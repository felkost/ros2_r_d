from setuptools import find_packages, setup

package_name = "robot_control"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="felkost",
    maintainer_email="felkost@users.noreply.github.com",
    description="Motion and status nodes for the PiRacer robot",
    license="MIT",
    entry_points={
        "console_scripts": [
            "cmd_vel_out = robot_control.cmd_vel_out:main",
            "piracer_status_gateway = robot_control.piracer_status_gateway:main",
        ],
    },
)
