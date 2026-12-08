"""Hot areas of a full-surface hob (CIT36YWBB)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from custom_components.homeconnect_ws.sensor import HCHotAreas
from homeassistant.helpers.update_coordinator import CoordinatorEntity

if TYPE_CHECKING:
    from homeconnect_websocket import HomeAppliance
    from homeconnect_websocket.testutils import MockApplianceType

STATE_ENUM = {"0": "NotSelectable", "1": "Off", "2": "Active", "3": "ResiduelHeat"}


def _fixed_zone(zone: str, position_uid: int, x: float, y: float) -> list[dict]:
    """Position and State of a fixed zone as in the CIT36YWBB profile."""
    return [
        {
            "access": "readstatic",
            "available": True,
            "initValue": json.dumps({"x": x, "y": y, "angleX": 0}),
            "contentType": "pose2D",
            "protocolType": "Object",
            "uid": position_uid,
            "name": f"Cooking.Hob.Status.Zone.{zone}.Position",
        },
        {
            "access": "readstatic",
            "available": True,
            "enumeration": STATE_ENUM,
            "initValue": "3",
            "contentType": "enumeration",
            "protocolType": "Integer",
            "uid": position_uid + 4,
            "name": f"Cooking.Hob.Status.Zone.{zone}.State",
        },
    ]


CIT36YWBB = {
    "info": {"brand": "THERMADOR", "model": "CIT36YWBB", "type": "Hob", "deviceID": "test_hob"},
    "status": [
        *_fixed_zone("F00", 11777, 15.67, 7.165),
        *_fixed_zone("F33", 11975, 22.165, 33.415),
    ],
}
# Seen on CIT36YWBB 05.12.: switch-off with hot glass at F33, list uid 11974.
F33_HOT = {"uid": 11974, "parentUID": 258, "available": True}


def _hot_areas_sensor(appliance: HomeAppliance) -> HCHotAreas | None:
    available = get_available_entities(appliance)
    if not available["hot_areas"]:
        return None
    runtime = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=MagicMock(),
    )
    return HCHotAreas(available["hot_areas"][0], runtime)


async def test_hot_area_follows_the_status_list(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """A hot area shows while its list is available, and goes with the next snapshot without it."""
    appliance = await mock_homeconnect_appliance(description=CIT36YWBB)
    sensor = _hot_areas_sensor(appliance)
    assert sensor.native_value == 0
    assert sensor.extra_state_attributes == {"Areas": []}

    await appliance._update_entities([F33_HOT])
    assert sensor.native_value == 1
    assert sensor.extra_state_attributes == {"Areas": [{"name": "F33", "x": 22.165, "y": 33.415}]}

    # Seen on CIT36YWBB: allDescriptionChanges of a cold hob has no F zone list.
    await appliance._update_entities([], snapshot=True)
    assert sensor.native_value == 0


async def test_hot_areas_list_callback(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """The sensor writes its state on a change of one of its lists."""
    appliance = await mock_homeconnect_appliance(description=CIT36YWBB)
    sensor = _hot_areas_sensor(appliance)
    sensor.async_write_ha_state = MagicMock()
    with patch.object(CoordinatorEntity, "async_added_to_hass", AsyncMock()):
        await sensor.async_added_to_hass()
    await sensor._list_callback(11974)
    await sensor._list_callback(4373)
    assert sensor.async_write_ha_state.call_count == 1

    await sensor.async_will_remove_from_hass()
    assert sensor._list_callback not in appliance._list_callbacks


async def test_no_hot_areas_without_static_fixed_zones(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Hobs with fixed zones or a readable F zone state get no hot areas sensor."""
    description = json.loads((Path(__file__).parent / "fixtures/ex851lyv5e_hob.json").read_text())
    appliance = await mock_homeconnect_appliance(
        description=description["entry_data"]["description"]
    )
    assert _hot_areas_sensor(appliance) is None

    # Seen on ED811HQ26E: one zone F55 whose State is readable, not static.
    zone = _fixed_zone("F55", 12107, 0, 0)
    zone[1]["access"] = "read"
    appliance = await mock_homeconnect_appliance(
        description={"info": CIT36YWBB["info"], "status": zone}
    )
    assert _hot_areas_sensor(appliance) is None
