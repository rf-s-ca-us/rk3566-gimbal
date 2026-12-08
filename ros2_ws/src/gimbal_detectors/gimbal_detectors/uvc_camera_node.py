"""Lightweight V4L2 UVC camera publisher using opencv-python-headless."""

import array

import cv2
import rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image


class UvcCameraNode(Node):
    def __init__(self) -> None:
        super().__init__("camera_node")
        self.declare_parameter("video_device", "/dev/video0")
        self.declare_parameter("image_topic", "/image_raw")
        self.declare_parameter("width", 640)
        self.declare_parameter("height", 480)
        self.declare_parameter("fps", 30.0)
        self.declare_parameter("fourcc", "MJPG")

        dev = str(self.get_parameter("video_device").value)
        topic = str(self.get_parameter("image_topic").value)
        width = int(self.get_parameter("width").value)
        height = int(self.get_parameter("height").value)
        fps = max(1.0, float(self.get_parameter("fps").value))
        fourcc = str(self.get_parameter("fourcc").value)

        self._pub = self.create_publisher(Image, topic, 5)
        self._cap = cv2.VideoCapture(dev, cv2.CAP_V4L2)
        if not self._cap.isOpened():
            raise RuntimeError(f"Failed to open UVC camera device: {dev}")

        if len(fourcc) == 4:
            self._cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc))
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self._cap.set(cv2.CAP_PROP_FPS, fps)

        self._timer = self.create_timer(1.0 / fps, self._on_timer)
        self.get_logger().info(f"UVC camera {dev} publishing {width}x{height}@{fps:.0f} to {topic}")

    def _on_timer(self) -> None:
        ok, frame = self._cap.read()
        if not ok or frame is None:
            return
        msg = Image()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = "camera_optical_frame"
        msg.height, msg.width = frame.shape[:2]
        msg.encoding = "bgr8"
        msg.is_bigendian = 0
        msg.step = int(frame.strides[0])
        # Passing array('B') hits rosidl's fast-path (~2.7 ms vs ~617 ms for raw bytes on ARM64).
        msg.data = array.array("B", frame.tobytes())
        self._pub.publish(msg)

    def destroy_node(self) -> bool:
        if self._cap is not None:
            self._cap.release()
        return super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = UvcCameraNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
