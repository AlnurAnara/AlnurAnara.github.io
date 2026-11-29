"""imu_control_node: turns the ESP32 + MPU6050 glove's IMU data into
velocity commands.

Subscribes
    imu_topic      (sensor_msgs/Imu)      default: imu/data_raw  (from ESP32
                                          via the micro-ROS agent)
Publishes
    cmd_vel_topic  (geometry_msgs/Twist)  default: cmd_vel_imu
    imu_tilt       (geometry_msgs/Vector3) roll, pitch in degrees (monitoring)
"""

import rclpy
from geometry_msgs.msg import Twist, Vector3
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Imu

from pose_robot_control.imu_tilt import (LowPass, TiltParams,
                                         command_from_tilt, tilt_from_accel)


class ImuControlNode(Node):
    def __init__(self):
        super().__init__('imu_control_node')
        defaults = {
            'imu_topic': 'imu/data_raw',
            'cmd_vel_topic': 'cmd_vel_imu',
            'publish_rate': 20.0,
            'imu_timeout': 0.5,
            'deadzone_deg': 12.0,
            'max_tilt_deg': 40.0,
            'max_linear': 0.22,
            'max_angular': 1.5,
            'invert_pitch': False,
            'invert_roll': False,
            'swap_axes': False,
            'filter_alpha': 0.3,
        }
        for name, value in defaults.items():
            self.declare_parameter(name, value)
        p = lambda n: self.get_parameter(n).value  # noqa: E731

        self.params = TiltParams(
            deadzone_deg=float(p('deadzone_deg')),
            max_tilt_deg=float(p('max_tilt_deg')),
            max_linear=float(p('max_linear')),
            max_angular=float(p('max_angular')),
            invert_pitch=bool(p('invert_pitch')),
            invert_roll=bool(p('invert_roll')),
            swap_axes=bool(p('swap_axes')),
            alpha=float(p('filter_alpha')))
        self.filter = LowPass(self.params.alpha)
        self.timeout = float(p('imu_timeout'))

        self.cmd_pub = self.create_publisher(Twist, p('cmd_vel_topic'), 10)
        self.tilt_pub = self.create_publisher(Vector3, 'imu_tilt', 10)
        self.create_subscription(Imu, p('imu_topic'), self.on_imu,
                                 qos_profile_sensor_data)
        self.create_timer(1.0 / max(1.0, float(p('publish_rate'))),
                          self.publish_cmd)
        self.cmd = (0.0, 0.0)
        self.last_msg_time = None
        self.connected = False
        self.get_logger().info(
            f'Waiting for ESP32 IMU data on {p("imu_topic")} ...')

    def on_imu(self, msg):
        a = msg.linear_acceleration
        ax, ay, az = self.filter.update((a.x, a.y, a.z))
        roll, pitch = tilt_from_accel(ax, ay, az)
        self.cmd = command_from_tilt(roll, pitch, self.params)
        self.last_msg_time = self.get_clock().now()
        if not self.connected:
            self.connected = True
            self.get_logger().info('ESP32 IMU connected')
        self.tilt_pub.publish(Vector3(x=roll, y=pitch, z=0.0))

    def publish_cmd(self):
        lin, ang = self.cmd
        if self.last_msg_time is None:
            lin, ang = 0.0, 0.0
        else:
            age = (self.get_clock().now() - self.last_msg_time).nanoseconds
            if age * 1e-9 > self.timeout:
                lin, ang = 0.0, 0.0
                if self.connected:
                    self.connected = False
                    self.filter.value = None
                    self.get_logger().warn('ESP32 IMU data lost - stopping')
        t = Twist()
        t.linear.x = lin
        t.angular.z = ang
        self.cmd_pub.publish(t)


def main(args=None):
    rclpy.init(args=args)
    node = ImuControlNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
