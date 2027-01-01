"""Tests for laundry entities that are off by default."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from custom_components.homeconnect_ws.entity_descriptions.common import generate_liquid_volume_unit
from custom_components.homeconnect_ws.entity_descriptions.laundry_care import (
    LAUNDRY_ENTITY_DESCRIPTIONS,
)

OFF_BY_DEFAULT = {
    "sensor": {
        "sensor_laundry_spin_speed",
    },
    "select": {
        "select_auto_power_off",
        "select_door_light_ring_brightness",
        "select_door_light_ring_mode",
        "select_laundry_brightness",
        "select_laundry_option_water_and_rinse_plus",
        "select_laundry_power_rating",
        "select_laundry_sound_volume",
    },
    "switch": {
        "switch_laundry_disinfectant",
        "switch_laundry_end_signal",
        "switch_laundry_hygienic_steam",
        "switch_laundry_rinse_plus1",
        "switch_laundry_rinse_plus3",
        "switch_laundry_sound_mute",
        "switch_laundry_time_light",
        "switch_laundry_water_and_rinse_plus1",
    },
    "number": {
        "number_door_light_ring_brightness",
    },
}


@pytest.mark.parametrize("platform", OFF_BY_DEFAULT)
def test_laundry_entities_off_by_default(platform: str) -> None:
    """Test which laundry entities start disabled."""
    off = {
        item.key
        for item in LAUNDRY_ENTITY_DESCRIPTIONS[platform]
        if not callable(item) and not item.entity_registry_enabled_default
    }
    assert off == OFF_BY_DEFAULT[platform]


@pytest.mark.parametrize(
    ("appliance_type", "enabled"), [("Washer", False), ("Dryer", False), ("CoffeeMaker", True)]
)
def test_liquid_volume_unit_default(appliance_type: str, *, enabled: bool) -> None:
    """Test the volume unit stays on for appliances other than laundry."""
    unit = SimpleNamespace(enum={0: "FluidOunces", 1: "MilliLiter"})
    appliance = SimpleNamespace(
        info={"type": appliance_type},
        entities={"BSH.Common.Setting.LiquidVolumeUnit": unit},
    )
    assert generate_liquid_volume_unit(appliance).entity_registry_enabled_default is enabled
