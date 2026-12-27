"""Print every /cmd_vel message as "linear angular" (m/s, rad/s).

piracer/laptop/bridge.py starts this node over SSH and reads its output, so no
port is opened on the server.
"""
import rclpy
from geometry_msgs.msg import Twist
from rclpy.executors import ExternalShutdownException


def main():
    rclpy.init()
    node = rclpy.create_node("piracer_cmd_vel_out")
    node.create_subscription(
        Twist, "cmd_vel", lambda m: print(f"{m.linear.x:.4f} {m.angular.z:.4f}", flush=True), 1)
    print("ready", flush=True)
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException, BrokenPipeError):
        pass


if __name__ == "__main__":
    main()
