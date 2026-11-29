"""camera_node: reads frames from a webcam with OpenCV and publishes them as
sensor_msgs/Image on /image_raw.

Parameters
    device_id   (int,   0)          OpenCV camera index (/dev/video0 -> 0)
    video_file  (str,   '')         optional video file to play instead
    width       (int,   640)
    height      (int,   480)
    fps         (float, 30.0)       publish rate
    frame_id    (str,   'camera')
    image_topic (str,   'image_raw')
"""

import cv2
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image

from pose_robot_control.image_utils import backend_name, cv2_to_imgmsg


class CameraNode(Node):
    def __init__(self):
        super().__init__('camera_node')
        self.declare_parameter('device_id', 0)
        self.declare_parameter('video_file', '')
        self.declare_parameter('width', 640)
        self.declare_parameter('height', 480)
        self.declare_parameter('fps', 30.0)
        self.declare_parameter('frame_id', 'camera')
        self.declare_parameter('image_topic', 'image_raw')

        p = lambda n: self.get_parameter(n).value  # noqa: E731
        self.frame_id = p('frame_id')
        self.video_file = p('video_file')
        source = self.video_file if self.video_file else int(p('device_id'))

        self.cap = cv2.VideoCapture(source)
        if not self.cap.isOpened():
            raise RuntimeError(f'Could not open camera/video source: {source}')
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(p('width')))
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(p('height')))

        self.pub = self.create_publisher(
            Image, p('image_topic'), qos_profile_sensor_data)
        fps = max(1.0, float(p('fps')))
        self.timer = self.create_timer(1.0 / fps, self.capture)
        self.frames = 0
        self.failures = 0
        self.get_logger().info(
            f'Publishing {source} on /{p("image_topic")} at {fps:.0f} Hz '
            f'(conversion: {backend_name()})')

    def capture(self):
        ok, frame = self.cap.read()
        if not ok:
            if self.video_file:  # loop the video for demos
                self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                return
            self.failures += 1
            if self.failures % 30 == 1:
                self.get_logger().warn('Failed to read frame from camera')
            return
        self.failures = 0
        msg = cv2_to_imgmsg(frame)
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = self.frame_id
        self.pub.publish(msg)
        self.frames += 1

    def destroy_node(self):
        self.cap.release()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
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
