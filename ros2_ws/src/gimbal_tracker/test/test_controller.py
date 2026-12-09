"""Host unit tests covering acceptance case 5.3 (PD control + gesture debounce)."""

import math

from gimbal_tracker.controller import (
    ControllerConfig,
    GimbalPDController,
    TrackerState,
)


def test_large_error_is_clamped_by_max_step():
    ctrl = GimbalPDController(ControllerConfig(kp_pan=20.0, max_step_deg=5.0))
    res = ctrl.update(valid=True, cx=0.5, cy=0.0, label="color")
    assert res.moved is True
    assert math.isclose(res.pan_deg, -5.0)
    assert math.isclose(res.tilt_deg, 0.0)


def test_deadzone_produces_zero_movement():
    ctrl = GimbalPDController(ControllerConfig(deadzone=0.05))
    res = ctrl.update(valid=True, cx=0.02, cy=-0.03, label="color")
    assert res.moved is False
    assert res.pan_deg == 0.0
    assert res.tilt_deg == 0.0


def test_invalid_target_holds_current_angle():
    ctrl = GimbalPDController(ControllerConfig(kp_pan=10.0, max_step_deg=5.0))
    ctrl.update(valid=True, cx=0.4, cy=0.0, label="color")
    held_pan = ctrl.pan_deg
    res = ctrl.update(valid=False, cx=0.9, cy=0.9, label="")
    assert res.moved is False
    assert res.pan_deg == held_pan


def test_mechanical_limits_never_exceeded():
    ctrl = GimbalPDController(ControllerConfig(kp_pan=100.0, max_step_deg=20.0))
    for _ in range(10):
        ctrl.update(valid=True, cx=-1.0, cy=-1.0, label="color")
    assert math.isclose(ctrl.pan_deg, 75.0)
    assert math.isclose(ctrl.tilt_deg, 45.0)


def test_gesture_palm_requires_five_consecutive_frames():
    ctrl = GimbalPDController(debounce_frames=5)
    ctrl.update(valid=True, cx=0.3, cy=0.0, label="color")

    for i in range(4):
        res = ctrl.update(valid=True, cx=0.0, cy=0.0, label="palm")
        assert res.state == TrackerState.TRACKING, f"premature pause on frame {i + 1}"
        assert res.center_requested is False

    res = ctrl.update(valid=True, cx=0.0, cy=0.0, label="palm")
    assert res.state == TrackerState.PAUSED
    assert res.center_requested is True
    assert res.pan_deg == 0.0
    assert res.tilt_deg == 0.0

    # While paused, non-gesture targets must not move the gimbal.
    res_still = ctrl.update(valid=True, cx=0.8, cy=0.8, label="color")
    assert res_still.moved is False
    assert res_still.state == TrackerState.PAUSED


def test_gesture_jitter_resets_debounce_and_thumb_up_resumes():
    ctrl = GimbalPDController(debounce_frames=5)
    for _ in range(3):
        ctrl.update(valid=True, cx=0.0, cy=0.0, label="palm")
    # Interruption resets streak
    ctrl.update(valid=True, cx=0.0, cy=0.0, label="color")
    for _ in range(4):
        res = ctrl.update(valid=True, cx=0.0, cy=0.0, label="palm")
        assert res.state == TrackerState.TRACKING

    # 5th palm enters PAUSED
    res = ctrl.update(valid=True, cx=0.0, cy=0.0, label="palm")
    assert res.state == TrackerState.PAUSED

    # 5 consecutive thumb_up resumes TRACKING
    for _ in range(5):
        res = ctrl.update(valid=True, cx=0.0, cy=0.0, label="thumb_up")
    assert res.state == TrackerState.TRACKING


def test_gesture_peace_triggers_capture_once_per_hold():
    ctrl = GimbalPDController(debounce_frames=5)
    triggers = []
    for _ in range(7):
        res = ctrl.update(valid=True, cx=0.0, cy=0.0, label="peace")
        triggers.append(res.capture_triggered)
    assert triggers == [False, False, False, False, True, False, False]


def test_explicit_set_tracking_enabled_pauses_and_resumes():
    ctrl = GimbalPDController(ControllerConfig(kp_pan=10.0, max_step_deg=5.0))
    res = ctrl.update(valid=True, cx=0.5, cy=0.0, label="color")
    assert res.moved is True
    held_pan = res.pan_deg

    state = ctrl.set_tracking_enabled(False)
    assert state == TrackerState.PAUSED
    res_paused = ctrl.update(valid=True, cx=0.8, cy=0.4, label="color")
    assert res_paused.moved is False
    assert res_paused.state == TrackerState.PAUSED
    assert math.isclose(res_paused.pan_deg, held_pan)

    state = ctrl.set_tracking_enabled(True)
    assert state == TrackerState.TRACKING
    res_resumed = ctrl.update(valid=True, cx=-0.5, cy=0.0, label="color")
    assert res_resumed.moved is True
    assert res_resumed.state == TrackerState.TRACKING
