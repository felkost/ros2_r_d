"""Text of /student_command and /student_state, and which answer belongs to which command.

No ROS here, so it can be tested on any computer. Every method returns a list of
events (state text or None, log line, is it an error).
"""
import json
import math
import re
import time

# robot_control/status_protocol.py has the same pattern; its test compares the two.
COMMAND = re.compile(r"(.+): command=(\d+); request_id=([0-9a-f-]{36})")
TIMEOUT = 5.0  # seconds without any status; longer than the 4 s of the Gateway
LIMIT = 32  # open commands, and statuses that arrived before their command
ERRORS = ("camera_error", "transport_error", "timeout", "busy", "invalid_request")


def format_command(robot_name, counter, request_id):
    return f"{robot_name}: command={counter}; request_id={request_id}"


def parse_command(text):
    """Return (robot_name, counter, request_id), or None for any other text."""
    match = COMMAND.fullmatch(text)
    return (match[1], int(match[2]), match[3]) if match else None


def _whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _result(status):
    """Return the part of the state after the command, or None if the status is not usable."""
    name, source = status.get("status"), status.get("source")
    if name == "ok":
        width, height = status.get("width"), status.get("height")
        brightness, captured = status.get("brightness_percent"), status.get("captured_at_utc")
        if not (source == "piracer" and status.get("camera_ok") is True
                and _whole(width) and width > 0 and _whole(height) and height > 0
                and isinstance(brightness, (int, float)) and not isinstance(brightness, bool)
                and math.isfinite(brightness) and 0 <= brightness <= 100
                and isinstance(captured, str) and captured):
            return None
        return (f"hardware=ok; source=piracer; camera=ok; width={width}; height={height}; "
                f"brightness_percent={brightness:.1f}; captured_at_utc={captured}")
    if name not in ERRORS or source not in ("piracer", "gateway"):
        return None
    reason = " ".join(str(status.get("error") or "not given").split())[:200]
    return f"hardware={name}; source={source}; error={reason}"


class StateTracker:
    def __init__(self, timeout=TIMEOUT, clock=time.monotonic):
        self.timeout = timeout
        self.clock = clock
        self.open = {}  # request_id -> (command text, robot_name, counter, deadline), oldest first
        self.early = {}  # request_id -> (status, arrival): it came on another topic first

    def on_command(self, text):
        command = parse_command(text)
        if command is None:
            state = (f"last={text}; hardware=invalid_request; source=subscriber; "
                     'error=text is not "<name>: command=<N>; request_id=<uuid>"')
            return [(state, "Command is not in the expected format, hardware=invalid_request", True)]
        robot_name, counter, request_id = command
        events = []
        if len(self.open) >= LIMIT:
            events.append(self._give_up(next(iter(self.open)), "too many open requests"))
        self.open[request_id] = (text, robot_name, counter, self.clock() + self.timeout)
        events.append((f"last={text}; hardware=pending",
                       f"Command received: command={counter} request_id={request_id[:8]}, hardware=pending",
                       False))
        if request_id in self.early:
            events += self._answer(self.early.pop(request_id)[0])
        return events

    def on_status(self, text):
        try:
            status = json.loads(text)
            valid = (status["kind"] == "response" and status["version"] == 1
                     and isinstance(status["request_id"], str))
        except (ValueError, TypeError, KeyError):
            valid = False
        if not valid:
            return [(None, "Ignored a status that is not a version 1 response", True)]
        if status["request_id"] not in self.open:
            if len(self.early) >= LIMIT:
                del self.early[next(iter(self.early))]
            self.early[status["request_id"]] = (status, self.clock())
            return []
        return self._answer(status)

    def expire(self):
        now = self.clock()
        self.early = {key: value for key, value in self.early.items() if now - value[1] < self.timeout}
        overdue = [key for key, value in self.open.items() if now >= value[3]]
        return [self._give_up(key, f"no status in {self.timeout:g} s") for key in overdue]

    def _answer(self, status):
        request_id = status["request_id"]
        text, robot_name, counter, _ = self.open[request_id]
        result = _result(status)
        if (result is None or status.get("robot_name") != robot_name
                or not _whole(status.get("counter")) or status["counter"] != counter):
            return [(None, f"Ignored a wrong status for request_id={request_id[:8]}", True)]
        del self.open[request_id]
        tail = f"command={counter} request_id={request_id[:8]}"
        if status["status"] == "ok":
            log = f"Robot state confirmed: {tail}, brightness={status['brightness_percent']:.1f}"
            return [(f"last={text}; {result}", log, False)]
        return [(f"last={text}; {result}", f"Robot state error: {tail}, hardware={status['status']}", True)]

    def _give_up(self, request_id, reason):
        text, _, counter, _ = self.open.pop(request_id)
        return (f"last={text}; hardware=timeout; source=subscriber; error={reason}",
                f"Robot state error: command={counter} request_id={request_id[:8]}, hardware=timeout",
                True)
