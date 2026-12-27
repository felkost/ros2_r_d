"""Run without a robot: python piracer/laptop/test_robot_link.py"""
import os
import sys
import tempfile
import time
from pathlib import Path

from robot_link import PERIOD, RobotLink

PI = Path(__file__).parents[1] / "pi"
FAKE = '''
import os, time
log = open(os.environ["FAKE_LOG"], "a", buffering=1)
class PiRacerStandard:
    def set_steering_percent(self, v): pass
    def set_throttle_percent(self, v): print(time.time(), v, file=log)
'''
RUN = "import drive_receiver as r; r.gamepad_service_active = lambda: False; r.main()"

with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    package = Path(folder) / "piracer"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "vehicles.py").write_text(FAKE)
    os.environ["PYTHONPATH"] = os.pathsep.join([folder, str(PI)])
    command = [sys.executable, "-c", RUN]

    def log(name):
        os.environ["FAKE_LOG"] = str(Path(folder) / name)
        return lambda: [tuple(map(float, line.split())) for line in (Path(folder) / name).read_text().splitlines()]

    # A steady stream keeps the motors on; close() stops them.
    read = log("steady")
    link = RobotLink("", command)
    for _ in range(12):
        link.send(0.0, 0.1)
        time.sleep(PERIOD)
    assert all(value == 0.1 for _, value in read()), read()
    assert link.close() == "stopped"
    assert read()[-1][1] == 0.0

    # The sender hangs: the robot stops by itself, although the link is open.
    read = log("silent")
    link = RobotLink("", command)
    link.send(0.0, 0.1)
    time.sleep(0.8)
    assert read()[-1][1] == 0.0, read()
    link.close()

    # The receiver dies: the laptop notices.
    log("dead")
    link = RobotLink("", command)
    link.process.kill()
    link.process.wait()
    try:
        link.send(0.0, 0.1)
        raise AssertionError("a closed link was not reported")
    except ConnectionError:
        pass

    # The receiver refuses to start.
    try:
        RobotLink("", [sys.executable, "-c", "print('no')"])
        raise AssertionError("a failed start was not reported")
    except ConnectionError:
        pass
print("OK")
