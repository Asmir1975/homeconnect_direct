"""Switching debug logging off also saves the cleaned diagnosis of each appliance."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from custom_components.homeconnect_ws.const import DIAGNOSTICS_DIR, DOMAIN, EXPORT_DIR
from homeassistant.setup import async_setup_component

from .test_debug_log_ha import _set_level
from .test_diag_export import private_values, saved_files, setup_named_entry

if TYPE_CHECKING:
    from pathlib import Path

    from homeassistant.core import HomeAssistant


@pytest.mark.usefixtures("mock_appliance", "patch_entity_description")
async def test_debug_off_saves_diagnoses(hass: HomeAssistant, tmp_path: Path) -> None:
    """Nothing while debug is on, then one file per appliance."""
    assert await async_setup_component(hass, "logger", {})
    await setup_named_entry(hass, tmp_path, "serial-1")
    await setup_named_entry(hass, tmp_path, "serial-2")

    await _set_level(hass, "DEBUG")
    assert not await hass.async_add_executor_job(saved_files, tmp_path)
    await _set_level(hass, "WARNING")

    files = await hass.async_add_executor_job(saved_files, tmp_path)
    assert len(files) == 2
    message = hass.data["persistent_notification"][f"{DOMAIN}_diagnostics"]["message"]
    assert f"{DOMAIN}_debug_log" in hass.data["persistent_notification"]
    assert f"config/{EXPORT_DIR}/{DIAGNOSTICS_DIR}/" in message
    for file in files:
        text = await hass.async_add_executor_job(file.read_text)
        for value in private_values():
            assert value not in text
