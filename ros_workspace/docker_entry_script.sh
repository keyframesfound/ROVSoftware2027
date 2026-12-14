#!/bin/bash

# Source ROS setup
source /opt/ros/jazzy/setup.sh

# Default ROV name to "ardusub" if not specified
ROV_NAME=${1:-ardusub}
DEV_MODE=$2

if [ ! -e /app/install/setup.sh ]
then 
  cd /app
  colcon build
fi

source /app/install/setup.sh

if [ "$ROV_NAME" == "ardusub" ]; then
  ros2 launch ardusub_bridge ardusub_startup.xml \
    connection_url:="${MAVLINK_URL:-udpin:0.0.0.0:14550}" \
    baudrate:="${MAVLINK_BAUD:-115200}"
fi
