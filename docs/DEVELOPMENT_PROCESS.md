# Development & Engineering Process

This document records the setup, architecture decisions, implementation details, verification workflow, and deployment steps used to adapt [EasternEdgeRobotics/Software_2026](https://github.com/EasternEdgeRobotics/Software_2026) into **ROVControl** for running a **Raspberry Pi + Pixhawk (ArduSub)** ROV in place of QGroundControl.

---

## 1. Upstream Import & Submodule Setup

`ROVControl` starts from the MIT-licensed `EasternEdgeRobotics/Software_2026` (`main` branch) while keeping `origin` pointed at `https://github.com/keyframesfound/ROVControl` and tracking upstream updates on `upstream`:

```bash
git remote add upstream https://github.com/EasternEdgeRobotics/Software_2026.git
git fetch upstream main
git merge upstream/main --allow-unrelated-histories -X theirs -m "Import EasternEdgeRobotics/Software_2026"
git submodule update --init --recursive
```

### Submodules
The repository uses 9 git submodules across `ros_workspace/` and `science_officer/`:
- `nlohmann/json` (`ros_workspace/src/bluestar_backend/include/json`, `ros_workspace/src/bluestar_frontend/include/json`, `science_officer/bluestar_officer_frontend/include/json`)
- `ocornut/imgui` (`ros_workspace/src/bluestar_frontend/include/imgui`, `science_officer/bluestar_officer_frontend/include/imgui`)
- `glfw/glfw` (`ros_workspace/src/bluestar_frontend/include/glfw`, `science_officer/bluestar_officer_frontend/include/glfw`)
- `nothings/stb` (`ros_workspace/src/bluestar_frontend/include/stb`, `science_officer/bluestar_officer_frontend/include/stb`)

### Cloning & Syncing Upstream Later
Anyone cloning this repo should clone with submodules:

```bash
git clone --recurse-submodules https://github.com/keyframesfound/ROVControl.git
```

To pull future upstream updates from `EasternEdgeRobotics/Software_2026`:

```bash
git fetch upstream
git merge upstream/main
git submodule update --init --recursive
```

---

## 2. Architecture Decision: Replacing QGroundControl (Option A vs. Option B)

| Aspect | Option A: Custom RP2040 + I2C (`bluestar_backend`) | Option B: Raspberry Pi + Pixhawk (`ardusub_bridge`) |
| :--- | :--- | :--- |
| **Low-level controller** | Custom RP2040 firmware over `/dev/i2c-1` (`0x69`) | Pixhawk running **ArduSub** over MAVLink (BlueOS UDP or USB) |
| **Stabilization & safety** | Open-loop manual thruster mixing only | Built-in IMU/EKF fusion, Depth Hold (`ALT_HOLD`), Stabilize, arming safety, failsafes, dive logs |
| **Fallback GCS** | None | Can immediately fall back to QGroundControl / BlueOS if needed |
| **Custom tooling** | Full custom PCB/firmware maintenance | Pixhawk AUX channels `9+` out of the box, plus optional USB/I2C RP2040 later |

**Decision**: **Option B** was chosen for long-term reliability, stabilization, safety failsafes, and faster iteration on ROS 2 autonomy and the custom ImGui pilot GUI (`bluestar_frontend`).

---

## 3. System Architecture & Implemented Changes

### Data Flow

```text
bluestar_frontend (Ubuntu 24.04 + ROS 2 Jazzy ImGui GUI)
   ├── publishes  /pilot_input        (eer_interfaces/msg/PilotInput)
   ├── calls      /ardusub/command    (eer_interfaces/srv/VehicleCommand)
   ├── subscribes /ardusub/telemetry  (eer_interfaces/msg/VehicleTelemetry)
   └── streams    WebRTC WHEP cameras (GStreamer webrtcbin / whepclientsrc)
         │
         ▼  (ROS 2 DDS over Ethernet tether)
ardusub_bridge (Raspberry Pi companion computer)
   └── mavlink_bridge_node (pymavlink + rclpy)
         │
         ▼  (MAVLink 2 over BlueOS UDP 14550 or USB /dev/ttyACM0)
Pixhawk (ArduSub firmware)
   ├── MAIN OUT 1–8  -> Thruster ESCs
   ├── AUX OUT 9+    -> Lights / Grippers / Tilt Servos
   └── I2C / Sensors -> IMU, Bar30 Depth & Temp, Battery Monitor
```

### Component Breakdown
1. **`ros_workspace/src/eer_interfaces/`**:
   - `msg/VehicleTelemetry.msg`: link state, arm state, flight mode, depth, heading, pitch/roll, battery voltage/current/remaining %, water temperature, and Pixhawk `STATUSTEXT`.
   - `srv/VehicleCommand.srv`: command/argument service for `arm`, `disarm`, `force_disarm`, and `set_mode`.
   - `CMakeLists.txt`: registers both new ROS 2 interfaces.
2. **`ros_workspace/src/ardusub_bridge/`** (`ament_python` ROS 2 package):
   - `ardusub_bridge/ardusub_protocol.py`: pure-Python protocol mapping and `TelemetryState` decoder.
   - `ardusub_bridge/mavlink_bridge_node.py`: `ArduSubBridgeNode` handling BlueOS UDP (`udpin:0.0.0.0:14550`) and USB serial (`/dev/ttyACM0`), streaming `MANUAL_CONTROL` at 20 Hz, `VehicleTelemetry` at 10 Hz, GCS heartbeat at 1 Hz, and `MAV_CMD_DO_SET_SERVO` for auxiliary channels.
   - `launch/ardusub_startup.xml`: launches `mavlink_bridge_node`, `config_manager`, and `rosbridge_server`.
   - `test/test_ardusub_protocol.py` & `test/test_mavlink_udp_roundtrip.py`: unit tests and real `pymavlink` localhost UDP round-trip integration test.
3. **`ros_workspace/src/bluestar_frontend/`**:
   - `include/bluestar_frontend/Config.hpp`: adds `ARM_TOGGLE`, `MODE_MANUAL`, `MODE_STABILIZE`, and `MODE_DEPTH_HOLD` gamepad button actions with `static_assert` array synchronization checks.
   - `include/bluestar_frontend/ROS.hpp`: adds `ArduSubTelemetryData` and non-blocking `ArduSubClientNode`.
   - `src/main.cpp`: adds top-bar telemetry HUD (`LINK`/`NO LINK`, `ARMED`/`DISARMED`, flight mode, depth, heading, battery voltage), rising-edge gamepad latches, and the **ArduSub Control & Telemetry** window.
4. **Docker & Compose**:
   - `ros_workspace/Dockerfile`: installs `pymavlink` and adds `MAVLINK_URL` / `MAVLINK_BAUD` environment variables.
   - `ros_workspace/docker_entry_script.sh`: adds `ROV_NAME=ardusub` launch branch.
   - `compose.ardusub.yaml`: container definition for running `ardusub_bridge` on the Raspberry Pi.

### Key Safety Invariants
- **ArduSub `MANUAL_CONTROL` neutral heave is `z = 500`** (range `0..1000`), not `0` (`z = 0` commands full downward thrust).
- **Pilot-loss failsafe**: if `/pilot_input` stops arriving for `pilot_timeout_ms` (default `1000` ms), `mavlink_bridge_node` automatically reverts to neutral (`x=0, y=0, z=500, r=0`).
- **Thruster channel isolation**: auxiliary lights/servos default to channels `9+` (or `0` = disabled) so `MAV_CMD_DO_SET_SERVO` never overrides Pixhawk thruster outputs `1–8`.
- **Non-blocking GUI**: `ArduSubClientNode` uses `service_is_ready()` + `async_send_request` pumped via `rclcpp::spin_some()` so the ImGui render loop never stalls.
- **No single-key keyboard arming**: arming requires clicking **ARM** in the GUI or explicitly binding a gamepad button to `Arm / Disarm`.

---

## 4. Verification & Testing Workflow

### Local Unit + Live `pymavlink` UDP Round-Trip Tests
Run on macOS or Linux without ROS 2 installed (uses `uv` and `pytest`):

```bash
cd ros_workspace/src/ardusub_bridge
PYTHONPATH=. uv run --with pytest --with pymavlink pytest -v test/
```

### Static & Config Checks
```bash
clang++ -std=c++20 -Wall -Wextra -Wpedantic -x c++ -fsyntax-only ros_workspace/src/bluestar_frontend/include/bluestar_frontend/Config.hpp
docker compose -f compose.ardusub.yaml config --quiet
bash -n ros_workspace/docker_entry_script.sh
python3 -c "import xml.etree.ElementTree as ET; ET.parse('ros_workspace/src/ardusub_bridge/package.xml'); ET.parse('ros_workspace/src/ardusub_bridge/launch/ardusub_startup.xml')"
python3 -m py_compile ros_workspace/src/ardusub_bridge/setup.py ros_workspace/src/ardusub_bridge/ardusub_bridge/*.py ros_workspace/src/ardusub_bridge/test/*.py
```

### Full ROS 2 Jazzy Build (On Raspberry Pi / Ubuntu 24.04)
- **Docker backend build**:
  ```bash
  docker compose -f compose.ardusub.yaml build
  ```
- **Topside workspace build (including `bluestar_frontend`)**:
  ```bash
  cd ros_workspace
  source /opt/ros/jazzy/setup.bash
  colcon build
  ```

---

## 5. Deployment Workflow

See [docs/ARDUSUB_OPTION_B.md](./ARDUSUB_OPTION_B.md) for the full hardware wiring checklist, BlueOS MAVLink endpoint setup (`UDP Client` to port `14550`), USB serial override (`MAVLINK_URL=/dev/ttyACM0`), WebRTC WHEP camera URL configuration, and SITL bench testing instructions.
