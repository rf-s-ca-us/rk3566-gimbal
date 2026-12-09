"""ROS 2 hardware execution node talking to /dev/gimbal."""

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from std_msgs.msg import Empty
from std_srvs.srv import Trigger

from gimbal_driver.ioctl_client import GimbalIoctlClient
from gimbal_interfaces.msg import GimbalAngle


class GimbalDriverNode(Node):
    def __init__(self) -> None:
        super().__init__("gimbal_driver_node")
        self.declare_parameter("device_path", "/dev/gimbal")
        device_path = self.get_parameter("device_path").get_parameter_value().string_value

        self._client = GimbalIoctlClient(device_path=device_path)
        latched_qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self._angle_pub = self.create_publisher(
            GimbalAngle, "/gimbal/current_angle", latched_qos
        )
        self._centered_pub = self.create_publisher(Empty, "/gimbal/centered", 10)
        self._sub = self.create_subscription(
            GimbalAngle, "/gimbal/cmd_angle", self._on_cmd, 10
        )
        self._srv = self.create_service(
            Trigger, "/gimbal/center", self._on_center
        )
        try:
            pan_deg, tilt_deg = self._client.get_angle_deg()
        except OSError:
            pan_deg, tilt_deg = 0.0, 0.0
        self._publish_angle(pan_deg, tilt_deg)
        self.get_logger().info(f"Connected to {device_path}")

    def _publish_angle(self, pan_deg: float, tilt_deg: float) -> None:
        msg = GimbalAngle()
        msg.pan_deg = float(pan_deg)
        msg.tilt_deg = float(tilt_deg)
        self._angle_pub.publish(msg)

    def _on_cmd(self, msg: GimbalAngle) -> None:
        try:
            pan_mdeg, tilt_mdeg = self._client.set_angle_deg(msg.pan_deg, msg.tilt_deg)
            self._publish_angle(pan_mdeg / 1000.0, tilt_mdeg / 1000.0)
        except OSError as exc:
            self.get_logger().error(f"Failed to set angle: {exc}")

    def _on_center(self, _req: Trigger.Request, resp: Trigger.Response) -> Trigger.Response:
        try:
            self._client.center()
            self._publish_angle(0.0, 0.0)
            self._centered_pub.publish(Empty())
            resp.success = True
            resp.message = "Gimbal centered to (0, 0)"
        except OSError as exc:
            resp.success = False
            resp.message = f"Center failed: {exc}"
        return resp

    def destroy_node(self) -> bool:
        self._client.close()
        return super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = GimbalDriverNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
