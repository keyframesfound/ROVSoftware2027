# ROVControl

MATE ROV control system built on [EasternEdgeRobotics/Software_2026](https://github.com/EasternEdgeRobotics/Software_2026) (MIT License), extended with **Option B: Raspberry Pi + Pixhawk (ArduSub / MAVLink)** support so `bluestar_frontend` can be used in place of QGroundControl.

## Documentation

- [**Option B Setup Guide (Raspberry Pi + Pixhawk / ArduSub)**](./docs/ARDUSUB_OPTION_B.md) — Hardware wiring checklist, BlueOS/USB MAVLink setup, topside GUI launch, and SITL testing.
- [**Development & Engineering Process**](./docs/DEVELOPMENT_PROCESS.md) — Upstream import & submodules, Option A vs. Option B decision, system architecture, safety invariants, and verification workflow.
- [**ROS Workspace Setup**](./ros_workspace/README.md) — Native Ubuntu 24.04 + ROS 2 Jazzy build instructions.

---

## Quick Start

### Clone with Submodules
```bash
git clone --recurse-submodules https://github.com/keyframesfound/ROVControl.git
cd ROVControl
```

### Option B: Raspberry Pi + Pixhawk (ArduSub)
1. **Onboard Raspberry Pi** (BlueOS forwarding MAVLink UDP to port `14550`):
   ```bash
   docker compose -f compose.ardusub.yaml up --build -d
   ```
   Or using direct Pixhawk USB serial without BlueOS:
   ```bash
   MAVLINK_URL=/dev/ttyACM0 MAVLINK_BAUD=115200 docker compose -f compose.ardusub.yaml up --build -d
   ```
2. **Topside Pilot GUI** (Ubuntu 24.04 + ROS 2 Jazzy):
   ```bash
   cd ros_workspace
   source /opt/ros/jazzy/setup.bash
   colcon build
   source install/setup.bash
   ros2 run bluestar_frontend bluestar_frontend
   ```
3. **Run `ardusub_bridge` Tests**:
   ```bash
   cd ros_workspace/src/ardusub_bridge
   PYTHONPATH=. uv run --with pytest --with pymavlink pytest -v test/
   ```

---

## Repository Structure

### `ros_workspace`
This project uses ROS 2 Jazzy.

#### ROS 2 Packages
| Package Name | Description |
| :--- | :--- |
| [**ardusub_bridge**](./ros_workspace/src/ardusub_bridge/) | ROS 2 MAVLink bridge (`pymavlink`) for Raspberry Pi + Pixhawk (ArduSub) control, telemetry, and arm/mode commands. |
| [**bluestar_backend**](./ros_workspace/src/bluestar_backend/) | Original I2C/simulation backend for Eastern Edge Robotics' BlueStar ROV. |
| [**bluestar_frontend**](./ros_workspace/src/bluestar_frontend/) | C++20 ImGui/GLFW/GStreamer pilot GUI with WebRTC camera feeds and ArduSub telemetry & flight-mode HUD. |
| [**common_backend**](./ros_workspace/src/common_backend/) | Common backend ROS 2 nodes (`config_manager`) for storing/loading JSON configs. |
| [**eer_interfaces**](./ros_workspace/src/eer_interfaces/) | Custom ROS 2 `.msg` and `.srv` definitions shared across packages. |

More details [here](./ros_workspace/).

### `Tools`
Assorted tools useful for calibration, WebRTC plugin installation, and image processing.

### `Assets`
Image assets used by the frontends.

### `science_officer`
Python computer vision, photogrammetry, and non-ROS officer GUI tools (`bluestar_officer_frontend`, `coral_garden`, `Iceberg`, `invasive_craba`) that run natively on macOS or Linux.

### Upstream Firmware Reference
The original BlueStar RP2040 microcontroller firmware and PCB schematics live in [EasternEdgeRobotics/Electrical_2026](https://github.com/EasternEdgeRobotics/Electrical_2026).

### Agentic AI Tools
Agentic AI tools can read [.github/copilot-instructions.md](./.github/copilot-instructions.md) and [docs/DEVELOPMENT_PROCESS.md](./docs/DEVELOPMENT_PROCESS.md) for codebase context.
