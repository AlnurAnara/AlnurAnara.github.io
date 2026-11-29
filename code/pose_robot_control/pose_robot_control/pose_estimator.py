"""Thin wrapper around MediaPipe Pose that works with both MediaPipe APIs.

* MediaPipe <= 0.10.21 (the usual pip install on Ubuntu 22.04 / Python 3.10)
  ships the legacy ``mp.solutions.pose`` API, which needs no model file.
* Newer MediaPipe releases only ship the Tasks API (``PoseLandmarker``),
  which needs a ``.task`` model file. One is bundled in this package under
  ``models/pose_landmarker_lite.task``.

Both return 33 landmarks with normalised x, y and a visibility score.
"""

import time

import cv2
import mediapipe as mp

# Skeleton edges used for drawing (subset of MediaPipe's POSE_CONNECTIONS).
CONNECTIONS = [
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
    (11, 23), (12, 24), (23, 24), (23, 25), (25, 27), (24, 26), (26, 28),
]


class PoseEstimator:
    def __init__(self, model_path=None, min_detection_confidence=0.5,
                 min_tracking_confidence=0.5, model_complexity=0):
        self.backend = None
        self._t0 = time.monotonic()
        self._last_ts = -1
        if hasattr(mp, 'solutions') and hasattr(mp.solutions, 'pose'):
            self.backend = 'solutions'
            self._pose = mp.solutions.pose.Pose(
                static_image_mode=False,
                model_complexity=model_complexity,
                min_detection_confidence=min_detection_confidence,
                min_tracking_confidence=min_tracking_confidence)
        else:
            from mediapipe.tasks import python as mp_python
            from mediapipe.tasks.python import vision
            if not model_path:
                raise RuntimeError(
                    'This MediaPipe version needs a pose_landmarker .task '
                    'model file; set the model_path parameter.')
            options = vision.PoseLandmarkerOptions(
                base_options=mp_python.BaseOptions(model_asset_path=model_path),
                running_mode=vision.RunningMode.VIDEO,
                num_poses=1,
                min_pose_detection_confidence=min_detection_confidence,
                min_pose_presence_confidence=min_detection_confidence,
                min_tracking_confidence=min_tracking_confidence)
            self._pose = vision.PoseLandmarker.create_from_options(options)
            self.backend = 'tasks'

    def process(self, bgr_image):
        """Return a list of 33 landmarks (x, y, visibility) or None."""
        rgb = cv2.cvtColor(bgr_image, cv2.COLOR_BGR2RGB)
        if self.backend == 'solutions':
            result = self._pose.process(rgb)
            if result.pose_landmarks is None:
                return None
            return list(result.pose_landmarks.landmark)
        # Tasks API: timestamps must strictly increase.
        ts = int((time.monotonic() - self._t0) * 1000)
        if ts <= self._last_ts:
            ts = self._last_ts + 1
        self._last_ts = ts
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        result = self._pose.detect_for_video(image, ts)
        if not result.pose_landmarks:
            return None
        return list(result.pose_landmarks[0])

    def close(self):
        try:
            self._pose.close()
        except Exception:
            pass


def draw_skeleton(image, landmarks, min_visibility=0.5):
    """Draw the upper-body skeleton onto a BGR image in place."""
    if not landmarks:
        return
    h, w = image.shape[:2]

    def pt(i):
        lm = landmarks[i]
        vis = getattr(lm, 'visibility', 1.0)
        if vis is not None and vis < min_visibility:
            return None
        return int(lm.x * w), int(lm.y * h)

    for a, b in CONNECTIONS:
        pa, pb = pt(a), pt(b)
        if pa and pb:
            cv2.line(image, pa, pb, (255, 255, 255), 3)
    for i in (11, 12, 13, 14, 15, 16, 23, 24):
        p = pt(i)
        if p:
            cv2.circle(image, p, 6, (0, 200, 255), -1)
