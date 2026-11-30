#!/usr/bin/env python3

import os

from launch import LaunchDescription

from launch.actions import (
    DeclareLaunchArgument,
    ExecuteProcess,
    IncludeLaunchDescription,
    LogInfo,
    SetEnvironmentVariable,
    TimerAction,
    Shutdown,
)

from launch.conditions import IfCondition

from launch.launch_description_sources import (
    PythonLaunchDescriptionSource
)

from launch.substitutions import (
    LaunchConfiguration,
    PathJoinSubstitution,
)

from launch_ros.substitutions import FindPackageShare


def generate_launch_description():

    # ==================================================
    # 1. Launch 参数
    # ==================================================

    start_gazebo = LaunchConfiguration('start_gazebo')
    start_moveit = LaunchConfiguration('start_moveit')
    open_gripper = LaunchConfiguration('open_gripper')
    execute_alignment = LaunchConfiguration('execute_alignment')
    startup_delay = LaunchConfiguration('startup_delay')

    # ==================================================
    # 2. 功能包路径
    # ==================================================

    description_share = FindPackageShare(
        'ur5e_grasp_description'
    )

    moveit_share = FindPackageShare(
        'ur5e_grasp_moveit_config'
    )

    # ==================================================
    # 3. Gazebo
    # ==================================================

    gazebo_launch = IncludeLaunchDescription(

        PythonLaunchDescriptionSource(

            PathJoinSubstitution([
                description_share,
                'launch',
                'gazebo.launch.py'
            ])

        ),

        condition=IfCondition(start_gazebo)

    )

    # ==================================================
    # 4. MoveIt + RViz
    # ==================================================

    moveit_launch = IncludeLaunchDescription(

        PythonLaunchDescriptionSource(

            PathJoinSubstitution([
                moveit_share,
                'launch',
                'demo.launch.py'
            ])

        ),

        condition=IfCondition(start_moveit)

    )

    # ==================================================
    # 5. 仿真初始化脚本
    # ==================================================

    setup_script = r'''
#!/bin/bash
set -Ee -o pipefail

source /opt/ros/jazzy/setup.bash
source "$HOME/ur5e_grasp_ws/install/setup.bash"

WS="$HOME/ur5e_grasp_ws/src/ur5e_grasp_description"

TABLE="$WS/models/table/table.sdf"
BALL="$WS/models/red_ball/red_ball.sdf"

SCENE="$WS/scripts/add_grasp_scene.py"
ALIGN="$WS/scripts/execute_pregrasp.py"

WORLD="empty"

echo ""
echo "================================================"
echo "          UR5e RED BALL GRASP WORKFLOW"
echo "================================================"

# ==================================================
# 5.1 检查文件
# ==================================================

echo ""
echo "[1/7] Checking required files..."

for FILE in "$TABLE" "$BALL" "$SCENE"; do

    if [[ ! -f "$FILE" ]]; then

        echo "ERROR: File not found:"
        echo "$FILE"

        exit 1

    fi

done

echo "Required files OK!"

# ==================================================
# 5.2 等待 Gazebo
# ==================================================

echo ""
echo "[2/7] Waiting for Gazebo World..."

WORLD_READY=false

for i in $(seq 1 90); do

    if gz service -l 2>/dev/null \
        | grep -Fxq "/world/$WORLD/create"; then

        WORLD_READY=true
        break

    fi

    sleep 1

done

if [[ "$WORLD_READY" != "true" ]]; then

    echo "ERROR: Gazebo World unavailable!"

    exit 1

fi

echo "Gazebo World [$WORLD] READY!"

# ==================================================
# 5.3 模型检查函数
# ==================================================

model_exists()
{

    local MODEL="$1"

    gz model --list 2>/dev/null \
        | sed 's/^[[:space:]]*-[[:space:]]*//' \
        | grep -Fxq "$MODEL"

}

# ==================================================
# 5.4 检查模型位置
# ==================================================

pose_matches()
{

    local MODEL="$1"
    local TARGET_X="$2"
    local TARGET_Y="$3"
    local TARGET_Z="$4"

    local POSE

    POSE=$(gz model -m "$MODEL" --pose 2>/dev/null \
        | awk '/^[[:space:]]*\[-?[0-9]/ {
            gsub(/[][]/, "")
            print $1, $2, $3
            exit
        }')

    if [[ -z "$POSE" ]]; then
        return 1
    fi

    python3 - "$POSE" "$TARGET_X" "$TARGET_Y" "$TARGET_Z" <<'PY'

import sys

try:

    current = list(map(float, sys.argv[1].split()))

    target = list(map(float, sys.argv[2:5]))

    if len(current) != 3:
        sys.exit(1)

    for a, b in zip(current, target):

        if abs(a - b) > 0.003:
            sys.exit(1)

    sys.exit(0)

except Exception:

    sys.exit(1)

PY

}

# ==================================================
# 5.5 删除模型
# ==================================================

remove_model()
{

    local MODEL="$1"

    echo "Removing incorrect model: $MODEL"

    gz service \
        -s "/world/$WORLD/remove" \
        --reqtype gz.msgs.Entity \
        --reptype gz.msgs.Boolean \
        --timeout 3000 \
        --req "type: 2, name: \"$MODEL\"" \
        || return 1

    for i in $(seq 1 15); do

        if ! model_exists "$MODEL"; then

            return 0

        fi

        sleep 1

    done

    echo "ERROR: Cannot remove model $MODEL"

    return 1

}

# ==================================================
# 5.6 等待模型生成
# ==================================================

wait_model()
{

    local MODEL="$1"

    echo "Waiting for model: $MODEL"

    for i in $(seq 1 30); do

        if model_exists "$MODEL"; then

            echo "Model [$MODEL] READY!"

            return 0

        fi

        sleep 1

    done

    echo "ERROR: Model [$MODEL] creation failed!"

    return 1

}

# ==================================================
# 5.7 创建或修正模型
# ==================================================

ensure_model()
{

    local MODEL="$1"
    local FILE="$2"

    local X="$3"
    local Y="$4"
    local Z="$5"

    echo ""
    echo "----------------------------------------"
    echo "Checking model: $MODEL"
    echo "----------------------------------------"

    if model_exists "$MODEL"; then

        echo "Model [$MODEL] already exists."

        if pose_matches "$MODEL" "$X" "$Y" "$Z"; then

            echo "Model position is correct."

            return 0

        else

            echo "Model position is incorrect."

            remove_model "$MODEL" || return 1

        fi

    else

        echo "Model [$MODEL] does not exist."

    fi

    echo "Creating model [$MODEL]..."

    ros2 run ros_gz_sim create \
        -world "$WORLD" \
        -file "$FILE" \
        -name "$MODEL" \
        -x "$X" \
        -y "$Y" \
        -z "$Z"

    wait_model "$MODEL" || return 1

    if ! pose_matches "$MODEL" "$X" "$Y" "$Z"; then

        echo "ERROR: Model [$MODEL] position verification failed!"

        return 1

    fi

    echo "Model [$MODEL] created and verified!"

}

# ==================================================
# 6. 检查并生成桌子
# ==================================================

echo ""
echo "[3/7] TABLE INITIALIZATION"

ensure_model \
    table \
    "$TABLE" \
    0.5 \
    0.0 \
    0.0

# ==================================================
# 7. 检查并生成红球
# ==================================================

echo ""
echo "[4/7] RED BALL INITIALIZATION"

ensure_model \
    red_ball \
    "$BALL" \
    0.5 \
    0.0 \
    0.46

# ==================================================
# 8. 打印 Gazebo 模型信息
# ==================================================

echo ""
echo "================================================"
echo "             GAZEBO MODEL CHECK"
echo "================================================"

echo ""
echo "MODEL LIST:"

gz model --list

echo ""
echo "TABLE POSE:"

gz model -m table --pose

echo ""
echo "RED BALL POSE:"

gz model -m red_ball --pose

echo ""
echo "TABLE AND RED BALL VERIFIED!"

# ==================================================
# 9. 等待 MoveIt 服务
# ==================================================

echo ""
echo "[5/7] Waiting for MoveIt..."

MOVEIT_READY=false

for i in $(seq 1 90); do

    if ros2 service list 2>/dev/null \
        | grep -Fxq "/apply_planning_scene"; then

        MOVEIT_READY=true

        break

    fi

    sleep 1

done

if [[ "$MOVEIT_READY" != "true" ]]; then

    echo "ERROR: MoveIt service unavailable!"

    exit 1

fi

echo "MoveIt READY!"

# ==================================================
# 10. 加载碰撞场景
# ==================================================

echo ""
echo "[6/7] Loading MoveIt Planning Scene..."

python3 "$SCENE"

echo "MoveIt collision scene loading completed."

# ==================================================
# 11. 打开 Robotiq 夹爪
# ==================================================

if [[ "${OPEN_GRIPPER}" == "true" ]]; then

    echo ""
    echo "[7/7] Opening Robotiq 2F-85..."

    GRIPPER_READY=false

    for i in $(seq 1 60); do

        if ros2 action list 2>/dev/null \
            | grep -Fxq \
            "/robotiq_gripper_controller/follow_joint_trajectory"; then

            GRIPPER_READY=true

            break

        fi

        sleep 1

    done

    if [[ "$GRIPPER_READY" != "true" ]]; then

        echo "ERROR: Gripper controller unavailable!"

        exit 1

    fi

    ros2 action send_goal \
        /robotiq_gripper_controller/follow_joint_trajectory \
        control_msgs/action/FollowJointTrajectory \
        "{trajectory: {joint_names: [robotiq_85_left_knuckle_joint], points: [{positions: [0.0], time_from_start: {sec: 3, nanosec: 0}}]}}"

    echo "Gripper opening command completed."

fi

# ==================================================
# 12. 可选水平对准
# ==================================================

if [[ "${EXECUTE_ALIGNMENT}" == "true" ]]; then

    echo ""
    echo "Executing horizontal alignment..."

    if [[ ! -f "$ALIGN" ]]; then

        echo "ERROR: Alignment script not found!"

        exit 1

    fi

    echo ""
    echo "Press Enter to confirm horizontal alignment."

    printf '\n' | python3 "$ALIGN"

else

    echo ""
    echo "Horizontal alignment skipped."

fi

# ==================================================
# 13. 初始化完成
# ==================================================

echo ""
echo "================================================"
echo "       GRASP WORKFLOW INITIALIZATION DONE"
echo "================================================"

echo ""
echo "Gazebo:"
echo "  [OK] Table"
echo "  [OK] Red ball"

echo ""
echo "MoveIt:"
echo "  [OK] Planning scene"

echo ""
echo "Robotiq:"
echo "  [OK] Gripper opening command sent"

echo ""
echo "Next:"
echo "  1. Verify robot current state"
echo "  2. Execute horizontal alignment if needed"
echo "  3. Check 5mm descent endpoint collision"
echo "  4. Execute 5mm descent"
echo "  5. Measure fingertip positions"
echo "  6. Close gripper after collision verification"
echo "  7. Attach and lift red ball"
echo "  8. Move to placement position"

echo ""
echo "Descent and grasp are NOT automatic."

echo "================================================"

'''

    # ==================================================
    # 14. 执行初始化脚本
    # ==================================================

    setup_process = ExecuteProcess(

        cmd=[
            'bash',
            '-lc',
            setup_script
        ],

        additional_env={

            'LIBGL_ALWAYS_SOFTWARE': '1',

            'OPEN_GRIPPER': open_gripper,

            'EXECUTE_ALIGNMENT': execute_alignment,

        },

        output='screen',

    )

    # ==================================================
    # 15. 返回 Launch
    # ==================================================

    return LaunchDescription([

        DeclareLaunchArgument(
            'start_gazebo',
            default_value='true',
            description='Start Gazebo'
        ),

        DeclareLaunchArgument(
            'start_moveit',
            default_value='true',
            description='Start MoveIt'
        ),

        DeclareLaunchArgument(
            'open_gripper',
            default_value='true',
            description='Open Robotiq gripper'
        ),

        DeclareLaunchArgument(
            'execute_alignment',
            default_value='false',
            description='Execute horizontal alignment'
        ),

        DeclareLaunchArgument(
            'startup_delay',
            default_value='10.0',
            description='Initial startup delay'
        ),

        SetEnvironmentVariable(
            'LIBGL_ALWAYS_SOFTWARE',
            '1'
        ),

        LogInfo(
            msg='Starting UR5e Grasp Workflow...'
        ),

        gazebo_launch,

        moveit_launch,

        TimerAction(

            period=startup_delay,

            actions=[
                setup_process
            ]

        ),

    ])