# ROS 2 indoor robot (PiRacer)

This is a learning project. Its goal is to control a small robot car indoors with ROS 2 (Robot Operating System 2).

The robot is too small to run everything itself, so the work is shared between three computers. ROS 2 runs on a cloud server, and a laptop passes the commands to the robot.

## What the project uses

| Part | Used here | Its job |
|---|---|---|
| Robot | Waveshare PiRacer Standard, Raspberry Pi 4B, camera | Turns the motors and the steering |
| Laptop | Windows 10, Python 3, SSH client | Connects the server and the robot |
| Server | AWS EC2, Ubuntu 24.04, ROS 2 Jazzy | Runs ROS 2 and sends the drive commands |
| Network | Phone hotspot | Gives internet and connects the laptop with the robot |

ROS 2 is installed only on the server. The laptop and the robot do not need it.

## How the parts are connected

```text
Server (ROS 2)              Laptop                Robot
/cmd_vel topic
     |
cmd_vel_out node  --SSH-->  bridge.py  --SSH-->  drive_receiver.py --> motors
```

1. A ROS 2 program publishes the speed of the robot to the `/cmd_vel` topic.
2. The `cmd_vel_out` node reads this topic and prints the values.
3. `bridge.py` on the laptop changes the speed (m/s and rad/s) into steering and throttle.
4. `drive_receiver.py` on the robot moves the motors.

The laptop opens both SSH connections. The robot needs no open port to the internet.

## Install (once)

**Server.** Install ROS 2 Jazzy and `colcon` first. The folder must be `~/ros2_r_d`, because the bridge looks for it there.

```bash
git clone https://github.com/felkost/ros2_r_d.git ~/ros2_r_d
cd ~/ros2_r_d
source /opt/ros/jazzy/setup.bash
colcon build --symlink-install
```

**Laptop.** Install Python 3 and an SSH client, and clone this repository. No extra Python packages are needed.

**Robot.** The `piracer-py` library must be installed in `~/Robot/robot_env`. Then copy the receiver from the laptop:

```bash
scp piracer/pi/drive_receiver.py <user>@<robot>:Robot/
```

## Run

Replace the words in `< >` with your own values. **For the first test, lift the wheels off the ground.**

1. **Robot:** stop the gamepad program, because only one program may control the motors.

   ```bash
   sudo systemctl stop shanwan.service
   ```

2. **Laptop:** start the bridge in the project folder. Wait for the message `Bridge works`.

   ```bash
   python piracer/laptop/bridge.py <user>@<robot> ubuntu@<server> <path to the server key>
   ```

3. **Server:** drive forward at 0.3 m/s for 5 seconds.

   ```bash
   source ~/ros2_r_d/install/setup.bash
   ros2 topic pub -r 10 -t 50 /cmd_vel geometry_msgs/msg/Twist "{linear: {x: 0.3}}"
   ```

4. **To finish:** press `Ctrl+C` in the bridge window, run `sudo poweroff` on the robot, and stop the server in the AWS console. A running server costs money.

## Homework 1: the state of the robot

Turning the service on makes a node on the server ask the robot for a new camera frame once per period. The size, mean brightness and time of the frame come back in `/student_state`. No motor is used.

```text
Server                              Laptop                   Robot
/student_command  --> gateway --SSH--> status_bridge.py --SSH--> status_receiver.py --> camera
/student_state    <-- subscriber <-- /piracer/status
```

1. **Once:** copy the camera program: `scp piracer/pi/status_receiver.py <user>@<robot>:Robot/`
2. **Server:** `cd ~/ros2_r_d && git pull && colcon build --packages-select robot_control course_student_comm --symlink-install`
3. **Laptop:** `python piracer/laptop/status_bridge.py --aws-host ubuntu@<server> --aws-key <key> --robot-host <user>@<robot>` and wait for `Bridge ready`.
4. **Server:** `source install/setup.bash && ros2 launch course_student_comm student_communication.launch.py`
5. **Second server window:**

   ```bash
   ros2 service call /student_set_running example_interfaces/srv/SetBool '{data: true}'
   ros2 topic echo --full-length /student_state std_msgs/msg/String
   ```

`bash src/course_student_comm/test/smoke_aws.sh` checks the package on the server without the robot.

## Safety

- The motors stop after 0.5 seconds without a command, for example when the Wi-Fi connection is lost.
- The robot limits the throttle to 0.2 and the steering to 0.5. The steering motor can burn out if it pushes against its end position.
- Keep one hand near the power switch. If the Raspberry Pi freezes, only this switch stops the motors.

## What is done

- [x] Drive the robot from ROS 2 through the `/cmd_vel` topic
- [x] Stop the motors automatically when the connection is lost
- [x] Match the speed and the steering to measurements on the floor
- [x] Calibrate the camera: find the distance to a point on the floor from its row in the picture
- [ ] Homework 1: ask the robot for a camera measurement over topics and a service (written and tested with stand-ins, not yet run on ROS 2 or on the robot)
- [ ] Robot model (URDF)
- [ ] Navigation

## Folders

| Folder | Content |
|---|---|
| `src/robot_control` | ROS 2 package with the `cmd_vel_out` and `piracer_status_gateway` nodes |
| `src/course_student_comm` | Homework 1: publisher, subscriber, start/stop service, YAML |
| `src/robot_description` | Robot model, empty for now |
| `src/robot_navigation` | Navigation, empty for now |
| `piracer/laptop` | Laptop programs: drive bridge, status bridge, direct control without ROS 2, camera calibration |
| `piracer/pi` | Robot programs: motor control, camera measurement |

Files with the name `test_*.py` are tests. Example: `python piracer/laptop/test_bridge.py`.

The numbers in `bridge.py` and `camera_calibration.py` were measured on one car. Measure your own car before you use them.

## License

MIT, see [LICENSE](LICENSE).
