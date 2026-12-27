"""HW1: command publisher and start/stop service."""
import math
import sys
import uuid

import rclpy
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import String
from example_interfaces.srv import SetBool

from course_student_comm.messages import format_command


class CommandPublisher(Node):
    def __init__(self):
        super().__init__("student_command_publisher")
        # Both are read once, at the start; read_only makes "ros2 param set" say so.
        self.declare_parameter("robot_name", "student_robot", ParameterDescriptor(read_only=True))
        # dynamic_typing: "period: 2" in the YAML is as good as "period: 2.0".
        self.declare_parameter("period", 1.0, ParameterDescriptor(read_only=True, dynamic_typing=True))
        self.robot_name = self.get_parameter("robot_name").value
        period = self.get_parameter("period").value
        if not self.robot_name.strip() or "\n" in self.robot_name:
            raise ValueError("robot_name must be a non-empty single line")
        if (isinstance(period, bool) or not isinstance(period, (int, float))
                or not math.isfinite(period) or period <= 0):
            raise ValueError(f"period must be a positive number of seconds, got {period!r}")
        self.enabled = False
        self.counter = 0
        self.publisher = self.create_publisher(String, "/student_command", 10)
        self.service = self.create_service(
            SetBool, "/student_set_running", self.on_running)
        self.timer = self.create_timer(float(period), self.on_timer)
        self.get_logger().info(
            f"robot_name={self.robot_name} period={float(period)} running=false")

    def on_running(self, request, response):
        self.enabled = request.data
        response.success = True
        response.message = "running" if self.enabled else "stopped"
        self.get_logger().info("running=true" if self.enabled else "running=false")
        return response

    def on_timer(self):
        if not self.enabled:
            return
        request_id = str(uuid.uuid4())
        self.publisher.publish(String(data=format_command(self.robot_name, self.counter, request_id)))
        self.get_logger().info(f"Published command={self.counter} request_id={request_id[:8]}")
        self.counter += 1


def main(args=None):
    rclpy.init(args=args)
    try:
        node = CommandPublisher()
    except ValueError as error:
        rclpy.try_shutdown()
        sys.exit(f"student_command_publisher: {error}")
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
