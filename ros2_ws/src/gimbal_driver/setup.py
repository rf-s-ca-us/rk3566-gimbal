from setuptools import find_packages, setup

package_name = "gimbal_driver"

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
    description="ROS 2 driver node wrapping /dev/gimbal ioctl interface.",
    license="GPL-2.0-only",
    entry_points={
        "console_scripts": [
            "driver_node = gimbal_driver.driver_node:main",
        ],
    },
)
