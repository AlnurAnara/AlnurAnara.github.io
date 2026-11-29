"""Hand-tilt control from an accelerometer (pure Python, testable).

The ESP32 + MPU6050 glove publishes raw accelerometer data. When the hand
is still, the accelerometer measures gravity, so the tilt of the hand can be
computed from the direction of the gravity vector:

    roll  = atan2(ay, az)                      (tilt left / right)
    pitch = atan2(-ax, sqrt(ay^2 + az^2))      (tilt forward / back)

Tilt forward -> drive forward, tilt back -> reverse,
tilt right   -> turn right,   tilt left -> turn left.
"""

import math
from dataclasses import dataclass


@dataclass
class TiltParams:
    deadzone_deg: float = 12.0   # ignore small tilts (hand resting)
    max_tilt_deg: float = 40.0   # tilt that gives full speed
    max_linear: float = 0.22     # m/s  (TurtleBot3 burger max ~0.22)
    max_angular: float = 1.5     # rad/s
    invert_pitch: bool = False   # flip if forward/back are reversed
    invert_roll: bool = False    # flip if left/right are reversed
    swap_axes: bool = False      # sensor mounted rotated by 90 degrees
    alpha: float = 0.3           # low-pass filter factor (0..1, 1 = none)


def tilt_from_accel(ax, ay, az):
    """Return (roll_deg, pitch_deg) from accelerometer readings."""
    roll = math.degrees(math.atan2(ay, az))
    pitch = math.degrees(math.atan2(-ax, math.sqrt(ay * ay + az * az)))
    return roll, pitch


def _scale(angle, deadzone, max_tilt):
    """Map an angle to -1..1 with a dead zone and saturation."""
    a = abs(angle)
    if a <= deadzone:
        return 0.0
    span = max(max_tilt - deadzone, 1e-6)
    return math.copysign(min((a - deadzone) / span, 1.0), angle)


def command_from_tilt(roll_deg, pitch_deg, params=None):
    """Return (linear.x, angular.z) for a hand tilt."""
    params = params or TiltParams()
    if params.swap_axes:
        roll_deg, pitch_deg = pitch_deg, roll_deg
    fwd = _scale(pitch_deg, params.deadzone_deg, params.max_tilt_deg)
    turn = _scale(roll_deg, params.deadzone_deg, params.max_tilt_deg)
    if params.invert_pitch:
        fwd = -fwd
    if params.invert_roll:
        turn = -turn
    # Rolling the hand to the right (positive roll) turns right (-z).
    return fwd * params.max_linear, -turn * params.max_angular


class LowPass:
    """First-order low-pass filter for (ax, ay, az) to reduce hand shake."""

    def __init__(self, alpha=0.3):
        self.alpha = min(max(alpha, 0.01), 1.0)
        self.value = None

    def update(self, sample):
        if self.value is None:
            self.value = tuple(sample)
        else:
            a = self.alpha
            self.value = tuple(a * s + (1 - a) * v
                               for s, v in zip(sample, self.value))
        return self.value
