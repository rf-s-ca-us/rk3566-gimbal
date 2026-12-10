"""Host/container unit tests for gimbal_display (layout, touch, fbdev)."""

import os
import tempfile

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from gimbal_display.fb_renderer import (  # noqa: E402
    FramebufferRenderer,
    bgr_to_fb_bytes,
)
from gimbal_display.hud_layout import (  # noqa: E402
    BTN_H,
    BTN_W,
    BTN_X,
    BUTTON_SPECS,
    HudState,
    SCREEN_H,
    SCREEN_W,
    ViewMode,
    hit_test,
    render_hud,
)
from gimbal_display.touch_input import (  # noqa: E402
    ABS_MT_POSITION_X,
    ABS_MT_POSITION_Y,
    ABS_MT_TRACKING_ID,
    ABS_X,
    ABS_Y,
    BTN_TOUCH,
    EV_ABS,
    EV_KEY,
    EV_SYN,
    INPUT_EVENT_STRUCT,
    SYN_REPORT,
    TouchEventParser,
    find_touch_device,
)


def _ev(ev_type: int, code: int, value: int) -> bytes:
    return INPUT_EVENT_STRUCT.pack(0, 0, ev_type, code, value)


def test_hit_test_matches_all_four_buttons_and_rejects_margins():
    for expected_id, by in BUTTON_SPECS:
        assert hit_test(BTN_X + BTN_W // 2, by + BTN_H // 2) == expected_id
        assert hit_test(BTN_X - 1, by + 10) is None
        assert hit_test(BTN_X + BTN_W, by + 10) is None
    assert hit_test(300, 300) is None
    assert hit_test(800, 100) is None


def test_render_hud_outputs_1024x600_for_none_and_all_view_modes():
    state = HudState(fps=30.0, target_valid=True, target_cx=0.25, target_cy=-0.1, target_score=0.9)
    empty_canvas = render_hud(None, state, now=1.0)
    assert empty_canvas.shape == (SCREEN_H, SCREEN_W, 3)
    assert empty_canvas.dtype == np.uint8

    # Create a 480x640 BGR frame with an orange blob inside hsv_low=[5,140,120], hsv_high=[22,255,255]
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    frame[120:280, 220:380] = (20, 140, 255)  # orange in BGR

    renders = {}
    for mode in (ViewMode.LIVE, ViewMode.MASK, ViewMode.PIP):
        state.view_mode = mode
        canvas = render_hud(frame, state, now=1.0)
        assert canvas.shape == (SCREEN_H, SCREEN_W, 3)
        assert canvas.dtype == np.uint8
        renders[mode] = canvas

    assert not np.array_equal(renders[ViewMode.LIVE], renders[ViewMode.MASK])
    assert not np.array_equal(renders[ViewMode.LIVE], renders[ViewMode.PIP])


def test_touch_parser_handles_24_byte_mt_and_single_touch_with_debounce():
    parser = TouchEventParser(width=1024, height=600, max_x=1023, max_y=599, debounce_sec=0.25)

    mt_tap = (
        _ev(EV_ABS, ABS_MT_TRACKING_ID, 1)
        + _ev(EV_ABS, ABS_MT_POSITION_X, 880)
        + _ev(EV_ABS, ABS_MT_POSITION_Y, 290)
        + _ev(EV_SYN, SYN_REPORT, 0)
        + _ev(EV_ABS, ABS_MT_TRACKING_ID, -1)
        + _ev(EV_SYN, SYN_REPORT, 0)
    )
    taps = parser.feed(mt_tap, now=1.0)
    assert taps == [(880, 290)]
    assert hit_test(*taps[0]) == "track"

    # Second tap within 250 ms debounce window is ignored
    assert parser.feed(mt_tap, now=1.10) == []

    # Single-touch protocol after debounce window succeeds
    st_tap = (
        _ev(EV_KEY, BTN_TOUCH, 1)
        + _ev(EV_ABS, ABS_X, 880)
        + _ev(EV_ABS, ABS_Y, 540)
        + _ev(EV_SYN, SYN_REPORT, 0)
        + _ev(EV_KEY, BTN_TOUCH, 0)
        + _ev(EV_SYN, SYN_REPORT, 0)
    )
    taps2 = parser.feed(st_tap, now=1.40)
    assert taps2 == [(880, 540)]
    assert hit_test(*taps2[0]) == "snapshot"


def test_find_touch_device_matches_goodix_in_sysfs():
    with tempfile.TemporaryDirectory() as tmp:
        sysfs = os.path.join(tmp, "sys")
        dev = os.path.join(tmp, "dev")
        os.makedirs(os.path.join(sysfs, "event0", "device"))
        os.makedirs(os.path.join(sysfs, "event1", "device"))
        os.makedirs(dev)
        with open(os.path.join(sysfs, "event0", "device", "name"), "w") as fh:
            fh.write("adc-keys\n")
        with open(os.path.join(sysfs, "event1", "device", "name"), "w") as fh:
            fh.write("Goodix Capacitive TouchScreen\n")
        open(os.path.join(dev, "event0"), "w").close()
        open(os.path.join(dev, "event1"), "w").close()

        assert find_touch_device(sysfs_root=sysfs, dev_root=dev) == os.path.join(dev, "event1")


def test_bgr_to_fb_bytes_and_renderer_missing_and_mock_fb():
    bgr = np.array([[[10, 20, 30], [40, 50, 60]]], dtype=np.uint8)
    buf32 = bgr_to_fb_bytes(bgr, bpp=32, red_offset=16)
    assert buf32.shape == (1, 8)
    assert list(buf32[0]) == [10, 20, 30, 255, 40, 50, 60, 255]

    buf16 = bgr_to_fb_bytes(bgr, bpp=16)
    assert buf16.shape == (1, 4)

    missing = FramebufferRenderer("/nonexistent/fb99")
    assert missing.available is False
    assert missing.blit(np.zeros((600, 1024, 3), dtype=np.uint8)) is False

    # Verify FramebufferRenderer mmap write against a mock file + mocked ioctl
    with tempfile.NamedTemporaryFile() as nf:
        w, h, stride = 16, 8, 16 * 4
        nf.truncate(h * stride)
        nf.flush()

        import struct

        calls = []

        def fake_ioctl(_fd, req, arg, _mut=True):
            if req == 0x4600:
                struct.pack_into("<8I", arg, 0, w, h, w, h, 0, 0, 32, 0)
                struct.pack_into("<3I", arg, 32, 16, 8, 0)
                calls.append(("GET_VAR", None))
            elif req == 0x4601:
                act = struct.unpack_from("<I", arg, 84)[0]
                calls.append(("PUT_VAR", act))
            elif req == 0x4611:
                calls.append(("BLANK", arg))
            elif req == 0x4602:
                struct.pack_into("<16sQIIIIHHH2xI", arg, 0, b"mockfb", 0, h * stride, 0, 0, 0, 0, 0, 0, stride)
                calls.append(("GET_FIX", None))

        with FramebufferRenderer(nf.name, ioctl_fn=fake_ioctl) as fb:
            assert fb.available is True
            assert ("PUT_VAR", 128) in calls
            assert ("BLANK", 0) in calls
            img = np.full((h, w, 3), (12, 34, 56), dtype=np.uint8)
            assert fb.blit(img) is True
            assert fb.frames_written == 1
        nf.seek(0)
        written = nf.read(4)
        assert list(written) == [12, 34, 56, 255]
