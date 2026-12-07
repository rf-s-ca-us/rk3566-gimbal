"""Unit tests for lightweight ROS Image -> BGR8 decoding."""

from types import SimpleNamespace
import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")
from gimbal_detectors.image_codec import imgmsg_to_bgr8


def test_rgb8_converts_to_bgr8():
    rgb = np.zeros((2, 3, 3), dtype=np.uint8)
    rgb[0, 0] = [10, 20, 30]  # R=10, G=20, B=30
    msg = SimpleNamespace(height=2, width=3, step=9, encoding="rgb8", data=rgb.tobytes())
    bgr = imgmsg_to_bgr8(msg)
    assert bgr.shape == (2, 3, 3)
    assert tuple(bgr[0, 0]) == (30, 20, 10)


def test_bgr8_with_row_padding():
    row0 = bytes([1, 2, 3, 4, 5, 6, 99, 99])  # width=2 (6 bytes) + 2 pad bytes
    row1 = bytes([7, 8, 9, 10, 11, 12, 88, 88])
    msg = SimpleNamespace(height=2, width=2, step=8, encoding="bgr8", data=row0 + row1)
    bgr = imgmsg_to_bgr8(msg)
    assert bgr.shape == (2, 2, 3)
    assert tuple(bgr[1, 1]) == (10, 11, 12)


def test_unsupported_encoding_raises():
    msg = SimpleNamespace(height=2, width=2, step=4, encoding="bayer_rggb8", data=bytes(8))
    with pytest.raises(ValueError, match="Unsupported image encoding"):
        imgmsg_to_bgr8(msg)
