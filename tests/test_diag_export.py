"""The saved diagnosis holds only our data, one file per appliance."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest
from custom_components.homeconnect_ws.const import DIAGNOSTICS_DIR, DOMAIN, EXPORT_DIR
from custom_components.homeconnect_ws.diag_export import async_save_diagnostics, file_name
from homeassistant.const import __version__ as ha_version
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .const import MOCK_APPLIANCE_INFO, MOCK_CONFIG_DATA

if TYPE_CHECKING:
    from pathlib import Path

    from homeassistant.core import HomeAssistant

USER_NAME = "Annas Kaffeeecke"


async def setup_named_entry(
    hass: HomeAssistant, tmp_path: Path, unique_id: str = MOCK_APPLIANCE_INFO["serialNumber"]
) -> MockConfigEntry:
    """Set up one appliance the user renamed, with the config folder in tmp_path."""
    hass.config.config_dir = str(tmp_path)
    entry = MockConfigEntry(
        domain=DOMAIN, data=MOCK_CONFIG_DATA, title=USER_NAME, unique_id=unique_id
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # The mock session has no service versions, a real one always has.
    entry.runtime_data.appliance.session.service_versions = {"ro": 1}
    device_registry = dr.async_get(hass)
    for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id):
        device_registry.async_update_device(device.id, name_by_user=USER_NAME)
    return entry


def private_values() -> list[str]:
    """Values that must not reach the file or its path."""
    return [
        MOCK_CONFIG_DATA["host"],
        MOCK_CONFIG_DATA["psk"],
        MOCK_CONFIG_DATA["aes_iv"],
        MOCK_CONFIG_DATA["device_id"],
        MOCK_APPLIANCE_INFO["deviceID"],
        MOCK_APPLIANCE_INFO["serialNumber"],
        MOCK_APPLIANCE_INFO["mac"],
        USER_NAME,
    ]


def saved_files(tmp_path: Path) -> list[Path]:
    """All diagnoses below the export folder."""
    return sorted((tmp_path / EXPORT_DIR).glob(f"{DIAGNOSTICS_DIR}/*.json"))


def read_saved(tmp_path: Path, path: str) -> tuple[str, dict]:
    """Read one saved file."""
    text = (tmp_path / path).read_text(encoding="utf-8")
    return text, json.loads(text)


@pytest.mark.usefixtures("mock_appliance", "patch_entity_description")
async def test_saved_diagnosis_only_ours(hass: HomeAssistant, tmp_path: Path) -> None:
    """Our data plus two versions, no other integration, no private value."""
    entry = await setup_named_entry(hass, tmp_path)

    first = await async_save_diagnostics(hass, entry)
    second = await async_save_diagnostics(hass, entry)

    assert first == f"{EXPORT_DIR}/{DIAGNOSTICS_DIR}/HomeAppliance_Fake_vib.json"
    assert second == first
    assert len(await hass.async_add_executor_job(saved_files, tmp_path)) == 1
    text, content = await hass.async_add_executor_job(read_saved, tmp_path, first)
    assert set(content) == {"created", "home_assistant", "integration", "data"}
    assert set(content["home_assistant"]) == {"version", "installation_type"}
    assert content["home_assistant"]["version"] == ha_version
    assert set(content["integration"]) == {"domain", "version"}
    assert set(content["data"]) == {"entry_data", "appliance_state"}
    for value in private_values():
        assert value not in text
        assert value not in first
    assert content["data"]["entry_data"]["host"] == "ipv4 public"


@pytest.mark.usefixtures("mock_appliance", "patch_entity_description")
async def test_same_model_own_files(hass: HomeAssistant, tmp_path: Path) -> None:
    """Two appliances of one model get one file each."""
    first = await setup_named_entry(hass, tmp_path, "serial-1")
    second = await setup_named_entry(hass, tmp_path, "serial-2")

    for entry in (first, second):
        await async_save_diagnostics(hass, entry)

    assert file_name(hass, first) != file_name(hass, second)
    assert len(await hass.async_add_executor_job(saved_files, tmp_path)) == 2


@pytest.mark.usefixtures("mock_appliance", "patch_entity_description")
async def test_not_loaded_raises(hass: HomeAssistant, tmp_path: Path) -> None:
    """An entry that is not set up has no state to save."""
    entry = await setup_named_entry(hass, tmp_path)
    assert await hass.config_entries.async_unload(entry.entry_id)

    with pytest.raises(HomeAssistantError):
        await async_save_diagnostics(hass, entry)
    assert not await hass.async_add_executor_job(saved_files, tmp_path)
