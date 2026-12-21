"""Parameters of the running oven program, sequence and values from a HB774G1B1."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.binary_sensor import HCBinarySensor
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from custom_components.homeconnect_ws.sensor import HCSensor
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import UnitOfTemperature, UnitOfTime
from homeconnect_websocket.entities import DeviceDescription

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockApplianceType

FIXTURE = Path(__file__).parent / "fixtures" / "hb774g1b1_oven.json"
STATUS = "Cooking.Oven.Status.Cavity.001"
KEYS = {
    "SetpointTemperature": ("sensor", "sensor_oven_active_setpoint_temperature_001"),
    "Duration": ("sensor", "sensor_oven_active_duration_001"),
    "FastPreHeat": ("binary_sensor", "binary_sensor_oven_active_fast_preheat_001"),
}


async def _entities(mock_homeconnect_appliance: MockApplianceType) -> tuple[dict, dict]:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    appliance = await mock_homeconnect_appliance(
        description=DeviceDescription(data["entry_data"]["description"])
    )
    appliance.info = {"deviceID": "test_device_id", "type": "Oven"}
    available = get_available_entities(appliance)
    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=SimpleNamespace(connected=True),
    )
    created = {}
    for status, (platform, key) in KEYS.items():
        description = next(item for item in available[platform] if item.key == key)
        entity_class = HCSensor if platform == "sensor" else HCBinarySensor
        created[status] = entity_class(description, runtime_data)
    return created, {status: appliance.entities[f"{STATUS}.{status}"] for status in KEYS}


async def test_disabled_by_default_with_units(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """All three are opt-in and use the units of the matching options."""
    created, _ = await _entities(mock_homeconnect_appliance)
    assert not any(
        item.entity_description.entity_registry_enabled_default for item in created.values()
    )
    temperature = created["SetpointTemperature"].entity_description
    assert temperature.device_class is SensorDeviceClass.TEMPERATURE
    assert temperature.native_unit_of_measurement == UnitOfTemperature.CELSIUS
    duration = created["Duration"].entity_description
    assert duration.device_class is SensorDeviceClass.DURATION
    assert duration.native_unit_of_measurement == UnitOfTime.SECONDS


async def test_follow_a_program_run(mock_homeconnect_appliance: MockApplianceType) -> None:
    """The oven first repeats the last run, then corrects itself, and clears all at the end."""
    created, source = await _entities(mock_homeconnect_appliance)

    def state() -> tuple:
        return (
            created["SetpointTemperature"].native_value,
            created["Duration"].native_value,
            created["FastPreHeat"].is_on,
        )

    for entity in source.values():
        await entity.update({"available": False})
    assert not any(item.available for item in created.values())

    await source["FastPreHeat"].update({"available": True, "value": True})
    await source["SetpointTemperature"].update({"available": True, "value": 190})
    await source["Duration"].update({"available": True, "value": 3000})
    assert all(item.available for item in created.values())
    assert state() == (190, 3000, True)

    await source["Duration"].update({"value": 60})
    await source["FastPreHeat"].update({"value": False})
    await source["SetpointTemperature"].update({"value": 50})
    assert state() == (50, 60, False)

    for entity in source.values():
        await entity.update({"available": False})
    assert not any(item.available for item in created.values())
