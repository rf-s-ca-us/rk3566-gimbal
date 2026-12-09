"""ROS 2 display node rendering camera HUD to /dev/fb0 with GT911 touch."""

from collections import deque
import os
import threading
import time
from typing import Optional

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from sensor_msgs.msg import Image
from std_msgs.msg import Bool
from std_srvs.srv import SetBool, Trigger

from gimbal_detectors.image_codec import imgmsg_to_bgr8
from gimbal_display.fb_renderer import FramebufferRenderer
from gimbal_display.hud_layout import HudState, ViewMode, hit_test, render_hud
from gimbal_display.touch_input import TouchInputReader
from gimbal_interfaces.msg import GimbalAngle, Target


class GimbalDisplayNode(Node):
    """Subscribes to camera/tracker telemetry, blits HUD to fbdev, handles touch."""

    def __init__(self) -> None:
        super().__init__("display_node")
        self.declare_parameter("image_topic", "/image_raw")
        self.declare_parameter("fb_device", "/dev/fb0")
        self.declare_parameter("touch_device", "auto")
        self.declare_parameter("render_fps", 30.0)
        self.declare_parameter("hsv_low", [5, 140, 120])
        self.declare_parameter("hsv_high", [22, 255, 255])
        self.declare_parameter("deadzone", 0.05)
        self.declare_parameter("snapshot_dir", "/tmp/gimbal_snapshots")

        image_topic = str(self.get_parameter("image_topic").value)
        fb_device = str(self.get_parameter("fb_device").value)
        touch_param = str(self.get_parameter("touch_device").value)
        touch_device = (
            os.environ.get("TOUCH_DEVICE", "auto")
            if not touch_param or touch_param == "auto"
            else touch_param
        )
        render_fps = max(1.0, float(self.get_parameter("render_fps").value))
        self._snapshot_dir = str(self.get_parameter("snapshot_dir").value)

        self._lock = threading.Lock()
        self._latest_frame: Optional[np.ndarray] = None
        self._latest_hud: Optional[np.ndarray] = None
        self._frame_times: deque[float] = deque(maxlen=30)
        self._state = HudState(
            hsv_low=list(self.get_parameter("hsv_low").value),
            hsv_high=list(self.get_parameter("hsv_high").value),
            deadzone=float(self.get_parameter("deadzone").value),
        )

        self._fb = FramebufferRenderer(device_path=fb_device, logger=self.get_logger())
        fb_w = self._fb.width or 1024
        fb_h = self._fb.height or 600
        self._touch = TouchInputReader(
            device_path=touch_device,
            on_tap=self._on_touch_tap,
            width=fb_w,
            height=fb_h,
            logger=self.get_logger(),
        )
        self._state.touch_ready = self._touch.available

        latched_qos = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self._img_sub = self.create_subscription(
            Image, image_topic, self._on_image, QoSProfile(depth=1)
        )
        self._tgt_sub = self.create_subscription(
            Target, "/gimbal/target", self._on_target, 10
        )
        self._angle_sub = self.create_subscription(
            GimbalAngle, "/gimbal/current_angle", self._on_angle, latched_qos
        )
        self._trk_sub = self.create_subscription(
            Bool, "/gimbal/tracking_enabled", self._on_tracking_enabled, latched_qos
        )

        self._set_tracking_cli = self.create_client(SetBool, "/gimbal/set_tracking")
        self._center_cli = self.create_client(Trigger, "/gimbal/center")
        self._timer = self.create_timer(1.0 / render_fps, self._on_render_timer)
        self.get_logger().info(
            f"display_node started (fb={fb_device}, available={self._fb.available}, "
            f"touch_ready={self._touch.available})"
        )

    def _on_image(self, msg: Image) -> None:
        frame = imgmsg_to_bgr8(msg)
        now = time.monotonic()
        with self._lock:
            self._latest_frame = frame
            self._state.frame_height, self._state.frame_width = frame.shape[:2]
            self._frame_times.append(now)
            if len(self._frame_times) >= 2:
                span = self._frame_times[-1] - self._frame_times[0]
                if span > 0:
                    self._state.fps = (len(self._frame_times) - 1) / span

    def _on_target(self, msg: Target) -> None:
        with self._lock:
            self._state.target_valid = bool(msg.valid)
            self._state.target_cx = float(msg.cx)
            self._state.target_cy = float(msg.cy)
            self._state.target_w = float(msg.width)
            self._state.target_h = float(msg.height)
            self._state.target_score = float(msg.score)
            self._state.target_label = msg.label or "color"

    def _on_angle(self, msg: GimbalAngle) -> None:
        with self._lock:
            self._state.pan_deg = float(msg.pan_deg)
            self._state.tilt_deg = float(msg.tilt_deg)

    def _on_tracking_enabled(self, msg: Bool) -> None:
        with self._lock:
            self._state.tracking_enabled = bool(msg.data)

    def _set_toast(self, text: str, duration: float = 2.0) -> None:
        now = time.monotonic()
        with self._lock:
            self._state.toast_text = text
            self._state.toast_until = now + duration

    def _on_touch_tap(self, x: int, y: int) -> None:
        btn = hit_test(x, y)
        if btn is None:
            return
        now = time.monotonic()
        with self._lock:
            self._state.pressed_button = btn
            self._state.pressed_until = now + 0.18

        if btn == "track":
            with self._lock:
                next_enabled = not self._state.tracking_enabled
                self._state.tracking_enabled = next_enabled
            if self._set_tracking_cli.service_is_ready():
                req = SetBool.Request(data=next_enabled)
                self._set_tracking_cli.call_async(req)
                self._set_toast("TRACKING ON" if next_enabled else "TRACKING PAUSED")
            else:
                self._set_toast("TRACK SVC NOT READY")
        elif btn == "center":
            if self._center_cli.service_is_ready():
                self._center_cli.call_async(Trigger.Request())
                self._set_toast("CENTERING (0, 0)")
            else:
                self._set_toast("CENTER SVC NOT READY")
        elif btn == "view":
            with self._lock:
                self._state.view_mode = self._state.view_mode.next()
                mode_name = self._state.view_mode.value
            self._set_toast(f"VIEW -> {mode_name}")
        elif btn == "snapshot":
            self._trigger_snapshot()

    def _trigger_snapshot(self) -> None:
        with self._lock:
            raw = None if self._latest_frame is None else self._latest_frame.copy()
            hud = None if self._latest_hud is None else self._latest_hud.copy()
        if raw is None and hud is None:
            self._set_toast("NO FRAME TO SAVE")
            return

        def _save() -> None:
            try:
                os.makedirs(self._snapshot_dir, exist_ok=True)
                stamp = time.strftime("%Y%m%d_%H%M%S")
                if raw is not None:
                    cv2.imwrite(
                        os.path.join(self._snapshot_dir, f"snap_{stamp}_raw.png"), raw
                    )
                if hud is not None:
                    cv2.imwrite(
                        os.path.join(self._snapshot_dir, f"snap_{stamp}_hud.png"), hud
                    )
                self._set_toast(f"SAVED snap_{stamp}")
            except OSError as exc:
                self.get_logger().error(f"Snapshot failed: {exc}")
                self._set_toast("SNAPSHOT FAILED")

        threading.Thread(target=_save, daemon=True).start()

    def _on_render_timer(self) -> None:
        t0 = time.monotonic()
        with self._lock:
            frame = self._latest_frame
            state_snapshot = HudState(**vars(self._state))
        canvas = render_hud(frame, state_snapshot, now=t0)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        with self._lock:
            self._state.render_ms = elapsed_ms
            self._latest_hud = canvas
        self._fb.blit(canvas)

    def destroy_node(self) -> bool:
        self._touch.stop()
        self._fb.close()
        return super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = GimbalDisplayNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
