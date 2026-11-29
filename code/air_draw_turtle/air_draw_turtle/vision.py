"""MediaPipe hand tracking (Tasks API) and ROS Image -> OpenCV conversion.

Backup version written for the demo: same interface as the original
vision.py (DEFAULT_MODEL, HAND_CONNECTIONS, HandDetector, image_msg_to_bgr).
"""

import os
import time
import urllib.request

import numpy as np

MODEL_URL = ('https://storage.googleapis.com/mediapipe-models/hand_landmarker/'
             'hand_landmarker/float16/latest/hand_landmarker.task')
DEFAULT_MODEL = os.path.expanduser('~/.cache/air_draw_turtle/hand_landmarker.task')

# MediaPipe's 21-point hand skeleton
HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),            # thumb
    (0, 5), (5, 6), (6, 7), (7, 8),            # index
    (5, 9), (9, 10), (10, 11), (11, 12),       # middle
    (9, 13), (13, 14), (14, 15), (15, 16),     # ring
    (13, 17), (0, 17), (17, 18), (18, 19), (19, 20),  # pinky + palm
]


def image_msg_to_bgr(msg):
    """sensor_msgs/Image (bgr8 / rgb8 / mono8) -> HxWx3 BGR uint8 array."""
    enc = msg.encoding.lower()
    buf = np.frombuffer(bytes(msg.data), dtype=np.uint8)
    if enc in ('bgr8', 'rgb8'):
        img = buf.reshape(msg.height, msg.step)[:, :msg.width * 3]
        img = img.reshape(msg.height, msg.width, 3)
        return img[:, :, ::-1].copy() if enc == 'rgb8' else img.copy()
    if enc in ('mono8', '8uc1'):
        img = buf.reshape(msg.height, msg.step)[:, :msg.width]
        return np.repeat(img[:, :, None], 3, axis=2)
    raise ValueError(f'unsupported image encoding {msg.encoding!r} (use bgr8)')


def _ensure_model(path, logger=None):
    path = os.path.expanduser(path)
    if os.path.exists(path):
        return path
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if logger:
        logger.info(f'Downloading hand model to {path} ...')
    urllib.request.urlretrieve(MODEL_URL, path)
    return path


class HandDetector:
    """One hand, VIDEO mode. detect(rgb) -> 21 (x, y) pixel points or None."""

    def __init__(self, model_path=DEFAULT_MODEL, logger=None):
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision as mp_vision
        import mediapipe as mp
        self._mp = mp
        path = _ensure_model(model_path or DEFAULT_MODEL, logger)
        opts = mp_vision.HandLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=path),
            running_mode=mp_vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5)
        self._lm = mp_vision.HandLandmarker.create_from_options(opts)
        self._t0 = time.monotonic()
        self._last_ts = -1

    def detect(self, rgb):
        h, w = rgb.shape[:2]
        ts = int((time.monotonic() - self._t0) * 1000)
        if ts <= self._last_ts:                 # timestamps must increase
            ts = self._last_ts + 1
        self._last_ts = ts
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB,
                               data=np.ascontiguousarray(rgb))
        res = self._lm.detect_for_video(image, ts)
        if not res.hand_landmarks:
            return None
        return [(p.x * w, p.y * h) for p in res.hand_landmarks[0]]

    def close(self):
        try:
            self._lm.close()
        except Exception:  # noqa: BLE001
            pass
