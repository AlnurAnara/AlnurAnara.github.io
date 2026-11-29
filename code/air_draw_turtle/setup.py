from glob import glob

from setuptools import setup

package_name = 'air_draw_turtle'

setup(
    name=package_name,
    version='1.0.0',
    packages=[package_name],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
        ('share/' + package_name + '/models', glob('models/*.npy')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Maratova Aissulu',
    maintainer_email='student@example.com',
    description='Draw in the air with your hand; turtlesim redraws it (ROS 2 + MediaPipe + Q-learning)',
    license='MIT',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'camera_node = air_draw_turtle.camera_node:main',
            'air_draw_node = air_draw_turtle.air_draw_node:main',
        ],
    },
)
