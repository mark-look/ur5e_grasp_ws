import rclpy
from rclpy.node import Node

from moveit_msgs.srv import GetCartesianPath
from geometry_msgs.msg import Pose


class CartesianLiftTest(Node):
    def __init__(self):
        super().__init__('cartesian_lift_test')

        self.client = self.create_client(
            GetCartesianPath,
            '/compute_cartesian_path'
        )

        self.get_logger().info('Waiting for /compute_cartesian_path ...')

        if not self.client.wait_for_service(timeout_sec=10.0):
            self.get_logger().error('Cartesian path service unavailable!')
            rclpy.shutdown()
            return

        request = GetCartesianPath.Request()

        request.header.frame_id = 'base_link'
        request.group_name = 'ur_manipulator'
        request.link_name = 'tool0'

        # 使用当前机器人状态作为起始状态
        request.start_state.is_diff = True

        # 目标：沿 base_link 的 Z 轴抬升 10 mm
        target = Pose()
        target.position.x = 0.500
        target.position.y = 0.008
        target.position.z = 0.639

        # 保持当前末端姿态不变
        target.orientation.x = -0.723
        target.orientation.y = -0.098
        target.orientation.z = 0.092
        target.orientation.w = 0.678

        request.waypoints = [target]

        request.max_step = 0.001
        request.jump_threshold = 0.0
        request.prismatic_jump_threshold = 0.0
        request.revolute_jump_threshold = 0.0

        request.avoid_collisions = True
        request.max_velocity_scaling_factor = 0.02
        request.max_acceleration_scaling_factor = 0.02

        self.get_logger().info(
            'Computing Cartesian lift path: Z 0.629 -> 0.639 m'
        )

        future = self.client.call_async(request)
        rclpy.spin_until_future_complete(self, future)

        if future.result() is None:
            self.get_logger().error(
                f'Service call failed: {future.exception()}'
            )
            return

        response = future.result()

        self.get_logger().info('========== Cartesian Path Result ==========')
        self.get_logger().info(
            f'Path fraction : {response.fraction:.4f}'
        )
        self.get_logger().info(
            f'MoveIt code   : {response.error_code.val}'
        )
        self.get_logger().info(
            f'Trajectory points: '
            f'{len(response.solution.joint_trajectory.points)}'
        )
        self.get_logger().info(
            'Planning only. The robot has NOT been commanded to move.'
        )


def main():
    rclpy.init()
    node = CartesianLiftTest()

    if rclpy.ok():
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
