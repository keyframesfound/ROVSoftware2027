# Option B Setup Guide: Raspberry Pi + Pixhawk (ArduSub / MAVLink)

This guide covers running `ROVControl` (`bluestar_frontend` + `ardusub_bridge`) instead of QGroundControl on a **Raspberry Pi + Pixhawk** ROV running **ArduSub**. For architecture background and safety invariants, see [DEVELOPMENT_PROCESS.md](./DEVELOPMENT_PROCESS.md).

---

## 1. Hardware & Wiring Checklist

### Onboard ROV
- **Flight Controller**: Pixhawk (running **ArduSub** firmware)
- **Companion Computer**: Raspberry Pi 4B (connected to Pixhawk via USB)
- **ESCs & Thrusters**: Connected to Pixhawk **MAIN OUT 1–8** (standard ArduSub frame)
- **Auxiliary Tooling (optional)**:
  - Lights -> Pixhawk **AUX OUT 1** (MAVLink servo channel `9`, `lights1_servo_channel`)
  - Camera tilt / gripper servos -> Pixhawk **AUX OUT 2–3** (MAVLink servo channels `10–11`, `servo1_channel` / `servo2_channel`)
  - **Important**: Keep auxiliary channels on `9+` (or `0` to disable) so `MAV_CMD_DO_SET_SERVO` never interferes with thruster channels `1–8`.
- **Depth / Temp Sensor (optional)**: Bar30 / Bar02 wired to Pixhawk I2C
- **Cameras**: USB/CSI camera on the Raspberry Pi streamed via **MediaMTX** (or BlueOS video stream) as **WebRTC WHEP** (e.g. `http://<PI_IP>:8889/cam/whep`)

### Tether & Topside
- **Tether**: Cat5e/Cat6 or 2-wire tether + Fathom-X / HomePlug AV Ethernet bridge
- **Topside Laptop/PC**: Ubuntu 24.04 (native or VM) running ROS 2 Jazzy + `bluestar_frontend`
- **Controller**: Standard USB gamepad/joystick (or keyboard mode for bench testing)

---

## 2. Companion Pi Configuration

### Option 2A: With BlueOS (Recommended)
1. Flash **BlueOS** on the Raspberry Pi and verify ArduSub connects in the BlueOS web UI (`http://blueos.local`).
2. In BlueOS **MAVLink Endpoints** (pirate mode enabled), add or check a **UDP Client** endpoint pointing to `127.0.0.1:14550` (or the bridge container host IP on port `14550`).
3. Start the ROS 2 ArduSub bridge container on the Raspberry Pi:
   ```bash
   docker compose -f compose.ardusub.yaml up --build -d
   ```

### Option 2B: Direct USB MAVLink (Raspberry Pi OS / Ubuntu without BlueOS)
Connect Pixhawk to the Raspberry Pi over USB (`/dev/ttyACM0`) and launch:
```bash
MAVLINK_URL=/dev/ttyACM0 MAVLINK_BAUD=115200 docker compose -f compose.ardusub.yaml up --build -d
```

---

## 3. Topside Pilot GUI (`bluestar_frontend`)

On your Ubuntu 24.04 + ROS 2 Jazzy topside machine (on the same LAN / `ROS_DOMAIN_ID` as the Pi):

1. Build the workspace:
   ```bash
   cd ros_workspace
   source /opt/ros/jazzy/setup.bash
   colcon build
   source install/setup.bash
   ```
2. Run the frontend:
   ```bash
   ros2 run bluestar_frontend bluestar_frontend
   ```
3. In the **ArduSub Control & Telemetry** window:
   - Verify `Link: CONNECTED`, live depth, heading, attitude, and battery voltage.
   - Select **MANUAL**, **STABILIZE**, or **DEPTH HOLD** (`ALT_HOLD`).
   - Click **ARM** (or bind a gamepad button to `Arm / Disarm` in `Config -> Controls (User)`).
4. In `Config -> Cameras`, set your WebRTC WHEP URL (e.g., `http://192.168.137.200:8889/cam/whep`).

---

## 4. Bench Testing Without Hardware

### Unit & MAVLink UDP Round-Trip Tests
```bash
cd ros_workspace/src/ardusub_bridge
PYTHONPATH=. uv run --with pytest --with pymavlink pytest -v test/
```

### ArduSub SITL
Run ArduSub SITL and forward MAVLink to `udpin:0.0.0.0:14550`, or run `ardusub_startup.xml` directly:
```bash
ros2 launch ardusub_bridge ardusub_startup.xml connection_url:=udpin:0.0.0.0:14550
```
