from setuptools import find_packages, setup

package_name = "gimbal_detectors"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="rf_s",
    maintainer_email="rf.s.ca.us@gmail.com",
    description="Swappable visual detector nodes (color, RKNN YOLO, gesture).",
    license="GPL-2.0-only",
    entry_points={
        "console_scripts": [
            "color_detector = gimbal_detectors.color_detector:main",
            "uvc_camera = gimbal_detectors.uvc_camera_node:main",
        ],
    },
)
