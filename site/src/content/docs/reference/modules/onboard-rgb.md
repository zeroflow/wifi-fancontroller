---
title: Onboard RGB
description: Switch the per-fan RGB LEDs between off, temperature colour and RPM colour at runtime
sidebar:
  order: 8
---

:::caution[Rev 3.1+ Only]
This module requires **Rev 3.1 or later** hardware. Earlier revisions do not have per-fan RGB LEDs.
:::

## Purpose

The Onboard RGB module lets you pick at runtime what the four per-fan RGB LEDs show, from Home Assistant or the web UI, without reflashing. It is part of the [Web Only firmware](/getting-started/web-only/) and works the same in Home Assistant builds.

| Mode | What the LEDs show |
|------|--------------------|
| **Off** | Nothing. The module switches the LEDs off once and then leaves them alone, so you can set them by hand. |
| **Temperature** | All four LEDs in the same colour, from the control temperature: blue at the low end of the range, through green and yellow, red at the high end. |
| **RPM** | Each LED shows the RPM of its own fan: red when stopped, through yellow, green at "RGB Full RPM" and above. Same colours as [RPM Status LEDs](/reference/modules/rpm-status-leds/). |

The selected mode, the full RPM value and the brightness are stored on the board and survive reboots and firmware updates. A fresh board starts in RPM mode with 2500 RPM as full green and 50 % brightness.

Do not combine this module with [RPM Status LEDs](/reference/modules/rpm-status-leds/): both write to the same LEDs. The board status LED is never touched. While [USR Buttons](/reference/modules/usr-buttons/) or [USR Buttons Mode](/reference/modules/usr-buttons-mode/) use the fan LEDs for their own feedback, this module waits until they release them.

## Entities

| Entity | Type | Description |
|--------|------|-------------|
| Onboard RGB | select | Off, Temperature or RPM |
| RGB Brightness | number (0 to 100 %, step 5) | LED brightness in Temperature and RPM mode. 0 % keeps the LEDs dark without changing the mode |
| RGB Full RPM | number (300 to 10000, step 100) | The RPM that counts as 100 % (full green) in RPM mode |

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `full_rpm` | `"2500"` | Initial value of "RGB Full RPM" |
| `brightness` | `"50"` | Initial value of "RGB Brightness" in % |
| `update_interval` | `"1s"` | LED update frequency |
| `temperature_sensor_id` | `fancontroller_temperature` | Sensor used in Temperature mode |
| `temp_low` | `"20.0f"` | Blue end of the temperature range, as a C++ float expression |
| `temp_high` | `"50.0f"` | Red end of the temperature range, as a C++ float expression |
| `fan1_led_enabled` to `fan4_led_enabled` | `"true"` | Drive this LED |

Temperatures outside the range show the colour of the nearest end. If the sensor has no reading, the LEDs keep their last colour.

## YAML Examples

### Basic usage

```yaml
packages:
  onboard_rgb:
    url: https://github.com/zeroflow/wifi-fancontroller
    ref: main
    files: [modules/onboard_rgb.yaml]
```

### Temperature range from the temperature curve

`temp_low` and `temp_high` are expressions, so they can read other entities. With [Temperature Curve](/reference/modules/temperature-curve/) the range follows the lowest and highest curve point, and changes as soon as you move a point. This is what the Web Only image uses:

```yaml
packages:
  temperature_curve:
    url: https://github.com/zeroflow/wifi-fancontroller
    ref: main
    files: [modules/temperature_curve.yaml]
  onboard_rgb:
    url: https://github.com/zeroflow/wifi-fancontroller
    ref: main
    files:
      - path: modules/onboard_rgb.yaml
        vars:
          temp_low: "std::min({id(curve_temp1).state, id(curve_temp2).state, id(curve_temp3).state, id(curve_temp4).state, id(curve_temp5).state})"
          temp_high: "std::max({id(curve_temp1).state, id(curve_temp2).state, id(curve_temp3).state, id(curve_temp4).state, id(curve_temp5).state})"
```

If all curve points are equal, the LEDs show green.

### Web UI group

In a Web Only build, add the overlay to put the three entities into a group "Onboard RGB" (weight 300):

```yaml
packages:
  onboard_rgb_web: github://zeroflow/wifi-fancontroller/modules/web/onboard_rgb.yaml@main
```

## Tuning Tips

1. **Set "RGB Full RPM" to your fans' real top speed.** Run the fans at 100 % and read the RPM sensor. If the LEDs are always green, the value is too low.
2. **Dim the LEDs** with "RGB Brightness" at 10 to 20 % in a dark room.
3. **Leave unused channels dark** with `fan3_led_enabled: "false"` and so on.
