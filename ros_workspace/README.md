# ROS Workspace

ROS 2 Jazzy workspace for the ROV's ArduSub control stack.

## Packages

| Package | Type | Description |
| --- | --- | --- |
| `ardusub_bridge` | `ament_python` | MAVLink bridge to an ArduSub autopilot (Pixhawk over BlueOS). Exposes pilot input and vehicle command services, publishes vehicle telemetry. |
| `rov_interfaces` | `ament_cmake` | Custom messages/services: `PilotInput`, `VehicleTelemetry`, `VehicleCommand`. |

## Build

Requires Ubuntu 24.04 (Noble) with [ROS 2 Jazzy](https://docs.ros.org/en/jazzy/Releases/Release-Jazzy-Jalisco.html) installed. The Dockerfile in this directory lists the exact dependencies.

```
cd ros_workspace
colcon build
source install/setup.bash
```

## Run

The container is built and launched with Docker Compose from the repository root:

```
docker compose -f compose.ardusub.yaml up --build
```

The entrypoint runs `ros2 launch ardusub_bridge ardusub_startup.xml`, forwarding
`MAVLINK_URL` (default `udpin:0.0.0.0:14550`) and `MAVLINK_BAUD` (default `115200`).
For a direct Pixhawk USB connection without BlueOS:

```
MAVLINK_URL=/dev/ttyACM0 MAVLINK_BAUD=115200 docker compose -f compose.ardusub.yaml up --build
```

## Test

```
cd ros_workspace/src/ardusub_bridge && PYTHONPATH=. uv run --with pytest --with pymavlink pytest -v test/
```
