from setuptools import find_packages, setup

package_name = "gimbal_display"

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
    description="Lightweight MIPI framebuffer HUD and GT911 touch node for rk3566-gimbal.",
    license="GPL-2.0-only",
    entry_points={
        "console_scripts": [
            "display_node = gimbal_display.display_node:main",
        ],
    },
)
