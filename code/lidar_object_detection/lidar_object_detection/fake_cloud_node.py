"""Backup plan: publishes a synthetic LiDAR point cloud on /points, so the
detectors can be shown without Gazebo.

mode:=lidar (default) imitates the Gazebo LiDAR in worlds/objects.world
(same beams, same 4 objects, 1 cm noise). mode:=dense is a denser scene
(floor + 2 boxes + 1 cylinder) that slowly rotates."""
import numpy as np
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import PointCloud2
from std_msgs.msg import Header

from .cloud_utils import xyz_to_cloud
from .detection_core import make_lidar_scene, make_synthetic_scene


class FakeCloudNode(Node):
    def __init__(self):
        super().__init__('fake_cloud')
        self.declare_parameter('frame_id', 'lidar_link')
        self.declare_parameter('rate', 10.0)
        self.declare_parameter('mode', 'lidar')
        self.mode = self.get_parameter('mode').value
        if self.mode == 'lidar':
            self.get_logger().info('Ray-casting the LiDAR scene (about 1 s)...')
            self.lidar_pts = make_lidar_scene()
        self.pub = self.create_publisher(PointCloud2, '/points', 10)
        self.rng = np.random.default_rng()
        self.t = 0.0
        self.create_timer(1.0 / self.get_parameter('rate').value, self.tick)
        self.get_logger().info('Publishing a synthetic scene on /points')

    def tick(self):
        if self.mode == 'lidar':
            pts = self.lidar_pts + self.rng.normal(0, 0.01, self.lidar_pts.shape)
            self.publish(pts)
            return
        pts = make_synthetic_scene(self.rng)
        # make the scene slowly rotate so the demo looks alive
        self.t += 0.02
        c, s = np.cos(self.t), np.sin(self.t)
        pts[:, :2] = pts[:, :2] @ np.array([[c, s], [-s, c]])
        self.publish(pts)

    def publish(self, pts):
        header = Header()
        header.stamp = self.get_clock().now().to_msg()
        header.frame_id = self.get_parameter('frame_id').value
        self.pub.publish(xyz_to_cloud(pts.astype(np.float32), header))


def main():
    rclpy.init()
    node = FakeCloudNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == '__main__':
    main()
