# WiFi Fan Controller - Example Configurations

This directory contains example configurations showing how to use the hardware packages.

## Basic Examples

Simple configurations that get you started quickly:

- **`basic-rev-1.0.yaml`** - Minimal config for Hardware Revision 1.0 (ESP32)
- **`basic-rev-2.0.yaml`** - Minimal config for Hardware Revision 2.0 (ESP32-S2)
- **`basic-rev-3.0.yaml`** - Minimal config for Hardware Revision 3.0 (ESP32-S2)
- **`basic-rev-3.1.yaml`** - Minimal config for Hardware Revision 3.1 (ESP32-S2 with RGB LEDs)

## Advanced Examples

Examples showing additional features and modules:

- **`with-rpm-pi-control-rev-3.1.yaml`** - Shows how to use the RPM PI control module for precise fan speed regulation with deadband and I-term reset
- **`with-rgb-status-leds-rev-3.1.yaml`** - Shows how to use the RGB status LED module for visual fan speed feedback
- **`with-temperature-curve-rev-3.1.yaml`** - Shows how to use the temperature curve module for flexible multi-point fan control (recommended!)
- **`with-temperature-control-rev-3.1.yaml`** - Shows how to use temperature control modules (linear/PID) for automatic fan speed adjustment
- **`with-temperature-curve-external-sensor-rev-3.1.yaml`** - Shows how to drive the temperature curve from an external Qwiic BME680 instead of the onboard sensor, via `temperature_sensor_id`
- **`standalone-humidity-curve-rev-3.3.yaml`** - Standalone Rev 3.3 config without Home Assistant that drives the fans from the onboard humidity sensor through the temperature curve module, adjustable in the built-in web UI

## Usage

1. Copy one of the example files to your ESPHome configuration directory
2. Rename it to match your device (e.g., `my-fancontroller.yaml`)
3. Create a `secrets.yaml` file with your WiFi credentials and an API encryption key:
   ```yaml
   wifi_ssid: "Your WiFi SSID"
   wifi_password: "Your WiFi Password"
   api_key: "Your 32-byte base64 key"
   ```

   The `api_key` encrypts the Home Assistant API. The examples' OTA entry reuses the
   same key through `encryption: {}`, so there is no separate OTA password. Generate a
   key with `openssl rand -base64 32` (or use the random key shown on the ESPHome
   native API documentation page). Home Assistant asks for this key when you add the
   device. The standalone examples have no `api:` block and do not need it.
4. Customize the configuration to your needs
5. Flash to your device using ESPHome

## Hardware Packages

All examples use hardware packages located in the root directory:

- `hardware-rev-1.0.yaml` - ESP32 board configuration
- `hardware-rev-2.0.yaml` - ESP32-S2 board configuration
- `hardware-rev-3.0.yaml` - ESP32-S2 with monochromatic status LED
- `hardware-rev-3.1.yaml` - ESP32-S2 with RGB status LEDs

## Optional Modules

Additional functionality can be added via modules in the `modules/` directory:

- `modules/rpm_pi_control.yaml` - PI controller for precise RPM regulation with deadband and I-term reset features
- `modules/rpm_status_leds.yaml` - Visual feedback for fan operation (RGB LEDs change color based on RPM)
- `modules/temperature_curve.yaml` - Flexible 5-point temperature curve with linear interpolation (recommended!)
- `modules/temperature_linear.yaml` - Simple linear temperature-based fan control
- `modules/temperature_pid.yaml` - PID-based temperature control for precise regulation

## Factory Images

For initial device flashing, use the factory images instead:

- `fancontroller-rev1.0-esp32.factory.yaml`
- `fancontroller-rev2.0-esp32s2.factory.yaml`
- `fancontroller-rev3.0-esp32s2.factory.yaml`
- `fancontroller-rev3.1-esp32s2.factory.yaml`

Factory images include additional provisioning features like improv_serial and are meant for first-time setup.

### Independent profiles per fan

[`with-temperature-curve-per-fan-rev-3.3.yaml`](with-temperature-curve-per-fan-rev-3.3.yaml)
adds the optional per-fan curve module on Rev 3.3. Each fan has its own Manual,
Silent, Balanced, Aggressive, Server, or Custom selector and five editable rules.
Select Manual before setting a fixed speed or holding a fan off. Use one
temperature-control module per configuration. The [Rev 1.0 example](with-temperature-curve-per-fan-rev-1.0.yaml)
provides the same controls on an ESP32 board.
