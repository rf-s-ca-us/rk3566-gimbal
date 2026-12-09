"""Stage 2 bringup: UVC camera + detector + tracker + driver + MIPI touch HUD."""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    cfg = os.path.join(
        get_package_share_directory("gimbal_bringup"),
        "config",
        "gimbal.yaml",
    )

    video_device = LaunchConfiguration("video_device")
    width = LaunchConfiguration("width")
    height = LaunchConfiguration("height")
    fps = LaunchConfiguration("fps")
    enable_display = LaunchConfiguration("enable_display")
    fb_device = LaunchConfiguration("fb_device")
    touch_device = LaunchConfiguration("touch_device")
    snapshot_dir = LaunchConfiguration("snapshot_dir")

    return LaunchDescription([
        DeclareLaunchArgument("video_device", default_value="/dev/video0"),
        DeclareLaunchArgument("width", default_value="640"),
        DeclareLaunchArgument("height", default_value="480"),
        DeclareLaunchArgument("fps", default_value="30.0"),
        DeclareLaunchArgument("enable_display", default_value="true"),
        DeclareLaunchArgument("fb_device", default_value="/dev/fb0"),
        DeclareLaunchArgument("touch_device", default_value="auto"),
        DeclareLaunchArgument("snapshot_dir", default_value="/tmp/gimbal_snapshots"),
        Node(
            package="gimbal_detectors",
            executable="uvc_camera",
            name="camera_node",
            parameters=[{
                "video_device": video_device,
                "width": ParameterValue(width, value_type=int),
                "height": ParameterValue(height, value_type=int),
                "fps": ParameterValue(fps, value_type=float),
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
        Node(
            package="gimbal_display",
            executable="display_node",
            name="display_node",
            condition=IfCondition(enable_display),
            parameters=[
                cfg,
                {
                    "fb_device": fb_device,
                    "touch_device": touch_device,
                    "snapshot_dir": snapshot_dir,
                },
            ],
        ),
    ])
