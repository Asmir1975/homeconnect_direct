"""General door state on a fridge whose compartment door reports the same."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from custom_components.homeconnect_ws import coordinator
from custom_components.homeconnect_ws.const import DOMAIN
from homeassistant.const import CONF_DESCRIPTION
from homeassistant.helpers import entity_registry as er
from homeconnect_websocket.testutils import MockAppliance

from . import setup_config_entry
from .const import MOCK_CONFIG_DATA

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

FIXTURE = Path(__file__).parent / "fixtures/t36ir905sp_refrigerator.json"
DESCRIPTION = json.loads(FIXTURE.read_text())["entry_data"]["description"]
GENERAL = (
    ("binary_sensor", "binary_sensor_door_state"),
    ("sensor", "sensor_door_state"),
)
OWN = ("binary_sensor", "binary_sensor_fridge_door_state")


@pytest.mark.parametrize("already_used", [False, True])
async def test_general_door_default(
    hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, *, already_used: bool
) -> None:
    """A new setup gets the general door disabled, an existing one keeps it enabled."""
    appliance = MockAppliance(deepcopy(DESCRIPTION), "host", "app", "id", "psk", "iv")
    appliance.session.connected = True
    monkeypatch.setattr(coordinator, "HomeAppliance", Mock(return_value=appliance))
    monkeypatch.setattr(coordinator.HomeConnectCoordinator, "connected", True)
    registry = er.async_get(hass)

    def unique_id(key: str) -> str:
        return f"{DESCRIPTION['info']['deviceID']}-{key}"

    before = {}
    if already_used:
        before = {
            key: registry.async_get_or_create(platform, DOMAIN, unique_id(key)).entity_id
            for platform, key in GENERAL
        }

    assert await setup_config_entry(hass, {**MOCK_CONFIG_DATA, CONF_DESCRIPTION: DESCRIPTION})
    await hass.async_block_till_done()

    for platform, key in GENERAL:
        entity_id = registry.async_get_entity_id(platform, DOMAIN, unique_id(key))
        assert registry.async_get(entity_id).disabled is not already_used
        assert (hass.states.get(entity_id) is not None) is already_used
        assert before.get(key, entity_id) == entity_id
    own = registry.async_get_entity_id(OWN[0], DOMAIN, unique_id(OWN[1]))
    assert registry.async_get(own).disabled is False
