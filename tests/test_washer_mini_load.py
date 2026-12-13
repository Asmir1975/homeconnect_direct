"""Miniload option of a washer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from custom_components.homeconnect_ws.switch import HCSwitch
from homeconnect_websocket.message import Action, Message

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockApplianceType

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE = FIXTURES / "wgb244a7nl_washer.json"
KEY = "switch_laundry_mini_load"
UID = 24602


async def _switch(mock_homeconnect_appliance: MockApplianceType) -> tuple[HCSwitch, object]:
    fixture = json.loads(FIXTURE.read_text())
    appliance = await mock_homeconnect_appliance(description=fixture["entry_data"]["description"])
    available = get_available_entities(appliance)
    data = HCData(
        appliance=appliance,
        device_info={},
        available_entity_descriptions=available,
        coordinator=MagicMock(connected=True),
    )
    return HCSwitch(next(item for item in available["switch"] if item.key == KEY), data), appliance


async def test_mini_load_follows_the_washer(mock_homeconnect_appliance: MockApplianceType) -> None:
    """The switch follows the reported availability and value, and writes the option."""
    switch, appliance = await _switch(mock_homeconnect_appliance)
    assert switch.entity_registry_enabled_default is True
    assert not switch.available

    await appliance._update_entities(
        [{"uid": UID, "parentUID": 5661, "available": True, "access": "READWRITE", "value": False}]
    )
    assert switch.available
    assert switch.is_on is False

    await appliance._update_entities([{"uid": UID, "parentUID": 5661, "value": True}])
    assert switch.is_on is True

    await appliance._update_entities(
        [{"uid": UID, "parentUID": 5661, "available": False, "access": "NONE"}]
    )
    assert not switch.available


async def test_mini_load_turn_on(mock_homeconnect_appliance: MockApplianceType) -> None:
    """Turning the switch on sends the option value."""
    switch, appliance = await _switch(mock_homeconnect_appliance)
    await appliance._update_entities(
        [{"uid": UID, "parentUID": 5661, "available": True, "access": "READWRITE", "value": False}]
    )
    await switch.async_turn_on()
    appliance.session.send_sync.assert_awaited_once_with(
        Message(resource="/ro/values", action=Action.POST, data={"uid": UID, "value": True})
    )


@pytest.mark.parametrize(
    ("fixture", "count"),
    [
        ("wgb244a7nl_washer", 1),
        ("wnc244070_washerdryer", 1),
        ("wnc254as0_washerdryer", 1),
        ("wqb246c7nl_dryer", 0),
        ("wtx87eh0eu_dryer", 0),
        ("sx63hx52be_dishwasher", 0),
    ],
)
async def test_mini_load_only_where_reported(
    mock_homeconnect_appliance: MockApplianceType, fixture: str, count: int
) -> None:
    """Only appliances with the option get the switch."""
    data = json.loads((FIXTURES / f"{fixture}.json").read_text())
    appliance = await mock_homeconnect_appliance(description=data["entry_data"]["description"])
    found = [item for item in get_available_entities(appliance)["switch"] if item.key == KEY]
    assert len(found) == count
