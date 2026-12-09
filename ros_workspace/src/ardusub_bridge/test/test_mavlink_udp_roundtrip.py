"""Real pymavlink UDP round-trip integration test for ArduSubBridgeNode."""

from __future__ import annotations

import importlib
import math
import socket
import sys
import time
from types import ModuleType, SimpleNamespace

import pytest

mavutil = pytest.importorskip("pymavlink.mavutil")


def _install_ros_stubs(monkeypatch: pytest.MonkeyPatch) -> None:
    """Install minimal rclpy and eer_interfaces stubs when ROS 2 is not installed."""
    if "rclpy" in sys.modules:
        return

    class _FakeLogger:
        def info(self, *_args, **_kwargs) -> None:
            pass

        def warning(self, *_args, **_kwargs) -> None:
            pass

        def error(self, *_args, **_kwargs) -> None:
            pass

    class _FakePublisher:
        def __init__(self) -> None:
            self.messages = []

        def publish(self, msg) -> None:
            self.messages.append(msg)

    class _FakeNode:
        def __init__(self, name: str) -> None:
            self._name = name
            self._params: dict[str, object] = {}
            self._logger = _FakeLogger()
            self.publishers: list[tuple[str, _FakePublisher]] = []

        def declare_parameter(self, name: str, default_value) -> None:
            self._params[name] = default_value

        def get_parameter(self, name: str):
            return SimpleNamespace(value=self._params[name])

        def create_publisher(self, _msg_type, topic: str, _qos: int) -> _FakePublisher:
            pub = _FakePublisher()
            self.publishers.append((topic, pub))
            return pub

        def create_subscription(self, _msg_type, _topic: str, _cb, _qos: int):
            return SimpleNamespace()

        def create_service(self, _srv_type, _name: str, _cb):
            return SimpleNamespace()

        def create_timer(self, _period: float, _cb):
            return SimpleNamespace()

        def get_logger(self) -> _FakeLogger:
            return self._logger

        def destroy_node(self) -> bool:
            return True

    rclpy_mod = ModuleType("rclpy")
    rclpy_mod.init = lambda args=None: None
    rclpy_mod.spin = lambda node: None
    rclpy_mod.shutdown = lambda: None
    rclpy_mod.ok = lambda: False

    rclpy_node_mod = ModuleType("rclpy.node")
    rclpy_node_mod.Node = _FakeNode
    rclpy_mod.node = rclpy_node_mod

    class _PilotInput:
        def __init__(self) -> None:
            self.surge = 0
            self.sway = 0
            self.heave = 0
            self.pitch = 0
            self.yaw = 0
            self.roll = 0
            self.dc_motor_1 = 0
            self.dc_motor_2 = 0
            self.power_multiplier = 100
            self.surge_multiplier = 100
            self.sway_multiplier = 100
            self.heave_multiplier = 100
            self.pitch_multiplier = 100
            self.yaw_multiplier = 100
            self.roll_multiplier = 100
            self.servo_1_angle = 0
            self.servo_2_angle = 0
            self.servo_3_angle = 0
            self.servo_4_angle = 0
            self.led_1_brightness = 0
            self.led_2_brightness = 0
            self.heave_up = False
            self.heave_down = False

    class _VehicleTelemetry:
        def __init__(self) -> None:
            self.connected = False
            self.armed = False
            self.flight_mode = ""
            self.custom_mode = 0
            self.depth_m = 0.0
            self.heading_deg = 0.0
            self.pitch_deg = 0.0
            self.roll_deg = 0.0
            self.battery_voltage_v = 0.0
            self.battery_current_a = 0.0
            self.battery_remaining_pct = -1
            self.water_temp_c = 0.0
            self.last_status_text = ""

    class _VehicleCommand:
        class Request:
            def __init__(self, command: str = "", arg: str = "") -> None:
                self.command = command
                self.arg = arg

        class Response:
            def __init__(self) -> None:
                self.success = False
                self.message = ""

    eer_mod = ModuleType("eer_interfaces")
    eer_msg_mod = ModuleType("eer_interfaces.msg")
    eer_msg_mod.PilotInput = _PilotInput
    eer_msg_mod.VehicleTelemetry = _VehicleTelemetry
    eer_srv_mod = ModuleType("eer_interfaces.srv")
    eer_srv_mod.VehicleCommand = _VehicleCommand
    eer_mod.msg = eer_msg_mod
    eer_mod.srv = eer_srv_mod

    monkeypatch.setitem(sys.modules, "rclpy", rclpy_mod)
    monkeypatch.setitem(sys.modules, "rclpy.node", rclpy_node_mod)
    monkeypatch.setitem(sys.modules, "eer_interfaces", eer_mod)
    monkeypatch.setitem(sys.modules, "eer_interfaces.msg", eer_msg_mod)
    monkeypatch.setitem(sys.modules, "eer_interfaces.srv", eer_srv_mod)


def _free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for(predicate, timeout_s: float = 3.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError("Timed out waiting for condition")


def _recv_matching(conn, predicate, timeout_s: float = 3.0):
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        msg = conn.recv_match(blocking=True, timeout=0.1)
        if msg is not None and msg.get_type() != "BAD_DATA" and predicate(msg):
            return msg
    raise AssertionError("Timed out waiting for expected MAVLink message")


def test_mavlink_udp_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_ros_stubs(monkeypatch)

    mod = importlib.import_module("ardusub_bridge.mavlink_bridge_node")
    eer_msg = importlib.import_module("eer_interfaces.msg")
    eer_srv = importlib.import_module("eer_interfaces.srv")

    port = _free_udp_port()
    monkeypatch.setattr(
        mod.ArduSubBridgeNode,
        "get_parameter",
        lambda self, name: SimpleNamespace(
            value=f"udpin:127.0.0.1:{port}" if name == "connection_url" else self._params[name]
        ),
    )

    node = mod.ArduSubBridgeNode()
    mock_pixhawk = mavutil.mavlink_connection(
        f"udpout:127.0.0.1:{port}",
        source_system=1,
        source_component=1,
    )

    try:
        # Wait until node opens its udpin socket before transmitting packets
        _wait_for(lambda: node._mav is not None)

        # 1. Mock Pixhawk sends HEARTBEAT (Submarine, armed, ALT_HOLD=2) + telemetry
        mock_pixhawk.mav.heartbeat_send(
            mavutil.mavlink.MAV_TYPE_SUBMARINE,
            mavutil.mavlink.MAV_AUTOPILOT_ARDUPILOTMEGA,
            mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED | mavutil.mavlink.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED,
            2,
            mavutil.mavlink.MAV_STATE_ACTIVE,
        )
        _wait_for(lambda: node._target_system == 1)

        mock_pixhawk.mav.vfr_hud_send(0.0, 0.0, 125, 0, -3.5, 0.0)
        mock_pixhawk.mav.attitude_send(0, 0.1, -0.05, 0.0, 0.0, 0.0, 0.0)
        mock_pixhawk.mav.sys_status_send(0, 0, 0, 0, 15200, 850, 80, 0, 0, 0, 0, 0, 0)
        mock_pixhawk.mav.scaled_pressure2_send(0, 1013.25, 0.0, 1425)
        mock_pixhawk.mav.statustext_send(
            mavutil.mavlink.MAV_SEVERITY_INFO, b"ArduSub Ready"
        )

        _wait_for(lambda: node._telemetry.last_status_text == "ArduSub Ready")

        # 2. Verify published VehicleTelemetry
        node._on_telemetry_timer()
        telemetry_pub = dict(node.publishers)["/ardusub/telemetry"]
        assert telemetry_pub.messages
        telem = telemetry_pub.messages[-1]
        assert telem.connected is True
        assert telem.armed is True
        assert telem.flight_mode == "ALT_HOLD"
        assert math.isclose(telem.depth_m, 3.5, rel_tol=1e-4)
        assert telem.heading_deg == 125.0
        assert math.isclose(telem.battery_voltage_v, 15.2, rel_tol=1e-4)
        assert math.isclose(telem.water_temp_c, 14.25, rel_tol=1e-4)
        assert telem.last_status_text == "ArduSub Ready"

        # 3. Verify /ardusub/command set_mode -> MANUAL (19)
        resp = node._on_vehicle_command(
            eer_srv.VehicleCommand.Request("set_mode", "MANUAL"),
            eer_srv.VehicleCommand.Response(),
        )
        assert resp.success is True
        mode_cmd = _recv_matching(
            mock_pixhawk,
            lambda m: m.get_type() == "COMMAND_LONG"
            and m.command == mavutil.mavlink.MAV_CMD_DO_SET_MODE,
        )
        assert mode_cmd.param2 == 19.0

        # 4. Verify disarm and force_disarm
        resp = node._on_vehicle_command(
            eer_srv.VehicleCommand.Request("disarm", ""),
            eer_srv.VehicleCommand.Response(),
        )
        assert resp.success is True
        disarm_cmd = _recv_matching(
            mock_pixhawk,
            lambda m: m.get_type() == "COMMAND_LONG"
            and m.command == mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM
            and m.param2 == 0.0,
        )
        assert disarm_cmd.param1 == 0.0

        resp = node._on_vehicle_command(
            eer_srv.VehicleCommand.Request("force_disarm", ""),
            eer_srv.VehicleCommand.Response(),
        )
        assert resp.success is True
        force_cmd = _recv_matching(
            mock_pixhawk,
            lambda m: m.get_type() == "COMMAND_LONG"
            and m.command == mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM
            and m.param2 == 21196.0,
        )
        assert force_cmd.param1 == 0.0

        # 5. Verify PilotInput -> MANUAL_CONTROL + DO_SET_SERVO
        pilot = eer_msg.PilotInput()
        pilot.surge = 50
        pilot.heave = 50
        pilot.led_1_brightness = 255
        node._on_pilot_input(pilot)
        node._on_control_timer()

        manual_msg = _recv_matching(
            mock_pixhawk, lambda m: m.get_type() == "MANUAL_CONTROL"
        )
        assert manual_msg.x == 500
        assert manual_msg.y == 0
        assert manual_msg.z == 750
        assert manual_msg.r == 0

        servo_msg = _recv_matching(
            mock_pixhawk,
            lambda m: m.get_type() == "COMMAND_LONG"
            and m.command == mavutil.mavlink.MAV_CMD_DO_SET_SERVO,
        )
        assert servo_msg.param1 == 9.0
        assert servo_msg.param2 == 1900.0

        # 6. Verify pilot timeout sends neutral MANUAL_CONTROL (z=500)
        node._latest_pilot_time -= 5.0
        node._on_control_timer()
        neutral_msg = _recv_matching(
            mock_pixhawk, lambda m: m.get_type() == "MANUAL_CONTROL"
        )
        assert neutral_msg.x == 0
        assert neutral_msg.y == 0
        assert neutral_msg.z == 500
        assert neutral_msg.r == 0
    finally:
        mock_pixhawk.close()
        node.destroy_node()
