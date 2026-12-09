"""ROS 2 node bridging PilotInput/VehicleCommand/VehicleTelemetry with ArduSub MAVLink."""

from __future__ import annotations

import os
import threading
import time
from typing import Any

os.environ.setdefault("MAVLINK20", "1")

from pymavlink import mavutil  # noqa: E402
import rclpy  # noqa: E402
from rclpy.node import Node  # noqa: E402

from eer_interfaces.msg import PilotInput, VehicleTelemetry  # noqa: E402
from eer_interfaces.srv import VehicleCommand  # noqa: E402

from ardusub_bridge.ardusub_protocol import (  # noqa: E402
    MAV_TYPE_GCS,
    NEUTRAL_MANUAL_CONTROL,
    ManualControlCommand,
    TelemetryState,
    byte_to_pwm,
    pilot_input_to_manual_control,
    resolve_mode_id,
)

# MAVLink message IDs for periodic stream interval requests
MSG_ID_SYS_STATUS = 1
MSG_ID_ATTITUDE = 30
MSG_ID_VFR_HUD = 74
MSG_ID_SCALED_PRESSURE2 = 137

ARDUPILOT_FORCE_ARM_DISARM_MAGIC = 21196


class ArduSubBridgeNode(Node):
    """Bridges ROS 2 pilot controls & services with an ArduSub Pixhawk via MAVLink."""

    def __init__(self) -> None:
        super().__init__("ardusub_bridge")

        self.declare_parameter("connection_url", "udpin:0.0.0.0:14550")
        self.declare_parameter("baudrate", 115200)
        self.declare_parameter("control_rate_hz", 20.0)
        self.declare_parameter("telemetry_rate_hz", 10.0)
        self.declare_parameter("pilot_timeout_ms", 1000)
        self.declare_parameter("heartbeat_timeout_s", 3.0)
        self.declare_parameter("send_gcs_heartbeat", True)
        self.declare_parameter("lights1_servo_channel", 9)
        self.declare_parameter("lights2_servo_channel", 0)
        self.declare_parameter("servo1_channel", 10)
        self.declare_parameter("servo2_channel", 11)
        self.declare_parameter("servo3_channel", 0)
        self.declare_parameter("servo4_channel", 0)
        self.declare_parameter("dc_motor1_channel", 0)
        self.declare_parameter("dc_motor2_channel", 0)
        self.declare_parameter("invert_surge", False)
        self.declare_parameter("invert_sway", False)
        self.declare_parameter("invert_heave", False)
        self.declare_parameter("invert_yaw", False)

        self._connection_url = str(self.get_parameter("connection_url").value)
        self._baudrate = int(self.get_parameter("baudrate").value)
        self._control_rate_hz = max(1.0, float(self.get_parameter("control_rate_hz").value))
        self._telemetry_rate_hz = max(1.0, float(self.get_parameter("telemetry_rate_hz").value))
        self._pilot_timeout_s = max(0.1, int(self.get_parameter("pilot_timeout_ms").value) / 1000.0)
        self._heartbeat_timeout_s = max(0.5, float(self.get_parameter("heartbeat_timeout_s").value))
        self._send_gcs_heartbeat = bool(self.get_parameter("send_gcs_heartbeat").value)

        self._aux_channel_map = {
            "led_1": int(self.get_parameter("lights1_servo_channel").value),
            "led_2": int(self.get_parameter("lights2_servo_channel").value),
            "servo_1": int(self.get_parameter("servo1_channel").value),
            "servo_2": int(self.get_parameter("servo2_channel").value),
            "servo_3": int(self.get_parameter("servo3_channel").value),
            "servo_4": int(self.get_parameter("servo4_channel").value),
            "dc_motor_1": int(self.get_parameter("dc_motor1_channel").value),
            "dc_motor_2": int(self.get_parameter("dc_motor2_channel").value),
        }

        self._invert_surge = bool(self.get_parameter("invert_surge").value)
        self._invert_sway = bool(self.get_parameter("invert_sway").value)
        self._invert_heave = bool(self.get_parameter("invert_heave").value)
        self._invert_yaw = bool(self.get_parameter("invert_yaw").value)

        self._mav_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._pilot_lock = threading.Lock()

        self._mav: Any = None
        self._target_system = 0
        self._target_component = 1
        self._streams_requested_for_target = 0

        self._telemetry = TelemetryState()
        self._latest_manual: ManualControlCommand = NEUTRAL_MANUAL_CONTROL
        self._latest_pilot_time = 0.0
        self._latest_aux_values: dict[str, int] = {}
        self._last_sent_aux_pwm: dict[int, int] = {}

        self._telemetry_pub = self.create_publisher(VehicleTelemetry, "/ardusub/telemetry", 10)
        self._pilot_sub = self.create_subscription(
            PilotInput, "/pilot_input", self._on_pilot_input, 10
        )
        self._command_srv = self.create_service(
            VehicleCommand, "/ardusub/command", self._on_vehicle_command
        )

        self._stop_event = threading.Event()
        self._reader_thread = threading.Thread(
            target=self._mavlink_reader_loop, name="mavlink_reader", daemon=True
        )
        self._reader_thread.start()

        self._control_timer = self.create_timer(
            1.0 / self._control_rate_hz, self._on_control_timer
        )
        self._telemetry_timer = self.create_timer(
            1.0 / self._telemetry_rate_hz, self._on_telemetry_timer
        )
        self._gcs_heartbeat_timer = self.create_timer(1.0, self._on_gcs_heartbeat_timer)

        self.get_logger().info(
            f"ArduSub MAVLink bridge listening/connecting on {self._connection_url}"
        )

    def _open_connection(self) -> Any:
        is_serial = self._connection_url.startswith("/") or self._connection_url.upper().startswith("COM")
        kwargs: dict[str, Any] = {
            "source_system": 255,
            "source_component": 190,
        }
        if is_serial:
            kwargs["baud"] = self._baudrate
        return mavutil.mavlink_connection(self._connection_url, **kwargs)

    def _close_connection(self) -> None:
        with self._mav_lock:
            if self._mav is not None:
                try:
                    self._mav.close()
                except Exception:
                    pass
                self._mav = None
            self._streams_requested_for_target = 0

    def _request_telemetry_streams(self, mav: Any, target_sys: int, target_comp: int) -> None:
        streams = [
            (MSG_ID_ATTITUDE, 100_000),
            (MSG_ID_VFR_HUD, 100_000),
            (MSG_ID_SYS_STATUS, 200_000),
            (MSG_ID_SCALED_PRESSURE2, 200_000),
        ]
        for msg_id, interval_us in streams:
            mav.mav.command_long_send(
                target_sys,
                target_comp,
                mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL,
                0,
                float(msg_id),
                float(interval_us),
                0.0,
                0.0,
                0.0,
                0.0,
                0.0,
            )

    def _mavlink_reader_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._mav_lock:
                mav = self._mav

            if mav is None:
                try:
                    new_mav = self._open_connection()
                    with self._mav_lock:
                        self._mav = new_mav
                    self.get_logger().info(
                        f"Opened MAVLink connection: {self._connection_url}"
                    )
                except Exception as exc:
                    self.get_logger().warning(
                        f"Waiting for MAVLink endpoint {self._connection_url}: {exc}",
                        throttle_duration_sec=5.0,
                    )
                    self._stop_event.wait(2.0)
                continue

            try:
                msg = mav.recv_match(blocking=True, timeout=0.1)
            except Exception as exc:
                self.get_logger().warning(f"MAVLink read error, reconnecting: {exc}")
                self._close_connection()
                self._stop_event.wait(1.0)
                continue

            if msg is None:
                continue

            msg_type = msg.get_type()
            if msg_type == "BAD_DATA":
                continue

            now = time.monotonic()
            if msg_type == "HEARTBEAT" and getattr(msg, "type", None) != MAV_TYPE_GCS:
                src_sys = int(msg.get_srcSystem())
                src_comp = int(msg.get_srcComponent()) or 1
                request_streams = False
                with self._mav_lock:
                    if src_sys > 0:
                        self._target_system = src_sys
                        self._target_component = src_comp
                        if self._streams_requested_for_target != src_sys:
                            self._streams_requested_for_target = src_sys
                            request_streams = True
                if request_streams:
                    self.get_logger().info(
                        f"Connected to ArduSub vehicle (sys={src_sys}, comp={src_comp})"
                    )
                    try:
                        with self._mav_lock:
                            if self._mav is not None:
                                self._request_telemetry_streams(self._mav, src_sys, src_comp)
                    except Exception as exc:
                        self.get_logger().warning(f"Failed to request telemetry streams: {exc}")

            if msg_type == "COMMAND_ACK":
                if int(msg.result) != mavutil.mavlink.MAV_RESULT_ACCEPTED:
                    self.get_logger().warning(
                        f"MAVLink command {msg.command} returned result={msg.result}"
                    )

            with self._state_lock:
                self._telemetry.update_from_mavlink_msg(msg, now)

    def _on_pilot_input(self, msg: PilotInput) -> None:
        cmd = pilot_input_to_manual_control(
            surge=int(msg.surge),
            sway=int(msg.sway),
            heave=int(msg.heave),
            yaw=int(msg.yaw),
            power_multiplier=int(msg.power_multiplier),
            surge_multiplier=int(msg.surge_multiplier),
            sway_multiplier=int(msg.sway_multiplier),
            heave_multiplier=int(msg.heave_multiplier),
            yaw_multiplier=int(msg.yaw_multiplier),
            heave_up=bool(msg.heave_up),
            heave_down=bool(msg.heave_down),
            invert_surge=self._invert_surge,
            invert_sway=self._invert_sway,
            invert_heave=self._invert_heave,
            invert_yaw=self._invert_yaw,
        )
        aux = {
            "led_1": int(msg.led_1_brightness),
            "led_2": int(msg.led_2_brightness),
            "servo_1": int(msg.servo_1_angle),
            "servo_2": int(msg.servo_2_angle),
            "servo_3": int(msg.servo_3_angle),
            "servo_4": int(msg.servo_4_angle),
            "dc_motor_1": int(msg.dc_motor_1),
            "dc_motor_2": int(msg.dc_motor_2),
        }
        with self._pilot_lock:
            self._latest_manual = cmd
            self._latest_aux_values = aux
            self._latest_pilot_time = time.monotonic()

    def _on_control_timer(self) -> None:
        now = time.monotonic()
        with self._pilot_lock:
            if self._latest_pilot_time > 0.0 and (now - self._latest_pilot_time) <= self._pilot_timeout_s:
                cmd = self._latest_manual
            else:
                cmd = NEUTRAL_MANUAL_CONTROL
            aux = dict(self._latest_aux_values)

        with self._mav_lock:
            mav = self._mav
            target_sys = self._target_system
            target_comp = self._target_component
            if mav is None or target_sys <= 0:
                return
            try:
                mav.mav.manual_control_send(target_sys, cmd.x, cmd.y, cmd.z, cmd.r, cmd.buttons)
                for key, channel in self._aux_channel_map.items():
                    if channel <= 0 or key not in aux:
                        continue
                    pwm = byte_to_pwm(aux[key])
                    if self._last_sent_aux_pwm.get(channel) != pwm:
                        mav.mav.command_long_send(
                            target_sys,
                            target_comp,
                            mavutil.mavlink.MAV_CMD_DO_SET_SERVO,
                            0,
                            float(channel),
                            float(pwm),
                            0.0,
                            0.0,
                            0.0,
                            0.0,
                            0.0,
                        )
                        self._last_sent_aux_pwm[channel] = pwm
            except Exception as exc:
                self.get_logger().warning(
                    f"Failed sending MAVLink control: {exc}", throttle_duration_sec=2.0
                )

    def _on_gcs_heartbeat_timer(self) -> None:
        if not self._send_gcs_heartbeat:
            return
        with self._mav_lock:
            if self._mav is None:
                return
            try:
                self._mav.mav.heartbeat_send(
                    mavutil.mavlink.MAV_TYPE_GCS,
                    mavutil.mavlink.MAV_AUTOPILOT_INVALID,
                    0,
                    0,
                    mavutil.mavlink.MAV_STATE_ACTIVE,
                )
            except Exception as exc:
                self.get_logger().warning(
                    f"Failed sending GCS heartbeat: {exc}", throttle_duration_sec=5.0
                )

    def _on_telemetry_timer(self) -> None:
        now = time.monotonic()
        with self._state_lock:
            if (
                self._telemetry.connected
                and (now - self._telemetry.last_heartbeat_time) > self._heartbeat_timeout_s
            ):
                self._telemetry.connected = False

            msg = VehicleTelemetry()
            msg.connected = self._telemetry.connected
            msg.armed = self._telemetry.armed
            msg.flight_mode = self._telemetry.flight_mode
            msg.custom_mode = self._telemetry.custom_mode
            msg.depth_m = float(self._telemetry.depth_m)
            msg.heading_deg = float(self._telemetry.heading_deg)
            msg.pitch_deg = float(self._telemetry.pitch_deg)
            msg.roll_deg = float(self._telemetry.roll_deg)
            msg.battery_voltage_v = float(self._telemetry.battery_voltage_v)
            msg.battery_current_a = float(self._telemetry.battery_current_a)
            msg.battery_remaining_pct = int(self._telemetry.battery_remaining_pct)
            msg.water_temp_c = float(self._telemetry.water_temp_c)
            msg.last_status_text = self._telemetry.last_status_text

        self._telemetry_pub.publish(msg)

    def _on_vehicle_command(
        self, request: VehicleCommand.Request, response: VehicleCommand.Response
    ) -> VehicleCommand.Response:
        cmd = request.command.strip().lower()
        arg = request.arg.strip()

        with self._mav_lock:
            mav = self._mav
            target_sys = self._target_system
            target_comp = self._target_component

            if mav is None or target_sys <= 0:
                response.success = False
                response.message = "No active MAVLink vehicle connection"
                return response

            try:
                if cmd == "arm":
                    mav.mav.command_long_send(
                        target_sys,
                        target_comp,
                        mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
                        0,
                        1.0,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                    )
                    response.success = True
                    response.message = "Sent ARM command"
                    return response

                if cmd == "disarm":
                    mav.mav.command_long_send(
                        target_sys,
                        target_comp,
                        mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
                        0,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                    )
                    response.success = True
                    response.message = "Sent DISARM command"
                    return response

                if cmd == "force_disarm":
                    mav.mav.command_long_send(
                        target_sys,
                        target_comp,
                        mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
                        0,
                        0.0,
                        float(ARDUPILOT_FORCE_ARM_DISARM_MAGIC),
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                    )
                    response.success = True
                    response.message = "Sent FORCE DISARM command"
                    return response

                if cmd == "set_mode":
                    mode_id = resolve_mode_id(arg)
                    if mode_id is None:
                        response.success = False
                        response.message = f"Unknown ArduSub mode: '{arg}'"
                        return response
                    mav.mav.command_long_send(
                        target_sys,
                        target_comp,
                        mavutil.mavlink.MAV_CMD_DO_SET_MODE,
                        0,
                        float(mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED),
                        float(mode_id),
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                    )
                    response.success = True
                    response.message = f"Sent SET_MODE ({arg.upper()} = {mode_id})"
                    return response

                response.success = False
                response.message = f"Unknown command: '{request.command}'"
                return response
            except Exception as exc:
                response.success = False
                response.message = f"MAVLink send failed: {exc}"
                return response

    def destroy_node(self) -> bool:
        self._stop_event.set()
        if self._reader_thread.is_alive():
            self._reader_thread.join(timeout=1.5)
        self._close_connection()
        return super().destroy_node()


def main(args: list[str] | None = None) -> None:
    rclpy.init(args=args)
    node = ArduSubBridgeNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
