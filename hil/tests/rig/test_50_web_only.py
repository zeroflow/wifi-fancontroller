"""Web Only access states on real hardware (web-ui-access-control, add-web-only-firmware task 4.7).

DUT A is on the commit image (test_41 flashed it over UART). The webonly image (rev3.2.webonly.yaml:
hardware-rev-3.2 + modules/web_only.yaml, no API, no hotspot, no captive portal) goes to it by encrypted
OTA, the way a customer moves to Web Only. The scenarios a rig can drive follow in order, each its own test:

  a  locked after the update: every HTTP request is 401, with or without a password, and ESPHome OTA
     refuses a wrong password and a missing one (password mode of hil.ota, environment only);
  c  a 3.5 s BOOT hold opens the claim window: the web UI answers 200 without login;
  d  the admin password set in the window closes it: 401 without and with a wrong password, 200 with it;
  e  the curve editor (add-curve-editor-ui 6.3): the start page loads /0.js only, /0.js is the editor bundle,
     the ten curve numbers are still in the event stream with their ranges, and a curve value set over REST
     arrives as a state event (then the old value goes back);
  f  the password survives an EN reset (the reset waits for the image's own `Boot seems successful`
     first, so the bootloader never rolls it back to the commit image);
  h  a 10.5 s BOOT hold resets the board to locked without opening a claim window first, and the
     supervisor's watchdog (BOOT limit 15 s since hil-rig d1b4685, EN 5 s) never released the line.

The last test writes the commit factory image back over UART (Bootloader button, serial flash), so the run
ends on the commit image under its own bootloader, outside any rollback window, whatever state the Web Only
board was left in: a locked board has a random OTA password nobody knows, so OTA cannot bring it back.

The image has no API, so the state checks between these tests are Dut.confirm_without_api (conftest
dut_state): the running boot's `Project ... version 3.2+webonly.<hex>` line on UART0, one ROM boot banner
since the boot mark, port 80 open, 6053 closed. UART0 lines are the primary evidence of every state. The
`Access` text sensor of the Status group (states Locked, Claim window open, Secured) is read from the web
server's event stream where the board lets the test in, and only checked when it is there: it is a parallel
change that may not be in this commit yet.

The admin password is random per run, never logged, never in a report or an assertion message.
Requests send Content-Length: 0 on purpose: without it web_server_idf answers 411 and logs the
whole URL, query string (the password) included, at WARN on UART0 (HIL run 2026-12-21).
"""

import gzip
import json
import re
import secrets
import time
import urllib.error
import urllib.request

import pytest

from hil import contract, recovery

pytestmark = pytest.mark.image("webonly")

BOOT = contract.SWITCH["A"]["boot"]
CLAIM_HOLD_S = 3.5
RESET_HOLD_S = 10.5
HTTP_S = 5
HTTP_AUTH_S = 6 * HTTP_S  # one Digest-authenticated status: urllib's digest handler sends at most 6 requests
HTTP_UP_S = 30  # an EN reset until port 80 answers again (boot plus WiFi join)
UART_S = 5
BOOT_LINE_S = 20
EVENTS_S = 5
ENTITY = "text/Admin%20password"
ACCESS_ID = "text_sensor/Access"
LOCKED_LINE = r"Access: locked, no admin password set"
SECURED_LINE = r"Access: secured with the admin password"
# espota2 (ESPHome 2026.12.2) on a refused password and on a challenge without one.
OTA_WRONG_PASSWORD = "Authentication invalid. Is the password correct?"
OTA_NO_PASSWORD = "ESP requests password, but no password given!"


def _opener(host, password):
    handlers = []
    if password is not None:
        mgr = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        mgr.add_password(None, "http://%s/" % host, "admin", password)
        handlers.append(urllib.request.HTTPDigestAuthHandler(mgr))
    return urllib.request.build_opener(*handlers)


def _status(host, password=None, path="/", method="GET"):
    """HTTP status of one request (Digest auth for user admin when a password is given); None when refused."""
    data = b"" if method == "POST" else None
    req = urllib.request.Request("http://%s%s" % (host, path), data=data, method=method)
    if method == "POST":
        req.add_header("Content-Length", "0")
    try:
        with _opener(host, password).open(req, timeout=HTTP_S) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except (urllib.error.URLError, OSError):
        return None


def _wait_http(host, deadline_s):
    """The first HTTP status port 80 gives within deadline_s, polling once a second; None if it never answers."""
    end = time.monotonic() + deadline_s
    while True:
        status = _status(host)
        if status is not None or time.monotonic() >= end:
            return status
        time.sleep(1)


def _access_state(host, password=None):
    """The `Access` text sensor's state from GET /events, or None (no sensor in this build, or no answer).

    The stream sends every entity's state once at connect; read it for EVENTS_S at most.
    """
    end = time.monotonic() + EVENTS_S
    try:
        with _opener(host, password).open("http://%s/events" % host, timeout=EVENTS_S) as resp:
            while time.monotonic() < end:
                line = resp.readline()
                if not line:
                    return None
                text = line.decode("utf-8", "replace").strip()
                if not text.startswith("data:"):
                    continue
                try:
                    data = json.loads(text[len("data:") :].strip())
                except ValueError:
                    continue
                if isinstance(data, dict) and data.get("id") == ACCESS_ID:
                    return data.get("state")
    except (urllib.error.URLError, OSError, ValueError):
        return None
    return None


# Full ids, not built from "Temperature": DUT entity names come from hil.entities only (test_contract_usage).
CURVE_IDS = ["number/Curve Temperature %d" % i for i in range(1, 6)] + ["number/Curve Speed %d" % i for i in range(1, 6)]
CURVE_SET_ID = "number/Curve Temperature 3"
CURVE_EVENT_S = 20  # the initial state dump of every entity, then the event of one set
CURVE_SET_PATH = "/number/Curve%20Temperature%203"


def _json_field(body, field):
    """One field of a JSON object body, or the start of the body when it is not one."""
    try:
        data = json.loads(body)
    except ValueError:
        return body[:80]
    return data.get(field) if isinstance(data, dict) else body[:80]


def _get(host, password, path):
    """(status, body) of an authenticated GET; the body ungzipped when the board sent it gzip."""
    req = urllib.request.Request("http://%s%s" % (host, path), headers={"Accept-Encoding": "gzip"})
    try:
        with _opener(host, password).open(req, timeout=HTTP_AUTH_S) as resp:
            body = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return resp.status, body.decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, ""


def _state_events(resp, deadline_s):
    """The parsed `state` events of an open /events response, until deadline_s has passed."""
    end = time.monotonic() + deadline_s
    event = None
    while time.monotonic() < end:
        line = resp.readline()
        if not line:
            return
        text = line.decode("utf-8", "replace").strip()
        if text.startswith("event:"):
            event = text[len("event:") :].strip()
        elif text.startswith("data:") and event == "state":
            try:
                data = json.loads(text[len("data:") :].strip())
            except ValueError:
                continue
            if isinstance(data, dict):
                yield data


def _check_access(host, expected, password=None):
    """Secondary evidence: the Access sensor, when this build has it, must read `expected`."""
    state = _access_state(host, password)
    if state is not None:
        assert state == expected, "Access text sensor reads %r, expected %r" % (state, expected)


def _hold_boot(supervisor, seconds):
    supervisor.set_switch(BOOT, True)
    try:
        time.sleep(seconds)
    finally:
        supervisor.set_switch(BOOT, False)


def _set_password(host, value, auth=None):
    # The value travels in the query string, as the web UI sends it; never put it in a message.
    return _status(host, auth, "/%s/set?value=%s" % (ENTITY, value), method="POST")


@pytest.fixture(scope="module")
def admin_password():
    return secrets.token_urlsafe(12)  # 16 characters, inside 8..64


@pytest.mark.image(before="commit", after="webonly")
def test_a_locked_after_update(dut_a, tap_a, fw_manifest, rig_config):
    image = fw_manifest.image("webonly")
    dut_a.ota_without_api(image, noise_psk=rig_config.dut_api_key)
    tap_a.wait_for(LOCKED_LINE, since=dut_a.boot_mark, deadline_s=BOOT_LINE_S)
    host = dut_a.cfg.host
    assert _wait_http(host, HTTP_UP_S) == 401
    assert _status(host, secrets.token_urlsafe(12)) == 401

    wrong = dut_a.ota_password_refused(image, secrets.token_urlsafe(12))
    assert OTA_WRONG_PASSWORD in wrong, "ESPHome OTA refused a wrong password, but not as an auth failure"
    missing = dut_a.ota_password_refused(image, None)
    assert OTA_NO_PASSWORD in missing, "ESPHome OTA refused an upload without password, but not for the password"


def test_c_claim_window_opens_web_ui_only(dut_a, tap_a, supervisor):
    host = dut_a.cfg.host
    mark = "web-only-claim"
    tap_a.mark(mark)
    _hold_boot(supervisor, CLAIM_HOLD_S)
    tap_a.wait_for(r"Access: claim window open", since=mark, deadline_s=UART_S)
    assert _status(host) == 200
    _check_access(host, "Claim window open")


def test_d_password_set_in_window(dut_a, tap_a, admin_password):
    host = dut_a.cfg.host
    mark = "web-only-set"
    tap_a.mark(mark)
    assert _set_password(host, admin_password) == 200
    tap_a.wait_for(r"Admin password saved, claim window closed", since=mark, deadline_s=UART_S)
    tap_a.wait_for(SECURED_LINE, since=mark, deadline_s=UART_S)
    assert _status(host) == 401
    assert _status(host, admin_password + "x") == 401
    assert _status(host, admin_password) == 200
    _check_access(host, "Secured", admin_password)
    assert admin_password not in tap_a.text(since=mark), "admin password on UART0"


def test_e1_curve_editor_is_served_by_the_board(dut_a, admin_password):
    host = dut_a.cfg.host
    status, page = _get(host, admin_password, "/")
    assert status == 200
    scripts = re.findall(r"<script[^>]*>", page)
    assert scripts == ["<script type=module src=/0.js>"], "start page scripts: %r" % scripts
    assert not re.search(r"(src|href)=[\"']?(https?:)?//", page), "start page loads from another host"
    status, js = _get(host, admin_password, "/0.js")
    assert status == 200
    assert js.startswith("// fancontroller-ui.js: GENERATED by tools/build_web_ui.py"), "/0.js is not the bundle"
    assert 'customElements.define("fc-curve-editor"' in js, "/0.js has no curve editor"
    assert "window.source=new EventSource(" in js, "/0.js has no standard web UI"


def test_e2_curve_value_set_over_rest_arrives_as_event(dut_a, admin_password):
    host = dut_a.cfg.host
    seen = {}
    with _opener(host, admin_password).open("http://%s/events" % host, timeout=EVENTS_S) as resp:
        # The board sends no bare state event to a client until its initial listing of every entity is done
        # (web_server deferrable_send_state drops them), so a set made during the listing never shows up.
        # The listing names each entity once: the first entity seen twice means it is done.
        listed, listing_done = set(), False
        for data in _state_events(resp, CURVE_EVENT_S):
            key = data.get("name_id") or data.get("id")
            if key in listed:
                listing_done = True
                break
            listed.add(key)
            if key in CURVE_IDS:
                seen[key] = data
        assert listing_done, "the initial listing did not end within %d s (%d entities listed)" % (CURVE_EVENT_S, len(listed))
        assert sorted(seen) == sorted(CURVE_IDS), "curve numbers missing from the event stream: %r" % (
            sorted(set(CURVE_IDS) - set(seen)),
        )
        first = seen[CURVE_SET_ID]
        assert (first.get("min_value"), first.get("max_value"), first.get("step")) == ("0.0", "60.0", "0.5")
        old = float(first["value"])
        new = 33.5 if old != 33.5 else 34.0
        path = "/number/Curve%%20Temperature%%203/set?value=%s" % new
        assert _status(host, admin_password, path, method="POST") == 200
        # Read the set back over REST first: a failure below then says whether the board took the value
        # (and only the event went missing) or not.
        status, body = _get(host, admin_password, CURVE_SET_PATH)
        rest_value = _json_field(body, "value") if status == 200 else "HTTP %s" % status
        arrived, carried, values, t0 = None, {}, [], time.monotonic()
        for data in _state_events(resp, CURVE_EVENT_S):
            key = data.get("name_id") or data.get("id")
            carried[key] = carried.get(key, 0) + 1
            if key == CURVE_SET_ID:
                values.append(data.get("value"))
                if float(data.get("value", "nan")) == new:
                    arrived = data
                    break
        waited = time.monotonic() - t0
        assert arrived is not None, (
            "no state event for %s = %s after the REST set; REST reads %r; the stream carried %d state events "
            "of %d entities in %.1f s%s; %s values seen: %r"
            % (
                CURVE_SET_ID,
                new,
                rest_value,
                sum(carried.values()),
                len(carried),
                waited,
                " (ended early)" if waited < CURVE_EVENT_S - 1 else "",
                CURVE_SET_ID,
                values,
            )
        )
        assert str(rest_value) == "%.1f" % new, "REST reads %r for %s after setting %s" % (rest_value, CURVE_SET_ID, new)
    back = "/number/Curve%%20Temperature%%203/set?value=%s" % old
    assert _status(host, admin_password, back, method="POST") == 200


def test_f_password_survives_en_reset(dut_a, tap_a, admin_password):
    host = dut_a.cfg.host
    mark = dut_a.reset()  # waits for the webonly image's own 'Boot seems successful' first (rollback guard)
    tap_a.wait_for(SECURED_LINE, since=mark, deadline_s=BOOT_LINE_S)
    assert _wait_http(host, HTTP_UP_S) == 401
    assert _status(host, admin_password) == 200
    assert admin_password not in tap_a.text(since=mark), "admin password on UART0"


def test_h_long_hold_resets_to_locked(dut_a, tap_a, supervisor, admin_password):
    host = dut_a.cfg.host
    mark = "web-only-reset"
    tap_a.mark(mark)
    t0 = time.monotonic()
    _hold_boot(supervisor, RESET_HOLD_S)
    assert not supervisor.releases_since(t0), "supervisor watchdog released a line during the 10 s BOOT hold"
    tap_a.wait_for(r"Admin password reset, board locked", since=mark, deadline_s=UART_S)
    tap_a.wait_for(LOCKED_LINE, since=mark, deadline_s=UART_S)
    assert "claim window open" not in tap_a.text(since=mark), "reset hold opened a claim window first"
    assert _status(host, admin_password) == 401
    assert _status(host) == 401
    assert admin_password not in tap_a.text(since=mark), "admin password on UART0"


@pytest.mark.image(after="commit")
def test_z_commit_image_back_over_uart(dut_a, fw_manifest, rig_config):
    """No before-check: whatever the Web Only board shows, the commit image goes back over UART."""
    image = fw_manifest.image("commit")
    report = dut_a.flash_regions([(image.offset, image.path)], report_name=recovery.WEBONLY_RESTORE_FLASH_REPORT)
    assert report.ok and report.verified, "the UART flash of the commit image was not verified"
    info = dut_a.wait_running(rig_config.dut_api_key, dut_a.last_reset_mark)
    assert info.project_version == image.build_id

