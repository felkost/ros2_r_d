# ros2_r_d

ROS 2 indoor robot R&D workspace.

## Layout

- `src/robot_description` - URDF/robot model
- `src/robot_control` - motion control nodes
- `src/robot_navigation` - navigation
- `piracer/laptop`, `piracer/pi` - programs for the laptop and the robot, which have no ROS 2
- `build/`, `install/`, `log/` - colcon output (git-ignored)
- `.claude/` - agents and skills for AI-assisted work

## PiRacer bridge

`/cmd_vel` on the ROS 2 server -> laptop -> PiRacer Standard, over SSH only.

- Server: Ubuntu 24.04 with ROS 2 Jazzy; clone to `~/ros2_r_d`, then `colcon build`.
- Laptop: any OS with Python 3 and an SSH client; no extra Python packages.
- Robot: `piracer-py` in `~/Robot/robot_env`; copy `piracer/pi/drive_receiver.py` to `~/Robot`.

```bash
python piracer/laptop/bridge.py <user>@<robot> ubuntu@<server> <path to the server key>
```

The motors stop after 0.5 s without a command. Test with the wheels off the ground first.
Wheelbase, steering angle and speed in `bridge.py` are estimates: measure them on your car.
Never commit keys, passwords or real addresses.
