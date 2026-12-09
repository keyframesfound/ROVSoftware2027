#ifndef ROS_HPP
#define ROS_HPP

#include "rclcpp/rclcpp.hpp"
#include "eer_interfaces/srv/list_config.hpp"
#include "eer_interfaces/msg/save_config.hpp"
#include "eer_interfaces/msg/pilot_input.hpp"
#include "eer_interfaces/msg/vehicle_telemetry.hpp"
#include "eer_interfaces/srv/vehicle_command.hpp"
#include <cstdint>
#include <mutex>
#include <string>
#include "Power.hpp"

class SaveConfigPublisher : public rclcpp::Node {
    public:
        SaveConfigPublisher() : Node("save_config_publisher") {
            publisher_ = this->create_publisher<eer_interfaces::msg::SaveConfig>("/save_config", 10);
        }

        void saveConfig(const std::string & name, const std::string & data) {
            auto msg = eer_interfaces::msg::SaveConfig();
            msg.name = name;
            msg.data = data;
            publisher_->publish(msg);
        }

    private:
        rclcpp::Publisher<eer_interfaces::msg::SaveConfig>::SharedPtr publisher_;
};

class PilotInputPublisher : public rclcpp::Node {
    public:
        PilotInputPublisher() : Node("pilot_input_publisher") {
            publisher_ = this->create_publisher<eer_interfaces::msg::PilotInput>("/pilot_input", 10);
        }

        void sendInput(const Power& power,
        const int& surge,
        const int& sway,
        const int& heave,
        const int& yaw,
        const int& roll,
        const int& DCmotor_1,
        const int& DCmotor_2,
        const int& LED1Brightness,
        const int& LED2Brightness,
        const int& Servo1Angle,
        const int& Servo2Angle,
        const int& Servo3Angle,
        const int& Servo4Angle,
        const bool& configurationMode,
        const int& configurationModeThrusterNumber)
        {
            // THIS MUST MATCH THE ORDER IN main.cpp
            auto msg = eer_interfaces::msg::PilotInput();
            msg.surge = surge;
            msg.sway = sway;
            msg.heave = heave;
            msg.yaw = yaw;
            msg.roll = roll;

            msg.power_multiplier = power.power;
            msg.surge_multiplier = power.surge;
            msg.sway_multiplier = power.sway;
            msg.heave_multiplier = power.heave;
            msg.roll_multiplier = power.roll;
            msg.yaw_multiplier = power.yaw;

            msg.led_1_brightness = LED1Brightness;
            msg.led_2_brightness = LED2Brightness;

            msg.dc_motor_1 = DCmotor_1;
            msg.dc_motor_2 = DCmotor_2;

            msg.servo_1_angle = Servo1Angle;
            msg.servo_2_angle = Servo2Angle;
            msg.servo_3_angle = Servo3Angle;
            msg.servo_4_angle = Servo4Angle;

            msg.configuration_mode = configurationMode;
            msg.configuration_mode_thruster_number = configurationModeThrusterNumber;
            publisher_->publish(msg);
            // ########################
            // Add more inputs to this function
            // ########################
        }

    private:
        rclcpp::Publisher<eer_interfaces::msg::PilotInput>::SharedPtr publisher_;
};

std::array<std::vector<std::string>, 2> getConfigs() {
    auto node = rclcpp::Node::make_shared("list_configs_client");
    auto client = node->create_client<eer_interfaces::srv::ListConfig>("list_configs");
    auto request = std::make_shared<eer_interfaces::srv::ListConfig::Request>();
  
    while (!client->wait_for_service(1s)) {
        if (!rclcpp::ok()) {
            RCLCPP_ERROR(rclcpp::get_logger("rclcpp"), "Interrupted while waiting for the service. Exiting.");
            return std::array<std::vector<std::string>, 2>();
        }
        RCLCPP_INFO(rclcpp::get_logger("rclcpp"), "service not available, waiting again...");
    }

    std::array<std::vector<std::string>, 2> output;
  
    auto result = client->async_send_request(request);
    if (rclcpp::spin_until_future_complete(node, result) == rclcpp::FutureReturnCode::SUCCESS) {
        auto response = result.get();
        output[0] = response->names;
        output[1] = response->configs;
        for (const auto & config : response->configs) {
            RCLCPP_INFO(rclcpp::get_logger("rclcpp"), "Config: %s", config.c_str());
        }
    } else {
        RCLCPP_ERROR(rclcpp::get_logger("rclcpp"), "Failed to call service list_configs");
    }

    return output;
}

struct ArduSubTelemetryData {
    bool has_data = false;
    bool connected = false;
    bool armed = false;
    std::string flight_mode = "DISCONNECTED";
    uint32_t custom_mode = 0;
    float depth_m = 0.0f;
    float heading_deg = 0.0f;
    float pitch_deg = 0.0f;
    float roll_deg = 0.0f;
    float battery_voltage_v = 0.0f;
    float battery_current_a = 0.0f;
    int battery_remaining_pct = -1;
    float water_temp_c = 0.0f;
    std::string last_status_text;
    std::string last_command_feedback;
};

class ArduSubClientNode : public rclcpp::Node {
    public:
        ArduSubClientNode() : Node("ardusub_frontend_client") {
            telemetry_sub_ = this->create_subscription<eer_interfaces::msg::VehicleTelemetry>(
                "/ardusub/telemetry",
                10,
                [this](const eer_interfaces::msg::VehicleTelemetry::SharedPtr msg) {
                    std::lock_guard<std::mutex> lock(mutex_);
                    telemetry_.has_data = true;
                    telemetry_.connected = msg->connected;
                    telemetry_.armed = msg->armed;
                    telemetry_.flight_mode = msg->flight_mode;
                    telemetry_.custom_mode = msg->custom_mode;
                    telemetry_.depth_m = msg->depth_m;
                    telemetry_.heading_deg = msg->heading_deg;
                    telemetry_.pitch_deg = msg->pitch_deg;
                    telemetry_.roll_deg = msg->roll_deg;
                    telemetry_.battery_voltage_v = msg->battery_voltage_v;
                    telemetry_.battery_current_a = msg->battery_current_a;
                    telemetry_.battery_remaining_pct = static_cast<int>(msg->battery_remaining_pct);
                    telemetry_.water_temp_c = msg->water_temp_c;
                    telemetry_.last_status_text = msg->last_status_text;
                });
            command_client_ = this->create_client<eer_interfaces::srv::VehicleCommand>("/ardusub/command");
        }

        void sendCommand(const std::string& command, const std::string& arg = "") {
            if (!command_client_->service_is_ready()) {
                std::lock_guard<std::mutex> lock(mutex_);
                telemetry_.last_command_feedback = "ArduSub bridge not connected";
                return;
            }
            auto request = std::make_shared<eer_interfaces::srv::VehicleCommand::Request>();
            request->command = command;
            request->arg = arg;
            command_client_->async_send_request(
                request,
                [this](rclcpp::Client<eer_interfaces::srv::VehicleCommand>::SharedFuture future) {
                    const auto response = future.get();
                    std::lock_guard<std::mutex> lock(mutex_);
                    telemetry_.last_command_feedback = response->message;
                });
        }

        ArduSubTelemetryData getTelemetry() const {
            std::lock_guard<std::mutex> lock(mutex_);
            return telemetry_;
        }

    private:
        mutable std::mutex mutex_;
        ArduSubTelemetryData telemetry_;
        rclcpp::Subscription<eer_interfaces::msg::VehicleTelemetry>::SharedPtr telemetry_sub_;
        rclcpp::Client<eer_interfaces::srv::VehicleCommand>::SharedPtr command_client_;
};

#endif