"""cmd_mux_node: combines the webcam (body pose) and ESP32 glove commands
into the single cmd_vel the robot listens to, and tells the ESP32 what the
robot is doing so it can show it on its LED.

Subscribes
    cmd_vel_pose   (geometry_msgs/Twist)  from pose_control_node
    cmd_vel_imu    (geometry_msgs/Twist)  from imu_control_node
    gesture        (std_msgs/String)      ARMS_CROSSED = emergency stop
Publishes
    output_topic   (geometry_msgs/Twist)  default: /cmd_vel (Gazebo robot)
    robot_mode     (std_msgs/Int32)       0 stopped, 1 moving, 2 emergency
                                          (subscribed by the ESP32)
    active_source  (std_msgs/String)      pose / imu / emergency / none
Parameter
    source: 'both' (default), 'pose' (webcam only) or 'imu' (glove only)
"""

import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node
from std_msgs.msg import Int32, String

from pose_robot_control.mux import arbitrate


class CmdMuxNode(Node):
    def __init__(self):
        super().__init__('cmd_mux_node')
        self.declare_parameter('source', 'both')
        self.declare_parameter('output_topic', '/cmd_vel')
        self.declare_parameter('rate', 20.0)
        self.declare_parameter('input_timeout', 0.5)
        p = lambda n: self.get_parameter(n).value  # noqa: E731
        self.source = str(p('source'))
        self.timeout = float(p('input_timeout'))

        self.inputs = {'pose': None, 'imu': None}
        self.emergency = False
        self.create_subscription(Twist, 'cmd_vel_pose',
                                 lambda m: self.on_cmd('pose', m), 10)
        self.create_subscription(Twist, 'cmd_vel_imu',
                                 lambda m: self.on_cmd('imu', m), 10)
        self.create_subscription(String, 'gesture', self.on_gesture, 10)
        self.out_pub = self.create_publisher(Twist, p('output_topic'), 10)
        self.mode_pub = self.create_publisher(Int32, 'robot_mode', 10)
        self.src_pub = self.create_publisher(String, 'active_source', 10)
        self.create_timer(1.0 / max(1.0, float(p('rate'))), self.tick)
        self.last_active = None
        self.get_logger().info(
            f'Input source: {self.source}; output: {p("output_topic")}')

    def on_cmd(self, name, msg):
        self.inputs[name] = ((msg.linear.x, msg.angular.z),
                             self.get_clock().now())

    def on_gesture(self, msg):
        self.emergency = (msg.data == 'ARMS_CROSSED')

    def _fresh(self, name):
        entry = self.inputs[name]
        if entry is None:
            return None
        cmd, stamp = entry
        age = (self.get_clock().now() - stamp).nanoseconds * 1e-9
        return cmd if age <= self.timeout else None

    def tick(self):
        (lin, ang), active, mode = arbitrate(
            self.source, self._fresh('pose'), self._fresh('imu'),
            self.emergency)
        t = Twist()
        t.linear.x = float(lin)
        t.angular.z = float(ang)
        self.out_pub.publish(t)
        self.mode_pub.publish(Int32(data=mode))
        self.src_pub.publish(String(data=active))
        if active != self.last_active:
            self.get_logger().info(f'Active source: {active}')
            self.last_active = active

    def destroy_node(self):
        try:
            self.out_pub.publish(Twist())
        except Exception:
            pass
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = CmdMuxNode()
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
