from glob import glob
import os
from setuptools import find_packages, setup

package_name = "ardusub_bridge"

setup(
    name=package_name,
    version="0.1.0",
    packages=find_packages(exclude=["test"]),
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/" + package_name]),
        ("share/" + package_name, ["package.xml"]),
        (os.path.join("share", package_name, "launch"), glob("launch/*.xml")),
    ],
    install_requires=["setuptools", "pymavlink"],
    zip_safe=True,
    maintainer="Eastern Edge Robotics",
    maintainer_email="easternedgerobotics@gmail.com",
    description="ROS 2 Jazzy MAVLink bridge for ArduSub ROVs",
    license="MIT",
    tests_require=["pytest"],
    entry_points={
        "console_scripts": [
            "mavlink_bridge_node = ardusub_bridge.mavlink_bridge_node:main",
        ],
    },
)
