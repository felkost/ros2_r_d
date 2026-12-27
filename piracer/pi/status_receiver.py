"""Answer "get_status" requests with a fresh frame of the camera of the PiRacer.

piracer/laptop/status_bridge.py starts it over SSH:
    ssh -T <user>@<robot> python3 ~/Robot/status_receiver.py

It needs the system python3 with picamera2, not robot_env. Standard input and output
carry one JSON object per line. No motor is touched and no picture leaves the robot.
"""
import json
import os
import queue
import re
import signal
import socket
import sys
import threading
import time
from datetime import datetime, timezone

SIZE = (640, 480)
FRAME_TIMEOUT = 2.0  # seconds; shorter than the 4 s of the Gateway
WARM_UP = 2.0  # seconds for the automatic exposure before it is fixed
SILENCE = 10.0  # seconds without any line, counted after the first ping
MAX_LINE = 4096
UUID = re.compile(r"[0-9a-f-]{36}")


class Camera:
    def __init__(self):
        from picamera2 import Picamera2

        self.camera = Picamera2()
        try:
            self.camera.configure(self.camera.create_preview_configuration(
                main={"size": SIZE, "format": "YUV420"}))
            self.width, self.height = self.camera.camera_configuration()["main"]["size"]
            self.camera.start()
            time.sleep(WARM_UP)
            request = self._request()
            try:
                metadata = request.get_metadata()
            finally:
                request.release()
            # Fixed exposure, or the camera would hide part of the change when the lens is covered.
            self.camera.set_controls({"AeEnable": False, "ExposureTime": metadata["ExposureTime"],
                                      "AnalogueGain": metadata["AnalogueGain"]})
        except BaseException:
            self.close()
            raise

    def _request(self):
        try:  # flush: only a frame whose exposure started after this call
            return self.camera.capture_request(wait=FRAME_TIMEOUT, flush=True)
        except TimeoutError:
            self.camera.cancel_all_and_flush()
            raise TimeoutError(f"no frame in {FRAME_TIMEOUT:g} s") from None

    def brightness(self):
        """Mean of the luma plane of a new frame, 0-100 %."""
        request = self._request()
        try:
            luma = request.make_array("main")[:self.height, :self.width]
            return round(100.0 * float(luma.mean()) / 255.0, 1)
        finally:
            request.release()

    def close(self):
        for action in (self.camera.stop, self.camera.close):
            try:
                action()
            except Exception as error:
                print("camera:", error, file=sys.stderr)


def answer(message, camera, start_error):
    """Return the response to a request, or None for a line that cannot be answered."""
    request_id = message.get("request_id")
    if message.get("kind") != "request" or not (isinstance(request_id, str) and UUID.fullmatch(request_id)):
        return None
    name, counter = message.get("robot_name"), message.get("counter")
    response = {"version": 1, "kind": "response", "request_id": request_id, "robot_name": name,
                "counter": counter, "source": "piracer", "status": "camera_error",
                "robot_hostname": socket.gethostname(), "camera_ok": None, "captured_at_utc": None,
                "width": None, "height": None, "brightness_percent": None, "error": None}
    if not (message.get("version") == 1 and message.get("operation") == "get_status"
            and isinstance(name, str) and name and type(counter) is int and counter >= 0):
        response.update(status="invalid_request", error="unknown operation or wrong fields")
    elif camera is None:
        response.update(camera_ok=False, error=start_error)
    else:
        try:
            brightness = camera.brightness()
        except Exception as error:
            response.update(camera_ok=False, error=str(error) or type(error).__name__)
        else:
            now = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            response.update(status="ok", camera_ok=True, captured_at_utc=now, width=camera.width,
                            height=camera.height, brightness_percent=brightness)
    return response


def read_lines(lines):
    """Put every line of standard input in the queue, then None at its end."""
    rest = b""
    while True:
        try:
            data = os.read(0, 4096)
        except OSError:
            data = b""
        if not data:
            lines.put(None)
            return
        *full, rest = (rest + data).split(b"\n")
        for line in full:
            if len(line) <= MAX_LINE:
                lines.put(line)
        rest = rest[:MAX_LINE + 1]  # a line that is too long stays too long and is dropped


def serve(lines, camera, start_error, send, silence):
    pinged = False
    while True:
        try:
            line = lines.get(timeout=silence if pinged else None)
        except queue.Empty:
            return  # a dead SSH session can stay open for hours and would keep the camera
        if line is None:
            return
        try:
            message = json.loads(line)
            kind = message["kind"]
        except (ValueError, TypeError, KeyError):
            print("ignored a line that is not a message", file=sys.stderr)
            continue
        if kind == "ping":
            pinged = True
            continue
        response = answer(message, camera, start_error)
        if response:
            send(response)


def main():
    # Only the protocol may use standard output: libraries that print go to standard error.
    output = os.dup(1)
    os.dup2(2, 1)

    def send(message):
        data = (json.dumps(message) + "\n").encode()
        while data:
            data = data[os.write(output, data):]

    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit(0))

    camera, error = None, None
    try:
        camera = Camera()
    except Exception as problem:  # no camera, another program uses it, or no frames
        error = f"{type(problem).__name__}: {problem}"
    try:
        lines = queue.Queue()
        threading.Thread(target=read_lines, args=(lines,), daemon=True).start()
        send({"version": 1, "kind": "ready", "source": "piracer", "camera_ok": camera is not None,
              "width": camera and camera.width, "height": camera and camera.height, "error": error})
        serve(lines, camera, error, send, SILENCE)
    except (KeyboardInterrupt, OSError):
        pass  # the link is gone
    finally:
        if camera:
            camera.close()


if __name__ == "__main__":
    main()
