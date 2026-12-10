"""Log lines lose addresses, identifiers and user text, analysis data stays."""

# The lines follow real debug logs of our appliances, with made-up values.

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from types import FunctionType
from typing import TYPE_CHECKING

from custom_components.homeconnect_ws.const import DOMAIN
from custom_components.homeconnect_ws.log_redact import Redactor, build_redactor, is_ours
from homeassistant.components.diagnostics import REDACTED
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

FIXTURES = Path(__file__).parent / "fixtures"
PREFIX = "2026-11-10 19:27:12.831+01:00 DEBUG (MainThread)"
SOCKET = f"{PREFIX} [homeconnect_websocket.hc_socket] Received wss://192.0.2.10/homeconnect: "
SERIAL = "012345678901234567"
SECRETS = [
    "192.0.2.10",
    "192.0.2.1",
    "198.51.100.53",
    "2001:db8:0:0:200:ff:fe00:abcd",
    "fe80::200:ff:fe00:1",
    "02:00:00:AA:BB:CC",
    "02-00-00-AA-BB-CC",
    SERIAL,
    "SIEMENS-EX851LYV5E-020000AABBCC",
    "0123456789ABCDEF0123456789ABCDEF01234567",
    "0123456789abcdef0123456789abcdef",
    "HomeNetwork",
    "Galaxy Phone",
    "a1b2c3d4e5f60718",
    "nonce-value-1234567890",
    "Sunday Roast",
    "Quick Lunch",
    "authcode123",
]
LINES = [
    (
        SOCKET + '{"sID":1,"msgID":2,"resource":"/ni/info","version":1,"action":"RESPONSE",'
        '"data":[{"interfaceID":0,"type":"WiFi","ssid":"HomeNetwork","rssi":-51,"primary":true,'
        '"status":"CONNECTED","configured":true,"euiAddress":"02:00:00:AA:BB:CC",'
        '"ipV4":{"ipAddress":"192.0.2.10","prefixSize":24,"gateway":"192.0.2.1",'
        '"dnsServer":"198.51.100.53"},"ipV6":{"ipAddress":"2001:db8:0:0:200:ff:fe00:abcd",'
        '"prefixSize":64,"gateway":"fe80::200:ff:fe00:1","dnsServer":""}}]}'
    ),
    (
        SOCKET + '{"sID":1,"msgID":3,"resource":"/iz/info","version":1,"action":"RESPONSE",'
        f'"data":[{{"deviceID":"{SERIAL}","eNumber":"HB774G1B1/K3","brand":"SIEMENS",'
        '"vib":"HB774G1B1","mac":"02-00-00-AA-BB-CC","haVersion":"10.0","swVersion":"3.13.0.4",'
        '"hwVersion":"1.1.1.4","deviceType":"Oven","deviceInfo":"","customerIndex":"K3",'
        f'"serialNumber":"{SERIAL}","fdString":"0608",'
        '"shipSki":"0123456789ABCDEF0123456789ABCDEF01234567"}]}'
    ),
    (
        SOCKET + '{"sID":1,"msgID":4,"resource":"/ci/registeredDevices","version":2,'
        '"action":"NOTIFY","data":[{"endDeviceID":1,"deviceType":"Application",'
        '"deviceName":"Galaxy Phone","deviceID":"a1b2c3d4e5f60718","connected":false,'
        '"protected":false}]}'
    ),
    (
        f"{PREFIX} [homeconnect_websocket.hc_socket] Send     ws://192.0.2.10/homeconnect: "
        '{"sID":1,"msgID":5,"resource":"/ci/authentication","version":2,"action":"GET",'
        '"data":[{"nonce":"nonce-value-1234567890"}]}'
    ),
    (
        SOCKET + '{"sID":1,"msgID":6,"resource":"/ro/values","version":1,"action":"NOTIFY",'
        '"data":[{"uid":32825,"value":"Sunday Roast"},{"uid":32830,"value":""},'
        '{"uid":520,"value":"2026-12-01T13:44:35"},{"uid":552,"value":1}]}'
    ),
    (
        SOCKET + '{"sID":1,"msgID":7,"resource":"/ro/allDescriptionChanges","version":1,'
        '"action":"RESPONSE","data":[{"uid":32773,"parentUID":32828,"default":8203},'
        '{"uid":32772,"parentUID":32828,"default":"Quick Lunch"},'
        '{"access":"READWRITE","value":"Quick Lunch","uid":32825}]}'
    ),
    (
        f"{PREFIX} [custom_components.homeconnect_ws.config_flow] "
        "Discovered Appliance HB774G1B1 @ 2001:db8:0:0:200:ff:fe00:abcd"
    ),
    (
        f"{PREFIX} [custom_components.homeconnect_ws.config_flow] "
        f"Using IPv4 192.0.2.10 instead of SIEMENS-Hood-{SERIAL}"
    ),
    (
        f"{PREFIX} [custom_components.homeconnect_ws] Updating discovery keys for "
        f"homeconnect_ws entry {SERIAL} {{}} -> {{'zeroconf': ()}}"
    ),
    (
        f"{PREFIX} [custom_components.homeconnect_ws.hc_auth] "
        "HC: processing SIEMENS-EX851LYV5E-020000AABBCC"
    ),
    (
        f"{PREFIX} [custom_components.homeconnect_ws.coordinator] Can't connect to 192.0.2.10, "
        "retrying (WSServerHandshakeError(RequestInfo(url=URL('ws://192.0.2.10/homeconnect'), "
        "headers=<CIMultiDictProxy('Host': '192.0.2.10')>)))"
    ),
    (
        f"{PREFIX} [custom_components.homeconnect_ws.config_flow] "
        "Could not parse redirect URL: hcauth://auth/prod?code=authcode123&state=xyz"
    ),
    (
        "2026-12-06 15:52:18.577+01:00 ERROR (MainThread) [homeassistant.components.api] "
        "Error during service call to homeconnect_ws.select_program_with_options with target "
        "{'device_id': '0123456789abcdef0123456789abcdef'}: Error 516 selecting program, "
        "resource /ro/selectedProgram"
    ),
    (
        f"{PREFIX} [homeconnect_websocket.session] Received Code 504: 504 GatewayTimeout "
        "for Message 4024678272"
    ),
    (f"{PREFIX} [homeconnect_websocket.session] Socket closed with code 1002 (192.0.2.10)"),
    (
        f"{PREFIX} [custom_components.homeconnect_ws.log_redact] "
        "homeconnect-websocket version 1.5.4.3"
    ),
]
KEEP = [
    "19:27:12.831",
    '"resource":"/ni/info"',
    '"rssi":-51',
    '"ssid":"<ssid1>"',
    '"euiAddress":"<mac1>"',
    '"status":"CONNECTED"',
    '"eNumber":"HB774G1B1/K3"',
    '"swVersion":"3.13.0.4"',
    '"hwVersion":"1.1.1.4"',
    '"deviceType":"Oven"',
    '"uid":32825',
    '{"uid":32830,"value":""}',
    '{"uid":520,"value":"2026-12-01T13:44:35"}',
    '{"uid":552,"value":1}',
    '{"uid":32773,"parentUID":32828,"default":8203}',
    f'{{"uid":32772,"parentUID":32828,"default":"{REDACTED}"}}',
    f'{{"access":"READWRITE","value":"{REDACTED}","uid":32825}}',
    "Discovered Appliance HB774G1B1 @ <ip6-private-3.1>",
    '"gateway":"<ip4-private-1.2>"',
    '"dnsServer":"<ip4-private-2.1>"',
    '"gateway":"<ip6-link-local-4.1>"',
    "[homeconnect_websocket.hc_socket]",
    '"msgID":6',
    "Error 516 selecting program",
    "homeconnect_ws.select_program_with_options",
    "Received Code 504: 504 GatewayTimeout for Message 4024678272",
    "Socket closed with code 1002 (<ip4-private-1.1>)",
    "homeconnect-websocket version 1.5.4.3",
]


def _oven_entry(hass: HomeAssistant) -> None:
    data = json.loads((FIXTURES / "hb774g1b1_oven.json").read_text())["entry_data"]
    MockConfigEntry(domain=DOMAIN, data=data).add_to_hass(hass)


async def test_lines_lose_private_data(hass: HomeAssistant) -> None:
    """No address, identifier, network or phone name or favorite name stays."""
    _oven_entry(hass)
    redact = build_redactor(hass)
    text = "\n".join(redact(line) for line in LINES)
    for secret in SECRETS:
        assert secret not in text, secret
    for kept in KEEP:
        assert kept in text, kept


async def test_text_uids_come_from_profile(hass: HomeAssistant) -> None:
    """Favorite and program names of the stored oven profile are user text."""
    _oven_entry(hass)
    redact = build_redactor(hass)
    assert {"32825", "32772"} <= redact._text_uids
    assert "520" not in redact._text_uids


async def test_build_redactor_uses_entry_secrets(hass: HomeAssistant) -> None:
    """Host, keys and identifiers of configured appliances are removed anywhere."""
    data = json.loads((FIXTURES / "hb774g1b1_oven.json").read_text())["entry_data"]
    data["description"]["info"]["serialNumber"] = SERIAL
    data.update(host="oven.example", psk="c2VjcmV0LXBzay12YWx1ZQ", aes_iv="c2VjcmV0LWl2")
    MockConfigEntry(domain=DOMAIN, data=data, unique_id="unique-oven-id").add_to_hass(hass)
    redact = build_redactor(hass)
    line = redact(f"host oven.example psk c2VjcmV0LXBzay12YWx1ZQ id unique-oven-id {SERIAL}")
    assert "oven.example" not in line
    assert "c2VjcmV0" not in line
    assert "unique-oven-id" not in line
    assert SERIAL not in line
    assert line == f"host <HB774G1B1 hostname> psk {REDACTED} id <HB774G1B1 id> <HB774G1B1 id>"


def test_same_address_same_placeholder() -> None:
    """Family, scope and network stay visible, one address keeps its placeholder."""
    redact = Redactor()
    assert redact("Connecting to 192.0.2.10") == "Connecting to <ip4-private-1.1>"
    assert redact("Connecting to 192.0.2.11") == "Connecting to <ip4-private-1.2>"
    assert redact("Connecting to 198.51.100.7") == "Connecting to <ip4-private-2.1>"
    assert redact("Closing connection to 192.0.2.10") == "Closing connection to <ip4-private-1.1>"
    assert redact("Connecting to [fe80::1]") == "Connecting to [<ip6-link-local-3.1>]"
    assert redact("Discovered @ 2a00::1:20") == "Discovered @ <ip6-global-4.1>"
    assert redact("Discovered @ fd00::20") == "Discovered @ <ip6-ula-5.1>"
    assert redact('"gateway":"::","dnsServer":"0.0.0.0"') == '"gateway":"::","dnsServer":"0.0.0.0"'


def test_known_host_only_as_whole_value() -> None:
    """A known host shows model, family and network, a longer address stays apart."""
    redact = Redactor(hosts={"192.0.2.1": "HB774G1B1", "2001:db8::1": "LC91KLT60"})
    line = redact("wss://192.0.2.10/homeconnect wss://192.0.2.1/homeconnect")
    assert line == (
        "wss://<ip4-private-1.2>/homeconnect wss://<HB774G1B1 ip4-private-1.1>/homeconnect"
    )
    assert redact("Connecting to 2001:db8::1") == "Connecting to <LC91KLT60 ip6-private-2.1>"


def test_registered_apps_stay_apart() -> None:
    """Our own app name stays, other names and ids get placeholders."""
    redact = Redactor()
    line = redact(
        '[{"deviceName":"Galaxy Phone","deviceID":"a1b2c3d4e5f60718"},'
        '{"deviceName":"Homeassistant","deviceID":"0000aaaa"},'
        '{"deviceName":"Homeassistant","deviceID":"0000bbbb"}]'
    )
    assert line == (
        '[{"deviceName":"<name1>","deviceID":"<dev1>"},'
        '{"deviceName":"Homeassistant","deviceID":"<dev2>"},'
        '{"deviceName":"Homeassistant","deviceID":"<dev3>"}]'
    )


def _raise_in(path: str, error: str) -> logging.LogRecord:
    """Return an ERROR record whose traceback runs through a file at path."""
    module = compile(f"def fail():\n    raise {error}\n", path, "exec")
    try:
        FunctionType(module.co_consts[0], {})()
    except Exception:  # noqa: BLE001
        exc_info = sys.exc_info()
    return logging.LogRecord(
        "homeassistant", logging.ERROR, "", 0, "Error doing job: %s", ("failed",), exc_info
    )


LIBRARY = "/usr/local/lib/python3.14/site-packages/homeconnect_websocket/session.py"
OURS = "/config/custom_components/homeconnect_ws/coordinator.py"
ZEROCONF = "/usr/local/lib/python3.14/site-packages/zeroconf/_cache.py"


def test_other_loggers_only_about_us() -> None:
    """Errors of other loggers come along only when they name us or run through our code."""
    assert is_ours(_raise_in(LIBRARY, "AttributeError('close')"))
    assert is_ours(_raise_in(OURS, "OSError(113, 'Connect call failed')"))
    # zeroconf about our service type counts, other errors without us do not.
    assert is_ours(_raise_in(ZEROCONF, "KeyError('_homeconnect._tcp.local.')"))
    assert not is_ours(_raise_in(ZEROCONF, "KeyError('_other._tcp.local.')"))
    setup = logging.LogRecord(
        "homeassistant.config_entries",
        logging.ERROR,
        "",
        0,
        "Error setting up entry %s for %s",
        ("SIEMENS Hob", DOMAIN),
        None,
    )
    assert is_ours(setup)
    setup = logging.LogRecord(
        "homeassistant.setup", logging.INFO, "", 0, "Setting up %s", (DOMAIN,), None
    )
    assert is_ours(setup)
    stage = logging.LogRecord(
        "homeassistant.bootstrap", logging.INFO, "", 0, "Setting up stage 2: %s", ({DOMAIN},), None
    )
    assert not is_ours(stage)
    service = logging.LogRecord(
        "homeassistant.components.websocket_api.http.connection",
        logging.ERROR,
        "",
        0,
        "[123] Not a Homeconnect Appliance",
        (),
        None,
    )
    assert is_ours(service)
    other = logging.LogRecord(
        "homeassistant.components.other", logging.WARNING, "", 0, "other 192.0.2.99", (), None
    )
    assert not is_ours(other)
    debug = logging.LogRecord(
        "homeconnect_websocket.hc_socket", logging.DEBUG, "", 0, "Received", (), None
    )
    assert is_ours(debug)


def test_cause_through_our_code() -> None:
    """An error raised elsewhere counts when its cause ran through our code."""
    cause = _raise_in(OURS, "OSError(113, 'Connect call failed')").exc_info
    assert cause is not None
    wrapped = RuntimeError("wrapped")
    wrapped.__cause__ = cause[1]
    exc_info = (RuntimeError, wrapped, None)
    record = logging.LogRecord("asyncio", logging.ERROR, "", 0, "Task failed", (), exc_info)
    assert is_ours(record)


async def test_names_and_registry_ids(hass: HomeAssistant) -> None:
    """User device names, entity ids and device ids of our entries get placeholders."""
    data = json.loads((FIXTURES / "hb774g1b1_oven.json").read_text())["entry_data"]
    entry = MockConfigEntry(domain=DOMAIN, data=data, title="SIEMENS Oven")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "oven")}, name="SIEMENS Oven"
    )
    dr.async_get(hass).async_update_device(device.id, name_by_user="Ground Floor Kitchen Oven")
    entity = er.async_get(hass).async_get_or_create(
        "sensor",
        DOMAIN,
        "oven-water_tank",
        config_entry=entry,
        device_id=device.id,
        suggested_object_id="ground_floor_kitchen_oven_water_tank",
        translation_key="water_tank",
    )
    redact = build_redactor(hass)
    line = redact(
        f"Error adding entity {entity.entity_id} and sensor.ground_floor_kitchen_oven_door "
        f"for Ground Floor Kitchen Oven, device {device.id}, SIEMENS Oven"
    )
    assert line == (
        "Error adding entity <sensor HB774G1B1 water_tank> and sensor.<HB774G1B1 name>_door "
        "for <HB774G1B1 name>, device <HB774G1B1 device>, SIEMENS Oven"
    )
