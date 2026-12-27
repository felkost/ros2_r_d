"""Run without ROS: python test/test_messages.py"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from course_student_comm import messages  # noqa: E402

ID = "2e41a82b-0bdf-4fe6-a899-af410f0e053f"
ID2 = "9c1d0000-0bdf-4fe6-a899-af410f0e053f"


def status(request_id=ID, counter=4, **change):
    data = {"version": 1, "kind": "response", "request_id": request_id, "robot_name": "piracer",
            "counter": counter, "source": "piracer", "status": "ok", "robot_hostname": "Dell1234",
            "camera_ok": True, "captured_at_utc": "2026-12-27T20:15:30.123Z", "width": 640,
            "height": 480, "brightness_percent": 43.1, "error": None}
    data.update(change)
    return json.dumps(data)


class Clock:
    now = 100.0

    def __call__(self):
        return self.now


def texts(events):
    return [state for state, _, _ in events if state]


class MessagesTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.tracker = messages.StateTracker(clock=self.clock)
        self.command = messages.format_command("piracer", 4, ID)

    def test_format_and_parse(self):
        self.assertEqual(self.command, f"piracer: command=4; request_id={ID}")
        self.assertEqual(messages.parse_command(self.command), ("piracer", 4, ID))
        for bad in ("", "hello", "piracer: command=4", self.command + " x", self.command + "\n",
                    f": command=1; request_id={ID}", "piracer: command=1; request_id=123"):
            self.assertIsNone(messages.parse_command(bad), bad)

    def test_pending_then_ok(self):
        self.assertEqual(texts(self.tracker.on_command(self.command)),
                         [f"last={self.command}; hardware=pending"])
        self.assertEqual(texts(self.tracker.on_status(status())),
                         [f"last={self.command}; hardware=ok; source=piracer; camera=ok; width=640; "
                          "height=480; brightness_percent=43.1; "
                          "captured_at_utc=2026-12-27T20:15:30.123Z"])

    def test_answer_keeps_its_own_command(self):
        newer = messages.format_command("piracer", 5, ID2)
        self.tracker.on_command(self.command)
        self.tracker.on_command(newer)
        self.assertIn(f"last={self.command}; hardware=ok", texts(self.tracker.on_status(status()))[0])

    def test_status_before_command(self):
        busy = status(source="gateway", status="busy", camera_ok=None, captured_at_utc=None,
                      width=None, height=None, brightness_percent=None, error="previous request open")
        self.assertEqual(texts(self.tracker.on_status(busy)), [])
        self.assertEqual(texts(self.tracker.on_command(self.command)),
                         [f"last={self.command}; hardware=pending",
                          f"last={self.command}; hardware=busy; source=gateway; error=previous request open"])

    def test_old_early_status_is_forgotten(self):
        self.tracker.on_status(status())
        self.clock.now += 6
        self.tracker.expire()
        self.assertEqual(len(texts(self.tracker.on_command(self.command))), 1)

    def test_late_and_repeated(self):
        self.tracker.on_command(self.command)
        self.tracker.on_status(status())
        self.assertEqual(texts(self.tracker.on_status(status())), [])
        other = messages.format_command("piracer", 5, ID2)
        self.tracker.on_command(other)
        self.clock.now += 6
        self.assertEqual(texts(self.tracker.expire()),
                         [f"last={other}; hardware=timeout; source=subscriber; error=no status in 5 s"])
        self.assertEqual(texts(self.tracker.on_status(status(ID2, 5))), [])

    def test_not_expired_too_early(self):
        self.tracker.on_command(self.command)
        self.clock.now += 4.9
        self.assertEqual(self.tracker.expire(), [])

    def test_limit_of_open_requests(self):
        ids = [f"{n:08d}-0bdf-4fe6-a899-af410f0e053f" for n in range(33)]
        states = []
        for n, request_id in enumerate(ids):
            states += texts(self.tracker.on_command(messages.format_command("piracer", n, request_id)))
        reported = [text for text in states if "hardware=timeout" in text]
        self.assertEqual(len(reported), 1)
        self.assertIn("command=0;", reported[0])

    def test_foreign_text(self):
        state = texts(self.tracker.on_command("hello"))
        self.assertEqual(len(state), 1)
        self.assertTrue(state[0].startswith("last=hello; hardware=invalid_request; source=subscriber"))

    def test_bad_status_is_ignored(self):
        self.tracker.on_command(self.command)
        for bad in ("", "not json", "[]", status(kind="request"), status(version=2),
                    status(request_id=ID2), status(counter=5), status(counter="4"),
                    status(robot_name="other"), status(source="gateway"), status(camera_ok=False),
                    status(width=0), status(height=None), status(brightness_percent=101),
                    status(brightness_percent=float("nan")), status(captured_at_utc=""),
                    status(status="great"), status(status="timeout", source="nobody")):
            self.assertEqual(texts(self.tracker.on_status(bad)), [], bad)
        self.assertEqual(len(texts(self.tracker.on_status(status()))), 1)  # still open

    def test_error_reason_is_one_short_line(self):
        self.tracker.on_command(self.command)
        state = texts(self.tracker.on_status(status(status="camera_error", camera_ok=False,
                                                    width=None, height=None, brightness_percent=None,
                                                    captured_at_utc=None, error="a\nb" + "x" * 500)))[0]
        self.assertNotIn("\n", state)
        self.assertLess(len(state), 400)
        self.assertIn("hardware=camera_error; source=piracer; error=a b", state)


if __name__ == "__main__":
    unittest.main()
