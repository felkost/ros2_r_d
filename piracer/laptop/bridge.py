"""Bridge /cmd_vel from ROS 2 on AWS to the PiRacer. The laptop needs no ROS.

    python piracer/laptop/bridge.py <user>@<robot> ubuntu@<server> <path to the server key>

The robot gets zero throttle when /cmd_vel is older than MAX_AGE, and stops by
itself when this program, the server link or the Wi-Fi fails.
"""
import math
import subprocess
import sys
import threading
import time

from robot_link import PERIOD, RobotLink

MAX_AGE = 0.5  # seconds; an older /cmd_vel means stop

# NOT MEASURED YET, replace after the tests on the ground.
WHEELBASE = 0.17  # m
MAX_STEER = 0.45  # rad, angle of the front wheels at steering 1.0
THROTTLE_PER_MPS = 0.5  # throttle for 1 m/s

# -i reads .bashrc, so the node gets the same ROS_DOMAIN_ID and RMW as the user's terminals.
REMOTE = 'bash -ic "source ~/ros2_r_d/install/setup.bash && exec ros2 run robot_control cmd_vel_out"'


def to_car(v, w):
    """Convert m/s and rad/s to (steering, throttle). Positive steering is left, as in ROS."""
    if abs(v) < 0.01:
        return 0.0, 0.0  # a car cannot turn in place
    steering = math.atan(WHEELBASE * w / v) / MAX_STEER
    return max(-1.0, min(1.0, steering)), max(-1.0, min(1.0, v * THROTTLE_PER_MPS))


def parse(line):
    try:
        v, w = map(float, line.split())
    except ValueError:
        return None
    return (v, w) if math.isfinite(v) and math.isfinite(w) else None


class RosLink:
    def __init__(self, target, key, command=None):
        self.process = subprocess.Popen(
            command or ["ssh", "-T", "-i", key, "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=2",
                        "-o", "ServerAliveCountMax=2", target, REMOTE],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        for line in self.process.stdout:
            if line.strip() == b"ready":
                break
        else:
            raise ConnectionError("The ROS node did not start on the server, see the message above.")
        self.latest = (0.0, 0.0, -math.inf)  # v, w, time of arrival
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            command = parse(line)
            if command:
                self.latest = (*command, time.monotonic())

    def command(self):
        """Return (steering, throttle); zero when /cmd_vel is missing or old."""
        if self.process.poll() is not None:
            raise ConnectionError("The link to the server is closed.")
        v, w, arrived = self.latest
        return to_car(v, w) if time.monotonic() - arrived <= MAX_AGE else (0.0, 0.0)

    def close(self):
        self.process.kill()


def run(ros, robot):
    shown = None
    while True:
        command = ros.command()
        robot.send(*command)
        if command != shown:
            print("steering {:+.2f}  throttle {:+.2f}".format(*command), flush=True)
            shown = command
        time.sleep(PERIOD)


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    print("Connecting to the server...", flush=True)
    ros = RosLink(sys.argv[2], sys.argv[3])  # first, because the robot gives up after 5 s of silence
    try:
        print("Connecting to the robot...", flush=True)
        robot = RobotLink(sys.argv[1])
        print("Bridge works. Ctrl+C stops.", flush=True)
        try:
            run(ros, robot)
        finally:
            print("Robot:", robot.close())
    except KeyboardInterrupt:
        pass
    except ConnectionError as error:
        print(error)
    finally:
        ros.close()


if __name__ == "__main__":
    main()
