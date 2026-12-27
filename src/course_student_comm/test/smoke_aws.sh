#!/usr/bin/env bash
# Smoke test of homework 1 on real ROS 2, on the server, without the bridge and the robot:
#   bash ~/ros2_r_d/src/course_student_comm/test/smoke_aws.sh
# It builds, launches and checks the six grading criteria with the ROS CLI. student.yaml
# is changed for the last check and restored.
cd "$(dirname "$0")/../../.." || exit 1
source /opt/ros/jazzy/setup.bash
export PYTHONUNBUFFERED=1
YAML=src/course_student_comm/config/student.yaml
SAVED=$(mktemp) && cp "$YAML" "$SAVED"
LAUNCH=
FAILED=0
set -m  # an own process group for launch, so that Ctrl+C can be sent to it

stop_launch() { [ -n "$LAUNCH" ] && kill -INT -- "-$LAUNCH" 2>/dev/null && wait "$LAUNCH"; LAUNCH=; }
finish() { stop_launch; cp "$SAVED" "$YAML"; rm -f "$SAVED"; }
trap finish EXIT

check() {  # check "what" command...
    local what=$1; shift
    if "$@"; then echo "PASS  $what"; else echo "FAIL  $what"; FAILED=1; fi
}
build() { colcon build --packages-select robot_control course_student_comm --symlink-install && source install/setup.bash; }
start_launch() { ros2 launch course_student_comm student_communication.launch.py & LAUNCH=$!; sleep 6; }
set_running() { timeout 15 ros2 service call /student_set_running example_interfaces/srv/SetBool "{data: $1}"; }
commands_in() { timeout "$1" ros2 topic echo --full-length /student_command std_msgs/msg/String | grep -c '^data:'; }

check "1 build" build
[ "$FAILED" = 0 ] || exit 1
if ros2 node list | grep -q -E '^/(student_|piracer_status_gateway)'; then echo "Stop the running launch and the bridge first."; exit 1; fi
start_launch
check "1 both nodes run" test "$(ros2 node list | grep -c -E '^/student_(command_publisher|state_subscriber)$')" = 2
check "6 service type" test "$(ros2 service type /student_set_running)" = example_interfaces/srv/SetBool
check "2 no commands before Start" test "$(commands_in 5)" = 0
check "4 Start" grep -q "success=True, message='running'" <<<"$(set_running true)"
check "2 commands while running" test "$(commands_in 6)" -ge 3
STATES=$(timeout 12 ros2 topic echo --full-length /student_state std_msgs/msg/String)
check "3 state holds the command and pending" grep -q "last=piracer: command=.*hardware=pending" <<<"$STATES"
check "3 state says timeout without the robot" grep -q "hardware=timeout; source=subscriber" <<<"$STATES"
check "4 Stop" grep -q "success=True, message='stopped'" <<<"$(set_running false)"
sleep 1
check "2 no commands after Stop" test "$(commands_in 4)" = 0

stop_launch
sed -i 's/robot_name: .*/robot_name: piracer_standard/; s/period: .*/period: 2.0/' "$YAML"
check "5 rebuild" build
start_launch
check "5 robot_name from YAML" grep -q piracer_standard <<<"$(timeout 15 ros2 param get /student_command_publisher robot_name)"
check "5 period from YAML" grep -q '2\.0' <<<"$(timeout 15 ros2 param get /student_command_publisher period)"
set_running true >/dev/null
RATE=$(timeout 12 ros2 topic hz /student_command | grep 'average rate' | tail -1)
echo "      $RATE"
check "5 rate about 0.5 Hz" grep -q -E 'average rate: 0\.(4[5-9]|5[0-5])' <<<"$RATE"
set_running false >/dev/null

[ "$FAILED" = 0 ] && echo "ALL PASSED" || echo "SOMETHING FAILED"
exit "$FAILED"
