from glob import glob
import os
from setuptools import setup

package_name = "gimbal_bringup"

setup(
    name=package_name,
    version="0.1.0",
    packages=[],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        (os.path.join("share", package_name, "launch"), glob("launch/*.launch.py")),
        (os.path.join("share", package_name, "config"), glob("config/*.yaml")),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="rf_s",
    maintainer_email="rf.s.ca.us@gmail.com",
    description="Launch files and configuration for rk3566-gimbal.",
    license="GPL-2.0-only",
)
