"""Body-pose gesture classification.

This module is pure Python (no ROS, no MediaPipe) so it can be unit tested
on any machine. It takes MediaPipe Pose landmarks (normalised image
coordinates, y grows downwards) and returns one of the gestures below.

Gesture -> robot command
    BOTH_ARMS_UP  -> drive forward
    RIGHT_ARM_UP  -> turn right
    LEFT_ARM_UP   -> turn left
    ARMS_CROSSED  -> emergency stop
    NONE          -> stop (person visible, no command pose)
    NO_PERSON     -> stop (safety: nobody in front of the camera)
"""

from dataclasses import dataclass
from enum import Enum

# MediaPipe Pose landmark indices (same in the legacy and Tasks APIs).
NOSE = 0
LEFT_SHOULDER = 11
RIGHT_SHOULDER = 12
LEFT_ELBOW = 13
RIGHT_ELBOW = 14
LEFT_WRIST = 15
RIGHT_WRIST = 16
LEFT_HIP = 23
RIGHT_HIP = 24


class Gesture(str, Enum):
    NO_PERSON = 'NO_PERSON'
    NONE = 'NONE'
    BOTH_ARMS_UP = 'BOTH_ARMS_UP'
    RIGHT_ARM_UP = 'RIGHT_ARM_UP'
    LEFT_ARM_UP = 'LEFT_ARM_UP'
    ARMS_CROSSED = 'ARMS_CROSSED'


@dataclass
class GestureParams:
    # Landmarks with lower visibility than this are treated as missing.
    min_visibility: float = 0.5
    # A wrist counts as "raised" when it is above the shoulder by at least
    # this fraction of the body scale (shoulder width / torso).
    raise_margin: float = 0.30
    # For ARMS_CROSSED the wrists must be swapped left/right by at least
    # this fraction of the shoulder width ...
    cross_margin: float = 0.10
    # ... and sit below the shoulders, but not lower than this fraction of the
    # shoulder-to-hip distance (i.e. in front of the chest).
    cross_max_drop: float = 1.0


def _get(lms, idx):
    """Return (x, y, visibility) for landmark idx, or None if absent."""
    if lms is None or idx >= len(lms):
        return None
    lm = lms[idx]
    vis = getattr(lm, 'visibility', 1.0)
    if vis is None:
        vis = 1.0
    return float(lm.x), float(lm.y), float(vis)


def _visible(p, params):
    return p is not None and p[2] >= params.min_visibility


def classify(landmarks, params=None):
    """Classify a single frame of pose landmarks into a Gesture."""
    params = params or GestureParams()
    if not landmarks:
        return Gesture.NO_PERSON

    ls = _get(landmarks, LEFT_SHOULDER)
    rs = _get(landmarks, RIGHT_SHOULDER)
    if not (_visible(ls, params) and _visible(rs, params)):
        # Without both shoulders we cannot reason about the arms safely.
        return Gesture.NO_PERSON

    lw = _get(landmarks, LEFT_WRIST)
    rw = _get(landmarks, RIGHT_WRIST)
    lw_ok = _visible(lw, params)
    rw_ok = _visible(rw, params)

    # Body scale: shoulder width, or 0.65 x torso length when the hips are
    # visible (shoulder width shrinks when the person turns sideways).
    shoulder_width = abs(ls[0] - rs[0])
    shoulder_y = (ls[1] + rs[1]) / 2.0
    lh = _get(landmarks, LEFT_HIP)
    rh = _get(landmarks, RIGHT_HIP)
    torso = None
    if _visible(lh, params) and _visible(rh, params):
        torso = ((lh[1] + rh[1]) / 2.0) - shoulder_y
    scale = max(shoulder_width, 0.65 * (torso or 0.0), 0.05)
    if not torso or torso < scale:
        torso = 1.5 * scale  # typical torso / shoulder-width ratio

    # 1) Emergency stop has the highest priority.
    if lw_ok and rw_ok:
        # In the (un-mirrored) camera image the person's left shoulder is on
        # one side of the right shoulder. When the arms cross, the wrists
        # end up on the opposite sides.
        shoulder_dir = 1.0 if ls[0] > rs[0] else -1.0
        wrist_offset = (lw[0] - rw[0]) * shoulder_dir
        crossed = wrist_offset < -params.cross_margin * scale

        max_y = shoulder_y + params.cross_max_drop * torso
        # Wrists may be slightly above the shoulders (hands on shoulders).
        min_y = shoulder_y - 0.5 * scale
        at_chest = all(min_y <= w[1] <= max_y for w in (lw, rw))
        if crossed and at_chest:
            return Gesture.ARMS_CROSSED

    # 2) Raised arms. Smaller y = higher in the image.
    margin = params.raise_margin * scale
    left_up = lw_ok and lw[1] < ls[1] - margin
    right_up = rw_ok and rw[1] < rs[1] - margin

    if left_up and right_up:
        return Gesture.BOTH_ARMS_UP
    if right_up:
        return Gesture.RIGHT_ARM_UP
    if left_up:
        return Gesture.LEFT_ARM_UP
    return Gesture.NONE


def swap_sides(gesture):
    """Swap left/right (use if the camera image is mirrored)."""
    if gesture == Gesture.RIGHT_ARM_UP:
        return Gesture.LEFT_ARM_UP
    if gesture == Gesture.LEFT_ARM_UP:
        return Gesture.RIGHT_ARM_UP
    return gesture


class GestureFilter:
    """Debounce: only change the reported gesture after it has been seen in
    `stable_frames` consecutive frames. Safety gestures (ARMS_CROSSED and
    NO_PERSON) take effect immediately."""

    IMMEDIATE = (Gesture.ARMS_CROSSED, Gesture.NO_PERSON)

    def __init__(self, stable_frames=3):
        self.stable_frames = max(1, int(stable_frames))
        self.current = Gesture.NO_PERSON
        self._candidate = None
        self._count = 0

    def update(self, gesture):
        if gesture in self.IMMEDIATE:
            self.current = gesture
            self._candidate = None
            self._count = 0
            return self.current
        if gesture == self.current:
            self._candidate = None
            self._count = 0
            return self.current
        if gesture == self._candidate:
            self._count += 1
        else:
            self._candidate = gesture
            self._count = 1
        if self._count >= self.stable_frames:
            self.current = gesture
            self._candidate = None
            self._count = 0
        return self.current


def command_for(gesture, linear_speed, angular_speed):
    """Map a gesture to (linear.x, angular.z). ROS convention: +z = left."""
    if gesture == Gesture.BOTH_ARMS_UP:
        return linear_speed, 0.0
    if gesture == Gesture.RIGHT_ARM_UP:
        return 0.0, -angular_speed
    if gesture == Gesture.LEFT_ARM_UP:
        return 0.0, angular_speed
    return 0.0, 0.0
