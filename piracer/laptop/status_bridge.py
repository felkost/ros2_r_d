"""Pass requests for the state of the PiRacer from ROS 2 on AWS to the robot and the answers back.

    python piracer/laptop/status_bridge.py --aws-host ubuntu@<server> --aws-key <key> --robot-host <user>@<robot>

The laptop needs no ROS. It opens both SSH connections; SSH asks for the robot password
itself, this program never sees it. One JSON object per line in both directions.
"""
import argparse
import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

PING = 2.0  # seconds; the Gateway and the robot end after 10 s without any line
MAX_LINE = 4096
LIMIT = 32  # requests whose answer time is still measured
LOG = Path(__file__).resolve().parents[2] / "log" / "status_bridge.log"
SSH_OPTIONS = ["-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=2", "-o", "ServerAliveCountMax=2"]
# -i reads .bashrc, so the node gets the same ROS_DOMAIN_ID and RMW as the user's terminals.
GATEWAY = ('bash -ic "source ~/ros2_r_d/install/setup.bash && export RCUTILS_LOGGING_USE_STDOUT=0 '
           '&& exec ros2 run robot_control piracer_status_gateway"')
RECEIVER = "python3 ~/Robot/status_receiver.py"  # the system python3 has picamera2


def commands(aws_host, aws_key, robot_host):
    return (["ssh", "-T", "-i", aws_key, *SSH_OPTIONS, aws_host, GATEWAY],
            ["ssh", "-T", *SSH_OPTIONS, robot_host, RECEIVER])


def parse(line):
    """Return a version 1 message, or None for anything else, such as the noise of .bashrc."""
    if not line.endswith(b"\n") or len(line) > MAX_LINE + 1:
        return None
    try:
        message = json.loads(line)
        return message if message["version"] == 1 and isinstance(message["kind"], str) else None
    except (ValueError, TypeError, KeyError):
        return None


class Link:
    """One SSH process. Its thread reads; a second one pings it, from its ready on."""

    def __init__(self, name, command, errors, on_message):
        self.name, self.on_message = name, on_message
        self.hello = None
        self.ready, self.closed = threading.Event(), threading.Event()
        self.lock = threading.Lock()
        # An own process group: Ctrl+C must not kill ssh before this program closed its input.
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=errors, creationflags=flags)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in iter(lambda: self.process.stdout.readline(MAX_LINE + 1), b""):
            message = parse(line)
            if message is None:
                continue
            if self.ready.is_set():
                self.on_message(message)
            elif message["kind"] == "ready":
                self.hello = message
                self.ready.set()
                threading.Thread(target=self._ping, daemon=True).start()
        self.closed.set()

    def _ping(self):
        # Never prints: a selection in the console window must not stop the pings.
        while self.send({"version": 1, "kind": "ping"}) and not self.closed.wait(PING):
            pass

    def send(self, message):
        with self.lock:
            try:
                self.process.stdin.write((json.dumps(message) + "\n").encode())
                self.process.stdin.flush()
                return True
            except (OSError, ValueError):
                return False

    def close(self):
        """Close the input, so that the program on the other side ends by itself."""
        self.closed.set()
        with self.lock:
            try:
                self.process.stdin.close()
            except OSError:
                pass
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()


class Bridge:
    def __init__(self, out=lambda line: print(line, flush=True)):
        self.out = out
        self.lines = queue.Queue()  # only the main thread prints
        self.links = []
        self.robot = None
        self.sent = {}  # request_id -> (command number, time)

    def from_gateway(self, message):
        request_id = message.get("request_id")
        if not (message["kind"] == "request" and message.get("operation") == "get_status"
                and isinstance(request_id, str)):
            return
        tail = f"command={message.get('counter')} request_id={request_id[:8]}"
        if not (self.robot and self.robot.ready.is_set()):
            self.lines.put(f"[BRIDGE] PiRacer not ready, dropped {tail}")
            return
        if len(self.sent) >= LIMIT:
            del self.sent[next(iter(self.sent))]
        self.sent[request_id] = (tail, time.monotonic())
        if self.robot.send(message):
            self.lines.put(f"[BRIDGE] TX {tail} -> PiRacer")

    def from_robot(self, message):
        request_id = message.get("request_id")
        if not (message["kind"] == "response" and isinstance(request_id, str)):
            return
        self.links[0].send(message)
        tail, started = self.sent.pop(request_id, (f"request_id={request_id[:8]}", None))
        text = f"[BRIDGE] RX {tail} <- PiRacer status={message.get('status')}"
        if message.get("status") == "ok":
            text += f" brightness={message.get('brightness_percent')}"
        else:
            text += f" error={message.get('error')}"
        if started is not None:  # both times come from the clock of this laptop
            text += f" rtt={(time.monotonic() - started) * 1000:.0f} ms"
        self.lines.put(text)

    def show(self, wait):
        """Print what the threads reported; wait in short steps, so that Ctrl+C gets through."""
        try:
            self.out(self.lines.get(timeout=wait))
            while True:
                self.out(self.lines.get_nowait())
        except queue.Empty:
            pass

    def connect(self, name, command, errors, on_message):
        link = Link(name, command, errors, on_message)
        self.links.append(link)
        while not link.ready.is_set():
            if link.closed.is_set():
                raise ConnectionError(f"{name} did not start")
            self.show(0.1)
        return link

    def run(self, aws_command, robot_command, errors):
        """Work until a link closes (ConnectionError) or Ctrl+C."""
        try:
            self.out("[BRIDGE] Connecting to AWS Gateway...")
            self.connect("AWS Gateway", aws_command, errors, self.from_gateway)
            self.out("[BRIDGE] AWS Gateway ready")
            self.out("[BRIDGE] Connecting to PiRacer...")
            # self.robot is set before the link is ready; from_gateway checks ready.
            robot = Link("PiRacer", robot_command, errors, self.from_robot)
            self.links.append(robot)
            self.robot = robot
            while not robot.ready.is_set():
                if robot.closed.is_set():
                    raise ConnectionError("PiRacer did not start")
                self.show(0.1)
            self.out("[BRIDGE] Raspberry Pi ready")
            hello = robot.hello
            if hello.get("camera_ok") is True:
                self.out(f"[PI] Camera ready {hello.get('width')}x{hello.get('height')}")
            else:
                self.out(f"[PI] Camera error: {hello.get('error')}")
            self.out("[BRIDGE] Bridge ready; waiting for ROS commands")
            while True:
                for link in self.links:
                    if link.closed.is_set():
                        raise ConnectionError(f"Link to {link.name} closed")
                self.show(0.2)
        finally:
            for link in self.links:
                link.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--aws-host", required=True, help="ubuntu@<server address>")
    parser.add_argument("--aws-key", required=True, help="path to the private key of the server")
    parser.add_argument("--robot-host", required=True, help="<user>@<robot>")
    args = parser.parse_args()
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "ab") as errors:
        start = errors.tell()
        try:
            Bridge().run(*commands(args.aws_host, args.aws_key, args.robot_host), errors)
        except KeyboardInterrupt:
            print("[BRIDGE] Stopped")
        except ConnectionError as error:
            print(f"[BRIDGE] {error}")
            errors.flush()
            with open(LOG, "rb") as log:
                log.seek(start)
                print(*log.read().decode("utf-8", "replace").splitlines()[-8:], sep="\n")
            sys.exit(f"Full messages: {LOG}")


if __name__ == "__main__":
    main()
