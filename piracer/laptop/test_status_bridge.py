"""Run without a robot and a server: python piracer/laptop/test_status_bridge.py

The real Gateway node, bridge and receiver work together; only ROS and the camera are stand-ins.
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import status_bridge

PROJECT = Path(__file__).resolve().parents[2]

FILES = {
    "rclpy/__init__.py": '''
import os, sys, time, uuid
from std_msgs.msg import String
class Node:
    counter, due = 0, 0.0
    def create_publisher(self, kind, topic, depth):
        return self
    def publish(self, message):
        with open(os.environ["FAKE_STATUS"], "a") as file:
            print(message.data, file=file)
    def wait_for_all_acked(self, timeout):
        return True
    def create_subscription(self, kind, topic, callback, depth):
        self.callback, self.due = callback, time.monotonic() + 0.3
    def get_logger(self):
        return self
    def info(self, text):
        print(text, file=sys.stderr)
    warning = info
    def destroy_node(self):
        pass
def init(): pass
def ok(): return True
def try_shutdown(): pass
def create_node(name): return Node()
def spin_once(node, timeout_sec):
    time.sleep(timeout_sec)
    if time.monotonic() >= node.due:
        node.callback(String(data=f"piracer: command={node.counter}; request_id={uuid.uuid4()}"))
        node.counter += 1
        node.due = time.monotonic() + 0.4
''',
    "rclpy/duration.py": "class Duration:\n    def __init__(self, seconds): pass\n",
    "rclpy/executors.py": "class ExternalShutdownException(Exception): pass\n",
    "std_msgs/__init__.py": "",
    "std_msgs/msg.py": "class String:\n    def __init__(self, data=''): self.data = data\n",
    "picamera2.py": '''
import os, time
class Frame:
    def __getitem__(self, key): return self
    def mean(self): return 128.0
class Request:
    def get_metadata(self): return {"ExposureTime": 1, "AnalogueGain": 1.0}
    def make_array(self, name): return Frame()
    def release(self): pass
class Picamera2:
    def create_preview_configuration(self, main): return {"main": main}
    def configure(self, config): self.config = config
    def camera_configuration(self): return self.config
    def start(self): pass
    def set_controls(self, controls): pass
    def capture_request(self, wait, flush):
        time.sleep(float(os.environ.get("FAKE_FRAME_TIME", "0")))
        return Request()
    def stop(self): pass
    def close(self):
        open(os.environ["FAKE_CLOSED"], "w").close()
''',
}
GATEWAY = ('import functools; print("welcome from .bashrc", flush=True); '
           'import robot_control.piracer_status_gateway as g; '
           'g.GatewayCore = functools.partial(g.GatewayCore, silence=1.0); g.main()')
PI = "import time; time.sleep({}); import status_receiver as r; r.WARM_UP = 0; r.main()"

status_bridge.PING = 0.3

aws_command, pi_command = status_bridge.commands("ubuntu@server", "key.pem", "user@robot")
assert aws_command[:3] == ["ssh", "-T", "-i"] and aws_command[-2] == "ubuntu@server", aws_command
assert "exec ros2 run robot_control piracer_status_gateway" in aws_command[-1], aws_command
assert "RCUTILS_LOGGING_USE_STDOUT=0" in aws_command[-1], aws_command
assert pi_command[-2:] == ["user@robot", "python3 ~/Robot/status_receiver.py"], pi_command

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    folder = Path(folder)
    for name, text in FILES.items():
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_text(text)
    os.environ["PYTHONPATH"] = os.pathsep.join(
        [str(folder), str(PROJECT / "src" / "robot_control"), str(PROJECT / "piracer" / "pi")])
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

    def run(case, enough, pi_delay=0.0, frame_time=0.0, pi=None):
        """Run the bridge until enough(bridge, line) says so; return what it printed and what ROS got."""
        os.environ.update(FAKE_STATUS=str(folder / f"{case}.status"), FAKE_CLOSED=str(folder / f"{case}.closed"),
                          FAKE_FRAME_TIME=str(frame_time))
        lines = []
        deadline = time.monotonic() + 20

        def out(line):
            lines.append(line)
            assert time.monotonic() < deadline, lines
            enough(bridge, line)

        bridge = status_bridge.Bridge(out)
        error = None
        with open(folder / f"{case}.log", "wb") as errors:
            try:
                bridge.run([sys.executable, "-c", GATEWAY],
                           pi or [sys.executable, "-c", PI.format(pi_delay)], errors)
            except KeyboardInterrupt:
                pass
            except ConnectionError as problem:
                error = str(problem)
        statuses = folder / f"{case}.status"
        return (lines, [json.loads(text) for text in statuses.read_text().splitlines()] if statuses.exists() else [],
                error, bridge)

    def stop_after(word, count=1):
        seen = []

        def enough(bridge, line):
            if word in line:
                seen.append(line)
                if len(seen) == count:
                    raise KeyboardInterrupt
        return enough

    # The whole chain: requests go to the Pi, its answers reach ROS with the same ID.
    lines, statuses, error, bridge = run("chain", stop_after(" RX ", 3))
    assert lines[:4] == ["[BRIDGE] Connecting to AWS Gateway...", "[BRIDGE] AWS Gateway ready",
                         "[BRIDGE] Connecting to PiRacer...", "[BRIDGE] Raspberry Pi ready"], lines
    assert "[PI] Camera ready 640x480" in lines and "[BRIDGE] Bridge ready; waiting for ROS commands" in lines
    ok = [status for status in statuses if status["status"] == "ok"]
    assert len(ok) >= 3 and all(status["source"] == "piracer" and status["brightness_percent"] == 50.2
                                for status in ok), statuses
    sent = {line.split("request_id=")[1].split()[0] for line in lines if " TX " in line}
    assert {status["request_id"][:8] for status in ok} <= sent, (statuses, lines)
    assert any("status=ok brightness=50.2 rtt=" in line for line in lines), lines
    # Ctrl+C: both programs end by themselves and the camera is free.
    assert [link.process.returncode for link in bridge.links] == [0, 0]
    assert (folder / "chain.closed").exists()

    # Ctrl+C with a request open: the Gateway still reports it.
    lines, statuses, error, bridge = run("open", stop_after(" TX "), frame_time=1.0)
    assert statuses and statuses[-1]["status"] == "transport_error", statuses

    # The robot side dies.
    def kill_pi(bridge, line):
        if " RX " in line:
            bridge.links[1].process.kill()

    lines, statuses, error, bridge = run("dead", kill_pi)
    assert error == "Link to PiRacer closed", (error, lines)
    assert bridge.links[0].process.returncode == 0

    # The password is typed for longer than the silence limit: the Gateway keeps waiting.
    lines, statuses, error, bridge = run("slow", stop_after("status=ok"), pi_delay=2.5)
    assert error is None and any("not ready" in line for line in lines), (error, lines)

    # A side that does not start is named.
    lines, statuses, error, bridge = run("nostart", stop_after("never"), pi=[sys.executable, "-c", "print('no')"])
    assert error == "PiRacer did not start", (error, lines)
    assert bridge.links[0].process.returncode == 0

print("OK")
