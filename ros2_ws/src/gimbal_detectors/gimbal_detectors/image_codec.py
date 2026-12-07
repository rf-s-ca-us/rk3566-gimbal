"""Lightweight ROS 2 sensor_msgs/Image to BGR8 numpy decoder without cv_bridge."""

import cv2
import numpy as np


def imgmsg_to_bgr8(msg) -> np.ndarray:
    """Convert a ROS 2 sensor_msgs/Image-like object to a (H, W, 3) uint8 BGR array."""
    encoding = (msg.encoding or "").lower()
    height = int(msg.height)
    width = int(msg.width)
    step = int(msg.step)
    buf = np.frombuffer(msg.data, dtype=np.uint8)

    if height <= 0 or width <= 0:
        raise ValueError(f"Invalid image dimensions: {width}x{height}")

    if encoding in ("bgr8", "rgb8"):
        row_bytes = width * 3
        if step < row_bytes:
            raise ValueError(f"Row step {step} smaller than {row_bytes} for {encoding}")
        arr = buf[: height * step].reshape(height, step)[:, :row_bytes].reshape(height, width, 3)
        if encoding == "rgb8":
            return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        return np.ascontiguousarray(arr)

    if encoding == "mono8":
        if step < width:
            raise ValueError(f"Row step {step} smaller than {width} for mono8")
        gray = buf[: height * step].reshape(height, step)[:, :width]
        return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)

    if encoding in ("yuyv", "yuv422_yuy2"):
        row_bytes = width * 2
        if step < row_bytes:
            raise ValueError(f"Row step {step} smaller than {row_bytes} for {encoding}")
        yuv = buf[: height * step].reshape(height, step)[:, :row_bytes].reshape(height, width, 2)
        return cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR_YUY2)

    raise ValueError(f"Unsupported image encoding: {msg.encoding!r}")
