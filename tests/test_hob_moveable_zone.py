"""Zones that follow the pot report where it stands and how big it is (CIT36YWBB)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from custom_components.homeconnect_ws.sensor import HCSensor
from homeassistant.helpers.update_coordinator import CoordinatorEntity

if TYPE_CHECKING:
    from homeconnect_websocket import HomeAppliance
    from homeconnect_websocket.testutils import MockApplianceType

ZONE = "Cooking.Hob.Status.Zone.001"
KEY = "sensor_hob_zone_001_state"

# Zone 001 as in the CIT36YWBB profile.
CIT36YWBB = {
    "info": {"brand": "THERMADOR", "model": "CIT36YWBB", "type": "Hob", "deviceID": "test_hob"},
    "status": [
        {
            "access": "read",
            "available": True,
            "contentType": "pose2D",
            "protocolType": "Object",
            "uid": 11266,
            "name": f"{ZONE}.Position",
        },
        {
            "access": "read",
            "available": True,
            "contentType": "length",
            "protocolType": "Float",
            "uid": 11267,
            "name": f"{ZONE}.LengthX",
        },
        {
            "access": "read",
            "available": True,
            "contentType": "length",
            "protocolType": "Float",
            "uid": 11268,
            "name": f"{ZONE}.LengthY",
        },
        {
            "access": "read",
            "available": True,
            "enumeration": {"0": "NotSelectable", "1": "Off", "2": "Active", "3": "ResiduelHeat"},
            "contentType": "enumeration",
            "protocolType": "Integer",
            "uid": 11270,
            "name": f"{ZONE}.State",
        },
    ],
}


def _state_sensor(appliance: HomeAppliance) -> HCSensor | None:
    available = get_available_entities(appliance)
    description = next((item for item in available["sensor"] if item.key == KEY), None)
    if description is None:
        return None
    runtime = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=MagicMock(),
    )
    return HCSensor(description, runtime)


async def test_moveable_zone_has_position_and_size(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Values as sent in the log of the CIT36YWBB, unit as sent."""
    appliance = await mock_homeconnect_appliance(description=CIT36YWBB)
    sensor = _state_sensor(appliance)
    await appliance.entities[f"{ZONE}.Position"].update(
        {"value": {"x": 17, "y": 25, "angleX": 0.0}}
    )
    await appliance.entities[f"{ZONE}.LengthX"].update({"value": 14})
    await appliance.entities[f"{ZONE}.LengthY"].update({"value": 14})

    attributes = sensor.extra_state_attributes
    assert attributes["Position"] == {"x": 17, "y": 25, "angleX": 0.0}
    assert attributes["Length X"] == 14
    assert attributes["Length Y"] == 14


async def test_position_alone_updates_the_state_sensor(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """The hob often sends only the Position while the pot slides (test 1 of the log)."""
    appliance = await mock_homeconnect_appliance(description=CIT36YWBB)
    sensor = _state_sensor(appliance)
    fields = [appliance.entities[f"{ZONE}.{field}"] for field in ("Position", "LengthX", "LengthY")]
    with patch.object(CoordinatorEntity, "async_added_to_hass", AsyncMock()):
        await sensor.async_added_to_hass()
    for field in fields:
        assert sensor.callback in field._callbacks

    await sensor.async_will_remove_from_hass()
    for field in fields:
        assert sensor.callback not in field._callbacks


async def test_fixed_zones_keep_their_attributes(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """The EX851LYV5E reports Position and size readstatic; its zones stay unchanged."""
    description = json.loads((Path(__file__).parent / "fixtures/ex851lyv5e_hob.json").read_text())
    appliance = await mock_homeconnect_appliance(
        description=description["entry_data"]["description"]
    )
    available = get_available_entities(appliance)
    for item in available["sensor"]:
        if item.key.startswith("sensor_hob_zone_") and item.key.endswith("_state"):
            assert [attribute["name"] for attribute in item.extra_attributes] == ["Type"]
