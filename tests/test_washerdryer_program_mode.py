"""WasherDryer options of a WNC254AS0 washer dryer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from custom_components.homeconnect_ws.select import HCSelect
from homeconnect_websocket.message import Action, Message

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockApplianceType

FIXTURES = Path(__file__).parent / "fixtures"
FIXTURE = FIXTURES / "wnc254as0_washerdryer.json"
KEY = "select_laundry_washer_dryer_program_mode"
UID = 27395


async def test_program_mode(mock_homeconnect_appliance: MockApplianceType) -> None:
    """The select is on by default, shows the reported mode and writes the new one."""
    fixture = json.loads(FIXTURE.read_text())
    appliance = await mock_homeconnect_appliance(description=fixture["entry_data"]["description"])
    state = next(item for item in fixture["appliance_state"]["entities"] if item["uid"] == UID)
    await appliance._update_entities(
        [
            {"uid": UID, "available": state["available"], "access": state["access"].upper()},
            {"uid": UID, "value": state["value_raw"]},
        ]
    )
    available = get_available_entities(appliance)
    data = HCData(
        appliance=appliance,
        device_info={},
        available_entity_descriptions=available,
        coordinator=MagicMock(connected=True),
    )
    select = HCSelect(next(item for item in available["select"] if item.key == KEY), data)

    assert select.entity_registry_enabled_default is True
    assert select.available
    assert select.options == ["washing", "washinganddrying", "drying"]
    assert select.current_option == "washing"

    await select.async_select_option("drying")
    appliance.session.send_sync.assert_awaited_once_with(
        Message(resource="/ro/values", action=Action.POST, data={"uid": UID, "value": 2})
    )


@pytest.mark.parametrize(
    ("fixture", "count"),
    [
        ("wnc254as0_washerdryer", 3),
        ("wnc244070_washerdryer", 3),
        ("wgb244a7nl_washer", 0),
        ("wqb246c7nl_dryer", 0),
        ("wtx87eh0eu_dryer", 0),
    ],
)
async def test_washer_dryer_options_only_on_washer_dryers(
    mock_homeconnect_appliance: MockApplianceType, fixture: str, count: int
) -> None:
    """Only washer dryers get the WasherDryer options."""
    data = json.loads((FIXTURES / f"{fixture}.json").read_text())
    appliance = await mock_homeconnect_appliance(description=data["entry_data"]["description"])
    found = [
        item
        for items in get_available_entities(appliance).values()
        for item in items
        if "_washer_dryer_" in item.key
    ]
    assert len(found) == count
