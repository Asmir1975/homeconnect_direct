"""Oven temperature names distinguish cavities and also work for unnumbered sensors."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from homeconnect_websocket.entities import Access, DeviceDescription, EntityDescription

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockApplianceType


@pytest.mark.parametrize("cavities", [(), ("001",), ("001", "002")])
async def test_oven_temperature_names(
    mock_homeconnect_appliance: MockApplianceType, cavities: tuple[str, ...]
) -> None:
    """Only ovens with multiple cavities append a number to the localized sensor name."""
    names = [f"Cooking.Oven.Status.Cavity.{cavity}.CurrentTemperature" for cavity in cavities]
    names.append("Cooking.Oven.Status.CurrentCavityTemperature")
    appliance = await mock_homeconnect_appliance(
        description=DeviceDescription(
            info={"type": "Oven"},
            status=[
                EntityDescription(
                    uid=uid, name=name, protocolType="Float", access=Access.READ, available=True
                )
                for uid, name in enumerate(names, start=1)
            ],
        )
    )
    sensors = {item.key: item for item in get_available_entities(appliance)["sensor"]}
    base = "sensor_oven_current_temperature"
    catalogs = Path(__file__).parents[1] / "custom_components/homeconnect_ws/translations"
    for catalog in catalogs.glob("*.json"):
        label = json.loads(catalog.read_text(encoding="utf-8"))["entity"]["sensor"][base]["name"]
        general = label.format(**sensors[base].translation_placeholders)
        for cavity in cavities:
            sensor = sensors[f"{base}_{cavity}"]
            suffix = f" {int(cavity)}" if len(cavities) > 1 else ""
            assert label.format(**sensor.translation_placeholders) == general + suffix, catalog.name
