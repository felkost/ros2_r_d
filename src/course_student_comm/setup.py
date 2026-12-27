from setuptools import setup

package_name = "course_student_comm"
setup(
    name=package_name, version="0.1.0", packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        ("share/" + package_name + "/launch", ["launch/student_communication.launch.py"]),
        ("share/" + package_name + "/config", ["config/student.yaml"]),
    ],
    install_requires=["setuptools"], zip_safe=True,
    maintainer="felkost", maintainer_email="felkost@users.noreply.github.com",
    description="Homework 1: commands and states of the PiRacer over topics and a service",
    license="Apache-2.0",
    entry_points={"console_scripts": [
        "command_publisher = course_student_comm.command_publisher:main",
        "state_subscriber = course_student_comm.state_subscriber:main",
    ]},
)
