"""ROS 2 hardware execution node talking to /dev/gimbal."""

import rclpy
from rclpy.node import Node
from std_srvs.srv import Trigger

from gimbal_interfaces.msg import GimbalAngle
from gimbal_driver.ioctl_client import GimbalIoctlClient


class GimbalDriverNode(Node):
    def __init__(self) -> None:
        super().__init__("gimbal_driver_node")
        self.declare_parameter("device_path", "/dev/gimbal")
        device_path = self.get_parameter("device_path").get_parameter_value().string_value

        self._client = GimbalIoctlClient(device_path=device_path)
        self._sub = self.create_subscription(
            GimbalAngle, "/gimbal/cmd_angle", self._on_cmd, 10
        )
        self._srv = self.create_service(
            Trigger, "/gimbal/center", self._on_center
        )
        self.get_logger().info(f"Connected to {device_path}")

    def _on_cmd(self, msg: GimbalAngle) -> None:
        try:
            self._client.set_angle_deg(msg.pan_deg, msg.tilt_deg)
        except OSError as exc:
            self.get_logger().error(f"Failed to set angle: {exc}")

    def _on_center(self, _req: Trigger.Request, resp: Trigger.Response) -> Trigger.Response:
        try:
            self._client.center()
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
