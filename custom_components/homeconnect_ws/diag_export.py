"""Save the cleaned diagnosis of an appliance in the export folder."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_DESCRIPTION
from homeassistant.const import __version__ as ha_version
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.json import ExtendedJSONEncoder
from homeassistant.helpers.system_info import async_get_system_info
from homeassistant.helpers.translation import async_get_translations
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from .const import DIAGNOSTICS_DIR, DOMAIN, EXPORT_DIR
from .diagnostics import async_get_config_entry_diagnostics

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from . import HCConfigEntry


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _name(entry: HCConfigEntry) -> str:
    info = entry.data.get(CONF_DESCRIPTION, {}).get("info", {})
    name = f"{info.get('type') or 'Appliance'}_{info.get('vib') or 'unknown'}"
    return re.sub(r"[^A-Za-z0-9-]", "_", name)


def file_name(hass: HomeAssistant, entry: HCConfigEntry) -> str:
    """Type and model, plus the end of the entry id only for two of one model."""
    name = _name(entry)
    if any(
        other.entry_id != entry.entry_id and _name(other) == name
        for other in hass.config_entries.async_entries(DOMAIN)
    ):
        name = f"{name}_{entry.entry_id[-6:].lower()}"
    return f"{name}.json"


async def async_save_diagnostics(hass: HomeAssistant, entry: HCConfigEntry) -> str:
    """Write the appliance's file, replacing the last one, and return its path below config."""
    if entry.state is not ConfigEntryState.LOADED:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="not_loaded")
    integration = await async_get_integration(hass, DOMAIN)
    system = await async_get_system_info(hass)
    content = {
        "created": dt_util.now().isoformat(timespec="seconds"),
        "home_assistant": {
            "version": ha_version,
            "installation_type": system["installation_type"],
        },
        "integration": {"domain": DOMAIN, "version": str(integration.version)},
        "data": await async_get_config_entry_diagnostics(hass, entry),
    }
    text = json.dumps(content, cls=ExtendedJSONEncoder, indent=2, ensure_ascii=False)
    name = file_name(hass, entry)
    path = Path(hass.config.path(EXPORT_DIR, DIAGNOSTICS_DIR, name))
    await hass.async_add_executor_job(_write, path, text)
    return f"{EXPORT_DIR}/{DIAGNOSTICS_DIR}/{name}"


async def async_notify_saved(hass: HomeAssistant) -> None:
    """Tell the user where the files are and which one to post."""
    translations = await async_get_translations(hass, hass.config.language, "exceptions", [DOMAIN])
    message = translations.get(
        f"component.{DOMAIN}.exceptions.diagnostics_written.message", "config/{folder}"
    )
    persistent_notification.async_create(
        hass,
        message.replace("{folder}", f"{EXPORT_DIR}/{DIAGNOSTICS_DIR}/"),
        notification_id=f"{DOMAIN}_diagnostics",
    )
