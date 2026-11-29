"""ROS 2 node: PointCloud2 in -> detected objects (boxes in RViz) out.

Subscribes:  /points                       (sensor_msgs/PointCloud2)
Publishes:   /detection/ground             floor points (RANSAC inliers)
             /detection/objects            non-floor points, intensity = cluster id
             /detection/markers            (visualization_msgs/MarkerArray) boxes + labels
"""
import time

import numpy as np
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import PointCloud2
from visualization_msgs.msg import Marker, MarkerArray

from .cloud_utils import cloud_to_xyz, xyz_to_cloud
from .detection_core import detect

COLORS = [(1.0, 0.2, 0.2), (0.2, 0.6, 1.0), (1.0, 0.8, 0.1), (0.7, 0.3, 1.0),
          (0.2, 1.0, 0.6), (1.0, 0.5, 0.0)]


class DetectorNode(Node):
    def __init__(self):
        super().__init__('lidar_detector')
        self.declare_parameter('input_topic', '/points')
        self.declare_parameter('voxel_size', 0.05)        # m, downsampling cube
        self.declare_parameter('ground_threshold', 0.05)  # m, RANSAC inlier distance
        self.declare_parameter('cluster_tolerance', 0.15)  # m, max gap inside one object
        self.declare_parameter('min_cluster_size', 10)
        self.declare_parameter('max_cluster_size', 20000)
        self.declare_parameter('max_range', 7.0)          # m, ignore far / no-return points

        topic = self.get_parameter('input_topic').value
        self.sub = self.create_subscription(PointCloud2, topic, self.on_cloud, 10)
        self.pub_ground = self.create_publisher(PointCloud2, '/detection/ground', 10)
        self.pub_objects = self.create_publisher(PointCloud2, '/detection/objects', 10)
        self.pub_markers = self.create_publisher(MarkerArray, '/detection/markers', 10)
        self.get_logger().info(f'Waiting for point clouds on {topic} ...')

    def on_cloud(self, msg):
        t0 = time.time()
        p = lambda n: self.get_parameter(n).value  # noqa: E731
        points = cloud_to_xyz(msg)
        res = detect(points,
                     crop={'max_range': p('max_range')},
                     voxel=p('voxel_size'),
                     ground_thresh=p('ground_threshold'),
                     cluster_tol=p('cluster_tolerance'),
                     min_cluster=p('min_cluster_size'),
                     max_cluster=p('max_cluster_size'))

        # ground cloud
        self.pub_ground.publish(xyz_to_cloud(res['ground'], msg.header))
        # clustered object cloud, intensity = cluster id (RViz colours by it)
        if res['clusters']:
            pts = np.vstack(res['clusters'])
            ids = np.concatenate([np.full(len(c), i, np.float32)
                                  for i, c in enumerate(res['clusters'])])
        else:
            pts, ids = np.zeros((0, 3)), np.zeros(0, np.float32)
        self.pub_objects.publish(xyz_to_cloud(pts, msg.header, ids))
        # boxes
        self.pub_markers.publish(self.make_markers(res['boxes'], msg.header))

        dt = (time.time() - t0) * 1000
        summary = ', '.join(f"#{i} {b['label']} at ({b['center'][0]:.1f}, {b['center'][1]:.1f})"
                            for i, b in enumerate(res['boxes']))
        self.get_logger().info(
            f'{len(points)} pts -> {len(res["filtered"])} after crop+voxel, '
            f'{len(res["ground"])} ground, {len(res["boxes"])} objects '
            f'[{dt:.0f} ms] {summary}', throttle_duration_sec=1.0)

    def make_markers(self, boxes, header):
        arr = MarkerArray()
        clear = Marker()
        clear.header = header
        clear.action = Marker.DELETEALL
        arr.markers.append(clear)
        for i, b in enumerate(boxes):
            r, g, bl = COLORS[i % len(COLORS)]
            box = Marker()
            box.header = header
            box.ns, box.id = 'boxes', i
            box.type, box.action = Marker.CUBE, Marker.ADD
            box.pose.position.x, box.pose.position.y, box.pose.position.z = map(float, b['center'])
            box.pose.orientation.w = 1.0
            box.scale.x, box.scale.y, box.scale.z = map(float, b['size'])
            box.color.r, box.color.g, box.color.b, box.color.a = r, g, bl, 0.35
            arr.markers.append(box)

            txt = Marker()
            txt.header = header
            txt.ns, txt.id = 'labels', i
            txt.type, txt.action = Marker.TEXT_VIEW_FACING, Marker.ADD
            txt.pose.position.x = float(b['center'][0])
            txt.pose.position.y = float(b['center'][1])
            txt.pose.position.z = float(b['center'][2] + b['size'][2] / 2 + 0.25)
            txt.pose.orientation.w = 1.0
            txt.scale.z = 0.2
            txt.color.r = txt.color.g = txt.color.b = txt.color.a = 1.0
            s = b['size']
            txt.text = f"#{i} {b['label']}\n{s[0]:.2f}x{s[1]:.2f}x{s[2]:.2f} m"
            arr.markers.append(txt)
        return arr


def main():
    rclpy.init()
    node = DetectorNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == '__main__':
    main()
