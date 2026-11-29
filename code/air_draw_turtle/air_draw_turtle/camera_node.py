#!/usr/bin/env python3
"""Camera node: reads the webcam with OpenCV and publishes
sensor_msgs/Image on /camera/image_raw.

The Image message is filled by hand (encoding bgr8) instead of using
cv_bridge, which avoids the common cv_bridge/NumPy-2 version clash.
"""

import cv2
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image


class CameraNode(Node):
    def __init__(self):
        super().__init__('camera_node')

        self.declare_parameter('camera_index', 0)
        self.declare_parameter('width', 640)
        self.declare_parameter('height', 480)
        self.declare_parameter('fps', 15.0)
        self.declare_parameter('frame_id', 'camera')
        self.declare_parameter('topic', '/camera/image_raw')

        self.index = int(self.get_parameter('camera_index').value)
        self.width = int(self.get_parameter('width').value)
        self.height = int(self.get_parameter('height').value)
        self.fps = float(self.get_parameter('fps').value)
        self.frame_id = self.get_parameter('frame_id').value
        topic = self.get_parameter('topic').value

        self.pub = self.create_publisher(Image, topic, 1)
        self.cap = None
        self.frames = 0
        self.failures = 0
        self.open_camera()

        self.create_timer(1.0 / self.fps, self.tick)
        self.create_timer(5.0, self.report)
        self.get_logger().info(
            f'📷 Publishing camera {self.index} on {topic} '
            f'({self.width}x{self.height} @ {self.fps:.0f} fps)')

    def open_camera(self):
        if self.cap is not None:
            self.cap.release()
        self.cap = cv2.VideoCapture(self.index, cv2.CAP_V4L2)
        if not self.cap.isOpened():               # non-Linux / other backends
            self.cap = cv2.VideoCapture(self.index)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        self.cap.set(cv2.CAP_PROP_FPS, self.fps)
        if not self.cap.isOpened():
            self.get_logger().error(
                f'❌ Cannot open camera {self.index}. Check `ls /dev/video*` '
                'and, in a VM, that the webcam is passed through.')

    def tick(self):
        ok, frame = self.cap.read() if self.cap is not None else (False, None)
        if not ok or frame is None:
            self.failures += 1
            if self.failures % int(max(self.fps, 1) * 2) == 0:
                self.get_logger().warn('No frame from camera, re-opening...')
                self.open_camera()
            return
        self.failures = 0

        msg = Image()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = self.frame_id
        msg.height, msg.width = frame.shape[:2]
        msg.encoding = 'bgr8'
        msg.is_bigendian = 0
        msg.step = msg.width * 3
        msg.data = frame.tobytes()
        self.pub.publish(msg)
        self.frames += 1

    def report(self):
        self.get_logger().info(f'Published {self.frames} frames '
                               f'({self.frames / 5.0:.1f} fps)')
        self.frames = 0

    def destroy_node(self):
        if self.cap is not None:
            self.cap.release()
        super().destroy_node()


def main():
    rclpy.init()
    node = CameraNode()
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
