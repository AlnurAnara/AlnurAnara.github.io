"""Hand-pose rules on MediaPipe's 21 landmarks (pure Python, no ROS).

Landmarks: 0 wrist, 1-4 thumb (CMC, MCP, IP, TIP),
5-8 index, 9-12 middle, 13-16 ring, 17-20 pinky (MCP, PIP, DIP, TIP).
All rules use distances normalised by palm size, so they work for any hand
size, distance to the camera, rotation or mirroring.
"""

import math

LONG_FINGERS = {
    'index':  (5, 6, 8),
    'middle': (9, 10, 12),
    'ring':   (13, 14, 16),
    'pinky':  (17, 18, 20),
}


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def palm_size(lm):
    """Wrist -> middle-finger knuckle: the hand's scale."""
    return dist(lm[0], lm[9]) or 1e-6


def fingers_up(lm, finger_ratio=1.1, thumb_ratio=0.55):
    """dict finger -> extended?  lm = 21 (x, y) points in pixels."""
    if len(lm) != 21:
        raise ValueError('expected 21 landmarks, got %d' % len(lm))
    wrist, palm = lm[0], palm_size(lm)
    state = {name: dist(lm[tip], wrist) > finger_ratio * dist(lm[pip], wrist)
             for name, (_mcp, pip, tip) in LONG_FINGERS.items()}
    state['thumb'] = (dist(lm[4], lm[5]) > thumb_ratio * palm
                      and dist(lm[4], lm[17]) > dist(lm[3], lm[17]))
    return state


def count_fingers(lm, **kw):
    return sum(fingers_up(lm, **kw).values())


def pinch_ratio(lm):
    """Thumb-tip to index-tip distance in palm lengths (small = pinching)."""
    return dist(lm[4], lm[8]) / palm_size(lm)


def pinch_point(lm):
    """Where the 'pen' is: midway between thumb tip and index tip."""
    return ((lm[4][0] + lm[8][0]) / 2.0, (lm[4][1] + lm[8][1]) / 2.0)


class PinchDetector:
    """Pinch on/off with hysteresis.

    Pinch starts when the thumb-index gap drops below `on` palm lengths and
    ends only when it rises above `off` (> on). Without the gap between the
    two thresholds, a gap hovering near one threshold toggles the pen every
    frame and breaks the stroke into dashes.

    A fist also brings the thumb near the index finger, so a pinch also
    requires the index tip to be away from its own knuckle (finger not
    folded into the palm).
    """

    def __init__(self, on=0.30, off=0.45, min_index_reach=0.45):
        assert on < off
        self.on, self.off, self.min_reach = on, off, min_index_reach
        self.active = False

    def update(self, lm):
        r = pinch_ratio(lm)
        index_reach = dist(lm[8], lm[5]) / palm_size(lm)
        if not self.active:
            self.active = r < self.on and index_reach > self.min_reach
        else:
            self.active = r < self.off
        return self.active

    def reset(self):
        self.active = False


class HoldDetector:
    """True exactly once, when a condition has held for N consecutive frames."""

    def __init__(self, frames):
        self.frames = max(1, int(frames))
        self.count = 0

    def update(self, condition):
        if condition:
            self.count += 1
            return self.count == self.frames
        self.count = 0
        return False

    @property
    def progress(self):
        return min(1.0, self.count / self.frames)

    def reset(self):
        self.count = 0


def is_pointing(lm):
    """Index finger up, middle/ring/pinky folded (thumb ignored)."""
    up = fingers_up(lm)
    return up['index'] and not (up['middle'] or up['ring'] or up['pinky'])


class PointPen:
    """Pen down while only the index finger is up.

    The pen goes down on the first pointing frame, but lifts only after the
    hand has stopped pointing for `release_frames` frames in a row, so a single
    misread frame does not break the line into pieces.
    """

    def __init__(self, release_frames=2):
        self.release_frames = max(1, int(release_frames))
        self.active = False
        self.pointing_now = False      # this frame really shows a pointing hand
        self._miss = 0

    def update(self, lm):
        self.pointing_now = is_pointing(lm)
        if self.pointing_now:
            self.active, self._miss = True, 0
        else:
            self._miss += 1
            if self._miss >= self.release_frames:
                self.active = False
        return self.active

    def reset(self):
        self.active, self.pointing_now, self._miss = False, False, 0
