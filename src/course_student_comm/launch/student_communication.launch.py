"""Start both student HW1 nodes with YAML parameters."""
from pathlib import Path
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    cfg = Path(get_package_share_directory("course_student_comm")) / "config" / "student.yaml"
    return LaunchDescription([
        Node(package="course_student_comm", executable="command_publisher",
             parameters=[str(cfg)]),
        Node(package="course_student_comm", executable="state_subscriber"),
    ])
