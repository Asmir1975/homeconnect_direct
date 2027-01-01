"""Tests for the consumption sensors, created with the first reported value."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from custom_components.homeconnect_ws import coordinator
from homeassistant.const import CONF_DESCRIPTION, STATE_UNAVAILABLE
from homeassistant.helpers import entity_registry as er
from homeconnect_websocket.testutils import MockAppliance

from . import setup_config_entry
from .const import MOCK_CONFIG_DATA

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

FIXTURE = Path(__file__).parent / "fixtures" / "wnc244070_washerdryer.json"
DESCRIPTION = json.loads(FIXTURE.read_text())["entry_data"]["description"]
ENERGY_UID = 627
WATER_UID = 622
LAST_ENERGY_UID = 628
SUMMARY_UID = 625
LAST_WATER_UID = 623
KEYS = (
    "sensor_energy_consumed",
    "sensor_water_consumed",
    "sensor_laundry_detergent_consumed",
    "sensor_laundry_softener_consumed",
)


@pytest.fixture
def appliances(monkeypatch: pytest.MonkeyPatch) -> list[MockAppliance]:
    """Give each setup of the config entry a new Appliance, like a restart does."""
    created = []

    def make(*_: object, **__: object) -> MockAppliance:
        appliance = MockAppliance(deepcopy(DESCRIPTION), "host", "app", "id", "psk", "iv")
        appliance.session.connected = True
        created.append(appliance)
        return appliance

    monkeypatch.setattr(coordinator, "HomeAppliance", Mock(side_effect=make))
    monkeypatch.setattr(coordinator.HomeConnectCoordinator, "connected", True)
    return created


def consumption_entries(hass: HomeAssistant) -> dict[str, er.RegistryEntry]:
    """Return the registry entries of the consumption sensors, by key."""
    entries = er.async_get(hass).entities.values()
    return {key: entry for entry in entries for key in KEYS if entry.unique_id.endswith(f"-{key}")}


async def setup(hass: HomeAssistant) -> None:
    """Set up a config entry for the washer-dryer."""
    assert await setup_config_entry(hass, {**MOCK_CONFIG_DATA, CONF_DESCRIPTION: DESCRIPTION})
    await hass.async_block_till_done()


async def report(hass: HomeAssistant, appliance: MockAppliance, *data: dict) -> None:
    """Deliver description changes or values the way the Appliance sends them."""
    async with appliance.callback_manager:
        await appliance._update_entities(list(data))
    await hass.async_block_till_done()


async def test_not_created_without_a_value(
    hass: HomeAssistant, appliances: list[MockAppliance]
) -> None:
    """The profile lists the counters, without a report there is no sensor."""
    await setup(hass)
    assert consumption_entries(hass) == {}

    # Access alone is not enough
    await report(hass, appliances[-1], {"uid": ENERGY_UID, "access": "READ", "available": True})
    assert consumption_entries(hass) == {}

    # A value for a counter that stays closed is not enough either
    await report(hass, appliances[-1], {"uid": WATER_UID, "value": 5000})
    assert consumption_entries(hass) == {}


async def test_created_with_the_first_value(
    hass: HomeAssistant, appliances: list[MockAppliance]
) -> None:
    """Only the reported counter gets a sensor, enabled, and only once."""
    await setup(hass)
    await report(
        hass,
        appliances[-1],
        {"uid": WATER_UID, "access": "READ", "available": True},
        {"uid": WATER_UID, "value": 15110000},
    )

    entries = consumption_entries(hass)
    assert list(entries) == ["sensor_water_consumed"]
    assert entries["sensor_water_consumed"].disabled_by is None
    entity_id = entries["sensor_water_consumed"].entity_id
    assert float(hass.states.get(entity_id).state) == 15110.0

    await report(hass, appliances[-1], {"uid": WATER_UID, "value": 15177000})
    assert float(hass.states.get(entity_id).state) == 15177.0
    assert len(hass.states.async_entity_ids("sensor")) == len(
        set(hass.states.async_entity_ids("sensor"))
    )


async def test_known_sensor_is_back_after_a_restart(
    hass: HomeAssistant, appliances: list[MockAppliance], caplog: pytest.LogCaptureFixture
) -> None:
    """A sensor that was created once is added before the Appliance reports again."""
    await setup(hass)
    open_energy = {"uid": ENERGY_UID, "access": "READ", "available": True}
    await report(hass, appliances[-1], open_energy, {"uid": ENERGY_UID, "value": 229644.0})
    entity_id = consumption_entries(hass)["sensor_energy_consumed"].entity_id

    entry = hass.config_entries.async_entries("homeconnect_ws")[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    await report(hass, appliances[-1], open_energy, {"uid": ENERGY_UID, "value": 230367.0})
    assert float(hass.states.get(entity_id).state) == 230.367
    assert "already exists" not in caplog.text
    assert "does not generate unique IDs" not in caplog.text


def summary(*details: tuple[int, float]) -> dict:
    """Return a Program Session Summary value with these details."""
    listed = [{"uid": uid, "value": value} for uid, value in details]
    return {"uid": SUMMARY_UID, "value": {"sequence": [{"details": listed}]}}


async def test_last_run_consumption(hass: HomeAssistant, appliances: list[MockAppliance]) -> None:
    """The values of the last program come from the summary, in kWh and liters."""
    await setup(hass)

    def last_states() -> dict[str, float]:
        entries = er.async_get(hass).entities.values()
        return {
            entry.unique_id.rsplit("-", 1)[-1]: float(hass.states.get(entry.entity_id).state)
            for entry in entries
            if entry.unique_id.endswith("_last_run")
        }

    opened = [
        {"uid": uid, "access": "READ", "available": True}
        for uid in (SUMMARY_UID, LAST_ENERGY_UID, LAST_WATER_UID)
    ]
    # A summary without the values creates no sensor
    await report(hass, appliances[-1], *opened, summary((626, 0)))
    assert last_states() == {}

    await report(hass, appliances[-1], summary((LAST_ENERGY_UID, 1062.0), (LAST_WATER_UID, 56000)))
    assert last_states() == {
        "sensor_energy_last_run": 1.062,
        "sensor_water_last_run": 56.0,
    }
