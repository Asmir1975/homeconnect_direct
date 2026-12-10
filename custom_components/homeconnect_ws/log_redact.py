"""Remove addresses, identifiers and user text from log lines of this integration."""

from __future__ import annotations

import logging
import re
import sys
import traceback
from importlib.metadata import PackageNotFoundError, version
from ipaddress import ip_address, ip_network
from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import REDACTED
from homeassistant.const import CONF_DESCRIPTION, CONF_DEVICE_ID, CONF_HOST
from homeassistant.const import __version__ as ha_version
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util
from homeassistant.util import slugify

from .const import CONF_AES_IV, CONF_PSK, DOMAIN
from .diagnostics import USER_TEXT, host_kind

if TYPE_CHECKING:
    from collections.abc import Iterable

    from homeassistant.core import HomeAssistant

LOGGERS = (f"custom_components.{DOMAIN}", "homeconnect_websocket")
LOG_FORMAT = "%(asctime)s.%(msecs)03d %(levelname)s (%(threadName)s) [%(name)s] %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_LOGGER = logging.getLogger(__name__)

# Values in /ci/info, /iz/info, /ni/info, /ci/registeredDevices and /ci/authentication.
_KEYS = (
    "deviceID",
    "serialNumber",
    "mac",
    "shipSki",
    "ssid",
    "euiAddress",
    "ipAddress",
    "gateway",
    "dnsServer",
    "deviceName",
    "nonce",
    "response",
)
_ADDRESS_KEYS = {"ipAddress", "gateway", "dnsServer"}
_JSON_KEY = re.compile(r'"({})":(\s*)"([^"]*)"'.format("|".join(_KEYS)))
# Our own app name in /ci/registeredDevices (coordinator.py), not personal.
_APP_NAME = "Homeassistant"
_BOUNDARY = r"(?<![\w.:-])({})(?![\w.:-])"
# Names also sit inside entity ids, like sensor.<name>_water_tank.
_NAME_BOUNDARY = r"(?<![A-Za-z0-9])({})(?![A-Za-z0-9])"
# One entity object like {"uid":32772,"parentUID":32828,"default":"..."}, any key order.
_OBJECT = re.compile(r"\{[^{}]*\}")
_UID = re.compile(r'"uid":\s*(\d+)\b')
_STRING = re.compile(r'"(\w+)":(\s*)"([^"]+)"')
# Structure, not user text.
_STRING_KEEP = {"access", "contentType", "protocolType"}
_QUERY = re.compile(r"([?&](?:code|state|token|access_token|refresh_token)=)[^&\s'\"]+")
_HA_ID = re.compile(r"\b[A-Za-z]+-[A-Za-z0-9]+-[0-9A-Fa-f]{12,}\b|\b\d{15,}\b|\b[0-9a-f]{32}\b")
_MAC = re.compile(r"\b[0-9A-Fa-f]{2}(?:[:-][0-9A-Fa-f]{2}){5}\b")
# Versions like "swVersion":"3.13.0.4" or "version 1.5.4.3" look like addresses and stay.
_IPV4 = re.compile(r'(?<!Version":")(?<!"value":")(?<!version )\b(?:\d{1,3}\.){3}\d{1,3}\b')
_IPV6 = re.compile(r"(?<![\w:])[0-9A-Fa-f:]*:[0-9A-Fa-f:]*:[0-9A-Fa-f:]*(?![\w:])")
# Records of other loggers count only if they name us or run through our code.
_OUR_TEXT = re.compile(
    rf"\b{DOMAIN}\b|homeconnect[_-]websocket|_homeconnect\._tcp|Not a Homeconnect Appliance"
)
# These list every integration (and the analytics uuid), naming us proves nothing.
_LISTS_ALL = ("homeassistant.bootstrap", "homeassistant.components.analytics")
_OUR_FILE = re.compile(rf"[/\\](?:custom_components[/\\]{DOMAIN}|homeconnect_websocket)[/\\]")


class Redactor:
    """Clean log lines, the same value gets the same placeholder in one file."""

    def __init__(
        self,
        secrets: dict[str, str] | None = None,
        text_uids: Iterable[int] = (),
        hosts: dict[str, str] | None = None,
        names: dict[str, str] | None = None,
    ) -> None:
        """Take known secrets, user text uids, hosts with their model and user names."""
        self._labels: dict[str, str] = {}
        self._counts: dict[str, int] = {}
        self._nets: dict[str, tuple[int, dict[str, int]]] = {}
        # The host shows model, family and network, so lines stay assigned.
        secrets = dict(secrets or {})
        for host, model in (hosts or {}).items():
            address = self._address(host) or "<hostname>"
            secrets[host] = f"<{model} {address.strip('<>')}>"
        self._secrets = {key: label for key, label in secrets.items() if len(key) >= 4}
        self._names = {key.lower(): label for key, label in (names or {}).items() if len(key) >= 4}
        # Whole values only, 192.0.2.1 must not change 192.0.2.10.
        self._secret_re = self._pattern(_BOUNDARY, self._secrets)
        self._name_re = self._pattern(_NAME_BOUNDARY, self._names, re.IGNORECASE)
        self._text_uids = {str(uid) for uid in text_uids}

    @staticmethod
    def _pattern(boundary: str, values: dict[str, str], flags: int = 0) -> re.Pattern[str] | None:
        if not values:
            return None
        return re.compile(
            boundary.format("|".join(map(re.escape, sorted(values, key=len)[::-1]))), flags
        )

    def _label(self, kind: str, value: str) -> str:
        key = value.lower()
        if key not in self._labels:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            self._labels[key] = f"<{kind}{self._counts[kind]}>"
        return self._labels[key]

    def _address(self, value: str) -> str | None:
        """Return <ip4-private-1.2>: family, scope, network and host number."""
        try:
            address = ip_address(value.strip("[]").split("%")[0])
        except ValueError:
            return None
        if address.is_unspecified or address.is_loopback:
            return value  # "::" means not set, it identifies nothing
        family, scope = host_kind(str(address)).split(" ")
        prefix = 24 if address.version == 4 else 64
        network = str(ip_network(f"{address}/{prefix}", strict=False))
        if network not in self._nets:
            self._nets[network] = (len(self._nets) + 1, {})
        number, members = self._nets[network]
        members.setdefault(str(address), len(members) + 1)
        return f"<ip{family[-1]}-{scope}-{number}.{members[str(address)]}>"

    def _json_value(self, match: re.Match[str]) -> str:
        key, space, value = match.groups()
        if not value or value.startswith("<") or (key == "deviceName" and value == _APP_NAME):
            return match.group(0)
        if key in {"deviceID", "deviceName"}:
            # Registered apps stay apart, as <dev1>, <name1>.
            value = self._label("dev" if key == "deviceID" else "name", value)
        elif key in _ADDRESS_KEYS:
            value = self._address(value) or REDACTED
        elif key in {"ssid", "euiAddress", "mac"}:
            # A change of network or interface stays visible.
            value = self._label("ssid" if key == "ssid" else "mac", value)
        else:
            value = REDACTED
        return f'"{key}":{space}"{value}"'

    def _user_text(self, match: re.Match[str]) -> str:
        """Hide every string of a user text entity: value, default and others."""
        uid = _UID.search(match.group(0))
        if uid is None or uid.group(1) not in self._text_uids:
            return match.group(0)
        return _STRING.sub(
            lambda m: (
                m.group(0)
                if m.group(1) in _STRING_KEEP
                else f'"{m.group(1)}":{m.group(2)}"{REDACTED}"'
            ),
            match.group(0),
        )

    def _ipv6(self, match: re.Match[str]) -> str:
        text = match.group(0)
        if "::" in text or text.count(":") >= 3:
            return self._address(text) or self._label("addr", text)
        return text  # clock times like 19:27:13

    def __call__(self, line: str) -> str:
        """Return the line without secrets."""
        if self._secret_re is not None:
            line = self._secret_re.sub(lambda m: self._secrets[m.group(0)], line)
        if self._name_re is not None:
            line = self._name_re.sub(lambda m: self._names[m.group(0).lower()], line)
        line = _JSON_KEY.sub(self._json_value, line)
        line = _OBJECT.sub(self._user_text, line)
        line = _QUERY.sub(rf"\1{REDACTED}", line)
        line = _HA_ID.sub(lambda m: self._label("id", m.group(0)), line)
        line = _MAC.sub(lambda m: self._label("mac", m.group(0)), line)
        line = _IPV4.sub(lambda m: self._address(m.group(0)) or m.group(0), line)
        return _IPV6.sub(self._ipv6, line)


def _error_is_ours(record: logging.LogRecord) -> bool:
    """Return True if the traceback runs through our code or names our service."""
    if record.exc_text and (_OUR_FILE.search(record.exc_text) or _OUR_TEXT.search(record.exc_text)):
        return True
    error = record.exc_info[1] if record.exc_info else None
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if _OUR_TEXT.search(str(error)) or any(
            _OUR_FILE.search(frame.filename) for frame in traceback.extract_tb(error.__traceback__)
        ):
            return True
        error = error.__cause__ or error.__context__
    return False


def is_ours(record: logging.LogRecord) -> bool:
    """Our loggers, and records of other loggers that name us or run through our code."""
    if any(record.name == name or record.name.startswith(f"{name}.") for name in LOGGERS):
        return True
    if record.levelno < logging.WARNING and record.name in _LISTS_ALL:
        return False
    try:
        message = record.getMessage()
    except Exception:  # noqa: BLE001
        message = str(record.msg)
    return bool(_OUR_TEXT.search(message)) or (
        record.levelno >= logging.WARNING and _error_is_ours(record)
    )
    try:
        message = record.getMessage()
    except Exception:  # noqa: BLE001
        message = str(record.msg)
    if _OUR_TEXT.search(message) or (record.exc_text and _OUR_FILE.search(record.exc_text)):
        return True
    error = record.exc_info[1] if record.exc_info else None
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if any(
            _OUR_FILE.search(frame.filename) for frame in traceback.extract_tb(error.__traceback__)
        ):
            return True
        error = error.__cause__ or error.__context__
    return False


class OursFilter(logging.Filter):
    """Let only records about this integration through."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Return True for records about this integration."""
        return is_ours(record)


def _walk(node: Any, uids: set[int]) -> None:
    if isinstance(node, dict):
        if isinstance(node.get("name"), str) and USER_TEXT.search(node["name"]) and "uid" in node:
            uids.add(node["uid"])
        for value in node.values():
            _walk(value, uids)
    elif isinstance(node, list):
        for value in node:
            _walk(value, uids)


def build_redactor(hass: HomeAssistant) -> Redactor:
    """Collect secrets, names and user text uids from all appliances of this integration."""
    secrets: dict[str, str] = {}
    hosts: dict[str, str] = {}
    names: dict[str, str] = {}
    uids: set[int] = set()
    device_registry = dr.async_get(hass)
    entity_registry = er.async_get(hass)
    for entry in hass.config_entries.async_entries(DOMAIN):
        data = entry.data
        description = data.get(CONF_DESCRIPTION, {})
        info = description.get("info", {})
        model = info.get("vib") or "appliance"
        # Default names like "Siemens Oven" are not personal and stay readable.
        plain = {str(info.get(key, "")).lower() for key in ("brand", "type", "model", "vib")}
        if data.get(CONF_HOST):
            hosts[str(data[CONF_HOST])] = model
        labels = {
            data.get(CONF_PSK): REDACTED,
            data.get(CONF_AES_IV): REDACTED,
            info.get("shipSki"): REDACTED,
            info.get("mac"): f"<{model} mac>",
        }
        for value in (data.get(CONF_DEVICE_ID), info.get("deviceID"), info.get("serialNumber")):
            labels[value] = f"<{model} id>"
        labels[entry.unique_id] = f"<{model} id>"
        for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
            labels[device.id] = f"<{model} device>"
            for name in (device.name_by_user, device.name):
                if name and not set(slugify(name).split("_")) <= plain:
                    names[name] = names[slugify(name)] = f"<{model} name>"
        for entity in er.async_entries_for_config_entry(entity_registry, entry.entry_id):
            key = entity.translation_key or entity.unique_id.rsplit("-", 1)[-1]
            labels[entity.entity_id] = f"<{entity.domain} {model} {key}>"
        if entry.title and not set(slugify(entry.title).split("_")) <= plain:
            names[entry.title] = names[slugify(entry.title)] = f"<{model} name>"
        secrets.update({str(key): label for key, label in labels.items() if key})
        _walk(description, uids)
    return Redactor(secrets, uids, hosts, names)


async def async_log_header(hass: HomeAssistant) -> None:
    """Log versions and appliances at the start, the file handler cleans the hosts."""
    integration = await async_get_integration(hass, DOMAIN)
    pin = next((req.rsplit("@", 1)[-1][:7] for req in integration.requirements if "@" in req), "")
    try:
        library = await hass.async_add_executor_job(version, "homeconnect-websocket")
    except PackageNotFoundError:
        library = "unknown"
    _LOGGER.info(
        "Debug log start, placeholders are new from here: %s version %s, "
        "homeconnect-websocket version %s %s, "
        "Home Assistant %s, Python %s, UTC offset %s",
        DOMAIN,
        integration.version,
        library,
        pin,
        ha_version,
        sys.version.split()[0],
        dt_util.now().strftime("%z"),
    )
    for entry in hass.config_entries.async_entries(DOMAIN):
        info = entry.data.get(CONF_DESCRIPTION, {}).get("info", {})
        _LOGGER.info(
            "Appliance %s %s %s, firmware version %s, %s, host %s, state %s",
            info.get("brand"),
            info.get("type"),
            info.get("vib"),
            info.get("swVersion"),
            "AES" if entry.data.get(CONF_AES_IV) else "TLS",
            entry.data.get(CONF_HOST),
            entry.state.value,
        )
