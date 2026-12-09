"""Pure-Python PD gimbal tracker and gesture debounce state machine.

Kept free of rclpy imports so host unit tests can verify control math,
deadzone behavior, step clamping, and gesture debouncing without ROS 2.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple


class TrackerState(str, Enum):
    TRACKING = "TRACKING"
    PAUSED = "PAUSED"


@dataclass
class ControllerConfig:
    kp_pan: float = 12.0
    kp_tilt: float = 10.0
    kd_pan: float = 1.5
    kd_tilt: float = 1.2
    deadzone: float = 0.05
    max_step_deg: float = 5.0
    pan_min_deg: float = -75.0
    pan_max_deg: float = 75.0
    tilt_min_deg: float = -30.0
    tilt_max_deg: float = 45.0
    pan_sign: float = -1.0
    tilt_sign: float = -1.0


@dataclass
class StepResult:
    pan_deg: float
    tilt_deg: float
    moved: bool
    state: TrackerState
    center_requested: bool = False
    capture_triggered: bool = False


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


class GestureStateMachine:
    """Debounces discrete gesture labels before triggering state changes."""

    def __init__(self, debounce_frames: int = 5) -> None:
        if debounce_frames < 1:
            raise ValueError("debounce_frames must be >= 1")
        self.debounce_frames = debounce_frames
        self.state = TrackerState.TRACKING
        self._pending_label: Optional[str] = None
        self._streak = 0
        self._peace_latched = False

    def set_state(self, state: TrackerState) -> TrackerState:
        """Force tracker state transition and clear any pending gesture streak."""
        self.state = state
        self._pending_label = None
        self._streak = 0
        self._peace_latched = False
        return self.state

    def observe(self, valid: bool, label: str) -> Tuple[TrackerState, bool, bool]:
        """Return (state, center_requested, capture_triggered)."""
        if not valid or label not in ("thumb_up", "palm", "peace"):
            self._pending_label = None
            self._streak = 0
            self._peace_latched = False
            return self.state, False, False

        if label == self._pending_label:
            self._streak += 1
        else:
            self._pending_label = label
            self._streak = 1
            if label != "peace":
                self._peace_latched = False

        if self._streak < self.debounce_frames:
            return self.state, False, False

        if label == "palm":
            center = self.state != TrackerState.PAUSED
            self.state = TrackerState.PAUSED
            return self.state, center, False

        if label == "thumb_up":
            self.state = TrackerState.TRACKING
            return self.state, False, False

        if label == "peace":
            if not self._peace_latched:
                self._peace_latched = True
                return self.state, False, True
            return self.state, False, False

        return self.state, False, False


class GimbalPDController:
    """Incremental PD visual servo controller with deadzone & step clamping."""

    def __init__(
        self,
        config: Optional[ControllerConfig] = None,
        debounce_frames: int = 5,
    ) -> None:
        self.cfg = config or ControllerConfig()
        self.fsm = GestureStateMachine(debounce_frames=debounce_frames)
        self.pan_deg = 0.0
        self.tilt_deg = 0.0
        self._prev_cx: Optional[float] = None
        self._prev_cy: Optional[float] = None

    def center(self) -> Tuple[float, float]:
        self.pan_deg = 0.0
        self.tilt_deg = 0.0
        self._prev_cx = None
        self._prev_cy = None
        return self.pan_deg, self.tilt_deg

    def set_tracking_enabled(self, enabled: bool) -> TrackerState:
        """Explicitly enable or pause closed-loop visual tracking."""
        target = TrackerState.TRACKING if enabled else TrackerState.PAUSED
        self.fsm.set_state(target)
        self._prev_cx = None
        self._prev_cy = None
        return target

    def update(
        self,
        valid: bool,
        cx: float,
        cy: float,
        label: str = "",
        dt: float = 0.05,
    ) -> StepResult:
        state, center_req, capture_trig = self.fsm.observe(valid, label)

        if center_req:
            self.center()
            return StepResult(
                pan_deg=self.pan_deg,
                tilt_deg=self.tilt_deg,
                moved=True,
                state=state,
                center_requested=True,
                capture_triggered=capture_trig,
            )

        if state == TrackerState.PAUSED or not valid:
            self._prev_cx = None
            self._prev_cy = None
            return StepResult(
                pan_deg=self.pan_deg,
                tilt_deg=self.tilt_deg,
                moved=False,
                state=state,
                center_requested=False,
                capture_triggered=capture_trig,
            )

        dt_safe = max(dt, 1e-3)
        err_x = 0.0 if abs(cx) <= self.cfg.deadzone else cx
        err_y = 0.0 if abs(cy) <= self.cfg.deadzone else cy

        if err_x == 0.0 and err_y == 0.0:
            self._prev_cx = cx
            self._prev_cy = cy
            return StepResult(
                pan_deg=self.pan_deg,
                tilt_deg=self.tilt_deg,
                moved=False,
                state=state,
                center_requested=False,
                capture_triggered=capture_trig,
            )

        d_cx = 0.0 if self._prev_cx is None else (cx - self._prev_cx) / dt_safe
        d_cy = 0.0 if self._prev_cy is None else (cy - self._prev_cy) / dt_safe
        self._prev_cx = cx
        self._prev_cy = cy

        raw_dpan = self.cfg.pan_sign * (self.cfg.kp_pan * err_x + self.cfg.kd_pan * d_cx)
        raw_dtilt = self.cfg.tilt_sign * (self.cfg.kp_tilt * err_y + self.cfg.kd_tilt * d_cy)

        step_pan = _clamp(raw_dpan, -self.cfg.max_step_deg, self.cfg.max_step_deg)
        step_tilt = _clamp(raw_dtilt, -self.cfg.max_step_deg, self.cfg.max_step_deg)

        new_pan = _clamp(self.pan_deg + step_pan, self.cfg.pan_min_deg, self.cfg.pan_max_deg)
        new_tilt = _clamp(self.tilt_deg + step_tilt, self.cfg.tilt_min_deg, self.cfg.tilt_max_deg)

        moved = (new_pan != self.pan_deg) or (new_tilt != self.tilt_deg)
        self.pan_deg = new_pan
        self.tilt_deg = new_tilt

        return StepResult(
            pan_deg=self.pan_deg,
            tilt_deg=self.tilt_deg,
            moved=moved,
            state=state,
            center_requested=False,
            capture_triggered=capture_trig,
        )
