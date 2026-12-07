"""Tests for a connection that closes without a state callback."""

from __future__ import annotations

from datetime import timedelta
from typing import TYPE_CHECKING

import pytest
from homeassistant.util import dt as dt_util
from homeconnect_websocket import ConnectionState
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from . import setup_config_entry
from .const import MOCK_CONFIG_DATA

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeconnect_websocket.testutils import MockAppliance


async def _setup(hass: HomeAssistant, appliance: MockAppliance) -> tuple:
    appliance.session.connected = True
    appliance.session.connection_state = ConnectionState.CONNECTED
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    coordinator = hass.config_entries.async_entries("homeconnect_ws")[0].runtime_data.coordinator
    coordinator.connected = True
    coordinator.async_set_updated_data(None)
    states = hass.states.async_all()
    connection = next(s.entity_id for s in states if s.entity_id.endswith("_connection"))
    others = [s.entity_id for s in states if s.state != "unavailable" and s.entity_id != connection]
    assert others
    assert hass.states.get(connection).state == "on"
    return coordinator, connection, others


async def _tick(hass: HomeAssistant, seconds: int) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done()


async def test_silent_close(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The connection sensor turns off first, the others follow after the grace period."""
    coordinator, connection, others = await _setup(hass, mock_appliance)
    mock_appliance.session.connected = False

    await _tick(hass, 61)
    assert hass.states.get(connection).state == "off"
    assert all(hass.states.get(e).state != "unavailable" for e in others)
    assert "no reconnect is running" not in caplog.text

    coordinator._reconnect_timer.cancel()
    coordinator._connection_reconnect_callback()
    await hass.async_block_till_done()
    assert all(hass.states.get(e).state == "unavailable" for e in others)

    await _tick(hass, 122)
    assert coordinator._reconnect_timer is None
    assert caplog.text.count("no reconnect is running") == 1

    mock_appliance.session.connected = True
    await coordinator._connection_state_callback(ConnectionState.CONNECTED)
    assert hass.states.get(connection).state == "on"
    assert all(hass.states.get(e).state != "unavailable" for e in others)


async def test_late_reconnect_keeps_the_running_timer(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """A reconnect after the check must not leave a second timer behind."""
    coordinator, _, _ = await _setup(hass, mock_appliance)
    mock_appliance.session.connected = False
    await _tick(hass, 61)
    timer = coordinator._reconnect_timer

    await coordinator._connection_state_callback(ConnectionState.RECONNECTING)
    assert coordinator._reconnect_timer is timer
    await coordinator._connection_state_callback(ConnectionState.CONNECTED)
    assert timer.cancelled()


async def test_no_warning_while_reconnecting(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
    caplog: pytest.LogCaptureFixture,
) -> None:
    """An appliance that stays away is still retried, so a reload is not needed."""
    coordinator, _, others = await _setup(hass, mock_appliance)
    mock_appliance.session.connected = False
    mock_appliance.session.connection_state = ConnectionState.RECONNECTING
    await coordinator._connection_state_callback(ConnectionState.RECONNECTING)
    coordinator._reconnect_timer.cancel()
    coordinator._connection_reconnect_callback()
    assert all(hass.states.get(e).state == "unavailable" for e in others)
    assert "no reconnect is running" not in caplog.text


@pytest.mark.parametrize(
    ("state", "connected"),
    [
        (ConnectionState.CONNECTED, True),
        (ConnectionState.RECONNECTING, False),
        (ConnectionState.HANDSHAKE, False),
        (ConnectionState.CLOSING, False),
    ],
)
async def test_check_ignores_other_states(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
    state: ConnectionState,
    connected: bool,  # noqa: FBT001
) -> None:
    """A working connection and a running reconnect are left alone."""
    coordinator, _, _ = await _setup(hass, mock_appliance)
    mock_appliance.session.connection_state = state
    mock_appliance.session.connected = connected
    await _tick(hass, 61)
    assert coordinator._reconnect_timer is None
