"""Zero-dependency Linux framebuffer (/dev/fb0) mmap renderer."""

import fcntl
import mmap
import os
import struct
from typing import Callable, Optional, Tuple

import numpy as np

try:
    import cv2 as _cv2
except ImportError:  # pragma: no cover - optional fallback for pure-numpy envs
    _cv2 = None

FBIOGET_VSCREENINFO = 0x4600
FBIOPUT_VSCREENINFO = 0x4601
FBIOGET_FSCREENINFO = 0x4602
FBIOBLANK = 0x4611

FB_ACTIVATE_FORCE = 128
FB_BLANK_UNBLANK = 0
_VAR_ACTIVATE_OFFSET = 84
_UINT32_STRUCT = struct.Struct("<I")

_VAR_HEADER_STRUCT = struct.Struct("<8I")
_BITFIELD_STRUCT = struct.Struct("<3I")
_FIX_HEADER_STRUCT = struct.Struct("<16sQIIIIHHH2xI")


def parse_var_screeninfo(buf: bytes) -> Tuple[int, int, int, int]:
    """Return (xres, yres, bits_per_pixel, red_offset) from fb_var_screeninfo."""
    xres, yres, _, _, _, _, bpp, _ = _VAR_HEADER_STRUCT.unpack_from(buf, 0)
    red_offset, _, _ = _BITFIELD_STRUCT.unpack_from(buf, _VAR_HEADER_STRUCT.size)
    return int(xres), int(yres), int(bpp), int(red_offset)


def parse_fix_screeninfo(buf: bytes) -> Tuple[int, int]:
    """Return (smem_len, line_length) from fb_fix_screeninfo."""
    unpacked = _FIX_HEADER_STRUCT.unpack_from(buf, 0)
    smem_len = unpacked[2]
    line_length = unpacked[9]
    return int(smem_len), int(line_length)


def bgr_to_fb_bytes(
    bgr: np.ndarray,
    bpp: int,
    red_offset: int = 16,
    scratch: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Convert an HxWx3 uint8 BGR image into an Hx(W*bytes_per_pixel) uint8 buffer."""
    if bgr.ndim != 3 or bgr.shape[2] != 3:
        raise ValueError(f"Expected HxWx3 BGR image, got shape {bgr.shape}")

    h, w, _ = bgr.shape
    if bpp == 32:
        if scratch is not None and scratch.shape == (h, w, 4) and scratch.dtype == np.uint8:
            out = scratch
        else:
            out = np.empty((h, w, 4), dtype=np.uint8)
        if _cv2 is not None:
            code = _cv2.COLOR_BGR2BGRA if red_offset == 16 else _cv2.COLOR_BGR2RGBA
            _cv2.cvtColor(bgr, code, dst=out)
        else:
            if red_offset == 16:
                out[:, :, :3] = bgr
            else:
                out[:, :, 0] = bgr[:, :, 2]
                out[:, :, 1] = bgr[:, :, 1]
                out[:, :, 2] = bgr[:, :, 0]
            out[:, :, 3] = 255
        return out.reshape(h, w * 4)

    if bpp == 24:
        buf = bgr if red_offset == 16 else bgr[:, :, ::-1]
        return np.ascontiguousarray(buf).reshape(h, w * 3)

    if bpp == 16:
        b = bgr[:, :, 0].astype(np.uint16) >> 3
        g = bgr[:, :, 1].astype(np.uint16) >> 2
        r = bgr[:, :, 2].astype(np.uint16) >> 3
        rgb565 = ((r << 11) | (g << 5) | b).astype("<u2")
        return np.ascontiguousarray(rgb565).view(np.uint8).reshape(h, w * 2)

    raise ValueError(f"Unsupported framebuffer bpp: {bpp}")


class FramebufferRenderer:
    """Writes BGR frames directly to /dev/fb0 via mmap, degrading if missing."""

    def __init__(
        self,
        device_path: str = "/dev/fb0",
        ioctl_fn: Optional[Callable] = None,
        logger=None,
    ) -> None:
        self.device_path = device_path
        self._ioctl = ioctl_fn or fcntl.ioctl
        self._logger = logger
        self._fd: int = -1
        self._mm: Optional[mmap.mmap] = None
        self.available = False
        self.width = 0
        self.height = 0
        self.bpp = 32
        self.red_offset = 16
        self.line_length = 0
        self.frames_written = 0
        self._scratch32: Optional[np.ndarray] = None

        self._open()

    def _warn(self, msg: str) -> None:
        if self._logger is not None:
            self._logger.warn(msg)

    def _activate_display(self, vbuf: bytearray) -> None:
        """Ask DRM fbdev helper to take over scanout from the boot logo."""
        try:
            activate = _UINT32_STRUCT.unpack_from(vbuf, _VAR_ACTIVATE_OFFSET)[0]
            _UINT32_STRUCT.pack_into(
                vbuf, _VAR_ACTIVATE_OFFSET, activate | FB_ACTIVATE_FORCE
            )
            self._ioctl(self._fd, FBIOPUT_VSCREENINFO, vbuf, True)
            self._ioctl(self._fd, FBIOBLANK, FB_BLANK_UNBLANK)
        except OSError as exc:
            self._warn(f"Framebuffer {self.device_path} activation ioctl failed ({exc})")

    def _open(self) -> None:
        if not self.device_path:
            self._warn("Framebuffer path is empty; display output disabled")
            return
        try:
            self._fd = os.open(self.device_path, os.O_RDWR)
            vbuf = bytearray(256)
            self._ioctl(self._fd, FBIOGET_VSCREENINFO, vbuf, True)
            self._activate_display(vbuf)

            fbuf = bytearray(128)
            self._ioctl(self._fd, FBIOGET_VSCREENINFO, vbuf, True)
            self._ioctl(self._fd, FBIOGET_FSCREENINFO, fbuf, True)

            self.width, self.height, self.bpp, self.red_offset = parse_var_screeninfo(vbuf)
            smem_len, self.line_length = parse_fix_screeninfo(fbuf)
            if self.width <= 0 or self.height <= 0 or self.line_length <= 0:
                raise OSError(
                    f"Invalid fb geometry: {self.width}x{self.height} stride={self.line_length}"
                )

            map_size = max(smem_len, self.height * self.line_length)
            self._mm = mmap.mmap(
                self._fd, map_size, mmap.MAP_SHARED, mmap.PROT_WRITE | mmap.PROT_READ
            )
            if self.bpp == 32:
                self._scratch32 = np.empty((self.height, self.width, 4), dtype=np.uint8)
            self.available = True
        except (OSError, ValueError) as exc:
            self._warn(f"Framebuffer {self.device_path} unavailable ({exc}); HUD degraded to headless")
            self.close()

    def blit(self, canvas_bgr: np.ndarray) -> bool:
        """Blit a BGR image onto the framebuffer; returns False if unavailable."""
        if not self.available or self._mm is None:
            return False

        frame = canvas_bgr
        if frame.shape[1] != self.width or frame.shape[0] != self.height:
            if _cv2 is None:
                import cv2 as _local_cv2

                frame = _local_cv2.resize(
                    frame, (self.width, self.height), interpolation=_local_cv2.INTER_LINEAR
                )
            else:
                frame = _cv2.resize(
                    frame, (self.width, self.height), interpolation=_cv2.INTER_LINEAR
                )

        encoded = bgr_to_fb_bytes(
            frame, self.bpp, self.red_offset, scratch=self._scratch32
        )
        row_bytes = min(encoded.shape[1], self.line_length)
        view = np.frombuffer(
            self._mm, dtype=np.uint8, count=self.height * self.line_length
        ).reshape(self.height, self.line_length)
        view[:, :row_bytes] = encoded[:, :row_bytes]
        del view
        self.frames_written += 1
        return True

    def close(self) -> None:
        """Release mmap and file descriptor."""
        self.available = False
        if self._mm is not None:
            self._mm.close()
            self._mm = None
        if self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    def __enter__(self) -> "FramebufferRenderer":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()
