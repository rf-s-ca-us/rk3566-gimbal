"""Userspace ioctl client matching kernel/gimbal_pwm/uapi/gimbal.h."""

import fcntl
import os
import struct
from typing import Callable, Optional, Tuple

# Mirror kernel/gimbal_pwm/uapi/gimbal.h (Linux generic _IOC bit layout).
GIMBAL_PAN_MIN_DEG = -75.0
GIMBAL_PAN_MAX_DEG = 75.0
GIMBAL_TILT_MIN_DEG = -30.0
GIMBAL_TILT_MAX_DEG = 45.0

_IOC_NRBITS = 8
_IOC_TYPEBITS = 8
_IOC_SIZEBITS = 14
_IOC_NRSHIFT = 0
_IOC_TYPESHIFT = _IOC_NRSHIFT + _IOC_NRBITS
_IOC_SIZESHIFT = _IOC_TYPESHIFT + _IOC_TYPEBITS
_IOC_DIRSHIFT = _IOC_SIZESHIFT + _IOC_SIZEBITS
_IOC_NONE = 0
_IOC_WRITE = 1
_IOC_READ = 2


def _ioc(direction: int, magic: str, nr: int, size: int) -> int:
    return (
        (direction << _IOC_DIRSHIFT)
        | (ord(magic) << _IOC_TYPESHIFT)
        | (nr << _IOC_NRSHIFT)
        | (size << _IOC_SIZESHIFT)
    )


ANGLE_STRUCT = struct.Struct("<ii")
GIMBAL_IOC_SET_ANGLE = _ioc(_IOC_WRITE, "G", 1, ANGLE_STRUCT.size)
GIMBAL_IOC_GET_ANGLE = _ioc(_IOC_READ, "G", 2, ANGLE_STRUCT.size)
GIMBAL_IOC_CENTER = _ioc(_IOC_NONE, "G", 3, 0)


def clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def deg_to_mdeg(pan_deg: float, tilt_deg: float) -> Tuple[int, int]:
    pan_clamped = clamp(pan_deg, GIMBAL_PAN_MIN_DEG, GIMBAL_PAN_MAX_DEG)
    tilt_clamped = clamp(tilt_deg, GIMBAL_TILT_MIN_DEG, GIMBAL_TILT_MAX_DEG)
    return int(round(pan_clamped * 1000.0)), int(round(tilt_clamped * 1000.0))


class GimbalIoctlClient:
    """Thin wrapper around /dev/gimbal ioctl interface."""

    def __init__(
        self,
        device_path: str = "/dev/gimbal",
        ioctl_fn: Optional[Callable] = None,
        fd: Optional[int] = None,
    ) -> None:
        self.device_path = device_path
        self._ioctl = ioctl_fn or fcntl.ioctl
        self._owns_fd = fd is None
        self._fd = fd if fd is not None else os.open(device_path, os.O_RDWR)

    def close(self) -> None:
        if self._owns_fd and self._fd >= 0:
            os.close(self._fd)
            self._fd = -1

    def set_angle_deg(self, pan_deg: float, tilt_deg: float) -> Tuple[int, int]:
        pan_mdeg, tilt_mdeg = deg_to_mdeg(pan_deg, tilt_deg)
        buf = bytearray(ANGLE_STRUCT.pack(pan_mdeg, tilt_mdeg))
        self._ioctl(self._fd, GIMBAL_IOC_SET_ANGLE, buf, False)
        return pan_mdeg, tilt_mdeg

    def get_angle_deg(self) -> Tuple[float, float]:
        buf = bytearray(ANGLE_STRUCT.size)
        self._ioctl(self._fd, GIMBAL_IOC_GET_ANGLE, buf, True)
        pan_mdeg, tilt_mdeg = ANGLE_STRUCT.unpack(buf)
        return pan_mdeg / 1000.0, tilt_mdeg / 1000.0

    def center(self) -> None:
        self._ioctl(self._fd, GIMBAL_IOC_CENTER)
