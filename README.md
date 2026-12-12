# UR5e + Robotiq 2F-85 自动抓球入篮

基于 https://github.com/mark-look/ur5e_grasp_ws 提交 e39f8f7。使用 Ubuntu 24.04、ROS 2 Jazzy、Gazebo Harmonic。仅用于默认仿真场景，禁止连接真实机械臂。请在新目录解压，使用未加载旧工作空间的新终端，先关闭之前运行的 Gazebo 和控制器。

## 安装和启动

已配置 ROS 2 Jazzy 软件源且已安装 ROS 2 桌面版时，如缺少依赖可运行

```bash
sudo apt update
sudo apt install python3-colcon-common-extensions ros-jazzy-ros-gz ros-jazzy-gz-ros2-control ros-jazzy-ros2-controllers ros-jazzy-xacro ros-jazzy-robot-state-publisher
```

在解压出的 ur5e_grasp_ws 目录中运行

```bash
source /opt/ros/jazzy/setup.bash
colcon build --packages-select ur_description robotiq_description ur5e_grasp_description ur5e_grasp_moveit_config --cmake-args -DBUILD_TESTING=OFF
source install/setup.bash
ros2 launch ur5e_grasp_description basket.launch.py
```

只需一个终端。新入口启动 Gazebo、机器人和控制器，等待关节反馈后自动生成桌子、篮子和球。不要同时启动原 grasp_workflow.launch.py、MoveIt demo 或手动生成模型。新流程直接发送关节轨迹，无需 RViz。

启动文件强制 Gazebo 使用 Mesa llvmpipe 在 CPU 上渲染，无需手动设置环境变量。软件渲染可能降低帧率。Ubuntu 上如缺少 Mesa 驱动，可安装 `sudo apt install libgl1-mesa-dri libglx-mesa0`。如 Bullet Featherstone 引擎未找到，可按原项目设置 `export GZ_SIM_PHYSICS_ENGINE_PATH=/opt/ros/jazzy/opt/gz_physics_vendor/lib/gz-physics-7/engine-plugins`。

完成后 Gazebo 会保留最终场景。按 Ctrl+C 关闭，重新启动即可重放。若出现控制器超时、姿态异常、未成功抬球或未落入篮底，脚本会报错停止。请先检查 Gazebo 是否暂停、控制器是否已激活以及是否有旧实例。

## 仿真设计及限制

- 保留原启动方式。新入口单独选择 tool0 安装方向，使夹爪沿工具 Z 轴延伸。记录开机时的六轴和夹爪关节角，结束后恢复这些读数。
- 桌面高度 0.42 m。为适配 85 mm 夹爪，单独使用直径 60 mm 的红球，保留原来的 80 mm 模型。球心起点 (0.46, -0.14, 0.45) m。篮子中心位于 (0.46, 0.16)，内宽 0.22 m，篮沿高度 0.51 m。球心提至 0.59 m 后横移，降至 0.50 m 时开爪释放，落稳后球心高度约 0.46 m。
- Gazebo 使用 DetachableJoint 辅助抓取。插件会在子模型出现时立即连接。闭爪并核对红球位置后，脚本将 red_ball 替换成相同位置、相同物理参数的 carried_ball，与腕部建立固定约束。开爪时，关节角从 0.235 rad 降至 0.20 rad 时通过常驻 ros_gz_bridge 解除约束。每隔至少 50 ms 仿真时间可重发一次，收到 detached 后停止，最多发送三次。若球仍悬停在释放点，则移除携带模型，在实测位置重建同样的自由球，让它靠重力落下。连续两次确认球在篮底停稳后才撤离，归位后再次核验。此方法不验证真实夹持力。
- 固定场景使用离线求解的关节目标，未做在线视觉识别或通用避障。修改位置、工具长度或机械臂标定后需重新计算轨迹。控制逻辑在 src/ur5e_grasp_description/scripts/basket_cycle.py，模型在 models/basket 下。
- 已检查 Xacro 展开、网格引用、SDF 格式和四组关节目标的正运动学，并模拟测试正常流程与落球失败分支。当前开发环境没有 ROS 2 和 Gazebo，尚未在 Jazzy 中编译和联调。

## 依赖源码

随包包含仓库所引用的两个模型包，免去失效的 install 链接。保留各自 LICENSE。仅包含 UR5e 和公共 UR 网格。

- https://github.com/UniversalRobots/Universal_Robots_ROS2_Description/tree/0eb1a861f7772fceb38510d90fa2f98ec668070c
- https://github.com/robotiq/ros/tree/91ca17bae8129c202eb33eb4c16b91060fee8fab/grippers/robotiq_description
