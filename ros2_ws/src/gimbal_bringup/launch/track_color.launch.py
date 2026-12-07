"""Stage 2 bringup: UVC camera + HSV color detector + PD tracker + /dev/gimbal driver."""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    cfg = os.path.join(
        get_package_share_directory("gimbal_bringup"),
        "config",
        "gimbal.yaml",
    )

    return LaunchDescription([
        Node(
            package="gimbal_detectors",
            executable="uvc_camera",
            name="camera_node",
            parameters=[{
                "video_device": "/dev/video0",
                "width": 640,
                "height": 480,
                "fps": 30.0,
            }],
        ),
        Node(
            package="gimbal_detectors",
            executable="color_detector",
            name="detector_node",
            parameters=[cfg],
        ),
        Node(
            package="gimbal_tracker",
            executable="tracker_node",
            name="gimbal_tracker_node",
            parameters=[cfg],
        ),
        Node(
            package="gimbal_driver",
            executable="driver_node",
            name="gimbal_driver_node",
            parameters=[cfg],
        ),
    ])
