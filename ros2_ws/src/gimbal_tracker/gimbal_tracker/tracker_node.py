"""ROS 2 visual servo tracker node bridging /gimbal/target to /gimbal/cmd_angle."""

import time

import rclpy
from rclpy.node import Node
from std_srvs.srv import Trigger

from gimbal_interfaces.msg import GimbalAngle, Target
from gimbal_tracker.controller import ControllerConfig, GimbalPDController


class GimbalTrackerNode(Node):
    def __init__(self) -> None:
        super().__init__("gimbal_tracker_node")
        self.declare_parameter("kp_pan", 12.0)
        self.declare_parameter("kp_tilt", 10.0)
        self.declare_parameter("kd_pan", 1.5)
        self.declare_parameter("kd_tilt", 1.2)
        self.declare_parameter("deadzone", 0.05)
        self.declare_parameter("max_step_deg", 5.0)
        self.declare_parameter("debounce_frames", 5)

        cfg = ControllerConfig(
            kp_pan=self.get_parameter("kp_pan").value,
            kp_tilt=self.get_parameter("kp_tilt").value,
            kd_pan=self.get_parameter("kd_pan").value,
            kd_tilt=self.get_parameter("kd_tilt").value,
            deadzone=self.get_parameter("deadzone").value,
            max_step_deg=self.get_parameter("max_step_deg").value,
        )
        debounce = int(self.get_parameter("debounce_frames").value)
        self._ctrl = GimbalPDController(config=cfg, debounce_frames=debounce)
        self._last_ts = time.monotonic()

        self._pub = self.create_publisher(GimbalAngle, "/gimbal/cmd_angle", 10)
        self._sub = self.create_subscription(Target, "/gimbal/target", self._on_target, 10)
        self._center_cli = self.create_client(Trigger, "/gimbal/center")

    def _on_target(self, msg: Target) -> None:
        now = time.monotonic()
        dt = now - self._last_ts
        self._last_ts = now

        res = self._ctrl.update(
            valid=msg.valid,
            cx=msg.cx,
            cy=msg.cy,
            label=msg.label,
            dt=dt,
        )

        if res.center_requested and self._center_cli.service_is_ready():
            self._center_cli.call_async(Trigger.Request())

        if res.capture_triggered:
            self.get_logger().info("Gesture peace confirmed: capture trigger emitted")

        if res.moved:
            cmd = GimbalAngle()
            cmd.pan_deg = float(res.pan_deg)
            cmd.tilt_deg = float(res.tilt_deg)
            self._pub.publish(cmd)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = GimbalTrackerNode()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()
