"""Tests for binary sensor entity."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING
from unittest.mock import patch

from custom_components.homeconnect_ws.coordinator import HomeConnectCoordinator
from homeassistant.const import ATTR_FRIENDLY_NAME, STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from . import setup_config_entry
from .const import MOCK_CONFIG_DATA

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeconnect_websocket.testutils import MockAppliance


async def test_setup(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,  # noqa: ARG001
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test setting up entity."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)

    state = hass.states.get("binary_sensor.fake_brand_homeappliance_binarysensor")
    assert state
    assert state.state == STATE_OFF
    assert state.name == "Fake_brand HomeAppliance BinarySensor"
    assert state.attributes[ATTR_FRIENDLY_NAME] == "Fake_brand HomeAppliance BinarySensor"

    state = hass.states.get("binary_sensor.fake_brand_homeappliance_binarysensor_enum")
    assert state
    assert state.state == STATE_UNKNOWN
    assert state.name == "Fake_brand HomeAppliance BinarySensor.Enum"
    assert state.attributes[ATTR_FRIENDLY_NAME] == "Fake_brand HomeAppliance BinarySensor.Enum"


async def test_update(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test updating entity."""
    entity_id = "binary_sensor.fake_brand_homeappliance_binarysensor"
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)

    await mock_appliance.entities["Test.BinarySensor"].update({"value": True})
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == STATE_ON

    await mock_appliance.entities["Test.BinarySensor"].update({"value": False})
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == STATE_OFF


async def test_update_enum(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test updating entity with enum."""
    entity_id = "binary_sensor.fake_brand_homeappliance_binarysensor_enum"
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)

    await mock_appliance.entities["Test.BinarySensor.Enum"].update({"value": 0})
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == STATE_OFF

    await mock_appliance.entities["Test.BinarySensor.Enum"].update({"value": 1})
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.state == STATE_ON


async def test_connection_sensor_follows_session(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """The connection sensor follows the session without a coordinator update."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    entity_ids = [
        state.entity_id
        for state in hass.states.async_all("binary_sensor")
        if state.entity_id.endswith("_connection")
    ]
    assert len(entity_ids) == 1
    assert hass.states.get(entity_ids[0]).state == STATE_ON

    mock_appliance.session.connected = False
    with patch.object(HomeConnectCoordinator, "async_request_refresh") as refresh:
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
        await hass.async_block_till_done(wait_background_tasks=True)

    assert hass.states.get(entity_ids[0]).state == STATE_OFF
    refresh.assert_not_called()
