"""Run without a robot: python piracer/pi/test_drive_receiver.py"""
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import drive_receiver as receiver

FAKE = '''
import time
class PiRacerStandard:
    def set_steering_percent(self, v): print("S", v, flush=True)
    def set_throttle_percent(self, v): print("T", v, f"{time.monotonic():.3f}", flush=True)
'''
RUN = "import drive_receiver as r; r.gamepad_service_active = lambda: False; r.main()"


def start(folder):
    package = Path(folder) / "piracer"
    package.mkdir(exist_ok=True)
    (package / "__init__.py").write_text("")
    (package / "vehicles.py").write_text(FAKE)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([folder, str(Path(__file__).parent)]))
    process = subprocess.Popen([sys.executable, "-c", RUN], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, text=True, env=env)
    assert process.stdout.readline().strip() == "ready"
    return process


def send(process, text):
    process.stdin.write(text)
    process.stdin.flush()


def throttles(output):
    return [(float(line.split()[1]), float(line.split()[2])) for line in output.splitlines() if line.startswith("T ")]


assert receiver.parse("0.5 0.1") == (0.5, 0.1)
assert receiver.parse("-3 9") == (-receiver.MAX_STEERING, receiver.MAX_THROTTLE)
assert receiver.parse("1 0") == (receiver.MAX_STEERING, 0.0)
assert receiver.parse("0 -9") == (0.0, -receiver.MAX_THROTTLE)
for bad in ("", "1", "1 2 3", "a b", "nan 0.1", "0 inf"):
    assert receiver.parse(bad) is None, bad


class Flaky:
    errors = 3

    def set_throttle_percent(self, value):
        if self.errors:
            self.errors -= 1
            raise OSError

    def set_steering_percent(self, value):
        pass


assert receiver.stop(Flaky())

with tempfile.TemporaryDirectory() as folder:
    # Silence stops the motors although the link stays open.
    process = start(folder)
    send(process, "0.4 0.1\n")
    time.sleep(1.2)
    send(process, "0 0.1\nbroken\n")
    time.sleep(0.2)
    output, _ = process.communicate(timeout=5)
    values = throttles(output)
    assert values[0][0] == 0.1 and values[1][0] == 0.0, output
    assert 0.4 < values[1][1] - values[0][1] < 0.7, output
    assert "S 0.4\nT 0.1" in output and output.split("T 0.0", 1)[1].splitlines()[1] == "S 0.0", output
    assert values[-1][0] == 0.0 and output.strip().endswith("stopped"), output

    # A closed link stops the motors at once.
    process = start(folder)
    send(process, "0 0.1\n")
    time.sleep(0.2)
    output, _ = process.communicate(timeout=5)
    values = throttles(output)
    assert values[0][0] == 0.1 and values[-1][0] == 0.0, output

    # A dead session that stays open does not keep the receiver alive.
    process = start(folder)
    send(process, "0 0.1\n")
    assert process.wait(timeout=receiver.GIVE_UP + 2) == 0
    assert throttles(process.stdout.read())[-1][0] == 0.0
    process.stdin.close()

    # systemctl stop and a lost terminal stop the motors too (Linux only).
    if os.name == "posix":
        for number in (signal.SIGTERM, signal.SIGHUP):
            process = start(folder)
            send(process, "0 0.1\n")
            time.sleep(0.2)
            process.send_signal(number)
            output, _ = process.communicate(timeout=5)
            assert throttles(output)[-1][0] == 0.0 and "stopped" in output, output
        print("OK")
    else:
        print("OK, signals not tested on Windows")
