"""Diagnostics support."""

from __future__ import annotations

import re
from ipaddress import ip_address, ip_network
from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.const import CONF_DEVICE_ID, CONF_HOST

from .const import CONF_AES_IV, CONF_PSK

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from . import HCConfigEntry

TO_REDACT = [CONF_PSK, CONF_AES_IV, CONF_DEVICE_ID, "serialNumber", "deviceID", "shipSki", "mac"]
# Text the user can set, like favorite, program or container names.
USER_TEXT = re.compile(r"(Name|UserHint)$")


def host_kind(host: str) -> str:
    """Keep only the kind and scope of a host, not the address."""
    try:
        address = ip_address(host.strip("[]").split("%")[0])
    except ValueError:
        return "hostname"
    if address.is_link_local:
        scope = "link-local"
    elif address.version == 6 and address in ip_network("fc00::/7"):
        scope = "ula"
    elif address.is_private:
        scope = "private"
    else:
        scope = "public" if address.version == 4 else "global"
    return f"ipv{address.version} {scope}"


def _redact_user_text(entity: dict[str, Any]) -> dict[str, Any]:
    """Hide user text, keep empty values so unused slots stay visible."""
    if not USER_TEXT.search(entity["name"]) or not entity.get("value"):
        return entity
    return {**entity, "value": REDACTED, "value_raw": REDACTED}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,  # noqa: ARG001
    entry: HCConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    entry_data = async_redact_data(entry.data, TO_REDACT)
    if CONF_HOST in entry_data:
        entry_data[CONF_HOST] = host_kind(str(entry_data[CONF_HOST]))
    state = entry.runtime_data.appliance.dump()
    state["entities"] = [_redact_user_text(entity) for entity in state["entities"]]
    return {"entry_data": entry_data, "appliance_state": state}
