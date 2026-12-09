"""Pure-Python ArduSub MAVLink protocol mapping and telemetry state helpers."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

MAV_TYPE_GCS = 6
MAV_MODE_FLAG_SAFETY_ARMED = 128

MODE_NAME_TO_ID: dict[str, int] = {
    "STABILIZE": 0,
    "ACRO": 1,
    "ALT_HOLD": 2,
    "AUTO": 3,
    "GUIDED": 4,
    "CIRCLE": 7,
    "SURFACE": 9,
    "POSHOLD": 16,
    "MANUAL": 19,
}

MODE_ALIASES: dict[str, int] = {
    "DEPTH_HOLD": MODE_NAME_TO_ID["ALT_HOLD"],
    "ALTHOLD": MODE_NAME_TO_ID["ALT_HOLD"],
    "POS_HOLD": MODE_NAME_TO_ID["POSHOLD"],
}

MODE_ID_TO_NAME: dict[int, str] = {
    mode_id: name for name, mode_id in MODE_NAME_TO_ID.items()
}


@dataclass(frozen=True)
class ManualControlCommand:
    """MAVLink MANUAL_CONTROL payload values for ArduSub."""

    x: int
    y: int
    z: int
    r: int
    buttons: int = 0


# ArduSub MANUAL_CONTROL z (heave) uses 0..1000 with 500 as neutral.
NEUTRAL_MANUAL_CONTROL = ManualControlCommand(x=0, y=0, z=500, r=0, buttons=0)


def resolve_mode_id(mode_name: str) -> int | None:
    """Resolve an ArduSub flight mode name or alias to its custom_mode ID."""
    normalized = mode_name.strip().upper().replace(" ", "_").replace("-", "_")
    if normalized in MODE_NAME_TO_ID:
        return MODE_NAME_TO_ID[normalized]
    return MODE_ALIASES.get(normalized)


def mode_id_to_name(mode_id: int) -> str:
    """Return a human-readable flight mode name for an ArduSub custom_mode ID."""
    return MODE_ID_TO_NAME.get(mode_id, f"UNKNOWN({mode_id})")


def clamp(value: float, low: float, high: float) -> float:
    """Clamp a numeric value to [low, high]."""
    return max(low, min(high, value))


def byte_to_pwm(value: int, min_pwm: int = 1100, max_pwm: int = 1900) -> int:
    """Map an 8-bit unsigned value [0, 255] linearly to PWM microseconds."""
    clamped = int(clamp(value, 0, 255))
    return round(min_pwm + (clamped / 255.0) * (max_pwm - min_pwm))


def _normalize_axis(
    raw_value: int,
    axis_multiplier: int,
    power_multiplier: int,
    invert: bool,
) -> float:
    scaled = (raw_value / 100.0) * (axis_multiplier / 100.0) * (power_multiplier / 100.0)
    if invert:
        scaled = -scaled
    return clamp(scaled, -1.0, 1.0)


def pilot_input_to_manual_control(
    surge: int,
    sway: int,
    heave: int,
    yaw: int,
    power_multiplier: int = 100,
    surge_multiplier: int = 100,
    sway_multiplier: int = 100,
    heave_multiplier: int = 100,
    yaw_multiplier: int = 100,
    heave_up: bool = False,
    heave_down: bool = False,
    invert_surge: bool = False,
    invert_sway: bool = False,
    invert_heave: bool = False,
    invert_yaw: bool = False,
) -> ManualControlCommand:
    """Convert PilotInput axis values and multipliers into a MAVLink MANUAL_CONTROL command."""
    effective_heave = heave
    if heave_up or heave_down:
        effective_heave = (int(bool(heave_up)) - int(bool(heave_down))) * 100

    surge_norm = _normalize_axis(surge, surge_multiplier, power_multiplier, invert_surge)
    sway_norm = _normalize_axis(sway, sway_multiplier, power_multiplier, invert_sway)
    heave_norm = _normalize_axis(effective_heave, heave_multiplier, power_multiplier, invert_heave)
    yaw_norm = _normalize_axis(yaw, yaw_multiplier, power_multiplier, invert_yaw)

    x = int(round(surge_norm * 1000.0))
    y = int(round(sway_norm * 1000.0))
    z = int(clamp(round(500.0 + heave_norm * 500.0), 0, 1000))
    r = int(round(yaw_norm * 1000.0))
    return ManualControlCommand(x=x, y=y, z=z, r=r, buttons=0)


@dataclass
class TelemetryState:
    """Latest decoded ArduSub telemetry snapshot."""

    connected: bool = False
    armed: bool = False
    flight_mode: str = "UNKNOWN"
    custom_mode: int = 0
    depth_m: float = 0.0
    heading_deg: float = 0.0
    pitch_deg: float = 0.0
    roll_deg: float = 0.0
    battery_voltage_v: float = 0.0
    battery_current_a: float = 0.0
    battery_remaining_pct: int = -1
    water_temp_c: float = 0.0
    last_status_text: str = ""
    last_heartbeat_time: float = 0.0
    _has_vfr_heading: bool = False

    def update_from_mavlink_msg(self, msg: Any, now: float) -> bool:
        """Update telemetry state from a pymavlink message. Returns True if relevant."""
        msg_type = msg.get_type()

        if msg_type == "HEARTBEAT":
            if getattr(msg, "type", None) == MAV_TYPE_GCS:
                return False
            self.connected = True
            self.last_heartbeat_time = now
            self.armed = bool(int(msg.base_mode) & MAV_MODE_FLAG_SAFETY_ARMED)
            self.custom_mode = int(msg.custom_mode)
            self.flight_mode = mode_id_to_name(self.custom_mode)
            return True

        if msg_type == "VFR_HUD":
            self.heading_deg = float(msg.heading)
            self._has_vfr_heading = True
            self.depth_m = -float(msg.alt)
            return True

        if msg_type == "ATTITUDE":
            self.roll_deg = math.degrees(float(msg.roll))
            self.pitch_deg = math.degrees(float(msg.pitch))
            if not self._has_vfr_heading:
                self.heading_deg = (math.degrees(float(msg.yaw)) + 360.0) % 360.0
            return True

        if msg_type == "SYS_STATUS":
            voltage_mv = int(msg.voltage_battery)
            if voltage_mv != 65535:
                self.battery_voltage_v = voltage_mv / 1000.0
            current_ca = int(msg.current_battery)
            if current_ca != -1:
                self.battery_current_a = current_ca / 100.0
            self.battery_remaining_pct = int(msg.battery_remaining)
            return True

        if msg_type == "SCALED_PRESSURE2":
            self.water_temp_c = float(msg.temperature) / 100.0
            return True

        if msg_type == "STATUSTEXT":
            raw_text = msg.text
            if isinstance(raw_text, (bytes, bytearray)):
                text = raw_text.decode("utf-8", errors="replace")
            else:
                text = str(raw_text)
            cleaned = text.rstrip("\x00").strip()
            if cleaned:
                self.last_status_text = cleaned
            return True

        return False
