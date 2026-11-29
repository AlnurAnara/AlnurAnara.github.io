"""Backup demo, no Gazebo: synthetic point cloud -> detector -> RViz."""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    rviz = os.path.join(get_package_share_directory('lidar_object_detection'),
                        'rviz', 'detection.rviz')
    return LaunchDescription([
        Node(package='lidar_object_detection', executable='fake_cloud', output='screen'),
        Node(package='lidar_object_detection', executable='detector', output='screen'),
        Node(package='rviz2', executable='rviz2', arguments=['-d', rviz]),
    ])
