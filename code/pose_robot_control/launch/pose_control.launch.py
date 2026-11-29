"""Launch the webcam node, the pose control node and (optionally) turtlesim.

Examples
  ros2 launch pose_robot_control pose_control.launch.py
  ros2 launch pose_robot_control pose_control.launch.py use_turtlesim:=false \
      cmd_vel_topic:=/cmd_vel linear_speed:=0.15 angular_speed:=0.8
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    share = get_package_share_directory('pose_robot_control')
    default_params = os.path.join(share, 'config', 'params.yaml')

    args = [
        DeclareLaunchArgument('params_file', default_value=default_params),
        DeclareLaunchArgument('use_turtlesim', default_value='true'),
        DeclareLaunchArgument('cmd_vel_topic', default_value='/turtle1/cmd_vel'),
        DeclareLaunchArgument('device_id', default_value='0'),
        DeclareLaunchArgument('linear_speed', default_value='1.0'),
        DeclareLaunchArgument('angular_speed', default_value='1.0'),
        DeclareLaunchArgument('show_window', default_value='true'),
    ]
    params = LaunchConfiguration('params_file')

    return LaunchDescription(args + [
        Node(
            package='turtlesim', executable='turtlesim_node', name='turtlesim',
            condition=IfCondition(LaunchConfiguration('use_turtlesim'))),
        Node(
            package='pose_robot_control', executable='camera_node',
            name='camera_node', output='screen',
            parameters=[params,
                        {'device_id': ParameterValue(
                            LaunchConfiguration('device_id'), value_type=int)}]),
        Node(
            package='pose_robot_control', executable='pose_control_node',
            name='pose_control_node', output='screen',
            parameters=[params, {
                'cmd_vel_topic': LaunchConfiguration('cmd_vel_topic'),
                'linear_speed': ParameterValue(
                    LaunchConfiguration('linear_speed'), value_type=float),
                'angular_speed': ParameterValue(
                    LaunchConfiguration('angular_speed'), value_type=float),
                'show_window': ParameterValue(
                    LaunchConfiguration('show_window'), value_type=bool),
            }]),
    ])
