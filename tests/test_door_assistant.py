"""Door assistant settings of a T36IR905SP and a T18IF905SP."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from custom_components.homeconnect_ws.number import HCNumber
from custom_components.homeconnect_ws.select import HCSelect

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockApplianceType

FIXTURES = Path(__file__).parent / "fixtures"
TIMEOUT = "number_door_assistant_timeout_"
TRIGGER = "select_refrigerator_door_assistant_"


async def _runtime(mock_homeconnect_appliance: MockApplianceType, name: str) -> HCData:
    """Build the runtime data with the values the appliance reported."""
    fixture = json.loads((FIXTURES / f"{name}.json").read_text())
    appliance = await mock_homeconnect_appliance(description=fixture["entry_data"]["description"])
    for state in fixture["appliance_state"]["entities"]:
        if state["name"] in appliance.entities and state["value_raw"] is not None:
            await appliance.entities[state["name"]].update({"value": state["value_raw"]})
    return HCData(
        appliance=appliance,
        device_info={},
        available_entity_descriptions=get_available_entities(appliance),
        coordinator=MagicMock(connected=True),
    )


@pytest.mark.parametrize(
    ("name", "present", "absent"),
    [
        ("t36ir905sp_refrigerator", "fridge", "freezer"),
        ("t18if905sp_freezer", "freezer", "fridge"),
    ],
)
async def test_timeout_and_trigger(
    mock_homeconnect_appliance: MockApplianceType, name: str, present: str, absent: str
) -> None:
    """Each appliance gets the settings of its own compartment only, and can write them."""
    data = await _runtime(mock_homeconnect_appliance, name)
    numbers = {item.key: item for item in data.available_entity_descriptions["number"]}
    selects = {item.key: item for item in data.available_entity_descriptions["select"]}
    assert TIMEOUT + absent not in numbers
    assert f"{TRIGGER}{absent}_trigger" not in selects

    timeout = HCNumber(numbers[TIMEOUT + present], data)
    assert timeout.available
    assert timeout.native_value == 1
    assert (timeout.native_min_value, timeout.native_max_value) == (1, 10)
    await timeout.async_set_native_value(5)
    message = data.appliance.session.send_sync.await_args.args[0]
    assert message.data == {"uid": 10499, "value": 5}

    trigger = HCSelect(selects[f"{TRIGGER}{present}_trigger"], data)
    assert trigger.available
    assert trigger.options == ["push", "pull"]
    assert trigger.current_option == "push"
    await trigger.async_select_option("pull")
    message = data.appliance.session.send_sync.await_args.args[0]
    assert message.data == {"uid": 10497, "value": 2}
