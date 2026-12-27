"""Requests to the PiRacer and its answers, for piracer_status_gateway. No ROS here.

One request is open at a time. Status texts are JSON, ready for /piracer/status.
"""
import json
import re
import time

# The same pattern as in course_student_comm/messages.py; the test compares the two.
COMMAND = re.compile(r"(.+): command=(\d+); request_id=([0-9a-f-]{36})")
TIMEOUT = 4.0  # seconds for an answer; the subscriber waits 5
SILENCE = 10.0  # seconds without any line from the laptop, counted after its first ping
MAX_LINE = 4096
READY = '{"version":1,"kind":"ready","source":"gateway"}'
ANSWERS = ("ok", "camera_error", "invalid_request")  # what the robot may say
FIELDS = ("robot_hostname", "camera_ok", "captured_at_utc", "width", "height",
          "brightness_percent", "error")


def failure(request, status, error):
    """A response made here, without any measured value."""
    data = {"version": 1, "kind": "response", "request_id": request["request_id"],
            "robot_name": request["robot_name"], "counter": request["counter"],
            "source": "gateway", "status": status}
    data.update(dict.fromkeys(FIELDS))
    data["error"] = error
    return json.dumps(data)


class GatewayCore:
    def __init__(self, timeout=TIMEOUT, silence=SILENCE, clock=time.monotonic):
        self.timeout = timeout
        self.silence = silence
        self.clock = clock
        self.open = None  # (request, deadline)
        self.heard = None  # time of the last line, from the first ping on

    def on_command(self, text):
        """Return (line for the laptop or None, statuses to publish)."""
        match = COMMAND.fullmatch(text)
        if not match:
            return None, []  # the subscriber reports it
        request = {"version": 1, "kind": "request", "request_id": match[3], "robot_name": match[1],
                   "counter": int(match[2]), "operation": "get_status"}
        if self.open:
            return None, [failure(request, "busy", "the previous request is still open")]
        self.open = (request, self.clock() + self.timeout)
        return json.dumps(request), []

    def on_line(self, line):
        """Return (statuses to publish, note for the log or None) for a line from the laptop."""
        try:
            message = json.loads(line)
            kind = message["kind"]
        except (ValueError, TypeError, KeyError):
            return [], "Ignored a line that is not a message"
        if kind == "ping" or self.heard is not None:
            self.heard = self.clock()
        if kind == "ping":
            return [], None
        if kind != "response":
            return [], f"Ignored a message of kind {kind!r}"
        if not self.open or message.get("request_id") != self.open[0]["request_id"]:
            return [], "Ignored a late or unknown answer"
        request = self.open[0]
        self.open = None
        if (message.get("version") != 1 or message.get("source") != "piracer"
                or message.get("status") not in ANSWERS
                or message.get("robot_name") != request["robot_name"]
                or message.get("counter") != request["counter"]):
            return [failure(request, "transport_error", "the answer of the robot was malformed")], None
        return [json.dumps(message)], None

    def tick(self):
        if not self.open or self.clock() < self.open[1]:
            return []
        request, self.open = self.open[0], None
        return [failure(request, "timeout", f"no answer in {self.timeout:g} s")]

    def silent(self):
        return self.heard is not None and self.clock() - self.heard > self.silence

    def on_closed(self):
        if not self.open:
            return []
        request, self.open = self.open[0], None
        return [failure(request, "transport_error", "the link to the laptop closed")]
