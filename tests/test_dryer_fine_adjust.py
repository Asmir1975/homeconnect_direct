"""Drying target fine adjust of a WTX87EH0EU, with the messages the dryer sent."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from custom_components.homeconnect_ws.select import HCSelect
from homeassistant.exceptions import ServiceValidationError
from homeconnect_websocket.message import Action

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockApplianceType

KEY = "select_laundry_drying_target_fine_adjust"
UID = 25862


async def _select(mock_homeconnect_appliance: MockApplianceType) -> HCSelect:
    """Make the select with Cotton selected, as reported after connecting."""
    path = Path(__file__).parent / "fixtures/wtx87eh0eu_dryer.json"
    description = json.loads(path.read_text())["entry_data"]["description"]
    appliance = await mock_homeconnect_appliance(description=description)
    await appliance._update_entities(
        [{"uid": UID, "available": True, "access": "READWRITE"}, {"uid": UID, "value": 2}]
    )
    available = get_available_entities(appliance)
    data = HCData(
        appliance=appliance,
        device_info={},
        available_entity_descriptions=available,
        coordinator=MagicMock(connected=True),
    )
    return HCSelect(next(item for item in available["select"] if item.key == KEY), data)


async def test_fine_adjust_follows_the_dryer(mock_homeconnect_appliance: MockApplianceType) -> None:
    """The select shows the value set in the app and is enabled by default."""
    select = await _select(mock_homeconnect_appliance)
    assert select.entity_registry_enabled_default is True
    assert select.options == ["off", "plus1", "plus2", "plus3"]
    assert select.available
    assert select.current_option == "plus2"

    await select._runtime_data.appliance._update_entities([{"uid": UID, "value": 1}])
    assert select.current_option == "plus1"


async def test_fine_adjust_writes_the_raw_value(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """A selection is sent as a plain value write."""
    select = await _select(mock_homeconnect_appliance)
    await select.async_select_option("plus3")

    message = select._runtime_data.appliance.session.send_sync.await_args.args[0]
    assert message.resource == "/ro/values"
    assert message.action == Action.POST
    assert message.data == {"uid": UID, "value": 3}


async def test_fine_adjust_is_read_only_while_running(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """The dryer locks the option when the program starts, the value stays visible."""
    select = await _select(mock_homeconnect_appliance)
    appliance = select._runtime_data.appliance
    await appliance._update_entities([{"uid": UID, "available": True, "access": "READ"}])

    assert select.available
    assert select.current_option == "plus2"
    assert select.extra_state_attributes["readonly"] is True
    with pytest.raises(ServiceValidationError):
        await select.async_select_option("plus1")
    appliance.session.send_sync.assert_not_awaited()
