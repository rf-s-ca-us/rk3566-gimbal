"""Stage 2 OpenCV HSV color blob detector publishing /gimbal/target."""

import cv2
import numpy as np
import rclpy
from cv_bridge import CvBridge
from rclpy.node import Node
from sensor_msgs.msg import Image

from gimbal_interfaces.msg import Target


class ColorDetectorNode(Node):
    def __init__(self) -> None:
        super().__init__("detector_node")
        self.declare_parameter("image_topic", "/image_raw")
        self.declare_parameter("hsv_low", [5, 140, 120])
        self.declare_parameter("hsv_high", [22, 255, 255])
        self.declare_parameter("min_area", 600)

        self._bridge = CvBridge()
        self._pub = self.create_publisher(Target, "/gimbal/target", 10)
        topic = self.get_parameter("image_topic").value
        self._sub = self.create_subscription(Image, topic, self._on_image, 5)
        self.get_logger().info(f"Stage 2 color detector listening on {topic}")

    def _on_image(self, msg: Image) -> None:
        frame = self._bridge.imgmsg_to_cv2(msg, desired_encoding="bgr8")
        h, w = frame.shape[:2]
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

        low = np.array(self.get_parameter("hsv_low").value, dtype=np.uint8)
        high = np.array(self.get_parameter("hsv_high").value, dtype=np.uint8)
        min_area = int(self.get_parameter("min_area").value)

        mask = cv2.inRange(hsv, low, high)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        out = Target()
        out.stamp = msg.header.stamp
        out.valid = False
        out.label = "color"

        if contours:
            largest = max(contours, key=cv2.contourArea)
            area = cv2.contourArea(largest)
            if area >= min_area:
                x, y, bw, bh = cv2.boundingRect(largest)
                cx_px = x + bw * 0.5
                cy_px = y + bh * 0.5
                out.valid = True
                out.cx = float((cx_px / w) * 2.0 - 1.0)
                out.cy = float((cy_px / h) * 2.0 - 1.0)
                out.width = float(bw / w)
                out.height = float(bh / h)
                out.score = min(1.0, float(area / (w * h * 0.25)))

        self._pub.publish(out)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = ColorDetectorNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
