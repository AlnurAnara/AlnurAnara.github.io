"""Unit tests for the ESP32 glove tilt control and the command mixer."""

import math

import pytest

from pose_robot_control.imu_tilt import (LowPass, TiltParams,
                                         command_from_tilt, tilt_from_accel)
from pose_robot_control.mux import (MODE_EMERGENCY, MODE_MOVING,
                                    MODE_STOPPED, arbitrate)

G = 9.80665


def accel_for(roll_deg, pitch_deg):
    """Gravity vector seen by a sensor with the given roll and pitch."""
    r, p = math.radians(roll_deg), math.radians(pitch_deg)
    return (-G * math.sin(p), G * math.cos(p) * math.sin(r),
            G * math.cos(p) * math.cos(r))


@pytest.mark.parametrize('roll,pitch', [(0, 0), (30, 0), (-25, 0), (0, 35),
                                        (0, -20), (15, 20)])
def test_tilt_from_accel_roundtrip(roll, pitch):
    r, p = tilt_from_accel(*accel_for(roll, pitch))
    assert r == pytest.approx(roll, abs=1e-6)
    assert p == pytest.approx(pitch, abs=1e-6)


def test_flat_hand_is_zero():
    assert command_from_tilt(*tilt_from_accel(*accel_for(0, 0))) == (0.0, 0.0)


def test_small_tilt_inside_deadzone():
    assert command_from_tilt(8, -10) == (0.0, 0.0)


def test_forward_and_back():
    prm = TiltParams()
    lin, ang = command_from_tilt(0, 40, prm)
    assert lin == pytest.approx(prm.max_linear) and ang == 0.0
    lin, _ = command_from_tilt(0, -40, prm)
    assert lin == pytest.approx(-prm.max_linear)


def test_turn_right_and_left():
    prm = TiltParams()
    _, ang = command_from_tilt(60, 0, prm)        # saturates
    assert ang == pytest.approx(-prm.max_angular)  # right = negative z
    _, ang = command_from_tilt(-60, 0, prm)
    assert ang == pytest.approx(prm.max_angular)


def test_proportional_speed():
    prm = TiltParams(deadzone_deg=10, max_tilt_deg=40, max_linear=0.2)
    lin, _ = command_from_tilt(0, 25, prm)        # halfway between 10 and 40
    assert lin == pytest.approx(0.1)


def test_invert_and_swap():
    prm = TiltParams(invert_pitch=True)
    assert command_from_tilt(0, 40, prm)[0] < 0
    prm = TiltParams(swap_axes=True)
    lin, ang = command_from_tilt(40, 0, prm)       # roll now means forward
    assert lin > 0 and ang == 0.0


def test_low_pass_smooths():
    f = LowPass(alpha=0.5)
    assert f.update((0, 0, 10)) == (0, 0, 10)
    assert f.update((10, 0, 10)) == (5, 0, 10)


def test_mux_emergency_overrides_everything():
    cmd, src, mode = arbitrate('both', (0.15, 0), (0.2, 0), emergency=True)
    assert cmd == (0.0, 0.0) and src == 'emergency' and mode == MODE_EMERGENCY


def test_mux_camera_has_priority():
    cmd, src, mode = arbitrate('both', (0.15, 0), (0.0, 1.0), False)
    assert cmd == (0.15, 0) and src == 'pose' and mode == MODE_MOVING


def test_mux_falls_back_to_glove():
    cmd, src, _ = arbitrate('both', (0.0, 0.0), (0.0, 1.0), False)
    assert cmd == (0.0, 1.0) and src == 'imu'
    cmd, src, _ = arbitrate('both', None, (0.1, 0.0), False)   # camera stale
    assert src == 'imu'


def test_mux_single_source_modes():
    assert arbitrate('pose', None, (0.1, 0), False)[1] == 'none'
    assert arbitrate('imu', (0.1, 0), None, False)[1] == 'none'
    assert arbitrate('imu', (0.1, 0), (0.0, 0.5), False)[1] == 'imu'


def test_mux_everything_stale_stops():
    cmd, src, mode = arbitrate('both', None, None, False)
    assert cmd == (0.0, 0.0) and mode == MODE_STOPPED
