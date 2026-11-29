"""pose_control_node: subscribes to camera images, recognises body-pose
gestures with MediaPipe Pose and drives a robot with geometry_msgs/Twist.

    both arms up   -> forward
    right arm up   -> turn right
    left arm up    -> turn left
    arms crossed   -> EMERGENCY STOP
    no person / no gesture / camera silent -> stop

Subscribes
    image_topic   (sensor_msgs/Image)       default: image_raw
Publishes
    cmd_vel_topic (geometry_msgs/Twist)     default: /turtle1/cmd_vel
    gesture       (std_msgs/String)         recognised gesture name
    image_annotated (sensor_msgs/Image)     debug image (optional)
"""

import os

import cv2
import rclpy
from geometry_msgs.msg import Twist
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from std_msgs.msg import String

from pose_robot_control.gestures import (Gesture, GestureFilter,
                                         GestureParams, classify, command_for,
                                         swap_sides)
from pose_robot_control.image_utils import cv2_to_imgmsg, imgmsg_to_cv2
from pose_robot_control.pose_estimator import PoseEstimator, draw_skeleton

LABELS = {
    Gesture.NO_PERSON: ('NO PERSON - STOP', (128, 128, 128)),
    Gesture.NONE: ('NO GESTURE - STOP', (200, 200, 200)),
    Gesture.BOTH_ARMS_UP: ('BOTH ARMS UP - FORWARD', (0, 200, 0)),
    Gesture.RIGHT_ARM_UP: ('RIGHT ARM UP - TURN RIGHT', (255, 160, 0)),
    Gesture.LEFT_ARM_UP: ('LEFT ARM UP - TURN LEFT', (255, 160, 0)),
    Gesture.ARMS_CROSSED: ('ARMS CROSSED - EMERGENCY STOP', (0, 0, 255)),
}


def default_model_path():
    try:
        from ament_index_python.packages import get_package_share_directory
        share = get_package_share_directory('pose_robot_control')
        return os.path.join(share, 'models', 'pose_landmarker_lite.task')
    except Exception:
        return ''


class PoseControlNode(Node):
    def __init__(self):
        super().__init__('pose_control_node')
        defaults = {
            'image_topic': 'image_raw',
            'cmd_vel_topic': '/turtle1/cmd_vel',
            'linear_speed': 1.0,     # m/s (turtlesim units/s)
            'angular_speed': 1.0,    # rad/s
            'publish_rate': 10.0,    # Hz, cmd_vel publish rate
            'image_timeout': 0.5,    # s, stop if no camera frames
            'stable_frames': 3,      # debounce for non-safety gestures
            'min_visibility': 0.5,
            'raise_margin': 0.30,
            'cross_margin': 0.10,
            'swap_left_right': False,
            'show_window': True,
            'mirror_display': True,
            'publish_annotated': False,
            'model_path': '',
            'min_detection_confidence': 0.5,
            'min_tracking_confidence': 0.5,
        }
        for name, value in defaults.items():
            self.declare_parameter(name, value)
        p = lambda n: self.get_parameter(n).value  # noqa: E731

        self.linear_speed = float(p('linear_speed'))
        self.angular_speed = float(p('angular_speed'))
        self.image_timeout = float(p('image_timeout'))
        self.swap = bool(p('swap_left_right'))
        self.show_window = bool(p('show_window'))
        self.mirror_display = bool(p('mirror_display'))
        self.publish_annotated = bool(p('publish_annotated'))
        self.gesture_params = GestureParams(
            min_visibility=float(p('min_visibility')),
            raise_margin=float(p('raise_margin')),
            cross_margin=float(p('cross_margin')))
        self.filter = GestureFilter(int(p('stable_frames')))

        model_path = p('model_path') or default_model_path()
        self.estimator = PoseEstimator(
            model_path=model_path,
            min_detection_confidence=float(p('min_detection_confidence')),
            min_tracking_confidence=float(p('min_tracking_confidence')))

        self.cmd_pub = self.create_publisher(Twist, p('cmd_vel_topic'), 10)
        self.gesture_pub = self.create_publisher(String, 'gesture', 10)
        self.annot_pub = (self.create_publisher(Image, 'image_annotated', 1)
                          if self.publish_annotated else None)
        self.create_subscription(Image, p('image_topic'), self.on_image,
                                 qos_profile_sensor_data)
        self.timer = self.create_timer(1.0 / max(1.0, float(p('publish_rate'))),
                                       self.publish_cmd)

        self.gesture = Gesture.NO_PERSON
        self.last_image_time = None
        self.last_logged = None
        self.get_logger().info(
            f'MediaPipe backend: {self.estimator.backend}; '
            f'publishing Twist on {p("cmd_vel_topic")}')

    # ------------------------------------------------------------------
    def on_image(self, msg):
        frame = imgmsg_to_cv2(msg)
        landmarks = self.estimator.process(frame)
        raw = classify(landmarks, self.gesture_params)
        if self.swap:
            raw = swap_sides(raw)
        self.gesture = self.filter.update(raw)
        self.last_image_time = self.get_clock().now()

        if self.gesture != self.last_logged:
            self.get_logger().info(f'Gesture: {self.gesture.value}')
            self.last_logged = self.gesture
        self.gesture_pub.publish(String(data=self.gesture.value))

        if self.show_window or self.annot_pub is not None:
            annotated = self.annotate(frame, landmarks)
            if self.annot_pub is not None:
                out = cv2_to_imgmsg(annotated, header=msg.header)
                self.annot_pub.publish(out)
            if self.show_window:
                cv2.imshow('Pose Robot Control', annotated)
                cv2.waitKey(1)

    def annotate(self, frame, landmarks):
        img = frame.copy()
        draw_skeleton(img, landmarks, self.gesture_params.min_visibility)
        if self.mirror_display:  # selfie view feels natural to the user
            img = cv2.flip(img, 1)
        text, colour = LABELS[self.gesture]
        lin, ang = command_for(self.gesture, self.linear_speed,
                               self.angular_speed)
        cv2.rectangle(img, (0, 0), (img.shape[1], 70), (0, 0, 0), -1)
        cv2.putText(img, text, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                    colour, 2, cv2.LINE_AA)
        cv2.putText(img, f'cmd_vel: linear.x={lin:+.2f}  angular.z={ang:+.2f}',
                    (10, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255),
                    1, cv2.LINE_AA)
        if self.gesture == Gesture.ARMS_CROSSED:
            cv2.rectangle(img, (0, 0), (img.shape[1] - 1, img.shape[0] - 1),
                          (0, 0, 255), 8)
        return img

    def publish_cmd(self):
        gesture = self.gesture
        # Watchdog: if the camera stops, the robot must stop.
        if self.last_image_time is None:
            gesture = Gesture.NO_PERSON
        else:
            age = (self.get_clock().now() - self.last_image_time).nanoseconds
            if age * 1e-9 > self.image_timeout:
                gesture = Gesture.NO_PERSON
        lin, ang = command_for(gesture, self.linear_speed, self.angular_speed)
        twist = Twist()
        twist.linear.x = lin
        twist.angular.z = ang
        self.cmd_pub.publish(twist)

    def stop_robot(self):
        self.cmd_pub.publish(Twist())

    def destroy_node(self):
        try:
            self.stop_robot()
        except Exception:
            pass
        self.estimator.close()
        if self.show_window:
            cv2.destroyAllWindows()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = PoseControlNode()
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
