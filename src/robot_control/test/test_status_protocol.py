"""Run without ROS: python src/robot_control/test/test_status_protocol.py"""
import json
import sys
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SRC / "robot_control"))
sys.path.insert(0, str(SRC / "course_student_comm"))
from robot_control.status_protocol import GatewayCore  # noqa: E402

ID = "2e41a82b-0bdf-4fe6-a899-af410f0e053f"
ID2 = "9c1d0000-0bdf-4fe6-a899-af410f0e053f"
COMMAND = f"piracer: command=4; request_id={ID}"


def answer(**change):
    data = {"version": 1, "kind": "response", "request_id": ID, "robot_name": "piracer", "counter": 4,
            "source": "piracer", "status": "ok", "camera_ok": True, "width": 640, "height": 480,
            "brightness_percent": 43.1, "captured_at_utc": "2026-12-27T20:15:30.123Z", "error": None}
    data.update(change)
    return json.dumps(data).encode()


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


class GatewayTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.core = GatewayCore(clock=self.clock)

    def statuses(self, texts):
        return [json.loads(text) for text in texts]

    def test_request_and_answer(self):
        line, published = self.core.on_command(COMMAND)
        self.assertEqual(published, [])
        self.assertEqual(json.loads(line), {"version": 1, "kind": "request", "request_id": ID,
                                            "robot_name": "piracer", "counter": 4,
                                            "operation": "get_status"})
        published = self.statuses(self.core.on_line(answer())[0])
        self.assertEqual([(s["status"], s["source"], s["brightness_percent"]) for s in published],
                         [("ok", "piracer", 43.1)])
        self.assertIsNotNone(self.core.on_command(f"piracer: command=5; request_id={ID2}")[0])

    def test_busy(self):
        self.core.on_command(COMMAND)
        line, published = self.core.on_command(f"piracer: command=5; request_id={ID2}")
        self.assertIsNone(line)
        busy = self.statuses(published)[0]
        self.assertEqual((busy["status"], busy["source"], busy["request_id"], busy["counter"]),
                         ("busy", "gateway", ID2, 5))
        self.assertIsNone(busy["width"])

    def test_timeout_then_late_answer(self):
        self.core.on_command(COMMAND)
        self.clock.now += 3.9
        self.assertEqual(self.core.tick(), [])
        self.clock.now += 0.2
        self.assertEqual(self.statuses(self.core.tick())[0]["status"], "timeout")
        published, note = self.core.on_line(answer())
        self.assertEqual(published, [])
        self.assertIn("late", note)

    def test_malformed(self):
        self.core.on_command(COMMAND)
        for junk in (b"", b"hello", b"[1]", b'{"kind":"ping"}', answer(request_id=ID2)):
            self.assertEqual(self.core.on_line(junk)[0], [], junk)
        for bad in (answer(counter=5), answer(source="gateway"), answer(status="great")):
            self.core.open = None
            self.core.on_command(COMMAND)
            self.assertEqual(self.statuses(self.core.on_line(bad)[0])[0]["status"], "transport_error", bad)

    def test_closed_link(self):
        self.assertEqual(self.core.on_closed(), [])
        self.core.on_command(COMMAND)
        lost = self.statuses(self.core.on_closed())[0]
        self.assertEqual((lost["status"], lost["source"]), ("transport_error", "gateway"))
        self.assertEqual(self.core.on_closed(), [])

    def test_foreign_text(self):
        self.assertEqual(self.core.on_command("hello"), (None, []))

    def test_silence_counts_only_after_the_first_ping(self):
        self.clock.now += 60
        self.assertFalse(self.core.silent())
        self.core.on_line(b'{"version":1,"kind":"ping"}')
        self.clock.now += 9
        self.assertFalse(self.core.silent())
        self.core.on_line(b'{"version":1,"kind":"ping"}')
        self.clock.now += 10.1
        self.assertTrue(self.core.silent())

    def test_same_pattern_as_the_homework_package(self):
        try:
            from course_student_comm import messages
        except ImportError:
            self.skipTest("the homework package is not here")
        from robot_control import status_protocol
        self.assertEqual(status_protocol.COMMAND.pattern, messages.COMMAND.pattern)


if __name__ == "__main__":
    unittest.main()
