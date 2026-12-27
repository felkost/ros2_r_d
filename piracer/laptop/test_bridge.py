"""Run without a robot and a server: python piracer/laptop/test_bridge.py"""
import math
import sys

import bridge

assert bridge.to_car(0.0, 1.0) == (0.0, 0.0)
# The runs on the floor (their steering scatters by about 0.03): speed (m/s), turning radius (m, left is positive) -> steering, throttle.
for v, radius, steering, throttle in ((0.265, 0.648, 0.5, 0.15), (0.265, -0.813, -0.5, 0.15), (0.394, 1e9, -0.054, 0.2)):
    result = bridge.to_car(v, v / radius)
    assert math.isclose(result[0], steering, abs_tol=0.02) and math.isclose(result[1], throttle, abs_tol=0.002), result
# Backwards the same turn rate needs the wheels on the other side.
assert bridge.to_car(-0.3, 0.5) == (bridge.to_car(0.3, -0.5)[0], -bridge.to_car(0.3, 0.5)[1])
assert bridge.to_car(0.02, 9.0)[0] == 1.0
for bad in (b"", b"hello", b"nan 0", b"1", b"1 2 3"):
    assert bridge.parse(bad) is None

# The server prints noise, sends commands for 1 s, is silent for 1 s, then closes the link.
SERVER = """
import time
print("welcome", flush=True); print("ready", flush=True)
for _ in range(10): print("0.3 0.0", flush=True); time.sleep(0.1)
print("noise", flush=True); time.sleep(1)
"""


class Robot:
    def __init__(self):
        self.sent = []

    def send(self, steering, throttle):
        self.sent.append(throttle)


robot = Robot()
ros = bridge.RosLink("", "", [sys.executable, "-c", SERVER])
try:
    bridge.run(ros, robot)
    raise AssertionError("a closed server link was not reported")
except ConnectionError:
    pass
moving = [i for i, throttle in enumerate(robot.sent) if throttle > 0]
assert 10 <= len(moving) <= 17, robot.sent
assert robot.sent[-3:] == [0.0, 0.0, 0.0], robot.sent

try:
    bridge.RosLink("", "", [sys.executable, "-c", "print('error')"])
    raise AssertionError("a failed start was not reported")
except ConnectionError:
    pass
print("OK")
