"""Stage 2 bringup: UVC camera + HSV color detector + PD tracker + /dev/gimbal driver."""

import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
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

    return LaunchDescription([
        DeclareLaunchArgument("video_device", default_value="/dev/video0"),
        DeclareLaunchArgument("width", default_value="640"),
        DeclareLaunchArgument("height", default_value="480"),
        DeclareLaunchArgument("fps", default_value="30.0"),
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
    ])
