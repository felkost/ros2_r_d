"""Drive the PiRacer Standard from "steering throttle" lines on standard input.

Run it over SSH, so no network port is opened on the robot:
    ssh -t <user>@<robot> '~/Robot/robot_env/bin/python ~/Robot/drive_receiver.py'

Both values are -1.0 to 1.0, reduced to the limits below. The motors stop when no valid line comes for TIMEOUT
seconds, when a line is invalid, and when the link or this program ends. The program
ends after GIVE_UP seconds of silence: a dropped SSH session can stay open for hours,
and its receiver would fight the next one.
"""
import math
import os
import queue
import signal
import subprocess
import sys
import threading

TIMEOUT = 0.5  # seconds without a command before the motors stop
GIVE_UP = 5.0  # seconds without a command before the program ends
MAX_THROTTLE = 0.2  # raise only after tests on the ground

# The steering servo burns out when it keeps pushing against the end stop.
# ponytail: 0.5 moved freely in the tests, the real end stop is not measured.
MAX_STEERING = 0.5


def parse(line):
    """Return (steering, throttle), or None if the line is not a valid command."""
    try:
        steering, throttle = (float(word) for word in line.split())
    except ValueError:
        return None
    if not (math.isfinite(steering) and math.isfinite(throttle)):
        return None
    return (max(-MAX_STEERING, min(MAX_STEERING, steering)),
            max(-MAX_THROTTLE, min(MAX_THROTTLE, throttle)))


def read_lines(lines):
    """Put every line of standard input in the queue, then None at its end."""
    rest = b""
    while True:
        try:
            data = os.read(0, 4096)
        except OSError:
            data = b""
        if not data:
            lines.put(None)
            return
        *full, rest = (rest + data).split(b"\n")
        for line in full:
            lines.put(line.decode("ascii", "replace"))


def drive(car, lines):
    silence = 0.0
    while silence < GIVE_UP:
        try:
            line = lines.get(timeout=TIMEOUT)
            while line is not None and not lines.empty():
                line = lines.get()  # after a delay only the newest command counts
        except queue.Empty:
            car.set_throttle_percent(0.0)
            car.set_steering_percent(0.0)  # do not hold a turn without commands
            silence += TIMEOUT
            continue
        silence = 0.0
        if line is None:
            return
        command = parse(line)
        if command is None:
            car.set_throttle_percent(0.0)
            print("invalid, stopped", flush=True)
            continue
        car.set_steering_percent(command[0])
        car.set_throttle_percent(command[1])


def stop(car):
    for _ in range(5):  # a single I2C error must not leave the motors on
        try:
            car.set_throttle_percent(0.0)
            car.set_steering_percent(0.0)
            return True
        except OSError:
            pass
    return False


def gamepad_service_active():
    return subprocess.run(["systemctl", "is-active", "--quiet", "shanwan.service"]).returncode == 0


def main():
    if gamepad_service_active():
        sys.exit("shanwan.service controls the motors. First: sudo systemctl stop shanwan.service")
    # The PCA9685 keeps its last output, so every normal way out must pass `finally`.
    # ponytail: kill -9 or a frozen Pi is not covered; that needs a hardware cut-off.
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit(0))

    from piracer.vehicles import PiRacerStandard
    car = PiRacerStandard()  # sets zero throttle, takes 2 seconds
    try:
        lines = queue.Queue()
        threading.Thread(target=read_lines, args=(lines,), daemon=True).start()
        print("ready", flush=True)
        drive(car, lines)
    except KeyboardInterrupt:
        pass
    finally:
        print("stopped" if stop(car) else "MOTORS MAY STILL RUN: switch the power off", flush=True)


if __name__ == "__main__":
    main()
