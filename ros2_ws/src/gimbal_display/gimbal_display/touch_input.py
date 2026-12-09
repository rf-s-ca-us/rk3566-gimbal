"""Non-blocking Linux evdev touchscreen reader for Goodix GT911."""

import fcntl
import os
import select
import struct
import threading
import time
from typing import Callable, List, Optional, Tuple

INPUT_EVENT_STRUCT = struct.Struct("<qqHHi")  # 24 bytes on ARM64 Linux
ABSINFO_STRUCT = struct.Struct("<6i")

EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03

SYN_REPORT = 0x00
BTN_TOUCH = 0x14A
ABS_X = 0x00
ABS_Y = 0x01
ABS_MT_SLOT = 0x2F
ABS_MT_POSITION_X = 0x35
ABS_MT_POSITION_Y = 0x36
ABS_MT_TRACKING_ID = 0x39

_TOUCH_NAME_KEYWORDS = ("goodix", "gt911", "gt9xx", "touchscreen", "edt-ft5")


def _eviocgabs(axis: int) -> int:
    # Linux _IOR('E', 0x40 + axis, struct input_absinfo)
    return (2 << 30) | (ABSINFO_STRUCT.size << 16) | (ord("E") << 8) | (0x40 + axis)


def find_touch_device(
    sysfs_root: str = "/sys/class/input",
    dev_root: str = "/dev/input",
) -> Optional[str]:
    """Scan sysfs input event devices and return the first matching touchscreen path."""
    if not os.path.isdir(sysfs_root):
        return None

    candidates = sorted(
        entry for entry in os.listdir(sysfs_root) if entry.startswith("event")
    )
    for event_name in candidates:
        name = ""
        for rel in ("device/name", "name"):
            path = os.path.join(sysfs_root, event_name, rel)
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    name = fh.read().strip().lower()
                break
        if any(kw in name for kw in _TOUCH_NAME_KEYWORDS):
            dev_path = os.path.join(dev_root, event_name)
            if os.path.exists(dev_path):
                return dev_path
    return None


def _clamp_norm(val: int, lo: int, hi: int, target_size: int) -> int:
    span = max(1, hi - lo)
    norm = max(0.0, min(1.0, (val - lo) / span))
    return int(round(norm * max(1, target_size - 1)))


class TouchEventParser:
    """Parses 24-byte evdev events into debounced screen tap (x, y) coordinates."""

    def __init__(
        self,
        width: int = 1024,
        height: int = 600,
        min_x: int = 0,
        max_x: int = 1023,
        min_y: int = 0,
        max_y: int = 599,
        debounce_sec: float = 0.25,
    ) -> None:
        self.width = width
        self.height = height
        self.min_x = min_x
        self.max_x = max_x
        self.min_y = min_y
        self.max_y = max_y
        self.debounce_sec = debounce_sec

        self._slot = 0
        self._slots: dict[int, list[Optional[int]]] = {0: [None, None]}
        self._mt_saw_release = False
        self._st_x: Optional[int] = None
        self._st_y: Optional[int] = None
        self._st_down = False
        self._st_saw_release = False
        self._last_tap_ts = -1e9

    def _cur_slot_xy(self) -> list[Optional[int]]:
        if self._slot not in self._slots:
            self._slots[self._slot] = [None, None]
        return self._slots[self._slot]

    def feed(self, data: bytes, now: Optional[float] = None) -> List[Tuple[int, int]]:
        """Feed raw bytes (multiple of 24 bytes) and return emitted tap coordinates."""
        taps: List[Tuple[int, int]] = []
        ts = time.monotonic() if now is None else now
        limit = len(data) - (len(data) % INPUT_EVENT_STRUCT.size)

        for offset in range(0, limit, INPUT_EVENT_STRUCT.size):
            _, _, ev_type, code, value = INPUT_EVENT_STRUCT.unpack_from(data, offset)
            if ev_type == EV_ABS:
                if code == ABS_MT_SLOT:
                    self._slot = value
                elif code == ABS_MT_POSITION_X:
                    self._cur_slot_xy()[0] = value
                elif code == ABS_MT_POSITION_Y:
                    self._cur_slot_xy()[1] = value
                elif code == ABS_MT_TRACKING_ID:
                    if value == -1 and self._slot == 0:
                        self._mt_saw_release = True
                elif code == ABS_X:
                    self._st_x = value
                elif code == ABS_Y:
                    self._st_y = value
            elif ev_type == EV_KEY and code == BTN_TOUCH:
                if value == 0 and self._st_down:
                    self._st_saw_release = True
                self._st_down = value != 0
            elif ev_type == EV_SYN and code == SYN_REPORT:
                tap = self._flush_sync(ts)
                if tap is not None:
                    taps.append(tap)
        return taps

    def _flush_sync(self, ts: float) -> Optional[Tuple[int, int]]:
        mt_released = self._mt_saw_release
        st_released = self._st_saw_release
        self._mt_saw_release = False
        self._st_saw_release = False
        if not (mt_released or st_released):
            return None

        slot0 = self._slots.get(0, [None, None])
        if mt_released:
            raw_x = slot0[0] if slot0[0] is not None else self._st_x
            raw_y = slot0[1] if slot0[1] is not None else self._st_y
        else:
            raw_x = self._st_x if self._st_x is not None else slot0[0]
            raw_y = self._st_y if self._st_y is not None else slot0[1]
        if raw_x is None or raw_y is None:
            return None

        if ts - self._last_tap_ts < self.debounce_sec:
            return None

        self._last_tap_ts = ts
        px = _clamp_norm(raw_x, self.min_x, self.max_x, self.width)
        py = _clamp_norm(raw_y, self.min_y, self.max_y, self.height)
        return px, py


def _probe_axis_bounds(fd: int, width: int, height: int) -> Tuple[int, int, int, int]:
    bounds = [0, max(1, width - 1), 0, max(1, height - 1)]
    for idx, axes in ((0, (ABS_MT_POSITION_X, ABS_X)), (2, (ABS_MT_POSITION_Y, ABS_Y))):
        for axis in axes:
            try:
                buf = bytearray(ABSINFO_STRUCT.size)
                fcntl.ioctl(fd, _eviocgabs(axis), buf, True)
                _, lo, hi, _, _, _ = ABSINFO_STRUCT.unpack(buf)
                if hi > lo:
                    bounds[idx] = lo
                    bounds[idx + 1] = hi
                    break
            except OSError:
                continue
    return bounds[0], bounds[1], bounds[2], bounds[3]


class TouchInputReader:
    """Background daemon thread reading touch taps from an evdev device."""

    def __init__(
        self,
        device_path: Optional[str],
        on_tap: Callable[[int, int], None],
        width: int = 1024,
        height: int = 600,
        debounce_sec: float = 0.25,
        logger=None,
    ) -> None:
        self.device_path = (
            find_touch_device() if not device_path or device_path == "auto" else device_path
        )
        self._on_tap = on_tap
        self._logger = logger
        self._fd = -1
        self._stop_evt = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.available = False
        self._parser: Optional[TouchEventParser] = None

        if not self.device_path:
            if self._logger is not None:
                self._logger.info("No touchscreen evdev device detected; touch disabled")
            return

        try:
            self._fd = os.open(self.device_path, os.O_RDONLY | os.O_NONBLOCK)
            min_x, max_x, min_y, max_y = _probe_axis_bounds(self._fd, width, height)
            self._parser = TouchEventParser(
                width=width,
                height=height,
                min_x=min_x,
                max_x=max_x,
                min_y=min_y,
                max_y=max_y,
                debounce_sec=debounce_sec,
            )
            self.available = True
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
            if self._logger is not None:
                self._logger.info(
                    f"Touch input active on {self.device_path} "
                    f"(x=[{min_x},{max_x}], y=[{min_y},{max_y}])"
                )
        except OSError as exc:
            if self._logger is not None:
                self._logger.warn(f"Touch device {self.device_path} unavailable ({exc})")
            self.stop()

    def _run(self) -> None:
        while not self._stop_evt.is_set():
            try:
                ready, _, _ = select.select([self._fd], [], [], 0.1)
                if not ready:
                    continue
                chunk = os.read(self._fd, INPUT_EVENT_STRUCT.size * 32)
                if not chunk:
                    continue
                for tap_x, tap_y in self._parser.feed(chunk):
                    self._on_tap(tap_x, tap_y)
            except OSError:
                break

    def stop(self) -> None:
        """Stop the reader thread and close the evdev descriptor."""
        self._stop_evt.set()
        if self._thread is not None:
            self._thread.join(timeout=0.5)
            self._thread = None
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1
        self.available = False
