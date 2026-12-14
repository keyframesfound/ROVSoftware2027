# BlueOS + Cockpit Setup Guide — Task 2.6 (Auto Return to Surface)

How our ROV is wired and configured for MATE 2027 Task 2.6 "Technical Difficulties":
**Raspberry Pi + Pixhawk on ArduSub**, with **BlueOS** onboard and **Cockpit** in the browser as
the topside GCS. We do not use QGroundControl and we do not run a custom ImGui frontend.
For the task list and the rest of the software, see [`../README.md`](../README.md).

---

## 1. Hardware & Wiring Checklist

### Onboard ROV
- **Flight Controller**: Pixhawk running **ArduSub** firmware
- **Companion Computer**: Raspberry Pi 4B, connected to the Pixhawk over USB
- **ESCs & Thrusters**: Pixhawk **MAIN OUT 1–8** (standard ArduSub frame)
- **Auxiliary tooling (optional)**:
  - Lights → Pixhawk **AUX OUT 1** (MAVLink servo channel `9`, `lights1_servo_channel`)
  - Camera tilt / gripper servos → Pixhawk **AUX OUT 2–3** (servo channels `10–11`, `servo1_channel` / `servo2_channel`)
  - **Rule**: keep auxiliary channels on `9+` (or `0` to disable) so `MAV_CMD_DO_SET_SERVO` never
    collides with thruster channels `1–8`.
- **Depth / temp sensor (optional)**: Bar30 / Bar02 on the Pixhawk I2C bus
- **Cameras**: USB/CSI camera on the Raspberry Pi, exposed through the BlueOS video stream (or
  MediaMTX) and viewed in Cockpit

### Tether & Topside
- **Tether**: Cat5e/Cat6, or 2-wire tether with a Fathom-X / HomePlug AV Ethernet bridge
- **Topside**: any laptop with a browser — no ROS 2 install required on the topside for basic
  piloting
- **Controller**: USB gamepad/joystick plugged into the topside (Cockpit picks it up in the browser)

---

## 2. Companion Pi Configuration (BlueOS)

1. Flash **BlueOS** to the Raspberry Pi and confirm ArduSub connects, in the BlueOS web UI at
   `http://blueos.local` (or the Pi's IP).
2. In BlueOS **MAVLink Endpoints** (enable pirate mode first), add/verify a **UDP Client** endpoint
   to `127.0.0.1:14550` so the bridge container can reach the autopilot.
3. Start the bridge container on the Pi:
   ```bash
   docker compose -f compose.ardusub.yaml up --build -d
   ```

### Without BlueOS — direct Pixhawk USB
Connect the Pixhawk to the Pi over USB (`/dev/ttyACM0`) and override the MAVLink URL:

```bash
MAVLINK_URL=/dev/ttyACM0 MAVLINK_BAUD=115200 docker compose -f compose.ardusub.yaml up --build -d
```

---

## 3. Topside — BlueOS Cockpit

1. Open the BlueOS web UI (`http://blueos.local`) and launch **Cockpit** from it — in a browser on
   the topside machine on the same network.
2. In Cockpit, connect to the vehicle (BlueOS normally offers the local MAVLink endpoint), then use
   Cockpit's own controls for **arm/disarm** and **flight mode** (MANUAL, STABILIZE, DEPTH HOLD /
   `ALT_HOLD`) and for the camera feed.
3. Verify link state, depth, heading, attitude and battery voltage in Cockpit's telemetry before
   every run.

Cockpit is the sole GCS: arming and mode changes happen there (or from a bound gamepad button),
never from a single keypress in a terminal.

### What `ardusub_bridge` does on top of that
`ros_workspace/src/ardusub_bridge` is the ROS 2-side support for Task 2.6:

- Connects to MAVLink at `connection_url` (default `udpin:0.0.0.0:14550`) or USB serial.
- Streams `MANUAL_CONTROL` at 20 Hz, publishes `VehicleTelemetry` at 10 Hz, sends a GCS heartbeat at 1 Hz.
- **Pilot-loss failsafe**: if `/pilot_input` stops for `pilot_timeout_ms` (default `1000`), it sends
  neutral `MANUAL_CONTROL` — `x=0, y=0, z=500, r=0` — instead of repeating the last command.
- **Neutral heave is `z = 500`** (range `0..1000`). `z = 0` is full downward thrust, not neutral.

---

## 4. Bench Testing Without Hardware

### Unit & MAVLink UDP round-trip tests
Runs on macOS or Linux without ROS 2 installed (`uv` pulls `pytest` and `pymavlink`):

```bash
cd ros_workspace/src/ardusub_bridge
PYTHONPATH=. uv run --with pytest --with pymavlink pytest -v test/
```

### ArduSub SITL
Point SITL at `udpin:0.0.0.0:14550` (or override the launch argument), then:

```bash
ros2 launch ardusub_bridge ardusub_startup.xml connection_url:=udpin:0.0.0.0:14550
```

Launch arguments: `connection_url`, `baudrate` (default `115200`), `lights1_servo_channel` (default `9`),
`servo1_channel` (default `10`), `servo2_channel` (default `11`).
