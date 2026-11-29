"""Main demo: Gazebo world with a 3D LiDAR + objects -> detector -> RViz."""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch_ros.actions import Node


def generate_launch_description():
    pkg = get_package_share_directory('lidar_object_detection')
    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(os.path.join(
            get_package_share_directory('gazebo_ros'), 'launch', 'gazebo.launch.py')),
        launch_arguments={'world': os.path.join(pkg, 'worlds', 'objects.world')}.items())
    return LaunchDescription([
        gazebo,
        Node(package='lidar_object_detection', executable='detector', output='screen',
             parameters=[{'use_sim_time': True}]),
        Node(package='rviz2', executable='rviz2',
             arguments=['-d', os.path.join(pkg, 'rviz', 'detection.rviz')],
             parameters=[{'use_sim_time': True}]),
    ])
