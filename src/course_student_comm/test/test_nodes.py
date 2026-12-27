"""Behaviour of the two nodes with a stand-in for rclpy: python test/test_nodes.py

It does not replace the run on ROS 2; it finds wrong logic before the server is paid for.
"""
import json
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class String:
    def __init__(self, data=""):
        self.data = data


class Logger:
    def __init__(self):
        self.lines = []

    def info(self, text):
        self.lines.append(("info", text))

    def warning(self, text):
        self.lines.append(("warning", text))


class Node:
    overrides = {}

    def __init__(self, name):
        self.published, self.subscribed, self.timers, self.values = {}, {}, [], {}
        self.logger = Logger()

    def declare_parameter(self, name, default, descriptor=None):
        self.values[name] = Node.overrides.get(name, default)

    def get_parameter(self, name):
        return SimpleNamespace(value=self.values[name])

    def create_publisher(self, kind, topic, depth):
        sent = self.published.setdefault(topic, [])
        return SimpleNamespace(publish=lambda message: sent.append(message.data))

    def create_subscription(self, kind, topic, callback, depth):
        self.subscribed[topic] = callback

    def create_service(self, kind, name, callback):
        self.service_name = name

    def create_timer(self, period, callback):
        self.timers.append(period)

    def get_logger(self):
        return self.logger


def module(name, **content):
    result = ModuleType(name)
    result.__dict__.update(content)
    return result


FAKES = {
    "rclpy": module("rclpy"),
    "rclpy.executors": module("rclpy.executors", ExternalShutdownException=RuntimeError),
    "rclpy.node": module("rclpy.node", Node=Node),
    "rcl_interfaces": module("rcl_interfaces"),
    "rcl_interfaces.msg": module("rcl_interfaces.msg", ParameterDescriptor=lambda **kw: kw),
    "std_msgs": module("std_msgs"),
    "std_msgs.msg": module("std_msgs.msg", String=String),
    "example_interfaces": module("example_interfaces"),
    "example_interfaces.srv": module("example_interfaces.srv", SetBool=object),
}


class NodesTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(sys.modules, FAKES)
        patcher.start()
        self.addCleanup(patcher.stop)
        from course_student_comm import command_publisher, state_subscriber
        from course_student_comm.messages import parse_command
        self.publisher_module, self.subscriber_module = command_publisher, state_subscriber
        self.parse = parse_command
        Node.overrides = {"robot_name": "piracer", "period": 1.0}

    def switch(self, node, value):
        response = node.on_running(SimpleNamespace(data=value), SimpleNamespace())
        return response.success, response.message

    def test_start_stop_start(self):
        node = self.publisher_module.CommandPublisher()
        sent = node.published["/student_command"]
        self.assertEqual(node.service_name, "/student_set_running")
        node.on_timer()
        self.assertEqual(sent, [])
        self.assertEqual(self.switch(node, True), (True, "running"))
        self.assertEqual(self.switch(node, True), (True, "running"))
        for _ in range(3):
            node.on_timer()
        self.assertEqual(self.switch(node, False), (True, "stopped"))
        node.on_timer()
        self.assertEqual(len(sent), 3)
        self.switch(node, True)
        node.on_timer()
        parsed = [self.parse(text) for text in sent]
        self.assertEqual([(name, counter) for name, counter, _ in parsed],
                         [("piracer", 0), ("piracer", 1), ("piracer", 2), ("piracer", 3)])
        self.assertEqual(len({request_id for _, _, request_id in parsed}), 4)

    def test_parameters(self):
        Node.overrides = {"robot_name": "piracer_standard", "period": 2}
        node = self.publisher_module.CommandPublisher()
        self.assertEqual(node.timers, [2.0])
        self.switch(node, True)
        node.on_timer()
        self.assertTrue(node.published["/student_command"][0].startswith("piracer_standard: command=0; "))
        for name, period in (("", 1.0), ("  ", 1.0), ("a\nb", 1.0), ("piracer", 0), ("piracer", -1.0),
                             ("piracer", float("inf")), ("piracer", float("nan")), ("piracer", "1"),
                             ("piracer", True)):
            Node.overrides = {"robot_name": name, "period": period}
            with self.assertRaises(ValueError, msg=(name, period)):
                self.publisher_module.CommandPublisher()

    def test_subscriber(self):
        node = self.subscriber_module.StateSubscriber()
        states = node.published["/student_state"]
        self.assertEqual(set(node.subscribed), {"/student_command", "/piracer/status"})
        command = "piracer: command=4; request_id=2e41a82b-0bdf-4fe6-a899-af410f0e053f"
        node.on_command(String(command))
        self.assertEqual(node.last_command, command)
        node.on_status(String(json.dumps({
            "version": 1, "kind": "response", "request_id": command[-36:], "robot_name": "piracer",
            "counter": 4, "source": "piracer", "status": "ok", "camera_ok": True, "width": 640,
            "height": 480, "brightness_percent": 43.1, "captured_at_utc": "2026-12-27T20:00:00.000Z"})))
        self.assertEqual(states[0], f"last={command}; hardware=pending")
        self.assertIn("hardware=ok", states[1])
        self.assertEqual(node.last_state, states[1])
        node.on_expire()
        self.assertEqual(len(states), 2)
        node.on_command(String("hello"))
        self.assertEqual(node.last_command, "hello")
        self.assertEqual(node.logger.lines[-1][0], "warning")


if __name__ == "__main__":
    unittest.main()
