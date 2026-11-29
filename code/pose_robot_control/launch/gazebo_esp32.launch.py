"""Full system: webcam body pose + ESP32 IMU glove -> TurtleBot3 in Gazebo.

  webcam -> camera_node -> /image_raw -> pose_control_node -> /cmd_vel_pose ┐
  ESP32 --(micro-ROS serial)--> micro_ros_agent -> /imu/data_raw            │
                 -> imu_control_node -> /cmd_vel_imu ───────────────────────┤
                                     cmd_mux_node -> /cmd_vel -> TurtleBot3 ┘
                                     cmd_mux_node -> /robot_mode -> ESP32 LED

Examples
  ros2 launch pose_robot_control gazebo_esp32.launch.py
  ros2 launch pose_robot_control gazebo_esp32.launch.py serial_port:=/dev/ttyACM0
  ros2 launch pose_robot_control gazebo_esp32.launch.py use_esp32:=false   # webcam only
  ros2 launch pose_robot_control gazebo_esp32.launch.py source:=imu        # glove only
  ros2 launch pose_robot_control gazebo_esp32.launch.py world:=turtlebot3_world
"""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, IncludeLaunchDescription,
                            SetEnvironmentVariable)
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    share = get_package_share_directory('pose_robot_control')
    params = os.path.join(share, 'config', 'gazebo_params.yaml')
    world = LaunchConfiguration('world')

    args = [
        DeclareLaunchArgument('world', default_value='empty_world',
                              description='empty_world | turtlebot3_world | turtlebot3_house'),
        DeclareLaunchArgument('use_gazebo', default_value='true'),
        DeclareLaunchArgument('use_esp32', default_value='true',
                              description='Start the micro-ROS agent for the ESP32'),
        DeclareLaunchArgument('serial_port', default_value='/dev/ttyUSB0'),
        DeclareLaunchArgument('source', default_value='both',
                              description='both | pose | imu'),
        DeclareLaunchArgument('device_id', default_value='0'),
        DeclareLaunchArgument('show_window', default_value='true'),
    ]

    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(PathJoinSubstitution(
            [FindPackageShare('turtlebot3_gazebo'), 'launch',
             [world, '.launch.py']])),
        condition=IfCondition(LaunchConfiguration('use_gazebo')))

    agent = Node(
        package='micro_ros_agent', executable='micro_ros_agent',
        name='micro_ros_agent', output='screen',
        arguments=['serial', '--dev', LaunchConfiguration('serial_port'),
                   '-b', '115200'],
        condition=IfCondition(LaunchConfiguration('use_esp32')))

    camera = Node(
        package='pose_robot_control', executable='camera_node',
        name='camera_node', output='screen',
        parameters=[params, {'device_id': ParameterValue(
            LaunchConfiguration('device_id'), value_type=int)}])

    pose = Node(
        package='pose_robot_control', executable='pose_control_node',
        name='pose_control_node', output='screen',
        parameters=[params, {'show_window': ParameterValue(
            LaunchConfiguration('show_window'), value_type=bool)}])

    imu = Node(
        package='pose_robot_control', executable='imu_control_node',
        name='imu_control_node', output='screen', parameters=[params])

    mux = Node(
        package='pose_robot_control', executable='cmd_mux_node',
        name='cmd_mux_node', output='screen',
        parameters=[params, {'source': LaunchConfiguration('source')}])

    return LaunchDescription(args + [
        SetEnvironmentVariable('TURTLEBOT3_MODEL', 'burger'),
        gazebo, agent, camera, pose, imu, mux,
    ])
