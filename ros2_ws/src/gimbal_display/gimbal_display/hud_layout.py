"""1024x600 OpenCV HUD composition and touch button hit-testing."""

from dataclasses import dataclass, field
from enum import Enum
import time
from typing import List, Optional, Tuple

import cv2
import numpy as np

SCREEN_W = 1024
SCREEN_H = 600
SIDEBAR_X = 740

# Centered 4:3 viewport inside the 740x600 left region to keep 640x480 undistorted.
VIEWPORT_X = 10
VIEWPORT_Y = 30
VIEWPORT_W = 720
VIEWPORT_H = 540

BTN_X = 752
BTN_W = 260
BTN_H = 76
BUTTON_SPECS: Tuple[Tuple[str, int], ...] = (
    ("track", 252),
    ("center", 338),
    ("view", 424),
    ("snapshot", 510),
)

# BGR palette matching the dark clay design.
_BG = (19, 20, 20)
_VIDEO_BG = (18, 15, 14)
_PANEL_BG = (26, 28, 29)
_PANEL_ALT = (31, 36, 38)
_BORDER = (45, 51, 54)
_INK = (245, 249, 250)
_INK_SOFT = (187, 202, 207)
_INK_FAINT = (144, 157, 163)
_CLAY = (111, 144, 226)
_BLUE = (216, 176, 134)
_GREEN = (131, 192, 166)
_AMBER = (110, 189, 224)
_RED = (134, 154, 232)


class ViewMode(str, Enum):
    LIVE = "LIVE"
    MASK = "MASK"
    PIP = "PIP"

    def next(self) -> "ViewMode":
        order = (ViewMode.LIVE, ViewMode.MASK, ViewMode.PIP)
        return order[(order.index(self) + 1) % len(order)]


@dataclass
class HudState:
    fps: float = 0.0
    render_ms: float = 0.0
    frame_width: int = 0
    frame_height: int = 0
    tracking_enabled: bool = True
    view_mode: ViewMode = ViewMode.LIVE
    target_valid: bool = False
    target_cx: float = 0.0
    target_cy: float = 0.0
    target_w: float = 0.0
    target_h: float = 0.0
    target_score: float = 0.0
    target_label: str = "color"
    pan_deg: float = 0.0
    tilt_deg: float = 0.0
    pan_min_deg: float = -75.0
    pan_max_deg: float = 75.0
    tilt_min_deg: float = -30.0
    tilt_max_deg: float = 45.0
    hsv_low: List[int] = field(default_factory=lambda: [5, 140, 120])
    hsv_high: List[int] = field(default_factory=lambda: [22, 255, 255])
    deadzone: float = 0.05
    touch_ready: bool = False
    toast_text: str = ""
    toast_until: float = 0.0
    pressed_button: Optional[str] = None
    pressed_until: float = 0.0


def hit_test(x: int, y: int) -> Optional[str]:
    """Return button id if (x, y) falls inside one of the 4 sidebar hotzones."""
    if not (BTN_X <= x < BTN_X + BTN_W):
        return None
    for btn_id, by in BUTTON_SPECS:
        if by <= y < by + BTN_H:
            return btn_id
    return None


def _compute_mask_bgr(
    frame_bgr: np.ndarray,
    hsv_low: List[int],
    hsv_high: List[int],
) -> np.ndarray:
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    low = np.array(hsv_low, dtype=np.uint8)
    high = np.array(hsv_high, dtype=np.uint8)
    mask = cv2.inRange(hsv, low, high)
    out = np.zeros_like(frame_bgr)
    out[:, :, 0] = (mask >> 3)
    out[:, :, 1] = (mask * 3) // 4
    out[:, :, 2] = mask
    return out


def _draw_pill(
    canvas: np.ndarray,
    x: int,
    y: int,
    text: str,
    fg: Tuple[int, int, int],
    bg: Tuple[int, int, int] = _PANEL_BG,
    border: Tuple[int, int, int] = _BORDER,
) -> int:
    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 1)
    w = tw + 18
    h = th + 14
    cv2.rectangle(canvas, (x, y), (x + w, y + h), bg, -1)
    cv2.rectangle(canvas, (x, y), (x + w, y + h), border, 1)
    cv2.putText(
        canvas, text, (x + 9, y + h - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.48, fg, 1, cv2.LINE_AA
    )
    return x + w + 8


def _draw_axis_bar(
    canvas: np.ndarray,
    label: str,
    val: float,
    lo: float,
    hi: float,
    y: int,
    color: Tuple[int, int, int],
) -> None:
    cv2.putText(
        canvas,
        f"{label:<4} {val:+5.1f}d",
        (766, y + 10),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.44,
        _INK_SOFT,
        1,
        cv2.LINE_AA,
    )
    bx, bw, bh = 868, 130, 10
    cv2.rectangle(canvas, (bx, y), (bx + bw, y + bh), _BG, -1)
    cv2.rectangle(canvas, (bx, y), (bx + bw, y + bh), _BORDER, 1)
    span = max(1e-3, hi - lo)
    zero_x = bx + int(round(((0.0 - lo) / span) * bw))
    cur_x = bx + int(round((max(lo, min(hi, val)) - lo) / span * bw))
    x0, x1 = min(zero_x, cur_x), max(zero_x, cur_x)
    if x1 == x0:
        x1 = min(bx + bw, x0 + 2)
    cv2.rectangle(canvas, (x0, y + 1), (x1, y + bh - 1), color, -1)


def _draw_button(
    canvas: np.ndarray,
    btn_id: str,
    y: int,
    title: str,
    subtitle: str,
    accent: Tuple[int, int, int],
    fill: Tuple[int, int, int],
    pressed: bool,
) -> None:
    border_col = _INK if pressed else accent
    thickness = 3 if pressed else 2
    cv2.rectangle(canvas, (BTN_X, y), (BTN_X + BTN_W, y + BTN_H), fill, -1)
    cv2.rectangle(canvas, (BTN_X, y), (BTN_X + BTN_W, y + BTN_H), border_col, thickness)
    cv2.putText(
        canvas,
        title,
        (BTN_X + 16, y + 34),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.64,
        _INK,
        2,
        cv2.LINE_AA,
    )
    cv2.putText(
        canvas,
        subtitle,
        (BTN_X + 16, y + 58),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.41,
        accent,
        1,
        cv2.LINE_AA,
    )


def _render_video_region(
    canvas: np.ndarray,
    frame_bgr: Optional[np.ndarray],
    state: HudState,
) -> None:
    vx, vy, vw, vh = VIEWPORT_X, VIEWPORT_Y, VIEWPORT_W, VIEWPORT_H
    cv2.rectangle(canvas, (0, 0), (SIDEBAR_X, SCREEN_H), _VIDEO_BG, -1)

    if frame_bgr is None or frame_bgr.size == 0:
        cv2.rectangle(canvas, (vx, vy), (vx + vw, vy + vh), _PANEL_BG, -1)
        cv2.rectangle(canvas, (vx, vy), (vx + vw, vy + vh), _BORDER, 1)
        cv2.putText(
            canvas,
            "WAITING FOR CAMERA...",
            (vx + 205, vy + vh // 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.78,
            _INK_FAINT,
            2,
            cv2.LINE_AA,
        )
    else:
        if state.view_mode == ViewMode.MASK:
            display_src = _compute_mask_bgr(frame_bgr, state.hsv_low, state.hsv_high)
        else:
            display_src = frame_bgr
        resized = cv2.resize(display_src, (vw, vh), interpolation=cv2.INTER_LINEAR)
        canvas[vy : vy + vh, vx : vx + vw] = resized

        if state.view_mode == ViewMode.PIP:
            pip_w, pip_h = 192, 144
            pip_x, pip_y = vx + 12, vy + vh - pip_h - 12
            mask_bgr = _compute_mask_bgr(frame_bgr, state.hsv_low, state.hsv_high)
            pip_img = cv2.resize(mask_bgr, (pip_w, pip_h), interpolation=cv2.INTER_NEAREST)
            canvas[pip_y : pip_y + pip_h, pip_x : pip_x + pip_w] = pip_img
            cv2.rectangle(
                canvas, (pip_x, pip_y), (pip_x + pip_w, pip_y + pip_h), _CLAY, 2
            )

    cv2.rectangle(canvas, (vx, vy), (vx + vw, vy + vh), _BORDER, 1)
    cx_mid, cy_mid = vx + vw // 2, vy + vh // 2
    cv2.line(canvas, (cx_mid, vy + 14), (cx_mid, vy + vh - 14), _BORDER, 1)
    cv2.line(canvas, (vx + 14, cy_mid), (vx + vw - 14, cy_mid), _BORDER, 1)
    dz_r = max(8, int(round(state.deadzone * min(vw, vh) * 0.5)))
    cv2.circle(canvas, (cx_mid, cy_mid), dz_r, _BLUE, 1, cv2.LINE_AA)

    if state.target_valid:
        tx = vx + int(round((state.target_cx + 1.0) * 0.5 * vw))
        ty = vy + int(round((state.target_cy + 1.0) * 0.5 * vh))
        bw_px = max(12, int(round(state.target_w * vw)))
        bh_px = max(12, int(round(state.target_h * vh)))
        x0 = max(vx, tx - bw_px // 2)
        y0 = max(vy, ty - bh_px // 2)
        x1 = min(vx + vw - 1, tx + bw_px // 2)
        y1 = min(vy + vh - 1, ty + bh_px // 2)
        cv2.rectangle(canvas, (x0, y0), (x1, y1), _GREEN, 2)
        cv2.line(canvas, (cx_mid, cy_mid), (tx, ty), _CLAY, 2, cv2.LINE_AA)
        cv2.circle(canvas, (tx, ty), 5, _CLAY, -1, cv2.LINE_AA)
        cv2.putText(
            canvas,
            f"{state.target_label} {state.target_score:.2f} ({state.target_cx:+.2f},{state.target_cy:+.2f})",
            (x0, max(vy + 18, y0 - 6)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.46,
            _GREEN,
            1,
            cv2.LINE_AA,
        )

    px = _draw_pill(canvas, vx + 12, vy + 12, f"{state.fps:4.1f} FPS", _GREEN)
    res_txt = (
        f"{state.frame_width}x{state.frame_height}"
        if state.frame_width > 0
        else "NO CAM"
    )
    px = _draw_pill(canvas, px, vy + 12, res_txt, _INK_SOFT)
    status_txt = "PAUSED" if not state.tracking_enabled else ("LOCKED" if state.target_valid else "SEARCH")
    status_col = _AMBER if not state.tracking_enabled else (_GREEN if state.target_valid else _INK_FAINT)
    _draw_pill(canvas, px, vy + 12, status_txt, status_col)


def render_hud(
    frame_bgr: Optional[np.ndarray],
    state: HudState,
    now: Optional[float] = None,
) -> np.ndarray:
    """Render a complete 1024x600 BGR HUD frame with telemetry and touch buttons."""
    cur_ts = time.monotonic() if now is None else now
    canvas = np.empty((SCREEN_H, SCREEN_W, 3), dtype=np.uint8)
    cv2.rectangle(canvas, (SIDEBAR_X, 0), (SCREEN_W, SCREEN_H), _BG, -1)
    _render_video_region(canvas, frame_bgr, state)

    cv2.line(canvas, (SIDEBAR_X, 0), (SIDEBAR_X, SCREEN_H), _BORDER, 2)
    cv2.rectangle(canvas, (752, 14), (1012, 238), _PANEL_BG, -1)
    cv2.rectangle(canvas, (752, 14), (1012, 238), _BORDER, 1)

    cv2.putText(
        canvas, "TELEMETRY", (766, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.54, _CLAY, 2, cv2.LINE_AA
    )
    mode_txt = "TRACKING" if state.tracking_enabled else "PAUSED"
    mode_col = _GREEN if state.tracking_enabled else _AMBER
    cv2.rectangle(canvas, (908, 20), (1000, 44), _PANEL_ALT, -1)
    cv2.rectangle(canvas, (908, 20), (1000, 44), mode_col, 1)
    cv2.putText(
        canvas, mode_txt, (916, 37), cv2.FONT_HERSHEY_SIMPLEX, 0.44, mode_col, 1, cv2.LINE_AA
    )

    cv2.putText(
        canvas,
        f"FPS {state.fps:4.1f}  |  HUD {state.render_ms:4.1f} ms",
        (766, 68),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.48,
        _INK,
        1,
        cv2.LINE_AA,
    )
    tgt_str = (
        f"cx={state.target_cx:+.2f} cy={state.target_cy:+.2f} s={state.target_score:.2f}"
        if state.target_valid
        else "TARGET: NONE"
    )
    cv2.putText(
        canvas,
        tgt_str,
        (766, 98),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        _GREEN if state.target_valid else _INK_FAINT,
        1,
        cv2.LINE_AA,
    )

    _draw_axis_bar(canvas, "PAN", state.pan_deg, state.pan_min_deg, state.pan_max_deg, 124, _BLUE)
    _draw_axis_bar(canvas, "TILT", state.tilt_deg, state.tilt_min_deg, state.tilt_max_deg, 154, _CLAY)

    toast = (
        state.toast_text
        if state.toast_text and cur_ts <= state.toast_until
        else ("TOUCH READY" if state.touch_ready else "TOUCH: NO EVDEV")
    )
    toast_col = _AMBER if state.toast_text and cur_ts <= state.toast_until else _INK_FAINT
    cv2.rectangle(canvas, (766, 192), (998, 224), _BG, -1)
    cv2.rectangle(canvas, (766, 192), (998, 224), _BORDER, 1)
    cv2.putText(
        canvas,
        toast[:28],
        (774, 213),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.42,
        toast_col,
        1,
        cv2.LINE_AA,
    )

    pressed_id = state.pressed_button if cur_ts <= state.pressed_until else None
    button_meta = {
        "track": (
            "TRACK: ON" if state.tracking_enabled else "TRACK: PAUSED",
            "toggle /gimbal/set_tracking",
            _GREEN if state.tracking_enabled else _AMBER,
            (26, 36, 27) if state.tracking_enabled else (21, 36, 42),
        ),
        "center": (
            "CENTER (0, 0)",
            "call /gimbal/center",
            _BLUE,
            (44, 34, 25),
        ),
        "view": (
            f"VIEW: {state.view_mode.value}",
            "cycle LIVE / MASK / PIP",
            _CLAY,
            (27, 32, 43),
        ),
        "snapshot": (
            "SNAPSHOT",
            "save raw + HUD PNG",
            _AMBER,
            _PANEL_ALT,
        ),
    }
    for btn_id, by in BUTTON_SPECS:
        title, sub, accent, fill = button_meta[btn_id]
        _draw_button(canvas, btn_id, by, title, sub, accent, fill, pressed_id == btn_id)

    return canvas
