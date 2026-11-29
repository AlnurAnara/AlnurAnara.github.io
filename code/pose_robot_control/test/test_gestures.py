"""Unit tests for the gesture classifier (no ROS or camera needed).

Run with:  python3 -m pytest test/test_gestures.py -v
"""

from types import SimpleNamespace

from pose_robot_control.gestures import (Gesture, GestureFilter, classify,
                                         command_for, swap_sides)


def make_pose(lw=(0.65, 0.65), rw=(0.35, 0.65), vis=0.99, shoulders=True):
    """Person facing an un-mirrored camera: their right shoulder appears on
    the left of the image (x=0.4), their left shoulder on the right (x=0.6).
    Shoulders at y=0.4, hips at y=0.7, so y < 0.4 means 'above shoulder'."""
    pts = [SimpleNamespace(x=0.5, y=0.5, visibility=0.0) for _ in range(33)]

    def put(i, xy, v=vis):
        pts[i] = SimpleNamespace(x=xy[0], y=xy[1], visibility=v)

    put(0, (0.5, 0.25))
    if shoulders:
        put(11, (0.6, 0.4))   # left shoulder
        put(12, (0.4, 0.4))   # right shoulder
    put(23, (0.58, 0.7))
    put(24, (0.42, 0.7))
    if lw is not None:
        put(15, lw)
    if rw is not None:
        put(16, rw)
    return pts


def test_no_landmarks_is_no_person():
    assert classify(None) == Gesture.NO_PERSON
    assert classify([]) == Gesture.NO_PERSON


def test_missing_shoulders_is_no_person():
    assert classify(make_pose(shoulders=False)) == Gesture.NO_PERSON


def test_arms_down_is_none():
    assert classify(make_pose()) == Gesture.NONE


def test_both_arms_up():
    assert classify(make_pose(lw=(0.65, 0.15), rw=(0.35, 0.15))) \
        == Gesture.BOTH_ARMS_UP


def test_right_arm_up():
    assert classify(make_pose(rw=(0.35, 0.15))) == Gesture.RIGHT_ARM_UP


def test_left_arm_up():
    assert classify(make_pose(lw=(0.65, 0.15))) == Gesture.LEFT_ARM_UP


def test_wrist_just_above_shoulder_is_not_raised():
    # 0.39 is above 0.40 but inside the 30% (0.06) margin.
    assert classify(make_pose(rw=(0.35, 0.39))) == Gesture.NONE


def test_arms_crossed_in_front_of_chest():
    # Left wrist moved to the image-left, right wrist to the image-right.
    assert classify(make_pose(lw=(0.42, 0.5), rw=(0.58, 0.5))) \
        == Gesture.ARMS_CROSSED


def test_crossed_has_priority_over_raised():
    # Crossed at shoulder height (hands on opposite shoulders).
    assert classify(make_pose(lw=(0.42, 0.38), rw=(0.58, 0.38))) \
        == Gesture.ARMS_CROSSED


def test_crossed_above_head_is_not_stop():
    # Wrists crossed high above the head count as "both arms up".
    assert classify(make_pose(lw=(0.45, 0.1), rw=(0.55, 0.1))) \
        == Gesture.BOTH_ARMS_UP


def test_low_visibility_wrist_is_ignored():
    pose = make_pose(rw=(0.35, 0.15))
    pose[16].visibility = 0.2
    assert classify(pose) == Gesture.NONE


def test_swap_sides():
    assert swap_sides(Gesture.LEFT_ARM_UP) == Gesture.RIGHT_ARM_UP
    assert swap_sides(Gesture.RIGHT_ARM_UP) == Gesture.LEFT_ARM_UP
    assert swap_sides(Gesture.ARMS_CROSSED) == Gesture.ARMS_CROSSED


def test_commands():
    assert command_for(Gesture.BOTH_ARMS_UP, 1.0, 2.0) == (1.0, 0.0)
    assert command_for(Gesture.RIGHT_ARM_UP, 1.0, 2.0) == (0.0, -2.0)
    assert command_for(Gesture.LEFT_ARM_UP, 1.0, 2.0) == (0.0, 2.0)
    for g in (Gesture.NONE, Gesture.NO_PERSON, Gesture.ARMS_CROSSED):
        assert command_for(g, 1.0, 2.0) == (0.0, 0.0)


def test_filter_debounces_motion_gestures():
    f = GestureFilter(stable_frames=3)
    assert f.update(Gesture.BOTH_ARMS_UP) == Gesture.NO_PERSON
    assert f.update(Gesture.BOTH_ARMS_UP) == Gesture.NO_PERSON
    assert f.update(Gesture.BOTH_ARMS_UP) == Gesture.BOTH_ARMS_UP
    # One noisy frame does not change the command.
    assert f.update(Gesture.LEFT_ARM_UP) == Gesture.BOTH_ARMS_UP
    assert f.update(Gesture.BOTH_ARMS_UP) == Gesture.BOTH_ARMS_UP


def test_filter_stops_immediately():
    f = GestureFilter(stable_frames=5)
    for _ in range(5):
        f.update(Gesture.BOTH_ARMS_UP)
    assert f.current == Gesture.BOTH_ARMS_UP
    assert f.update(Gesture.ARMS_CROSSED) == Gesture.ARMS_CROSSED
    for _ in range(5):
        f.update(Gesture.BOTH_ARMS_UP)
    assert f.update(Gesture.NO_PERSON) == Gesture.NO_PERSON


def test_arms_out_sideways_is_not_raised():
    # T-pose: wrists level with the shoulders, slightly jittered upwards.
    assert classify(make_pose(lw=(0.85, 0.37), rw=(0.15, 0.37))) \
        == Gesture.NONE
