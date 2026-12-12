#!/usr/bin/env python3
"""Fixed-scene UR5e + 2F-85 cycle, Gazebo Harmonic only."""
import math
import os
import re
import subprocess
import time
from pathlib import Path

import rclpy
from ament_index_python.packages import get_package_share_directory
from control_msgs.action import FollowJointTrajectory
from rclpy.action import ActionClient
from rclpy.duration import Duration
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import JointState
from trajectory_msgs.msg import JointTrajectoryPoint

ARM = ['shoulder_pan_joint', 'shoulder_lift_joint', 'elbow_joint',
       'wrist_1_joint', 'wrist_2_joint', 'wrist_3_joint']
HAND = ['robotiq_85_left_knuckle_joint']
# Nominal UR5e kinematics, TCP at tool0 + 151 mm along local Z.
ABOVE = [-.57634809, -1.41177990, .69228396, -.85130039, -1.57079633, -2.14714441]
PICK = [-.57634809, -1.60183852, 1.30876574, -1.27772355, -1.57079633, -2.14714441]
ACROSS = [.05750031, -1.39368816, .66982389, -.84693206, -1.57079633, -1.51329602]
PLACE = [.05750031, -1.54223716, 1.11286378, -1.14142295, -1.57079633, -1.51329602]
START = (.46, -.14, .45)
BIN = (.46, .16, .42)


def cli(*args):
    result = subprocess.run(args, text=True, capture_output=True, timeout=30,
                            env=dict(os.environ, LC_ALL='C'))
    if result.returncode:
        raise RuntimeError(result.stderr + result.stdout)
    return result.stdout


def pose(name):
    out = cli('gz', 'model', '-m', name, '--pose')
    for row in re.findall(r'\[([^\[\]\n]+)\]', out):
        try:
            xyz = tuple(map(float, row.replace(',', ' ').split()))
        except ValueError:
            continue
        if len(xyz) == 3:
            return xyz
    raise RuntimeError(f'无法读取 {name} 位姿: {out}')


def check(name, target, tolerance=.008):
    xyz = pose(name)
    if not math.dist(xyz, target) < tolerance:
        raise RuntimeError(f'{name} 位置异常 {xyz}, 预期 {target}')
    return xyz


def spawn(name, file, xyz, *, falling=False):
    models = Path(get_package_share_directory('ur5e_grasp_description')) / 'models'
    cli('ros2', 'run', 'ros_gz_sim', 'create', '-world', 'empty',
        '-file', str(models/file), '-name', name,
        '-x', str(xyz[0]), '-y', str(xyz[1]), '-z', str(xyz[2]))
    if not falling:
        check(name, xyz)


class Cycle(Node):
    def __init__(self):
        super().__init__('basket_cycle')
        self.state = {}
        self.create_subscription(JointState, '/joint_states', self.update, qos_profile_sensor_data)
        self.arm = ActionClient(self, FollowJointTrajectory,
                                '/ur5e_arm_controller/follow_joint_trajectory')
        self.hand = ActionClient(self, FollowJointTrajectory,
                                 '/robotiq_gripper_controller/follow_joint_trajectory')

    def update(self, msg):
        self.state.update(zip(msg.name, msg.position))

    def wait(self, condition, timeout=15):
        until = time.monotonic()+timeout
        while rclpy.ok() and time.monotonic() < until:
            rclpy.spin_once(self, timeout_sec=.05)
            if condition():
                return
        raise RuntimeError('等待仿真时钟或关节反馈超时')

    def pause(self, seconds):
        start = self.get_clock().now()
        self.wait(lambda: (self.get_clock().now()-start).nanoseconds >= seconds*1e9)

    def result(self, future, timeout):
        rclpy.spin_until_future_complete(self, future, timeout_sec=timeout)
        if not future.done():
            raise TimeoutError('轨迹控制器响应超时')
        return future.result()

    def move(self, label, positions, seconds):
        self.get_logger().info(label)
        names, client = (HAND, self.hand) if len(positions)==1 else (ARM, self.arm)
        goal = FollowJointTrajectory.Goal()
        goal.trajectory.joint_names = names
        goal.trajectory.points = [JointTrajectoryPoint(
            positions=list(positions), velocities=[0.]*len(names),
            time_from_start=Duration(seconds=seconds).to_msg())]
        handle = self.result(client.send_goal_async(goal), 10)
        if not handle.accepted:
            raise RuntimeError(label+' 被拒绝')
        try:
            response = self.result(handle.get_result_async(), 90)
        except TimeoutError:
            self.result(handle.cancel_goal_async(), 5)
            raise
        if response.status != 4 or response.result.error_code != 0:
            raise RuntimeError(label+' 失败 '+response.result.error_string)
        self.wait(lambda: all(abs(self.state[n]-p)<.004 for n,p in zip(names,positions)))
        self.pause(.25)

    def run(self):
        for client in (self.arm, self.hand):
            if not client.wait_for_server(timeout_sec=120):
                raise RuntimeError('未找到 Gazebo 轨迹控制器')
        self.wait(lambda: all(n in self.state for n in ARM+HAND))
        self.pause(.5)
        home = [self.state[n] for n in ARM]
        opening = self.state[HAND[0]]
        if not all(abs(x-y)<.04 for x,y in zip(home,[0,-1.57,0,-1.57,0,0])):
            raise RuntimeError(f'非默认 Gazebo 起始姿态，停止执行 {home}')
        if '/basket/status' not in cli('gz','topic','-l').split():
            raise RuntimeError('未检测到可拆卸关节插件')
        models = cli('gz','model','--list')
        if any(re.search(r'(?m)^\s*-\s*'+name+r'\s*$',models)
               for name in ('table','basket','red_ball','carried_ball')):
            raise RuntimeError('请使用空白 Gazebo 场景')
        spawn('table','table/table.sdf',(.5,0.,0.))
        spawn('basket','basket/basket.sdf',BIN)
        spawn('red_ball','basket/ball.sdf',START)
        self.move('张开夹爪',[0.],3)
        self.move('到达球上方',ABOVE,5)
        self.move('下降',PICK,2)
        self.move('夹紧',[.235],1.3)
        xyz = check('red_ball',START,.004)
        # DetachableJoint automatically attaches as soon as its child exists.
        # Exchange identical spheres at the measured pose only after closure.
        self.remove_ball('red_ball')
        spawn('carried_ball','basket/ball.sdf',xyz)
        self.pause(.3)
        self.move('提起',ABOVE,2)
        check('carried_ball',(.46,-.14,.59))
        self.move('移到篮子上方',ACROSS,3)
        check('carried_ball',(.46,.16,.59))
        self.move('放入篮内',PLACE,2)
        check('carried_ball',(.46,.16,.50))
        self.move('松开',[0.],1.3)
        landed_ball = self.release()
        self.move('抬起夹爪',ACROSS,2)
        self.move('机械臂归位',home,5)
        self.move('恢复初始夹爪角度',[opening],3)
        self.verify_landing(landed_ball)
        self.get_logger().info('完成：红球在篮内，机械臂和夹爪均已复位')

    def remove_ball(self, name):
        out = cli('gz','service','-s','/world/empty/remove','--reqtype','gz.msgs.Entity',
                  '--reptype','gz.msgs.Boolean','--timeout','3000',
                  '--req',f'type: MODEL, name: "{name}"')
        if not re.search(r'data:\s*true',out):
            raise RuntimeError(f'无法移除 {name}: {out}')
        self.pause(.1)

    @staticmethod
    def on_floor(xyz):
        x, y, z = xyz
        return abs(x-BIN[0]) < .081 and abs(y-BIN[1]) < .081 and abs(z-.46) < .005

    def release(self):
        name = 'carried_ball'
        target = (BIN[0], BIN[1], .50)
        initial = check(name, target)
        # A successful CLI exit does not confirm detachment. Check motion.
        for attempt in range(1, 4):
            cli('gz', 'topic', '-t', '/basket/release', '-m', 'gz.msgs.Empty',
                '-p', 'unused: true')
            self.pause(.4)
            xyz = pose(name)
            self.get_logger().info(f'释放第 {attempt} 次，球心 {xyz}')
            if math.dist(xyz, initial) > .002:
                break
        else:
            # Only recover a stationary ball at the wrist. Never relocate a miss.
            xyz = check(name, target)
            if math.dist(xyz, initial) <= .002:
                self.get_logger().warning(
                    f'红球在释放点悬停，按实测位置 {xyz} 重建自由球，等待重力落球')
                self.remove_ball(name)
                name = 'red_ball'
                spawn(name, 'basket/ball.sdf', xyz, falling=True)
        self.verify_landing(name)
        return name

    def verify_landing(self, name):
        previous = None
        for _ in range(8):
            self.pause(.2)
            xyz = pose(name)
            if self.on_floor(xyz):
                if previous is not None and math.dist(previous, xyz) < .001:
                    return
                previous = xyz
            else:
                previous = None
        raise RuntimeError(f'红球未落稳在篮底 {xyz}，停止归位')


if __name__ == '__main__':
    rclpy.init()
    node = Cycle()
    try:
        node.run()
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
