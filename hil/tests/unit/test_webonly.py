"""The webonly image role (Web Only firmware, no native API), with fakes only: no hardware, no esphome import.

Covers every piece the role adds: the wrapper hil/rev3.2.webonly.yaml, its build target and the resolved-config
check in hil/tools/build_image.py, the manifest role, the UART0 evidence (bootlog.after_last_boot_banner,
recovery.running_build_id), Dut.ota_without_api, Dut.confirm_without_api, Dut.ota_password_refused and the
password mode of the OTA worker (hil.ota), which must leave the key path and its plaintext refusal untouched.
"""

import hashlib
import importlib.util
import json
import logging
import re
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from hil import FirmwareFailure, RigError, bootlog, contract, entities, manifest, ota, recovery
from hil import dut as dut_module
from hil.dut import Dut

REPO = Path(__file__).resolve().parents[3]
HIL = REPO / "hil"
KEY = "KEY-VALUE-THAT-MUST-NOT-LEAK"
PASSWORD = "PASSWORD-THAT-MUST-NOT-LEAK"
HEX = "c" * 12
WEBONLY_ID = "3.2+webonly." + HEX
BANNER = "rst:0x3 (RTC_SW_CPU_RST),boot:0x8 (SPI_FAST_FLASH_BOOT)\r\n"
PROJECT = "\x1b[0;32m[I][app:165]: Project zeroflow.fancontroller-rev3-2 version %s\x1b[0m\r\n"
LOCKED = "\x1b[0;32m[I][web_only:335]: Access: locked, no admin password set\x1b[0m\r\n"


def build_image_module():
    spec = importlib.util.spec_from_file_location("build_image", HIL / "tools" / "build_image.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TagTolerantLoader(yaml.SafeLoader):
    pass


TagTolerantLoader.add_multi_constructor(
    "!",
    lambda loader, _suffix, node: loader.construct_scalar(node)
    if isinstance(node, yaml.ScalarNode)
    else (loader.construct_sequence(node, deep=True) if isinstance(node, yaml.SequenceNode) else loader.construct_mapping(node, deep=True)),
)


def wrapper():
    return yaml.load((HIL / "rev3.2.webonly.yaml").read_text(encoding="utf-8"), Loader=TagTolerantLoader)  # noqa: S506


# ---- the wrapper ------------------------------------------------------------------------------------------


CURVE_MIN = "std::min({id(curve_temp1).state, id(curve_temp2).state, id(curve_temp3).state, id(curve_temp4).state, id(curve_temp5).state})"
CURVE_MAX = "std::max({id(curve_temp1).state, id(curve_temp2).state, id(curve_temp3).state, id(curve_temp4).state, id(curve_temp5).state})"


def test_the_wrapper_includes_the_hardware_the_module_and_the_shipped_controls_locally_and_nothing_else():
    data = wrapper()
    assert data["packages"] == {
        "hardware": "../hardware-rev-3.2.yaml",
        "web_only": "../modules/web_only.yaml",
        "temperature_curve": "../modules/temperature_curve.yaml",
        "temperature_curve_web": "../modules/web/temperature_curve.yaml",
        "curve_editor_web": "../modules/web/curve_editor.yaml",
        "onboard_rgb": {
            "file": "../modules/onboard_rgb.yaml",
            "vars": {"temp_low": CURVE_MIN, "temp_high": CURVE_MAX},
        },
        "onboard_rgb_web": "../modules/web/onboard_rgb.yaml",
    }
    assert "github://" not in json.dumps(data["packages"])


def test_the_wrapper_mirrors_the_controls_of_the_shipped_web_only_image():
    """Same modules and the same onboard_rgb vars as fancontroller-rev3.3-esp32s2.web.yaml (remote there, local here)."""
    shipped = yaml.load((REPO / "fancontroller-rev3.3-esp32s2.web.yaml").read_text(encoding="utf-8"), Loader=TagTolerantLoader)  # noqa: S506
    packages = shipped["packages"]
    for key in ("temperature_curve", "temperature_curve_web", "curve_editor_web", "onboard_rgb_web"):
        assert wrapper()["packages"][key].lstrip("./") in packages[key], key
    assert packages["onboard_rgb"]["files"][0]["vars"] == wrapper()["packages"]["onboard_rgb"]["vars"]


def test_the_wrapper_keeps_arduino_on_the_saola_board_and_logs_on_uart0():
    data = wrapper()
    assert data["esp32"] == {"board": "esp32-s2-saola-1", "framework": {"type": "arduino"}}
    assert data["logger"] == {"hardware_uart": "UART0"}


def test_the_wrapper_has_no_api_no_hotspot_no_portal_and_does_not_touch_ota():
    data = wrapper()
    for key in ("api", "captive_portal", "improv_serial", "ota", "web_server"):
        assert key not in data, key
    assert data["wifi"] == {"ssid": "${hil_wifi_ssid}", "password": "${hil_wifi_password}"}


def test_the_wrapper_sets_the_build_id_from_hil_commit_and_its_own_name():
    data = wrapper()
    assert data["esphome"]["project"]["version"] == "3.2+webonly.${hil_commit}"
    assert data["esphome"]["project"]["name"] == "zeroflow.fancontroller-rev3-2"
    assert data["esphome"]["name"] == "fancontroller-web-r3-2" and len(data["esphome"]["name"]) <= 24
    assert data["substitutions"] == {"hil_commit": "devbuild"}


# ---- the build target and the resolved-config check -----------------------------------------------------


def test_the_build_target_matches_the_wrapper_and_is_never_final():
    build_image = build_image_module()
    (target,) = [t for t in build_image.TARGETS if t["role"] == "webonly"]
    assert target["wrapper"] == "hil/rev3.2.webonly.yaml" and target["customer_config"] is None
    assert target["esphome_name"] == wrapper()["esphome"]["name"]
    assert target["final"] is False and target["factory"] is False and target["factory_out"] is None
    assert target["ota_out"] == "webonly-3.2.ota.bin"
    assert (target["chip"], target["offset"], target["framework"]) == ("esp32s2", "0x0", "arduino")
    assert build_image.BUILD_ID_TAG["webonly"] == "webonly"
    assert build_image.build_id_for(target, HEX) == WEBONLY_ID
    assert manifest.ROLE_BUILD_ID_RE["webonly"].match(build_image.build_id_for(target, HEX))
    assert "webonly" in build_image.NO_QC_ROLES


def resolved_webonly(change=None):
    resolved = {
        "esphome": {"name": "fancontroller-web-r3-2", "project": {"version": WEBONLY_ID}},
        "esp32": {"framework": {"type": "arduino"}},
        "logger": {"hardware_uart": "UART0"},
        "output": [{"platform": "ledc", "id": "pwm_fan%d" % n, "pin": {"number": 10 + n}, "frequency": 25000.0} for n in (1, 2, 3, 4)],
        "fan": [{"platform": "speed", "name": "Fan %d" % n} for n in (1, 2, 3, 4)],
        "sensor": [{"platform": "pulse_counter", "name": "Fan %d Speed" % n} for n in (1, 2, 3, 4)]
        + [{"platform": "hdc1080", "temperature": {"name": entities.TEMPERATURE}, "humidity": {"name": entities.HUMIDITY}}],
        "binary_sensor": [{"platform": "gpio", "name": "Button USR%d" % n} for n in (1, 2, 3)],
        "wifi": {"networks": [{"ssid": "x"}]},
        "web_server": {"version": 3},
        "ota": [{"platform": "esphome", "id": "web_only_ota", "password": ""}],
    }
    if change is not None:
        change(resolved)
    return build_image_module().check_configs({("webonly", "3.2"): resolved}, {"schema": 1, "revisions": {"3.2": "arduino"}}, {})


def test_a_clean_webonly_config_passes_without_qc_entities():
    assert resolved_webonly() == []


@pytest.mark.parametrize("key", ["api", "captive_portal", "improv_serial", "esp32_improv"])
def test_a_webonly_config_with_a_way_around_the_password_is_refused(key):
    assert "webonly: the resolved config has %s" % key in resolved_webonly(lambda r: r.update({key: {}}))


@pytest.mark.parametrize(
    "change,problem",
    [
        (lambda r: r["wifi"].update(ap={}), "webonly: wifi still has the fallback hotspot (ap)"),
        (lambda r: r.pop("wifi"), "webonly: the resolved config has no wifi"),
        (lambda r: r.pop("web_server"), "webonly: the resolved config has no web_server"),
        (lambda r: r.pop("ota"), "webonly: no esphome ota entry with id web_only_ota"),
        (lambda r: r["ota"][0].update(platform="http_request"), "webonly: no esphome ota entry with id web_only_ota"),
        (lambda r: r["ota"][0].update(encryption={"key": "x"}), "webonly: ota web_only_ota is encrypted (its password auth would not be tested)"),
        (lambda r: r["ota"].append({"platform": "web_server"}), "webonly: the resolved config has ota platform web_server (web upload)"),
        (lambda r: r["esp32"]["framework"].update(type="esp-idf"), "webonly: rev 3.2: framework esp-idf, table says arduino"),
        (lambda r: r["esphome"]["project"].update(version="3.2+hil." + HEX), "webonly: esphome.project.version does not start with 3.2+webonly."),
    ],
)
def test_a_webonly_config_that_is_not_the_tested_firmware_is_refused(change, problem):
    assert problem in resolved_webonly(change)


def test_every_real_wrapper_passes_the_remote_check_and_a_github_package_does_not():
    build_image = build_image_module()
    build_image.check_wrappers(build_image.REPO_ROOT, build_image.TARGETS)
    remote = "packages:\n  hardware: github://zeroflow/wifi-fancontroller/hardware-rev-3.2.yaml@main\n"
    with pytest.raises(build_image.BuildError, match="remote package reference"):
        build_image.check_wrappers(build_image.REPO_ROOT, build_image.TARGETS[-1:], lambda _path: remote)


def test_only_targets_with_a_customer_config_are_localized(tmp_path, monkeypatch):
    build_image = build_image_module()
    seen = []
    monkeypatch.setattr(build_image, "localize_config", lambda root, customer: seen.append(customer) or "x: 1\n")
    build_image.localize_customers(str(REPO), str(tmp_path), build_image.TARGETS)
    assert seen == [build_image.CUSTOMER_REV32]
    assert sorted(p.name for p in tmp_path.iterdir()) == [build_image.CUSTOMER_REV32]


# ---- the manifest role ---------------------------------------------------------------------------------


def test_the_manifest_pattern_takes_the_build_and_its_local_marker_only():
    pattern = manifest.ROLE_BUILD_ID_RE["webonly"]
    assert pattern.match(WEBONLY_ID).groups() == (HEX, None)
    assert pattern.match(WEBONLY_ID + ".local").group(2) == ".local"
    for bad in ("3.2+webonly." + "c" * 11, "3.2+web." + HEX, "3.3+webonly." + HEX, WEBONLY_ID + "x", "3.2+hil." + HEX):
        assert not pattern.match(bad), bad
    assert manifest.FINAL_ROLE == "commit"


def write_manifest(tmp_path, webonly_entry_changes=None):
    commit = "c" * 40
    factory, commit_ota, web_ota = b"factory", b"commit ota", b"webonly ota"
    for name, data in (("firmware.factory.bin", factory), ("firmware.ota.bin", commit_ota), ("webonly-3.2.ota.bin", web_ota)):
        (tmp_path / name).write_bytes(data)
    sha = lambda data: hashlib.sha256(data).hexdigest()  # noqa: E731
    web = {
        "role": "webonly", "rev": "3.2", "chip": "esp32s2", "offset": "0x0", "framework": "arduino",
        "build_id": WEBONLY_ID, "final": False, "ota_file": "webonly-3.2.ota.bin", "ota_sha256": sha(web_ota), "fan_hz": 25000,
    }
    web.update(webonly_entry_changes or {})
    data = {
        "schema": 2, "commit": commit, "build_id": "3.2+hil." + HEX,
        "images": [
            {
                "role": "commit", "rev": "3.2", "chip": "esp32s2", "offset": "0x0", "framework": "arduino",
                "build_id": "3.2+hil." + HEX, "final": True, "file": "firmware.factory.bin", "sha256": sha(factory),
                "ota_file": "firmware.ota.bin", "ota_sha256": sha(commit_ota),
            },
            web,
        ],
    }
    (tmp_path / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
    return commit


DUT = SimpleNamespace(id="A", rev="3.2", chip="esp32s2", flash_offset="0x0")


def test_a_webonly_entry_verifies_as_an_ota_only_non_final_image(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    commit = write_manifest(tmp_path)
    image = manifest.load_verified(tmp_path, commit, DUT).image("webonly")
    assert image.final is False and image.path is None and image.build_id == WEBONLY_ID
    assert image.ota_path.name == "webonly-3.2.ota.bin"


@pytest.mark.parametrize(
    "changes,message",
    [
        ({"final": True}, "only the commit image may be final"),
        ({"file": "firmware.factory.bin", "sha256": "0" * 64}, "only the commit image has a factory file"),
        ({"build_id": "3.2+webonly." + "d" * 12}, "not from the commit's build"),
        ({"build_id": "3.2+qc." + HEX}, "build_id of the webonly image has an unexpected format"),
    ],
)
def test_a_webonly_entry_that_breaks_a_rule_is_refused(tmp_path, monkeypatch, changes, message):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    commit = write_manifest(tmp_path, changes)
    with pytest.raises(RigError, match=message):
        manifest.load_verified(tmp_path, commit, DUT)


# ---- the UART0 evidence of the running boot -------------------------------------------------------------


def test_after_last_boot_banner_is_the_text_after_the_last_normal_boot_banner():
    text = "old\r\n" + BANNER + "first boot\r\n" + BANNER + "\x1b[0;32msecond boot\x1b[0m\r\n"
    assert bootlog.after_last_boot_banner(text, "esp32s2") == " (SPI_FAST_FLASH_BOOT)\r\nsecond boot\r\n"
    assert bootlog.after_last_boot_banner("no banner here", "esp32s2") is None
    assert bootlog.after_last_boot_banner("rst:0x1 (POWERON),boot:0x0 (DOWNLOAD)\r\n", "esp32s2") is None


def test_running_build_id_reads_only_the_running_boot():
    other = "3.2+hil." + HEX
    assert recovery.running_build_id(BANNER + PROJECT % WEBONLY_ID, "esp32s2") == WEBONLY_ID
    assert recovery.running_build_id(BANNER + PROJECT % other + BANNER + PROJECT % WEBONLY_ID, "esp32s2") == WEBONLY_ID
    # A Project line from before the latest banner belongs to an earlier image.
    assert recovery.running_build_id(BANNER + PROJECT % WEBONLY_ID + BANNER + "booting\r\n", "esp32s2") is None
    assert recovery.running_build_id(PROJECT % WEBONLY_ID, "esp32s2") is None
    assert recovery.running_build_id(BANNER + PROJECT % (WEBONLY_ID + ".local"), "esp32s2") == WEBONLY_ID + ".local"


# ---- Dut: the OTA to the image, its state check and the refused password OTA ----------------------------


class FakeOta:
    def __init__(self, result, password_result=None):
        self.result = result
        self.password_result = password_result
        self.uploads = []
        self.password_uploads = []

    def upload(self, path, key, deadline_s=None, on_done=None, **kwargs):
        self.uploads.append((path, key, kwargs))
        if self.result.ok and on_done is not None:
            on_done()
        return self.result

    def upload_with_password(self, path, password, deadline_s=None, on_done=None):
        self.password_uploads.append((path, password, deadline_s))
        return self.password_result


class FakeTap:
    """Marks are offsets into one growing buffer, as in SerialTap; `feed` appends what the DUT prints."""

    def __init__(self, on_mark=None):
        self.buf = ""
        self.offsets = {}
        self.marks = []
        self.closed = False
        self.on_mark = on_mark or {}

    def feed(self, text):
        self.buf += text

    def mark(self, name):
        self.marks.append(name)
        self.offsets[name] = len(self.buf)
        if name in self.on_mark:
            self.feed(self.on_mark[name])

    def has_mark(self, name):
        return name in self.offsets

    def text(self, since, until=None):
        return self.buf[self.offsets[since] : (self.offsets[until] if until else None)]

    def wait_for(self, regex, since, deadline_s):
        found = re.search(regex, self.text(since))
        if not found:
            raise RigError("no match for /%s/ within %ss" % (regex, deadline_s))
        return found


class FakeSupervisor:
    def __init__(self, on=()):
        self.on = set(on)
        self.pressed = []

    def press(self, name):
        self.pressed.append(name)

    def switch_is_on(self, name):
        return name in self.on


@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setenv("HIL_REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setattr(dut_module.time, "sleep", lambda seconds: None)
    firmware = tmp_path / "webonly-3.2.ota.bin"
    firmware.write_bytes(b"synthetic webonly firmware")
    image = SimpleNamespace(
        role="webonly", build_id=WEBONLY_ID, ota_path=firmware, ota_sha256=hashlib.sha256(b"synthetic webonly firmware").hexdigest()
    )

    def build(boot_text=BANNER + LOCKED + PROJECT % WEBONLY_ID, result=None, password_result=None, supervisor=None, ports=None):
        tap = FakeTap({"ota_end_webonly": boot_text})
        fake_ota = FakeOta(result or ota.OtaResult(True, 12.0, "", ""), password_result)
        device = Dut("A", SimpleNamespace(host="192.0.2.20", chip="esp32s2"), supervisor or FakeSupervisor(), None, tap=tap, ota=fake_ota)
        open_ports = {dut_module.HTTP_PORT} if ports is None else set(ports)
        device._port_open = lambda port: port in open_ports

        def probe(_key):
            raise AssertionError("the webonly image has no API: nothing may probe it")

        device.probe = probe
        return device, tap, fake_ota

    return SimpleNamespace(build=build, image=image, reports=tmp_path / "reports")


def test_ota_without_api_confirms_on_uart0_and_keeps_the_rollback_guard(rig, capsys):
    device, tap, fake_ota = rig.build()
    device.ota_without_api(rig.image, noise_psk=KEY)
    assert fake_ota.uploads == [(rig.image.ota_path, KEY, {})]  # the plain refusing key upload, no plaintext flag
    assert device.boot_mark == "ota_end_webonly" and "webonly_up" in tap.marks
    assert device.unconfirmed_until > 0 and device._ota_mark == "ota_end_webonly" and device._confirm_via == "uart"
    (entry,) = json.loads((rig.reports / "ota-dut-a.json").read_text(encoding="utf-8"))
    assert entry["role"] == "webonly" and entry["ok"] is True and entry["dark"] is True
    assert "no API, confirmed on UART0" in capsys.readouterr().out


def test_an_en_reset_after_ota_without_api_waits_for_the_image_s_own_mark(rig):
    device, tap, _ = rig.build()
    device.ota_without_api(rig.image, noise_psk=KEY)
    with pytest.raises(RigError, match="EN reset refused"):
        device.reset()
    assert device._supervisor.pressed == []
    tap.feed("[I][safe_mode:150]: Boot seems successful; resetting boot loop counter\r\n")
    mark = device.reset()
    assert device._supervisor.pressed == [contract.BUTTON["A"]["reset"]] and device.boot_mark == mark


def test_ota_without_api_without_the_project_line_is_a_firmware_failure(rig):
    device, _, _ = rig.build(boot_text=BANNER + PROJECT % ("3.2+hil." + HEX))
    with pytest.raises(FirmwareFailure, match="no Project line"):
        device.ota_without_api(rig.image, noise_psk=KEY)
    assert device.unconfirmed_until == 0.0


def test_ota_without_api_refuses_an_api_role(rig):
    device, _, fake_ota = rig.build()
    with pytest.raises(RigError, match="not qc-auto"):
        device.ota_without_api(SimpleNamespace(**{**vars(rig.image), "role": "qc-auto"}), KEY)
    assert fake_ota.uploads == []


def test_ota_dark_still_opens_no_rollback_guard(rig):
    device, _, _ = rig.build()
    device.ota_dark(rig.image, noise_psk=KEY)
    assert device.unconfirmed_until == 0.0 and device._ota_mark is None


def test_confirm_without_api_is_clean_on_the_running_webonly_boot(rig):
    device, _, _ = rig.build()
    device.ota_without_api(rig.image, noise_psk=KEY)
    assert device.confirm_without_api(WEBONLY_ID) == []


@pytest.mark.parametrize(
    "boot_text,ports,on,problem",
    [
        (BANNER + PROJECT % WEBONLY_ID + BANNER + PROJECT % WEBONLY_ID, None, (), "2 ROM boot banners since reset_7, expected 1"),
        (BANNER + PROJECT % ("3.2+hil." + HEX), None, (), "no 'Project ... version %s' line after the latest ROM boot banner" % WEBONLY_ID),
        (BANNER + PROJECT % WEBONLY_ID + "[W][safe_mode:080]: SAFE MODE IS ACTIVE\r\n", None, (), "safe mode: [W][safe_mode:080]: SAFE MODE IS ACTIVE"),
        (BANNER + PROJECT % WEBONLY_ID, (), (), "port 80 refuses"),
        (BANNER + PROJECT % WEBONLY_ID, (dut_module.HTTP_PORT, contract.API_PORT), (), "API port 6053 answers (an image with API is running)"),
        (BANNER + PROJECT % WEBONLY_ID, None, (contract.SWITCH["A"]["usr2"],), "supervisor switch '%s' is not OFF" % contract.SWITCH["A"]["usr2"]),
    ],
)
def test_confirm_without_api_names_each_signal_that_does_not_hold(rig, boot_text, ports, on, problem):
    device, tap, _ = rig.build(supervisor=FakeSupervisor(on), ports=ports)
    tap.mark("reset_7")
    tap.feed(boot_text)
    device.boot_mark = "reset_7"
    assert problem in device.confirm_without_api(WEBONLY_ID)


def test_confirm_without_api_without_a_tap_or_a_boot_mark_is_a_rig_error(rig):
    device, tap, _ = rig.build()
    with pytest.raises(RigError, match="no boot mark"):
        device.confirm_without_api(WEBONLY_ID)
    tap.closed = True
    with pytest.raises(RigError, match="no serial tap"):
        device.confirm_without_api(WEBONLY_ID)


def refusal(tail):
    return ota.OtaResult(False, 1.5, "exit 1", tail)


def test_a_refused_password_ota_returns_the_reason_and_never_touches_the_key(rig):
    device, tap, fake_ota = rig.build(password_result=refusal("Authentication invalid. Is the password correct?"))
    before = device.ota_count
    tail = device.ota_password_refused(rig.image, PASSWORD)
    assert tail == "Authentication invalid. Is the password correct?"
    assert fake_ota.password_uploads == [(rig.image.ota_path, PASSWORD, dut_module.OTA_REFUSAL_S)]
    assert fake_ota.uploads == [] and device.ota_count == before + 1
    assert tap.marks == ["ota_password_1"] and device.boot_mark is None


def test_an_accepted_password_ota_is_a_firmware_failure_without_the_password(rig):
    device, _, _ = rig.build(password_result=ota.OtaResult(True, 9.0, "", ""))
    with pytest.raises(FirmwareFailure) as caught:
        device.ota_password_refused(rig.image, PASSWORD)
    assert "accepted an OTA upload with a wrong password" in str(caught.value) and PASSWORD not in str(caught.value)
    assert device.boot_mark == "ota_password_1"


def test_a_password_ota_worker_that_cannot_run_is_a_rig_error(rig):
    device, _, _ = rig.build(password_result=ota.OtaResult(False, 0.1, "setup", "cannot import esphome.espota2"))
    with pytest.raises(RigError, match="could not run"):
        device.ota_password_refused(rig.image, None)


def test_a_password_ota_goes_only_to_a_no_api_image_with_an_intact_file(rig):
    device, _, fake_ota = rig.build(password_result=refusal("x"))
    with pytest.raises(RigError, match="not commit"):
        device.ota_password_refused(SimpleNamespace(**{**vars(rig.image), "role": "commit"}), PASSWORD)
    with pytest.raises(RigError, match="does not match its manifest sha256"):
        device.ota_password_refused(SimpleNamespace(**{**vars(rig.image), "ota_sha256": "0" * 64}), PASSWORD)
    assert fake_ota.password_uploads == []


# ---- hil.ota password mode: environment only, never with the key, never argv -------------------------------


FAKE_WORKER = r'''
import json, os, sys
json.dump({"argv": sys.argv[2:], "env": dict(os.environ)}, open(sys.argv[1], "w"))
print("Authentication invalid. Is the password correct?")
sys.exit(1)
'''


def test_upload_with_password_puts_the_password_in_the_environment_only(tmp_path):
    script = tmp_path / "worker.py"
    script.write_text(FAKE_WORKER, encoding="utf-8")
    state = tmp_path / "call.json"
    result = ota.Ota("192.0.2.20", worker_cmd=[sys.executable, str(script), str(state)]).upload_with_password(tmp_path / "fw.bin", PASSWORD)
    call = json.loads(state.read_text(encoding="utf-8"))
    assert result.ok is False and result.reason == "exit 1" and "Authentication invalid" in result.output_tail
    assert call["env"][ota.MODE_ENV] == ota.PASSWORD_MODE and call["env"][ota.PASSWORD_ENV] == PASSWORD
    assert ota.KEY_ENV not in call["env"] and ota.ALLOW_PLAINTEXT_ENV not in call["env"]
    assert PASSWORD not in json.dumps(call["argv"]) and PASSWORD not in result.output_tail
    assert call["argv"] == ["192.0.2.20", str(ota.OTA_PORT), str(tmp_path / "fw.bin")]


def test_password_worker_env_is_minimal_and_has_no_password_when_none_is_given(monkeypatch):
    monkeypatch.setenv(ota.KEY_ENV, KEY)  # a key in the harness's own environment never reaches this worker
    monkeypatch.setenv(ota.ALLOW_PLAINTEXT_ENV, "1")
    monkeypatch.setenv("HIL_SUPERVISOR_KEY", "x")
    env = ota.password_worker_env(None)
    assert set(env) <= set(ota.PASSED_ENV) | {ota.MODE_ENV}
    assert env[ota.MODE_ENV] == ota.PASSWORD_MODE and ota.PASSWORD_ENV not in env
    assert ota.password_worker_env(PASSWORD)[ota.PASSWORD_ENV] == PASSWORD


def stub_espota2(monkeypatch, returns=(1, None)):
    calls = []

    def run_ota(*args, **kwargs):
        calls.append((args, kwargs))
        return returns

    package = types.ModuleType("esphome")
    module = types.ModuleType("esphome.espota2")
    module.run_ota = run_ota
    package.espota2 = module
    monkeypatch.setitem(sys.modules, "esphome", package)
    monkeypatch.setitem(sys.modules, "esphome.espota2", module)
    return calls


def clean_env(monkeypatch):
    for name in (ota.KEY_ENV, ota.ALLOW_PLAINTEXT_ENV, ota.MODE_ENV, ota.PASSWORD_ENV):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("password", [PASSWORD, None])
def test_main_in_password_mode_sends_the_password_without_key_or_plaintext_flag(monkeypatch, tmp_path, password):
    clean_env(monkeypatch)
    calls = stub_espota2(monkeypatch)
    monkeypatch.setenv(ota.MODE_ENV, ota.PASSWORD_MODE)
    if password is not None:
        monkeypatch.setenv(ota.PASSWORD_ENV, password)
    assert ota.main(["192.0.2.20", "3232", str(tmp_path / "fw.bin")]) == ota.EXIT_OTA_FAILED
    ((args, kwargs),) = calls
    assert args[:3] == ("192.0.2.20", 3232, password)
    assert kwargs == {"noise_psk": None, "plaintext_fallback": False, "allow_plaintext_upload": False}


@pytest.mark.parametrize(
    "env",
    [
        {ota.MODE_ENV: ota.PASSWORD_MODE, ota.KEY_ENV: KEY},
        {ota.MODE_ENV: ota.PASSWORD_MODE, ota.ALLOW_PLAINTEXT_ENV: "1"},
        {ota.MODE_ENV: ota.PASSWORD_MODE, ota.PASSWORD_ENV: ""},
        {ota.MODE_ENV: "plaintext", ota.KEY_ENV: KEY},
    ],
)
def test_main_refuses_a_mixed_or_unknown_mode_before_importing_esphome(monkeypatch, tmp_path, capsys, env):
    clean_env(monkeypatch)
    calls = stub_espota2(monkeypatch)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert ota.main(["192.0.2.20", "3232", str(tmp_path / "fw.bin")]) == ota.EXIT_SETUP
    out = capsys.readouterr().out
    assert calls == [] and KEY not in out


def test_the_key_path_is_unchanged_by_password_mode(monkeypatch, tmp_path):
    clean_env(monkeypatch)
    calls = stub_espota2(monkeypatch, returns=(0, None))
    monkeypatch.setenv(ota.KEY_ENV, KEY)
    logging.getLogger("esphome.espota2").setLevel(logging.NOTSET)
    assert ota.main(["192.0.2.20", "3232", str(tmp_path / "fw.bin")]) == ota.EXIT_OK
    ((args, kwargs),) = calls
    assert args[2] is None
    assert kwargs == {"noise_psk": KEY, "plaintext_fallback": False, "allow_plaintext_upload": False}
