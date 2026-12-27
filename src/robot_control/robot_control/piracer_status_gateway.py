"""Pass /student_command to the PiRacer and its answer to /piracer/status.

piracer/laptop/status_bridge.py starts this node over SSH and talks to it over standard
input and output, one JSON object per line, so no port is opened on the server.
"""
import os
import queue
import threading

import rclpy
from rclpy.duration import Duration
from rclpy.executors import ExternalShutdownException
from std_msgs.msg import String

from robot_control.status_protocol import MAX_LINE, READY, GatewayCore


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
            if len(line) <= MAX_LINE:
                lines.put(line)
        rest = rest[:MAX_LINE + 1]  # a line that is too long stays too long and is dropped


def main():
    # Only the protocol may use standard output: everything else goes to standard error.
    output = os.dup(1)
    os.dup2(2, 1)
    rclpy.init()
    node = rclpy.create_node("piracer_status_gateway")
    publisher = node.create_publisher(String, "/piracer/status", 10)
    core = GatewayCore()
    closed = threading.Event()

    def publish(statuses):
        for status in statuses:
            publisher.publish(String(data=status))

    def send(line):
        data = (line + "\n").encode()
        try:
            while data:
                data = data[os.write(output, data):]
        except OSError:
            closed.set()

    def on_command(message):
        line, statuses = core.on_command(message.data)
        if line:
            send(line)
        publish(statuses)

    node.create_subscription(String, "/student_command", on_command, 10)
    node.get_logger().info(
        f"ROS_DOMAIN_ID={os.environ.get('ROS_DOMAIN_ID', '0')} "
        f"RMW_IMPLEMENTATION={os.environ.get('RMW_IMPLEMENTATION', 'default')}")
    lines = queue.Queue()
    threading.Thread(target=read_lines, args=(lines,), daemon=True).start()
    send(READY)
    try:
        while rclpy.ok() and not closed.is_set() and not core.silent():
            rclpy.spin_once(node, timeout_sec=0.05)
            while not lines.empty():
                line = lines.get()
                if line is None:
                    closed.set()
                    break
                statuses, note = core.on_line(line)
                publish(statuses)
                if note:
                    node.get_logger().warning(note)
            publish(core.tick())
        if rclpy.ok():
            publish(core.on_closed())
            publisher.wait_for_all_acked(Duration(seconds=1))
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
