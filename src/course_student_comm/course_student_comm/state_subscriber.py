"""HW1: command subscriber and state publisher."""
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import String

from course_student_comm.messages import StateTracker


class StateSubscriber(Node):
    def __init__(self):
        super().__init__("student_state_subscriber")
        self.last_command = None
        self.last_state = None
        self.tracker = StateTracker()
        self.subscription = self.create_subscription(
            String, "/student_command", self.on_command, 10)
        self.state_publisher = self.create_publisher(
            String, "/student_state", 10)
        self.status_subscription = self.create_subscription(
            String, "/piracer/status", self.on_status, 10)
        self.timer = self.create_timer(0.2, self.on_expire)
        self.get_logger().info("Waiting for student commands and PiRacer status")

    def on_command(self, msg):
        self.last_command = msg.data
        self.report(self.tracker.on_command(msg.data))

    def on_status(self, msg):
        self.report(self.tracker.on_status(msg.data))

    def on_expire(self):
        self.report(self.tracker.expire())

    def report(self, events):
        for state, line, error in events:
            if state:
                self.last_state = state
                self.state_publisher.publish(String(data=state))
            # rclpy refuses two severities from one line of code, hence two calls.
            if error:
                self.get_logger().warning(line)
            else:
                self.get_logger().info(line)


def main(args=None):
    rclpy.init(args=args)
    node = StateSubscriber()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
