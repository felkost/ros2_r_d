"""Run without a robot: python piracer/pi/test_status_receiver.py"""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# A camera for this test only: its pictures are invented and prove nothing about the robot.
FAKE = '''
import os
def log(*words):
    with open(os.environ["FAKE_LOG"], "a") as file:
        print(*words, file=file)

class Frame:
    def __getitem__(self, key):
        assert key == (slice(None, 480), slice(None, 640)), key  # the Y plane of YUV420 only
        return self
    def mean(self):
        return 128.0

class Request:
    def get_metadata(self):
        return {"ExposureTime": 10000, "AnalogueGain": 2.0}
    def make_array(self, name):
        return Frame()
    def release(self):
        log("release")

class Picamera2:
    def __init__(self):
        print("noise of a library", flush=True)
        self.mode, self.frames = os.environ["FAKE_CAMERA"], 0
        if self.mode == "missing":
            raise RuntimeError("no cameras available")
    def create_preview_configuration(self, main):
        return {"main": main}
    def configure(self, config):
        self.config = config
    def camera_configuration(self):
        return self.config
    def start(self):
        log("start")
    def set_controls(self, controls):
        log("controls", controls["AeEnable"], controls["ExposureTime"], controls["AnalogueGain"])
    def capture_request(self, wait, flush):
        assert wait == 2.0 and flush is True
        self.frames += 1
        if self.mode == "dead" or (self.mode == "stuck" and self.frames > 1):
            raise TimeoutError
        return Request()
    def cancel_all_and_flush(self):
        log("flush")
    def stop(self):
        log("stop")
    def close(self):
        log("close")
'''
RUN = "import status_receiver as r; r.WARM_UP = 0; r.SILENCE = 1.0; r.main()"
ID = "2e41a82b-0bdf-4fe6-a899-af410f0e053f"


def request(**change):
    message = {"version": 1, "kind": "request", "request_id": ID, "robot_name": "piracer",
               "counter": 4, "operation": "get_status"}
    message.update(change)
    return json.dumps(message) + "\n"


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    (Path(folder) / "picamera2.py").write_text(FAKE)
    log = Path(folder) / "log.txt"

    def start(camera):
        log.write_text("")
        env = dict(os.environ, FAKE_CAMERA=camera, FAKE_LOG=str(log), PYTHONDONTWRITEBYTECODE="1",
                   PYTHONPATH=os.pathsep.join([folder, str(Path(__file__).parent)]))
        process = subprocess.Popen([sys.executable, "-c", RUN], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        return process, json.loads(process.stdout.readline())

    def ask(process, text):
        process.stdin.write(text)
        process.stdin.flush()
        return json.loads(process.stdout.readline())

    def finish(process):
        output, errors = process.communicate(timeout=5)
        assert process.returncode == 0 and output == "", (process.returncode, output, errors)
        return errors

    # A good camera: fixed exposure, a real-looking answer, only JSON on standard output.
    process, ready = start("ok")
    assert ready == {"version": 1, "kind": "ready", "source": "piracer", "camera_ok": True,
                     "width": 640, "height": 480, "error": None}, ready
    answer = ask(process, request())
    assert (answer["status"], answer["source"], answer["camera_ok"], answer["width"], answer["height"],
            answer["brightness_percent"], answer["request_id"], answer["robot_name"], answer["counter"]) \
        == ("ok", "piracer", True, 640, 480, 50.2, ID, "piracer", 4), answer
    assert answer["captured_at_utc"].endswith("Z") and answer["robot_hostname"], answer
    for bad in (request(operation="drive"), request(counter="4"), request(robot_name=""), request(version=2)):
        answer = ask(process, bad)
        assert answer["status"] == "invalid_request" and answer["brightness_percent"] is None, answer
    process.stdin.write('rm -rf /\n[1]\n' + request(request_id="; ls") + "x" * 5000 + "\n")
    assert ask(process, request())["status"] == "ok"  # junk before it got no answer
    errors = finish(process)
    assert "noise of a library" in errors
    assert "controls False 10000 2.0" in log.read_text() and log.read_text().endswith("stop\nclose\n"), log.read_text()

    # No camera: ready says so, and no value is invented.
    process, ready = start("missing")
    assert ready["camera_ok"] is False and "no cameras" in ready["error"], ready
    answer = ask(process, request())
    assert answer["status"] == "camera_error" and answer["camera_ok"] is False, answer
    assert answer["width"] is None and answer["brightness_percent"] is None and answer["captured_at_utc"] is None
    finish(process)

    # A listed camera that gives no frames does not keep "ready" from being sent.
    process, ready = start("dead")
    assert ready["camera_ok"] is False and "no frame" in ready["error"], ready
    finish(process)
    assert "flush" in log.read_text() and "close" in log.read_text()

    # A frame that stops coming later is reported for that request.
    process, ready = start("stuck")
    answer = ask(process, request())
    assert answer["status"] == "camera_error" and "no frame" in answer["error"], answer
    finish(process)

    # Without a ping it waits; after the first ping, silence ends it and frees the camera.
    process, ready = start("ok")
    time.sleep(1.5)
    assert process.poll() is None
    process.stdin.write('{"version":1,"kind":"ping"}\n')
    process.stdin.flush()
    assert process.wait(timeout=4) == 0
    assert log.read_text().endswith("close\n")
    process.stdin.close()

    if os.name == "posix":
        for number in (signal.SIGTERM, signal.SIGHUP):
            process, ready = start("ok")
            process.send_signal(number)
            process.communicate(timeout=5)
            assert log.read_text().endswith("close\n"), number
        print("OK")
    else:
        print("OK, signals not tested on Windows")
