import rclpy
from rclpy.node import Node
from rclpy.action import ActionClient

from moveit_msgs.srv import GetCartesianPath
from moveit_msgs.action import ExecuteTrajectory
from geometry_msgs.msg import Pose


class CartesianLiftExecutor(Node):
    def __init__(self):
        super().__init__('cartesian_lift_executor')

        self.cartesian_client = self.create_client(
            GetCartesianPath,
            '/compute_cartesian_path'
        )

        self.execute_client = ActionClient(
            self,
            ExecuteTrajectory,
            '/execute_trajectory'
        )

    def run(self):
        self.get_logger().info('Waiting for Cartesian path service...')

        if not self.cartesian_client.wait_for_service(timeout_sec=10.0):
            self.get_logger().error('Cartesian path service unavailable.')
            return

        self.get_logger().info('Waiting for ExecuteTrajectory action...')

        if not self.execute_client.wait_for_server(timeout_sec=10.0):
            self.get_logger().error('ExecuteTrajectory action unavailable.')
            return

        # ---------- 重新规划笛卡尔抬升路径 ----------
        request = GetCartesianPath.Request()
        request.header.frame_id = 'base_link'
        request.group_name = 'ur_manipulator'
        request.link_name = 'tool0'
        request.start_state.is_diff = True

        target = Pose()
        target.position.x = 0.500
        target.position.y = 0.008
        target.position.z = 0.639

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

        self.get_logger().info('Planning 10 mm Cartesian lift...')

        future = self.cartesian_client.call_async(request)
        rclpy.spin_until_future_complete(self, future)

        if future.result() is None:
            self.get_logger().error(
                f'Planning service failed: {future.exception()}'
            )
            return

        response = future.result()
        point_count = len(response.solution.joint_trajectory.points)

        self.get_logger().info(
            f'Path fraction: {response.fraction:.4f}'
        )
        self.get_logger().info(
            f'MoveIt code: {response.error_code.val}'
        )
        self.get_logger().info(
            f'Trajectory points: {point_count}'
        )

        # 安全门槛：路径必须完整且包含有效轨迹点
        if response.error_code.val != 1:
            self.get_logger().error('Planning failed. Not executing.')
            return

        if response.fraction < 0.999:
            self.get_logger().error('Incomplete path. Not executing.')
            return

        if point_count <= 1:
            self.get_logger().error('Invalid trajectory. Not executing.')
            return

        # ---------- 执行轨迹 ----------
        goal = ExecuteTrajectory.Goal()
        goal.trajectory = response.solution

        self.get_logger().info(
            'Planning passed. Sending trajectory for execution...'
        )

        send_future = self.execute_client.send_goal_async(goal)
        rclpy.spin_until_future_complete(self, send_future)

        goal_handle = send_future.result()

        if goal_handle is None or not goal_handle.accepted:
            self.get_logger().error('Trajectory goal rejected.')
            return

        self.get_logger().info('Trajectory accepted. Executing...')

        result_future = goal_handle.get_result_async()
        rclpy.spin_until_future_complete(self, result_future)

        wrapped_result = result_future.result()

        if wrapped_result is None:
            self.get_logger().error('No execution result received.')
            return

        result = wrapped_result.result

        self.get_logger().info(
            f'Execution MoveIt code: {result.error_code.val}'
        )

        if result.error_code.val == 1:
            self.get_logger().info(
                'EXECUTION SUCCEEDED: Cartesian lift completed.'
            )
        else:
            self.get_logger().error(
                'EXECUTION FAILED. Check robot state and controller logs.'
            )


def main():
    rclpy.init()
    node = CartesianLiftExecutor()

    try:
        node.run()
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
