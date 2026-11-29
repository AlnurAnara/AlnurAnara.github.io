"""turtlesim + camera_node + air_draw_node with one command."""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    camera_index = LaunchConfiguration('camera_index')
    use_q = LaunchConfiguration('use_q_transit')
    hold = LaunchConfiguration('hold_frames')
    return LaunchDescription([
        DeclareLaunchArgument('camera_index', default_value='0'),
        DeclareLaunchArgument('use_q_transit', default_value='true'),
        DeclareLaunchArgument('hold_frames', default_value='15'),
        Node(package='turtlesim', executable='turtlesim_node', name='turtlesim'),
        Node(package='air_draw_turtle', executable='camera_node', name='camera_node',
             parameters=[{'camera_index': ParameterValue(camera_index, value_type=int)}]),
        Node(package='air_draw_turtle', executable='air_draw_node', name='air_draw_node',
             output='screen',
             parameters=[{'use_q_transit': ParameterValue(use_q, value_type=bool),
                          'hold_frames': ParameterValue(hold, value_type=int)}]),
    ])
