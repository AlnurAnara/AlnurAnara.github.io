from glob import glob

from setuptools import setup

package_name = 'pose_robot_control'

setup(
    name=package_name,
    version='1.0.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages',
         ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
        ('share/' + package_name + '/config', glob('config/*.yaml')),
        ('share/' + package_name + '/models', glob('models/*.task')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Student',
    maintainer_email='student@example.com',
    description='Body-pose (MediaPipe) robot control with ROS 2',
    license='MIT',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'camera_node = pose_robot_control.camera_node:main',
            'pose_control_node = pose_robot_control.pose_control_node:main',
            'imu_control_node = pose_robot_control.imu_control_node:main',
            'cmd_mux_node = pose_robot_control.cmd_mux_node:main',
        ],
    },
)
