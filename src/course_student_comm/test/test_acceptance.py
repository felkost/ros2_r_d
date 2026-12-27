"""Acceptance of homework 1 on the laptop: python test/test_acceptance.py  (about 40 s)

The real publisher, subscriber, Gateway, bridge and camera receiver work together and are
judged by the grading criteria. ROS 2 and the camera are stand-ins, so this is no proof of
the build, the launch, the ROS CLI or the robot: see smoke_aws.sh and the video.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
PROJECT = PACKAGE.parents[1]
LAPTOP = PROJECT / "piracer" / "laptop"

FILES = {
    # One process plays the ROS graph: topics, the service and the timers of all nodes.
    "rclpy/__init__.py": '''
import json, os, sys, time, uuid
from types import SimpleNamespace
topics, services, timers, queue, control = {}, {}, [], [], [0]
def event(**data):
    with open(os.environ["FAKE_EVENTS"], "a") as file:
        print(json.dumps(data), file=file)
def init(args=None): pass
def ok(): return True
def try_shutdown(): pass
def create_node(name):
    from rclpy.node import Node
    return Node(name)
def spin_once(node, timeout_sec=0.05):
    time.sleep(timeout_sec)
    with open(os.environ["FAKE_CONTROL"]) as file:  # "ros2 service call" from the test
        calls = file.read().split()
    while control[0] < len(calls):
        response = services["/student_set_running"](
            SimpleNamespace(data=calls[control[0]] == "true"), SimpleNamespace())
        event(service=calls[control[0]], success=response.success, message=response.message)
        control[0] += 1
    for timer in timers:
        if time.monotonic() >= timer[0]:
            timer[0] += timer[1]
            timer[2]()
    while queue:
        topic, data = queue.pop(0)
        for callback in topics.get(topic, []):
            callback(SimpleNamespace(data=data))
''',
    "rclpy/node.py": '''
import json, os, sys, time
from types import SimpleNamespace
import rclpy
class Node:
    def __init__(self, name):
        self.name, self.values = name, {}
    def declare_parameter(self, name, default, descriptor=None):
        self.values[name] = json.loads(os.environ["FAKE_PARAMETERS"]).get(self.name, {}).get(name, default)
    def get_parameter(self, name):
        return SimpleNamespace(value=self.values[name])
    def create_publisher(self, kind, topic, depth):
        def publish(message):
            rclpy.event(topic=topic, data=message.data, at=time.monotonic())
            rclpy.queue.append((topic, message.data))
        return SimpleNamespace(publish=publish, wait_for_all_acked=lambda timeout: True)
    def create_subscription(self, kind, topic, callback, depth):
        rclpy.topics.setdefault(topic, []).append(callback)
    def create_service(self, kind, name, callback):
        rclpy.services[name] = callback
    def create_timer(self, period, callback):
        rclpy.timers.append([time.monotonic() + period, period, callback])
    def get_logger(self):
        def log(text):
            print(f"[{self.name}] {text}", file=sys.stderr)
        return SimpleNamespace(info=log, warning=log)
    def destroy_node(self):
        pass
''',
    "rclpy/duration.py": "class Duration:\n    def __init__(self, seconds): pass\n",
    "rclpy/executors.py": "class ExternalShutdownException(Exception): pass\n",
    "rcl_interfaces/__init__.py": "",
    "rcl_interfaces/msg.py": "def ParameterDescriptor(**kw): return kw\n",
    "std_msgs/__init__.py": "",
    "std_msgs/msg.py": "class String:\n    def __init__(self, data=''): self.data = data\n",
    "example_interfaces/__init__.py": "",
    "example_interfaces/srv.py": "class SetBool: pass\n",
    # The camera sees what the test writes into FAKE_SCENE; an empty file means no camera.
    "picamera2.py": '''
import os
def scene():
    with open(os.environ["FAKE_SCENE"]) as file:
        return file.read()
class Frame:
    def __getitem__(self, key): return self
    def mean(self): return float(scene())
class Request:
    def get_metadata(self): return {"ExposureTime": 1, "AnalogueGain": 1.0}
    def make_array(self, name): return Frame()
    def release(self): pass
class Picamera2:
    def __init__(self):
        if not scene():
            raise RuntimeError("no cameras available")
    def create_preview_configuration(self, main): return {"main": main}
    def configure(self, config): self.config = config
    def camera_configuration(self): return self.config
    def start(self): pass
    def set_controls(self, controls): pass
    def capture_request(self, wait, flush): return Request()
    def stop(self): pass
    def close(self): pass
''',
    "aws.py": '''
import sys, time
import rclpy
from course_student_comm.command_publisher import CommandPublisher
from course_student_comm.state_subscriber import StateSubscriber
nodes = CommandPublisher(), StateSubscriber()  # what the launch file starts
if sys.argv[1] == "gateway":
    from robot_control.piracer_status_gateway import main
    main()
else:  # the bridge is not running
    end = time.monotonic() + float(sys.argv[1])
    while time.monotonic() < end:
        rclpy.spin_once(None)
''',
}
PI = "import status_receiver as r; r.WARM_UP = 0; r.main()"
ID = re.compile(r"request_id=([0-9a-f-]{36})")


def yaml_parameters():
    """The two values of the real config/student.yaml, the file that launch loads."""
    text = (PACKAGE / "config" / "student.yaml").read_text()
    assert text.startswith("student_command_publisher:\n  ros__parameters:\n"), text
    return {"robot_name": re.search(r"robot_name: (\S+)", text)[1],
            "period": float(re.search(r"period: (\S+)", text)[1])}


class World:
    """One run of the system in a temporary folder."""

    def __init__(self, folder, name, parameters, scene="128"):
        self.folder = Path(folder) / name
        self.folder.mkdir()
        for path, text in FILES.items():
            (self.folder / path).parent.mkdir(exist_ok=True)
            (self.folder / path).write_text(text)
        for path in ("events", "control"):
            (self.folder / path).write_text("")
        self.scene(scene)
        paths = [self.folder, PACKAGE, PROJECT / "src" / "robot_control", PROJECT / "piracer" / "pi"]
        self.env = dict(FAKE_EVENTS=str(self.folder / "events"), FAKE_CONTROL=str(self.folder / "control"),
                        FAKE_SCENE=str(self.folder / "scene"), PYTHONDONTWRITEBYTECODE="1",
                        FAKE_PARAMETERS=json.dumps({"student_command_publisher": parameters}),
                        PYTHONPATH=os.pathsep.join(map(str, paths)))

    def scene(self, value):
        (self.folder / "scene").write_text(value)

    def call(self, value):
        with open(self.folder / "control", "a") as file:
            print(value, file=file)

    def events(self, topic=None):
        lines = (self.folder / "events").read_text().split("\n")[:-1]  # the last one may be half written
        events = [json.loads(line) for line in lines]
        return events if topic is None else [e["data"] for e in events if e.get("topic") == topic]

    def commands(self):
        return self.events("/student_command")

    def states(self, word=""):
        return [s for s in self.events("/student_state") if word in s]

    def through_the_bridge(self, scenario):
        """Run the whole chain; scenario is a generator that yields what it waits for."""
        sys.path.insert(0, str(LAPTOP))
        import status_bridge

        class Scripted(status_bridge.Bridge):
            def show(bridge, wait):
                super().show(wait)
                nonlocal condition
                if "[BRIDGE] Bridge ready; waiting for ROS commands" not in printed:
                    return
                assert time.monotonic() < deadline, (self.events()[-10:], printed[-10:])
                if condition is None or condition():
                    try:
                        condition = next(steps)
                    except StopIteration:
                        raise KeyboardInterrupt from None

        printed, condition, steps = [], None, scenario()
        deadline = time.monotonic() + 60
        old = dict(os.environ)
        os.environ.update(self.env)
        try:
            with open(self.folder / "errors.log", "wb") as errors:
                Scripted(printed.append).run([sys.executable, str(self.folder / "aws.py"), "gateway"],
                                             [sys.executable, "-c", PI], errors)
        except KeyboardInterrupt:
            pass
        finally:
            os.environ.clear()
            os.environ.update(old)
        return printed


def pause(seconds):
    end = time.monotonic() + seconds
    return lambda: time.monotonic() >= end


@unittest.skipUnless((LAPTOP / "status_bridge.py").is_file(), "the project programs are not here")
class Homework1(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(temporary.cleanup)
        cls.parameters = yaml_parameters()
        period = cls.parameters["period"]
        cls.main = world = World(temporary.name, "main", cls.parameters)
        cls.marks = marks = {}

        def video():  # stages 4 to 9 of the report
            yield pause(2.5 * period)
            marks["before start"] = len(world.commands())
            world.call("true")
            yield lambda: len(world.states("hardware=ok")) >= 3
            world.scene("10")  # a hand over the lens
            yield lambda: len(world.states("brightness_percent=3.9")) >= 1
            world.scene("128")
            count = len(world.states("brightness_percent=50.2"))
            yield lambda: len(world.states("brightness_percent=50.2")) > count
            world.call("false")
            yield pause(0.5)
            marks["at stop"] = len(world.commands())
            yield pause(3 * period)
            marks["after stop"] = len(world.commands())
            world.call("true")
            yield lambda: len(world.commands()) >= marks["after stop"] + 2
            world.call("false")
            yield pause(0.5)

        cls.printed = world.through_the_bridge(video)

        # Stage 10: other values in the YAML, a new start.
        cls.changed = changed = World(temporary.name, "yaml", {"robot_name": "piracer_standard", "period": 2.0})

        def restart():
            changed.call("true")
            yield lambda: len(changed.states("hardware=ok")) >= 3

        changed.through_the_bridge(restart)

        cls.no_camera = broken = World(temporary.name, "camera", cls.parameters, scene="")

        def without_camera():
            broken.call("true")
            yield lambda: broken.states("hardware=camera_error")

        cls.camera_printed = broken.through_the_bridge(without_camera)

        cls.alone = alone = World(temporary.name, "alone", cls.parameters)
        alone.call("true")
        subprocess.run([sys.executable, str(alone.folder / "aws.py"), "8"], env=dict(os.environ, **alone.env),
                       check=True, capture_output=True, timeout=30)

    def test_publisher_sends_only_while_running(self):  # 3 points
        self.assertEqual(self.marks["before start"], 0)
        self.assertEqual(self.marks["after stop"], self.marks["at stop"])
        counters = [int(re.search(r"command=(\d+);", c)[1]) for c in self.main.commands()]
        self.assertEqual(counters, list(range(len(counters))))  # goes on after the second Start
        self.assertEqual(len(set(ID.findall("\n".join(self.main.commands())))), len(counters))

    def test_subscriber_passes_on_the_latest_state(self):  # 3 points
        commands, states = self.main.commands(), self.main.states()
        for command in commands[:3]:
            own = [s for s in states if s.startswith(f"last={command}; ")]
            self.assertEqual(own[0], f"last={command}; hardware=pending")
            self.assertRegex(own[1], r"hardware=ok; source=piracer; camera=ok; width=640; height=480; "
                                     r"brightness_percent=50\.2; captured_at_utc=\d{4}-\d\d-\d\dT")
            self.assertEqual(len(own), 2, own)

    def test_values_follow_what_the_camera_sees(self):  # the physical proof, A5
        brightness = [float(v) for v in re.findall(r"brightness_percent=([\d.]+)", "\n".join(self.main.states()))]
        covered = brightness.index(3.9)
        self.assertIn(50.2, brightness[:covered])
        self.assertIn(50.2, brightness[covered:])

    def test_service_switches_on_and_off(self):  # 3 points
        answers = [(e["service"], e["success"], e["message"]) for e in self.main.events() if "service" in e]
        self.assertEqual(answers, [("true", True, "running"), ("false", True, "stopped")] * 2)

    def test_yaml_parameters_change_the_behaviour(self):  # 2 points
        for world, name, period in ((self.main, self.parameters["robot_name"], self.parameters["period"]),
                                    (self.changed, "piracer_standard", 2.0)):
            sent = [e for e in world.events() if e.get("topic") == "/student_command"][:3]
            self.assertTrue(all(e["data"].startswith(f"{name}: command=") for e in sent), sent)
            for first, second in zip(sent, sent[1:]):
                self.assertAlmostEqual(second["at"] - first["at"], period, delta=0.3)
            self.assertTrue(world.states("hardware=ok"))

    def test_bridge_shows_both_directions(self):  # window W1 of the video
        for word in ("AWS Gateway ready", "Raspberry Pi ready", "Camera ready 640x480", " TX command=0 ",
                     "status=ok brightness=50.2 rtt="):
            self.assertTrue(any(word in line for line in self.printed), (word, self.printed))

    def test_no_values_are_invented_without_a_camera(self):
        self.assertTrue(any("[PI] Camera error: RuntimeError: no cameras" in l for l in self.camera_printed))
        state = self.no_camera.states("camera_error")[0]
        self.assertIn("source=piracer", state)
        self.assertNotIn("brightness", state)

    def test_criteria_hold_without_the_robot_and_say_timeout(self):
        commands = self.alone.commands()
        self.assertGreaterEqual(len(commands), 5)
        self.assertIn(f"last={commands[0]}; hardware=timeout; source=subscriber; error=no status in 5 s",
                      self.alone.states())
        self.assertFalse(self.alone.states("hardware=ok"))


if __name__ == "__main__":
    unittest.main()
