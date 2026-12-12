#!/usr/bin/env python3

import sys
import rclpy

from rclpy.node import Node
from moveit_msgs.srv import ApplyPlanningScene
from moveit_msgs.msg import PlanningScene, AttachedCollisionObject, CollisionObject
from shape_msgs.msg import SolidPrimitive
from geometry_msgs.msg import Pose


class AttachRedBall(Node):

    def __init__(self):
        super().__init__('attach_red_ball')

        self.client = self.create_client(
            ApplyPlanningScene,
            '/apply_planning_scene'
        )

    def attach(self):
        self.get_logger().info('Waiting for /apply_planning_scene ...')

        if not self.client.wait_for_service(timeout_sec=10.0):
            self.get_logger().error('ApplyPlanningScene service unavailable.')
            return False

        scene = PlanningScene()
        scene.is_diff = True

        # Attached object
        attached = AttachedCollisionObject()
        attached.link_name = 'tool0'

        obj = CollisionObject()
        obj.header.frame_id = 'tool0'
        obj.id = 'red_ball'
        obj.operation = CollisionObject.ADD

        # Sphere radius = 40 mm
        sphere = SolidPrimitive()
        sphere.type = SolidPrimitive.SPHERE
        sphere.dimensions = [0.04]

        # Red ball center expressed in tool0 frame
        ball_pose = Pose()
        ball_pose.position.x = -0.002136
        ball_pose.position.y = 0.169158
        ball_pose.position.z = 0.003120

        ball_pose.orientation.w = 1.0

        obj.primitives = [sphere]
        obj.primitive_poses = [ball_pose]

        attached.object = obj

        # Allow contact between the attached ball and both fingertips
        attached.touch_links = [
            'robotiq_85_left_finger_tip_link',
            'robotiq_85_right_finger_tip_link'
        ]

        scene.robot_state.is_diff = True
        scene.robot_state.attached_collision_objects = [attached]

        request = ApplyPlanningScene.Request()
        request.scene = scene

        self.get_logger().info(
            'Attaching red_ball to tool0 in MoveIt Planning Scene ...'
        )

        future = self.client.call_async(request)
        rclpy.spin_until_future_complete(
            self, future, timeout_sec=15.0
        )

        if not future.done() or future.result() is None:
            self.get_logger().error('No response from MoveIt.')
            return False

        response = future.result()

        if response.success:
            self.get_logger().info(
                'SUCCESS: red_ball attached to tool0 in Planning Scene.'
            )
            return True

        self.get_logger().error('Attach operation failed.')
        return False


def main():
    rclpy.init()
    node = AttachRedBall()

    try:
        success = node.attach()
    except Exception as e:
        node.get_logger().error(str(e))
        success = False
    finally:
        node.destroy_node()
        rclpy.shutdown()

    sys.exit(0 if success else 1)


if __name__ == '__main__':
    main()
