---
title: Web Only
description: Run the board from its own web page without Home Assistant, locked until the owner claims it with the BOOT button, with module entities sorted into named groups
sidebar:
  order: 13
---

## Purpose

`modules/web_only.yaml` turns a configuration into a Web Only build: the built-in web page is the only way to operate the board, and there is no Home Assistant API. The module adds:

- `web_server` version 3, served completely from the board (`local: true`) and without the log panel (`log: false`)
- a Digest login with the user name `admin`
- the claim gesture on the BOOT button, so the admin password is set on the board itself instead of being built into the firmware
- ESPHome OTA behind the same admin password
- three web UI groups for the hardware entities: Fans, Sensors and Status

The ready-made Rev 3.3 image uses exactly this module and adds [Temperature Curve](/reference/modules/temperature-curve/), [Onboard RGB](/reference/modules/onboard-rgb/) and [USR Buttons with Auto/Manual Mode](/reference/modules/usr-buttons-mode/) with their overlays. It leaves out the external NeoPixel port and hides the raw USR button states. For the setup from a user's point of view (flashing, WiFi, claiming, resetting), see [Web Only](/getting-started/web-only/). This page covers how the module works and how to build your own Web Only configuration, for example for Rev 1.0 to 3.2.

## Access states

| State | Web page | ESPHome OTA |
|-------|----------|-------------|
| **Locked** (no admin password stored, the state after flashing) | No login works: a random password, made fresh on every boot and never shown or logged, protects it | Same random password, no upload works |
| **Claim** (5 minutes after holding BOOT for 3 s) | Opens without a login, the admin password can be set | Stays locked |
| **Secured** (admin password stored) | Login with `admin` and the admin password | Accepts the admin password |

Setting the password closes the claim window at once. A claim window that runs out without a password returns the board to its previous state. If power is lost right after the password was set, before it reached flash, the board comes back locked, never open.

The **Access** sensor in the Status group shows the current state: `Locked`, `Claim window open` or `Secured`. A password input outside the claim window is ignored, and Access shows `Password input ignored: claim window closed` for 10 seconds.

## BOOT button

Press BOOT while the board is running, never while plugging in: BOOT held at power-on starts the chip's flashing mode and the board looks dead until it is unplugged and plugged in again.

| Gesture | Result |
|---------|--------|
| Short press (under 3 s) | Nothing |
| Hold 3 s, then release | The claim window opens for 5 minutes |
| Hold 10 s | Reset: the admin password is deleted and the board is locked again. WiFi and fan settings stay |

The gesture is evaluated on release and at 10 seconds, so a reset never opens a claim window first. The module uses the `btn_boot` binary sensor that every hardware package defines on the revision's boot pin (GPIO0 on Rev 1.0 to 3.3).

USR1 to USR3 are not used. [USR Buttons](/reference/modules/usr-buttons/) and [USR Buttons with Auto/Manual Mode](/reference/modules/usr-buttons-mode/) keep working unchanged.

## Status LED

Only the board status LED (`status_led`) is used, never the fan LEDs, so [RPM Status LEDs](/reference/modules/rpm-status-leds/) and the USR button modules are not affected.

| Signal | Rev 3.0 to 3.3 (Rev 3.0 in its single colour) | Rev 1.0 and 2.0 |
|--------|------------------------------------------------|-----------------|
| BOOT held 3 s | Solid amber | Slow blink |
| Claim window open | Amber, blinking | Slow blink |
| Admin password saved | Green, 3 blinks | Blinking stops |
| Password reset | White, 5 blinks | 2.5 s fast blink |

Afterwards the LED shows the WiFi state again (green connected, red not connected).

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `claim_window` | `"5min"` | How long the web page stays open without login after holding BOOT for 3 s |

The admin password needs 8 to 64 characters. The module sets no `wifi:` options and no `api:`.

## Building your own Web Only configuration

```yaml
packages:
  hardware: github://zeroflow/wifi-fancontroller/hardware-rev-3.1.yaml@main
  web_only: github://zeroflow/wifi-fancontroller/modules/web_only.yaml@main
  temperature_linear: github://zeroflow/wifi-fancontroller/modules/temperature_linear.yaml@main
  temperature_linear_web: github://zeroflow/wifi-fancontroller/modules/web/temperature_linear.yaml@main

esphome:
  name: my-fancontroller

esp32:
  board: esp32-s2-saola-1
  framework:
    type: arduino   # keep the framework of your revision, never switch it

logger:

wifi:
  ssid: !secret wifi_ssid
  password: !secret wifi_password

# No api: in a Web Only build.
```

Keep the framework your board shipped with: `esp-idf` on Rev 1.0, `arduino` on Rev 2.0 to 3.3. Switching it can brick the board.

**Building on the ready-made image.** `fancontroller-rev3.3-esp32s2.web.yaml` already contains `temperature_curve` with the curve editor, `onboard_rgb` and `usr_buttons_mode`. If you include it as a package, do not add those modules again, the duplicate ids stop the build. To swap the curve for another temperature module, start from `modules/web_only.yaml` as above instead.

**WiFi without a hotspot.** The ready-made images leave out `wifi: ap:` and `captive_portal:`. An open fallback hotspot with a captive portal lets anyone in radio range change the WiFi credentials without a login. For the same protection in your own configuration, leave them out too and add `improv_serial:` if you want to set WiFi over USB.

**Uploading over the network.** ESPHome OTA only accepts the admin password. The ESPHome CLI and Dashboard send the password from the `ota:` entry of your configuration, so put the admin password there:

```yaml
ota:
  - id: !extend web_only_ota
    password: !secret web_only_admin_password
```

The value compiled in this way is replaced at boot by the stored admin password (or by the random lock password while the board is locked), so it only has to match the password you set in the claim window.

## Grouping module entities in the web UI

The module groups the hardware entities: Fans (weight 10), Sensors (20) and Status (900). Modules do not set any `web_server:` keys themselves, because that would force a web server on every Home Assistant build that loads them. Instead, each module has an overlay in `modules/web/` that moves its entities into a named group with `!extend`. Include the overlay next to the module, as in the example above.

| Overlay | Group ID | Weight | Default group name | Name variable |
|---------|----------|--------|--------------------|---------------|
| `temperature_linear.yaml` | `grp_temp_linear` | 100 | Linear Temperature Control | `temperature_linear_web_group` |
| `temperature_curve.yaml` | `grp_temp_curve` | 110 | Temperature Curve | `temperature_curve_web_group` |
| `temperature_curve_dual.yaml` | `grp_temp_curve_dual` | 120 | Temperature Curve Dual | `temperature_curve_dual_web_group` |
| `temperature_curve_triple.yaml` | `grp_temp_curve_triple` | 130 | Temperature Curve Triple | `temperature_curve_triple_web_group` |
| `temperature_curve_triple_independent.yaml` | `grp_temp_curve_triple_ind` | 140 | Temperature Curve Triple Independent | `temperature_curve_triple_independent_web_group` |
| `rpm_pi_control.yaml` | `grp_rpm_pi` | 150 | RPM PI Control | `rpm_pi_control_web_group` |
| `temperature_pid.yaml` | `grp_temp_pid` | 160 | PID Temperature Control | `temperature_pid_web_group` |
| `stall_guard.yaml` | `grp_stall_guard` | 200 | Stall Guard | `stall_guard_web_group` |
| `fallback_mode.yaml` | `grp_fallback_mode` | 210 | Fallback Mode | `fallback_mode_web_group` |
| `onboard_rgb.yaml` | `grp_onboard_rgb` | 300 | Onboard RGB | `onboard_rgb_web_group` |
| `usr_buttons.yaml` | `grp_usr_buttons` | 400 | USR Buttons | `usr_buttons_web_group` |
| `usr_buttons_mode.yaml` | `grp_usr_buttons_mode` | 410 | USR Buttons with Auto/Manual Mode | `usr_buttons_mode_web_group` |
| `curve_editor.yaml` | none | none | Curve Editor, above all groups | none |

The group IDs and weights match the copy-paste snippets on each module's own page, so an overlay and a hand-written snippet never disagree. To rename a group, pass its name variable:

```yaml
packages:
  temperature_curve_web:
    url: https://github.com/zeroflow/wifi-fancontroller
    ref: main
    files:
      - path: modules/web/temperature_curve.yaml
        vars:
          temperature_curve_web_group: "Humidity Curve"
```

A module without an overlay still works; its entities appear in the default list instead of a named group.

**Curve editor.** `curve_editor.yaml` is not a group overlay. It replaces the ten sliders of `temperature_curve.yaml` with a graph whose points can be dragged, and belongs next to `temperature_curve.yaml` and its group overlay, after `modules/web_only.yaml` in `packages:`. It switches `web_server` to `local: false` with an empty `js_url` and serves its own script as `/0.js`: the editor followed by the unchanged standard web UI of the ESPHome release pin. The page still loads nothing from the internet. If the editor cannot start, the page shows the ten sliders. The script is built for the release pin by `tools/build_web_ui.py`, so use the overlay only with that ESPHome version. The ready-made Rev 3.3 image includes it.

```yaml
packages:
  curve_editor_web: github://zeroflow/wifi-fancontroller/modules/web/curve_editor.yaml@main
```

**Limit: nested ids.** `!extend` only reaches entities declared with their own top-level `id:`. Entities nested inside one sensor platform entry, such as the temperature and humidity of the onboard HDC1080 or the readings of the BME680 and SCD41 [Qwiic examples](/reference/qwiic/), cannot be moved into a group and show up in the default list of their kind.

## Security notes

- Logins use HTTP Digest, so the password does not travel in readable form when logging in. It travels in plain text once, when it is set in the claim window. There is no HTTPS.
- There is no delay or lockout after failed logins, neither for the web page nor for ESPHome OTA. Choose a long password that you use nowhere else.
- The admin password is stored in the board's flash. Reading it out requires physical access over USB; it is never shown on the web page.
- Physical access counts as ownership: whoever can press BOOT can claim or reset the board.
- Switching to a firmware without this module leaves the admin password in flash. Flashing Web Only again later brings it back into force; hold BOOT 10 s to clear it.
- Scripts that set the password must send a `POST` with a `Content-Length` header (`Content-Length: 0` is fine); browsers always do. Without it ESPHome answers 411 and writes the whole request URL, password included, to the USB log.

## Debugging

Without `api:` and with `log: false` there is no network log. Connect the board over USB and run `esphome logs <config> --device /dev/ttyACM0`, or use the logs view of [ESPHome Web](https://web.esphome.io/).

## Implementation note

The runtime web credentials use ESPHome's internal `WebServerBase::set_auth_username` / `set_auth_password`, which only store pointers. The module compiles placeholder credentials so the login code is built in and replaces them at boot, before the web server starts. A compile-time check fails the build if a new ESPHome release changes those signatures.

See the [modules overview](/reference/modules/) for a comparison of all available modules.
