"""sensor_msgs/Image <-> OpenCV conversion.

Uses cv_bridge when it imports cleanly. cv_bridge on ROS 2 Humble is built
against NumPy 1.x, so if a newer NumPy was pulled in by pip it can fail to
load; in that case we fall back to a small pure-NumPy conversion for the
bgr8/rgb8/mono8 encodings used here.
"""

import numpy as np
from sensor_msgs.msg import Image

try:
    from cv_bridge import CvBridge
    _BRIDGE = CvBridge()
except Exception:  # pragma: no cover - depends on the install
    _BRIDGE = None


def backend_name():
    return 'cv_bridge' if _BRIDGE is not None else 'numpy-fallback'


def cv2_to_imgmsg(frame, header=None):
    if _BRIDGE is not None:
        msg = _BRIDGE.cv2_to_imgmsg(frame, encoding='bgr8')
    else:
        msg = Image()
        msg.height, msg.width = frame.shape[:2]
        msg.encoding = 'bgr8'
        msg.is_bigendian = 0
        msg.step = int(frame.shape[1] * 3)
        msg.data = np.ascontiguousarray(frame).tobytes()
    if header is not None:
        msg.header = header
    return msg


def imgmsg_to_cv2(msg):
    if _BRIDGE is not None:
        return _BRIDGE.imgmsg_to_cv2(msg, desired_encoding='bgr8')
    buf = np.frombuffer(bytes(msg.data), dtype=np.uint8)
    if msg.encoding in ('bgr8', 'rgb8'):
        img = buf.reshape(msg.height, msg.step)[:, :msg.width * 3]
        img = img.reshape(msg.height, msg.width, 3)
        if msg.encoding == 'rgb8':
            img = img[:, :, ::-1]
        return np.ascontiguousarray(img)
    if msg.encoding == 'mono8':
        img = buf.reshape(msg.height, msg.step)[:, :msg.width]
        return np.ascontiguousarray(np.stack([img] * 3, axis=-1))
    raise ValueError(f'Unsupported image encoding: {msg.encoding}')
