"""Send drive commands from the laptop to piracer/pi/drive_receiver.py on the robot over SSH.

    python piracer/laptop/robot_link.py <user>@<robot> <steering> <throttle> <seconds>

SSH asks for the password itself; this program never sees it.
"""
import subprocess
import sys
import time

PERIOD = 0.1  # seconds between commands; the robot stops after 0.5 s without one
RECEIVER = "~/Robot/robot_env/bin/python ~/Robot/drive_receiver.py"


class RobotLink:
    def __init__(self, target, command=None):
        self.process = subprocess.Popen(
            command or ["ssh", "-T", "-o", "ConnectTimeout=10", "-o", "ServerAliveInterval=2",
                        "-o", "ServerAliveCountMax=2", target, RECEIVER],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        if self.process.stdout.readline().strip() != b"ready":
            self.process.kill()
            raise ConnectionError("The robot did not start the receiver, see the message above.")

    def send(self, steering, throttle):
        if self.process.poll() is not None:
            raise ConnectionError("The link to the robot is closed.")
        try:
            self.process.stdin.write(f"{steering:.3f} {throttle:.3f}\n".encode())
            self.process.stdin.flush()
        except OSError as error:
            raise ConnectionError("The link to the robot is closed.") from error

    def close(self):
        """Stop the car and return the last words of the receiver."""
        try:
            self.send(0.0, 0.0)
        except ConnectionError:
            pass
        try:
            output, _ = self.process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            return "no answer"
        return output.decode("utf-8", "replace").strip() or "no answer"


def main():
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    steering, throttle, seconds = map(float, sys.argv[2:])
    link = RobotLink(sys.argv[1])
    print("Connected, sending. Ctrl+C stops.", flush=True)
    end = time.monotonic() + seconds
    try:
        while time.monotonic() < end:
            link.send(steering, throttle)
            time.sleep(PERIOD)
    except KeyboardInterrupt:
        pass
    except ConnectionError as error:
        print(error)
    finally:
        print("Robot:", link.close())


if __name__ == "__main__":
    main()
