"""One-shot Gazebo simulation. Requires a fresh empty world."""
import os
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch_ros.actions import Node


def generate_launch_description():
    pkg = 'ur5e_grasp_description'
    path = os.path.join(get_package_share_directory(pkg), 'launch', 'gazebo.launch.py')
    return LaunchDescription([
        IncludeLaunchDescription(PythonLaunchDescriptionSource(path),
                                 launch_arguments={'adapter_parent': 'tool0',
                                                   'basket_demo': 'true'}.items()),
        Node(package=pkg, executable='basket_cycle.py', output='screen',
             parameters=[{'use_sim_time': True}]),
    ])
