"""Unit tests for pure-Python ArduSub MAVLink protocol helpers."""

import math
from types import SimpleNamespace

from ardusub_bridge.ardusub_protocol import (
    NEUTRAL_MANUAL_CONTROL,
    TelemetryState,
    byte_to_pwm,
    mode_id_to_name,
    pilot_input_to_manual_control,
    resolve_mode_id,
)


def _fake_msg(msg_type: str, **kwargs):
    ns = SimpleNamespace(**kwargs)
    ns.get_type = lambda: msg_type
    return ns


def test_neutral_manual_control_has_500_heave():
    cmd = pilot_input_to_manual_control(0, 0, 0, 0)
    assert cmd == NEUTRAL_MANUAL_CONTROL
    assert cmd.z == 500


def test_pilot_input_scaling_and_clamping():
    cmd = pilot_input_to_manual_control(
        surge=100,
        sway=-50,
        heave=50,
        yaw=25,
        power_multiplier=50,
        surge_multiplier=100,
        sway_multiplier=100,
        heave_multiplier=100,
        yaw_multiplier=100,
    )
    assert cmd.x == 500
    assert cmd.y == -250
    assert cmd.z == 625
    assert cmd.r == 125

    clamped = pilot_input_to_manual_control(
        surge=127,
        sway=-128,
        heave=127,
        yaw=-128,
        power_multiplier=100,
    )
    assert clamped.x == 1000
    assert clamped.y == -1000
    assert clamped.z == 1000
    assert clamped.r == -1000


def test_heave_buttons_override_and_inversion():
    cmd_up = pilot_input_to_manual_control(0, 0, -50, 0, heave_up=True)
    assert cmd_up.z == 1000

    cmd_down = pilot_input_to_manual_control(0, 0, 50, 0, heave_down=True)
    assert cmd_down.z == 0

    inverted = pilot_input_to_manual_control(
        surge=50,
        sway=50,
        heave=50,
        yaw=50,
        invert_surge=True,
        invert_sway=True,
        invert_heave=True,
        invert_yaw=True,
    )
    assert inverted.x == -500
    assert inverted.y == -500
    assert inverted.z == 250
    assert inverted.r == -500


def test_mode_resolution():
    assert resolve_mode_id("manual") == 19
    assert resolve_mode_id("ALT_HOLD") == 2
    assert resolve_mode_id("depth_hold") == 2
    assert resolve_mode_id("stabilize") == 0
    assert resolve_mode_id("nonexistent") is None
    assert mode_id_to_name(2) == "ALT_HOLD"
    assert mode_id_to_name(99) == "UNKNOWN(99)"


def test_byte_to_pwm():
    assert byte_to_pwm(0) == 1100
    assert byte_to_pwm(255) == 1900
    assert 1495 <= byte_to_pwm(127) <= 1505


def test_telemetry_state_updates():
    state = TelemetryState()

    # GCS heartbeat must be ignored
    assert not state.update_from_mavlink_msg(
        _fake_msg("HEARTBEAT", type=6, base_mode=0, custom_mode=0), now=1.0
    )
    assert not state.connected

    # Vehicle heartbeat (armed + ALT_HOLD=2)
    assert state.update_from_mavlink_msg(
        _fake_msg("HEARTBEAT", type=12, base_mode=128 | 1, custom_mode=2), now=2.0
    )
    assert state.connected
    assert state.armed
    assert state.custom_mode == 2
    assert state.flight_mode == "ALT_HOLD"

    # ATTITUDE before VFR_HUD sets fallback heading
    assert state.update_from_mavlink_msg(
        _fake_msg("ATTITUDE", roll=math.radians(5.0), pitch=math.radians(-3.0), yaw=-math.pi / 2),
        now=2.1,
    )
    assert math.isclose(state.roll_deg, 5.0, rel_tol=1e-4)
    assert math.isclose(state.pitch_deg, -3.0, rel_tol=1e-4)
    assert math.isclose(state.heading_deg, 270.0, rel_tol=1e-4)

    # VFR_HUD overrides depth and heading
    assert state.update_from_mavlink_msg(
        _fake_msg("VFR_HUD", heading=125, alt=-3.5), now=2.2
    )
    assert state.heading_deg == 125.0
    assert math.isclose(state.depth_m, 3.5, rel_tol=1e-5)

    # SYS_STATUS battery
    assert state.update_from_mavlink_msg(
        _fake_msg("SYS_STATUS", voltage_battery=15200, current_battery=845, battery_remaining=78),
        now=2.3,
    )
    assert math.isclose(state.battery_voltage_v, 15.2, rel_tol=1e-5)
    assert math.isclose(state.battery_current_a, 8.45, rel_tol=1e-5)
    assert state.battery_remaining_pct == 78

    # SCALED_PRESSURE2 temperature
    assert state.update_from_mavlink_msg(
        _fake_msg("SCALED_PRESSURE2", temperature=1425), now=2.4
    )
    assert math.isclose(state.water_temp_c, 14.25, rel_tol=1e-5)

    # STATUSTEXT
    assert state.update_from_mavlink_msg(
        _fake_msg("STATUSTEXT", text=b"PreArm: Ready to arm\x00\x00"), now=2.5
    )
    assert state.last_status_text == "PreArm: Ready to arm"
