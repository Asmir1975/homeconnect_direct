"""Tests for entity descriptions."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, Mock

import pytest
from custom_components.homeconnect_ws import HCData, entity_descriptions
from custom_components.homeconnect_ws.entity import HCEntity
from custom_components.homeconnect_ws.entity_descriptions import (
    HCBinarySensorEntityDescription,
    HCFanEntityDescription,
    HCLightEntityDescription,
    HCSelectEntityDescription,
    HCSensorEntityDescription,
    HCSwitchEntityDescription,
)
from custom_components.homeconnect_ws.entity_descriptions.common import (
    COMMON_ENTITY_DESCRIPTIONS,
    SOFTWARE_MESSAGES,
    generate_door_state,
    generate_door_state_binary_sensor,
    generate_elapsed_program_time,
    generate_power_switch,
    generate_program,
    generate_program_progress,
    generate_remaining_program_time,
    generate_start_button,
    generate_wifi,
    generate_wifi_status_sensor,
)
from custom_components.homeconnect_ws.entity_descriptions.cooking import (
    COOKING_ENTITY_DESCRIPTIONS,
    HOOD_FILTER_MESSAGES,
    OVEN_FLAT_MESSAGES,
    OVEN_MESSAGES,
    generate_hob_zones,
    generate_hood_fan,
)
from custom_components.homeconnect_ws.entity_descriptions.dishcare import (
    DISHCARE_ENTITY_DESCRIPTIONS,
    DISHWASHER_MESSAGES,
)
from custom_components.homeconnect_ws.entity_descriptions.laundry_care import (
    LAUNDRY_ENTITY_DESCRIPTIONS,
)
from custom_components.homeconnect_ws.entity_descriptions.refrigeration import (
    REFRIGERATION_ENTITY_DESCRIPTIONS,
    generate_internal_light,
    generate_internal_light_brightness,
    generate_setpoint,
)
from custom_components.homeconnect_ws.helpers import entity_is_available, merge_dicts
from custom_components.homeconnect_ws.number import HCNumber
from custom_components.homeconnect_ws.sensor import HCEventSensor, HCSensor
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.number import NumberDeviceClass, NumberMode
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.components.switch import SwitchDeviceClass
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature, UnitOfTime
from homeassistant.util.unit_conversion import DurationConverter
from homeconnect_websocket.entities import (
    Access,
    DeviceDescription,
    EntityDescription,
    Execution,
    OptionDescription,
)

try:
    from homeassistant.components.number.entity import ceil_decimal
except ImportError:  # Home Assistant vor 2026.11
    from homeassistant.components.number import ceil_decimal

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockAppliance, MockApplianceType


def test_merge_dicts() -> None:
    """Test merge dicts."""
    dict1 = {"a": [1, 2], "b": [3, 4]}
    dict2 = {"b": [5, 6], "c": [7, 8]}
    out_dict = merge_dicts(dict1, dict2)
    assert out_dict == {"a": [1, 2], "b": [3, 4, 5, 6], "c": [7, 8]}


def test_machine_care_remaining_program_runs_description() -> None:
    """Test the Machine Care remaining-runs sensor metadata."""
    description = next(
        item
        for item in DISHCARE_ENTITY_DESCRIPTIONS["sensor"]
        if item.key == "sensor_machine_care_reminder"
    )

    assert (
        description.entity == "Dishcare.Dishwasher.Status.MachineCareReminder.RemainingProgramRuns"
    )
    assert description.native_unit_of_measurement is None
    assert description.state_class is SensorStateClass.MEASUREMENT


def test_dishwasher_active_option_descriptions() -> None:
    """Test the read-only mirrors for active dishwasher options."""
    descriptions = {item.key: item.entity for item in DISHCARE_ENTITY_DESCRIPTIONS["binary_sensor"]}

    assert descriptions["binary_sensor_intensiv_zone_active"] == (
        "Dishcare.Dishwasher.Option.IntensivZone"
    )
    assert descriptions["binary_sensor_half_load_active"] == ("Dishcare.Dishwasher.Option.HalfLoad")
    assert descriptions["binary_sensor_hygiene_plus_active"] == (
        "Dishcare.Dishwasher.Option.HygienePlus"
    )
    assert descriptions["binary_sensor_pretreatment_active"] == (
        "Dishcare.Dishwasher.Option.Pretreatment"
    )


def test_dishwasher_pretreatment_switch_description() -> None:
    """Test the writable dishwasher Pre-Treatment option."""
    description = next(
        item for item in DISHCARE_ENTITY_DESCRIPTIONS["switch"] if item.key == "switch_pretreatment"
    )

    assert description.entity == "Dishcare.Dishwasher.Option.Pretreatment"
    assert description.device_class is SwitchDeviceClass.SWITCH


HOB_ZONE_SENSORS = (
    "State",
    "OperationState",
    "PowerLevel",
    "FryingSensorLevel",
    "Duration",
    "ElapsedProgramTime",
    "RemainingProgramTime",
    "ProgramProgress",
    "ActiveProgram",
    "SelectedProgram",
)


def hob_zones_of(zones: list[str]) -> set[str]:
    """Return the zones that get sensors for a hob reporting these zones."""
    appliance = MagicMock()
    appliance.entities = {}
    for zone in zones:
        for sensor in HOB_ZONE_SENSORS:
            appliance.entities[f"Cooking.Hob.Status.Zone.{zone}.{sensor}"] = MagicMock(value=None)

    descriptions = generate_hob_zones(appliance)["sensor"]

    return {item.key.split("_")[3] for item in descriptions}


def test_hob_extension_zones_not_created() -> None:
    """Test that hob extension zones get no entities at all (they never report a value)."""
    # Zones of the EX851LYV5E, where 120 to 341 never report a value.
    zones = ["100", "120", "121", "200", "201", "300", "301", "340", "341", "400"]

    assert hob_zones_of(zones) == {"100", "200", "300", "400"}


async def test_hob_zone_120_kept_without_zone_100(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test that 120 is a normal zone on a hob without zone 100 (PID775HC1E)."""
    description = json.loads((Path(__file__).parent / "fixtures/pid775hc1e_zones.json").read_text())
    appliance = await mock_homeconnect_appliance(description=description)

    descriptions = generate_hob_zones(appliance)["sensor"]

    assert {item.key.split("_")[3] for item in descriptions} == {"120", "300", "400"}


async def test_hob_joined_extension_zones_kept_disabled(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test that zones 120 and 340 of the EX975KXW1E get sensors, disabled by default."""
    description = json.loads((Path(__file__).parent / "fixtures/ex975kxw1e_zones.json").read_text())
    appliance = await mock_homeconnect_appliance(description=description)

    descriptions = generate_hob_zones(appliance)["sensor"]

    assert {item.key.split("_")[3] for item in descriptions} == {
        "100",
        "120",
        "200",
        "300",
        "340",
        "400",
        "500",
    }
    for item in descriptions:
        zone = item.key.split("_")[3]
        if zone in ("120", "340"):
            assert not item.entity_registry_enabled_default, item.key


async def test_hob_extension_zones_of_ex851lyv5e_not_created(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test that the real EX851LYV5E profile still gets sensors for its main zones only."""
    description = json.loads((Path(__file__).parent / "fixtures/ex851lyv5e_hob.json").read_text())
    appliance = await mock_homeconnect_appliance(
        description=description["entry_data"]["description"]
    )

    descriptions = generate_hob_zones(appliance)["sensor"]

    assert {item.key.split("_")[3] for item in descriptions} == {"100", "200", "300", "400"}


def test_description_disables_entity_by_default() -> None:
    """Test that a description can disable its entity by default."""
    appliance = MagicMock()
    appliance.info = {"deviceID": "test_device_id"}
    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=MagicMock(),
        coordinator=MagicMock(),
    )

    entity = HCEntity(
        HCSensorEntityDescription(
            key="sensor_hob_zone_120_state",
            entity_registry_enabled_default=False,
        ),
        runtime_data,
    )

    assert not entity.entity_registry_enabled_default


MOCK_ENTITY_DESCRIPTIONS = {
    "binary_sensor": [
        HCBinarySensorEntityDescription(key="binary_sensor_available", entity="Test.BinarySensor"),
        HCBinarySensorEntityDescription(
            key="binary_sensor_not_available", entity="Test.BinarySensor2"
        ),
    ],
    "event_sensor": [
        HCSensorEntityDescription(
            key="sensor_event_available",
            entities=[
                "Test.Event1",
                "Test.Event2",
            ],
        ),
        HCSensorEntityDescription(
            key="sensor_event_not_available",
            entities=[
                "Test.Event1",
                "Test.Event3",
            ],
        ),
    ],
}


def test_get_available_entities(
    mock_appliance: MockAppliance, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test get_available_entities."""
    monkeypatch.setattr(
        entity_descriptions,
        "get_all_entity_description",
        Mock(return_value=MOCK_ENTITY_DESCRIPTIONS),
    )
    entities = entity_descriptions.get_available_entities(mock_appliance)
    assert entities["binary_sensor"] == [
        HCBinarySensorEntityDescription(key="binary_sensor_available", entity="Test.BinarySensor")
    ]
    assert entities["event_sensor"] == [
        HCSensorEntityDescription(
            key="sensor_event_available",
            entities=[
                "Test.Event1",
                "Test.Event2",
            ],
        )
    ]


POWER_SWITCH = {
    "setting": [
        {
            "access": "readwrite",
            "available": True,
            "enumeration": {"0": "MainsOff", "1": "Off", "2": "On", "3": "Standby"},
            "min": 0,
            "max": 2,
            "uid": 539,
            "name": "BSH.Common.Setting.PowerState",
        },
    ]
}


async def test_power_switch(mock_homeconnect_appliance: MockApplianceType) -> None:
    """Test dynamic Power switch."""
    device_description = POWER_SWITCH.copy()

    # On/Off Switch
    device_description["setting"][0]["min"] = 1
    device_description["setting"][0]["max"] = 2
    appliance = await mock_homeconnect_appliance(description=device_description)
    switch_description = generate_power_switch(appliance)

    assert switch_description["switch"][0] == HCSwitchEntityDescription(
        key="switch_power_state",
        entity="BSH.Common.Setting.PowerState",
        device_class=SwitchDeviceClass.SWITCH,
        value_mapping=("On", "Off"),
    )

    # No Switch
    device_description["setting"][0]["min"] = 0
    device_description["setting"][0]["max"] = 4
    appliance = await mock_homeconnect_appliance(description=device_description)
    switch_description = generate_power_switch(appliance)

    assert "switch" not in switch_description

    # On/MainsOff Switch
    device_description["setting"][0]["enumeration"] = {"0": "MainsOff", "2": "On"}
    appliance = await mock_homeconnect_appliance(description=device_description)
    switch_description = generate_power_switch(appliance)

    assert switch_description["switch"][0] == HCSwitchEntityDescription(
        key="switch_power_state",
        entity="BSH.Common.Setting.PowerState",
        device_class=SwitchDeviceClass.SWITCH,
        value_mapping=("On", "MainsOff"),
    )

    # Standby/Off Switch
    device_description["setting"][0]["enumeration"] = {"1": "Off", "3": "Standby"}
    appliance = await mock_homeconnect_appliance(description=device_description)
    switch_description = generate_power_switch(appliance)

    assert switch_description["switch"][0] == HCSwitchEntityDescription(
        key="switch_power_state",
        entity="BSH.Common.Setting.PowerState",
        device_class=SwitchDeviceClass.SWITCH,
        value_mapping=("Standby", "Off"),
    )


def test_fridge_dispenser_and_sabbath_descriptions() -> None:
    """Test that the dispenser, quick ice, ice hopper and sabbath duration settings are mapped."""
    common = "Refrigeration.Common."
    expected = {
        "select_dispenser_function": f"{common}Setting.Dispenser.Function",
        "switch_quick_ice": f"{common}Setting.IceMaker.QuickIceEnabled",
        "number_sabbath_mode_duration": f"{common}Setting.SabbathModeDuration",
        "binary_sensor_water_tank_empty": f"{common}Event.Dispenser.WaterTankEmpty",
        "binary_sensor_ice_hopper_empty": f"{common}Event.Dispenser.EmptyIceHopper",
        "binary_sensor_quick_ice_bin_full": f"{common}Event.IceMaker.QuickIceBinFull",
        "binary_sensor_ice_hopper_presence": f"{common}Status.Dispenser.IceHopperPresence",
    }
    found = {
        item.key: item.entity
        for items in REFRIGERATION_ENTITY_DESCRIPTIONS.values()
        for item in items
        if not callable(item)
    }

    assert expected.items() <= found.items()


def test_wifi_is_polled_where_the_status_is_never_reported() -> None:
    """Test that the WiFi sensor asks the network info on coffee makers and fridge freezers."""
    appliance = MagicMock()

    for appliance_type, has_status, polled in (
        ("Oven", True, False),
        ("Hob", True, False),
        ("Oven", False, True),
        ("CoffeeMaker", True, True),
        ("FridgeFreezer", True, True),
        # T36IR905SP and T18IF905SP report the status as 0.
        ("Refrigerator", True, True),
        ("Freezer", True, True),
    ):
        appliance.info = {"type": appliance_type}
        appliance.entities = (
            {"BSH.Common.Status.WiFiSignalStrength": MagicMock()} if has_status else {}
        )
        assert (generate_wifi(appliance) is not None) is polled, (appliance_type, has_status)
        assert (generate_wifi_status_sensor(appliance) is None) is polled, (
            appliance_type,
            has_status,
        )


def test_door_state_left_out_on_fridge_freezers_with_own_doors() -> None:
    """Test that the general door state is only left out where the doors have their own state."""
    appliance = MagicMock()
    appliance.entities = {
        "BSH.Common.Status.DoorState": MagicMock(
            enum={0: "Open", 1: "Closed", 2: "Locked", 3: "Ajar"}
        )
    }

    for appliance_type, doors, kept in (
        ("Oven", (), True),
        ("Dishwasher", (), True),
        ("FridgeFreezer", (), True),
        ("FridgeFreezer", ("Refrigeration.Common.Status.Door.Freezer",), False),
        ("Oven", ("Refrigeration.Common.Status.Door.Freezer",), True),
    ):
        appliance.info = {"type": appliance_type}
        appliance.entities = {
            "BSH.Common.Status.DoorState": appliance.entities["BSH.Common.Status.DoorState"],
            **dict.fromkeys(doors, MagicMock()),
        }
        assert (generate_door_state_binary_sensor(appliance) is not None) is kept, (
            appliance_type,
            doors,
        )
        assert (generate_door_state(appliance) is not None) is kept, (appliance_type, doors)


def test_read_only_power_state_has_no_controls_where_seen() -> None:
    """Test that a read-only power state gets no switch or select on hobs and cooling appliances."""
    appliance = MagicMock()
    power_state = MagicMock()
    power_state.enum = {0: "MainsOff", 1: "Off", 2: "On", 3: "Standby"}
    power_state.min = None
    power_state.max = None
    appliance.entities = {"BSH.Common.Setting.PowerState": power_state}

    for appliance_type, access, controls in (
        ("Hob", Access.READ, False),
        ("FridgeFreezer", Access.READ, False),
        ("Refrigerator", Access.READ, False),
        ("Freezer", Access.READ, False),
        ("FridgeFreezer", Access.READ_WRITE, True),
        ("Oven", Access.READ, True),
    ):
        appliance.info = {"type": appliance_type}
        power_state.access = access
        assert bool(generate_power_switch(appliance)) is controls, (appliance_type, access)


def test_setpoints_of_both_units_are_registered_and_enabled() -> None:
    """Test both units are offered enabled, whichever unit the profile marks available."""
    celsius = "Refrigeration.Common.Setting.Freezer.SetpointTemperature"
    fahrenheit = celsius + "Fahrenheit"
    appliance = MagicMock()
    generate_celsius = generate_setpoint(
        "number_setpoint_freezer", celsius, UnitOfTemperature.CELSIUS
    )
    generate_fahrenheit = generate_setpoint(
        "number_setpoint_freezer_fahrenheit",
        fahrenheit,
        UnitOfTemperature.FAHRENHEIT,
    )

    for celsius_available, fahrenheit_available in (
        (True, False),  # as in the profile of the KFI96AXEA
        (False, True),  # as the Thermador freezer reports it live
        (True, True),
        (False, False),
    ):
        appliance.entities = {
            celsius: MagicMock(available=celsius_available),
            fahrenheit: MagicMock(available=fahrenheit_available),
        }
        assert generate_celsius(appliance).entity_registry_enabled_default is True
        assert generate_fahrenheit(appliance).entity_registry_enabled_default is True
        assert generate_fahrenheit(appliance).native_unit_of_measurement == (
            UnitOfTemperature.FAHRENHEIT
        )

    # Only one unit listed, as in the profile of the KG39NAICT
    appliance.entities = {celsius: MagicMock(available=False)}
    assert generate_celsius(appliance).entity_registry_enabled_default is True
    assert generate_fahrenheit(appliance) is None


def test_start_button_disabled_only_for_read_only_hob() -> None:
    """Test that only a read-only hob start button starts disabled."""
    appliance = MagicMock()
    appliance.programs = {
        "program": MagicMock(execution=Execution.SELECT_AND_START),
    }
    active_program = MagicMock()
    appliance.entities = {"BSH.Common.Root.ActiveProgram": active_program}

    appliance.info = {"type": "Hob"}
    active_program.access = Access.READ
    assert not generate_start_button(appliance).entity_registry_enabled_default

    active_program.access = Access.READ_WRITE
    assert generate_start_button(appliance).entity_registry_enabled_default

    appliance.info = {"type": "Dishwasher"}
    active_program.access = Access.READ
    assert generate_start_button(appliance).entity_registry_enabled_default


PROGRAM = DeviceDescription(
    setting=[
        EntityDescription(
            uid=101,
            name="BSH.Common.Setting.Favorite.001.Name",
            access=Access.READ_WRITE,
            available=True,
            max=30,
            min=0,
            default="Named Favorite",
        ),
        EntityDescription(
            uid=102,
            name="BSH.Common.Setting.Favorite.002.Name",
            access=Access.READ_WRITE,
            available=True,
            max=30,
            min=0,
            default="",
        ),
    ],
    program=[
        EntityDescription(
            uid=201,
            name="BSH.Common.Program.Favorite.001",
            available=True,
        ),
        EntityDescription(
            uid=202,
            name="BSH.Common.Program.Favorite.002",
            available=True,
        ),
        EntityDescription(
            uid=500,
            name="BSH.Common.Program.Program1",
        ),
    ],
)


async def test_program(mock_homeconnect_appliance: MockApplianceType) -> None:
    """Test dynamic Program."""
    appliance = await mock_homeconnect_appliance(description=PROGRAM)
    program_description = generate_program(appliance)
    assert program_description["program"][0] == HCSelectEntityDescription(
        key="select_program",
        entity="BSH.Common.Root.SelectedProgram",
        has_state_translation=False,
        mapping={
            "BSH.Common.Program.Favorite.001": "Named Favorite",
            "BSH.Common.Program.Favorite.002": "favorite_002",
            "BSH.Common.Program.Program1": "bsh_common_program_program1",
        },
    )
    assert program_description["active_program"][0] == HCSensorEntityDescription(
        key="sensor_active_program",
        entity="BSH.Common.Root.ActiveProgram",
        has_state_translation=False,
        device_class=SensorDeviceClass.ENUM,
        mapping={
            "BSH.Common.Program.Favorite.001": "Named Favorite",
            "BSH.Common.Program.Favorite.002": "favorite_002",
            "BSH.Common.Program.Program1": "bsh_common_program_program1",
        },
    )

    appliance = await mock_homeconnect_appliance(description={})


async def test_hood_fan_requires_venting_program(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Fan speed options without the owning Program must not create a fan entity."""
    description = DeviceDescription(
        option=[
            EntityDescription(
                uid=401, name="Cooking.Common.Option.Hood.VentingLevel", access=Access.READ_WRITE
            ),
        ],
    )
    appliance = await mock_homeconnect_appliance(description=description)

    assert generate_hood_fan(appliance) is None


async def test_hood_fan_requires_options_owned_by_venting_program(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Speed entities not part of the Venting Program's options must not create a fan."""
    description = DeviceDescription(
        option=[
            EntityDescription(
                uid=401, name="Cooking.Common.Option.Hood.VentingLevel", access=Access.READ_WRITE
            ),
        ],
        program=[
            EntityDescription(
                uid=500,
                name="Cooking.Common.Program.Hood.Venting",
                options=[],
            ),
        ],
    )
    appliance = await mock_homeconnect_appliance(description=description)

    assert generate_hood_fan(appliance) is None


async def test_hood_fan_generated(mock_homeconnect_appliance: MockApplianceType) -> None:
    """Fan speed options owned by an existing Venting Program create the fan entity."""
    description = DeviceDescription(
        option=[
            EntityDescription(
                uid=401, name="Cooking.Common.Option.Hood.VentingLevel", access=Access.READ_WRITE
            ),
        ],
        program=[
            EntityDescription(
                uid=500,
                name="Cooking.Common.Program.Hood.Venting",
                options=[OptionDescription(refUID=401)],
            ),
        ],
    )
    appliance = await mock_homeconnect_appliance(description=description)

    assert generate_hood_fan(appliance) == HCFanEntityDescription(
        key="fan_hood",
        entities=["Cooking.Common.Option.Hood.VentingLevel"],
        default_program="Cooking.Common.Program.Hood.Venting",
    )


INTERNAL_LIGHT = DeviceDescription(
    setting=[
        EntityDescription(
            uid=501,
            name="Refrigeration.Common.Setting.Light.Internal.Power",
            access=Access.READ_WRITE,
            available=True,
        ),
        EntityDescription(
            uid=502,
            name="Refrigeration.Common.Setting.Light.Internal.Brightness",
            access=Access.READ_WRITE,
            available=True,
            min=0,
            max=100,
        ),
    ]
)


async def test_internal_light_with_brightness(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test power and brightness materialize as one dimmable light."""
    appliance = await mock_homeconnect_appliance(description=INTERNAL_LIGHT)
    appliance.info = {"deviceID": "test_device_id"}
    available = entity_descriptions.get_available_entities(appliance)

    lights = [item for item in available["light"] if item.key == "light_internal"]
    assert lights == [
        HCLightEntityDescription(
            key="light_internal",
            entity="Refrigeration.Common.Setting.Light.Internal.Power",
            brightness_entity="Refrigeration.Common.Setting.Light.Internal.Brightness",
            entity_category=EntityCategory.CONFIG,
        )
    ]

    brightness = next(
        item for item in available["number"] if item.key == "number_light_internal_brightness"
    )
    assert not brightness.entity_registry_enabled_default

    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=MagicMock(),
    )
    number = HCNumber(brightness, runtime_data)
    assert not number.entity_registry_enabled_default


async def test_internal_light_with_power_only(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test power without brightness remains an on-off light."""
    description = DeviceDescription(setting=[INTERNAL_LIGHT["setting"][0]])
    appliance = await mock_homeconnect_appliance(description=description)

    assert generate_internal_light(appliance) == HCLightEntityDescription(
        key="light_internal",
        entity="Refrigeration.Common.Setting.Light.Internal.Power",
        entity_category=EntityCategory.CONFIG,
    )
    assert generate_internal_light_brightness(appliance) is None


async def test_internal_light_is_not_created_when_it_cannot_be_switched(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test a readstatic power Setting gets no light (T36IR905SP, T18IF905SP)."""
    setting = {**INTERNAL_LIGHT["setting"][0], "access": Access.READ_STATIC}
    appliance = await mock_homeconnect_appliance(description=DeviceDescription(setting=[setting]))

    assert generate_internal_light(appliance) is None


async def test_internal_light_with_brightness_only(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test brightness without power remains an enabled number."""
    description = DeviceDescription(setting=[INTERNAL_LIGHT["setting"][1]])
    appliance = await mock_homeconnect_appliance(description=description)
    appliance.info = {"deviceID": "test_device_id"}
    available = entity_descriptions.get_available_entities(appliance)

    assert generate_internal_light(appliance) is None
    brightness = next(
        item for item in available["number"] if item.key == "number_light_internal_brightness"
    )
    assert brightness == generate_internal_light_brightness(appliance)
    assert brightness.native_unit_of_measurement == PERCENTAGE
    assert brightness.mode is NumberMode.AUTO
    assert brightness.entity_registry_enabled_default

    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=MagicMock(),
    )
    number = HCNumber(brightness, runtime_data)
    assert number.entity_registry_enabled_default


def test_static_descriptions_have_english_name() -> None:
    """
    Test every static entity description resolves to a name in en.json.

    Entity names come from en.json keyed by translation_key, falling back to the
    description key. A description without a matching string silently produces an
    entity named after its object_id. Callable and dynamic descriptions are built
    at runtime and are not covered here.
    """
    en_path = Path(entity_descriptions.__file__).parents[1] / "translations" / "en.json"
    sections = json.loads(en_path.read_text(encoding="utf-8"))["entity"]

    missing = [
        (platform, key)
        for platform, items in entity_descriptions.get_all_entity_description().items()
        for item in items
        if not callable(item)
        and (key := item.translation_key or item.key)
        and not any(key in section for section in sections.values())
    ]

    assert missing == []


def test_delayed_shutoff_stage_translation_key_is_not_misspelled() -> None:
    """Test no translation file still uses the misspelled Delayed shut off stage key."""
    translations = Path(entity_descriptions.__file__).parents[1] / "translations"

    stale = [
        path.name
        for path in translations.glob("*.json")
        if "select_hob_delaye_shutoff_stage" in path.read_text(encoding="utf-8")
    ]

    assert stale == []


SILENCE_ON_DEMAND_PROFILE = {
    "setting": [
        {
            "access": "readwrite",
            "available": True,
            "min": 60,
            "max": 1800,
            "stepSize": 60,
            "uid": 4382,
            "name": "Dishcare.Dishwasher.Setting.SilenceOnDemandDefaultTime",
        },
    ],
    "status": [
        {
            "access": "read",
            "available": True,
            "uid": 4101,
            "name": "Dishcare.Dishwasher.Status.SilenceOnDemandRemainingTime",
        },
    ],
    "option": [
        {
            "access": "readwrite",
            "available": True,
            "uid": 5134,
            "name": "Dishcare.Dishwasher.Option.EcoDry",
        },
    ],
}


async def test_dishwasher_additions_materialize(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """
    Test the 1.10.5 dishwasher descriptions materialize on a real-profile shape.

    uid/access values are taken verbatim from reporter profiles and from the
    SX63HX52BE diagnostics.
    """
    appliance = await mock_homeconnect_appliance(description=SILENCE_ON_DEMAND_PROFILE)
    available = entity_descriptions.get_available_entities(appliance)

    number = next(
        item for item in available["number"] if item.key == "number_silence_on_demand_default_time"
    )
    assert number.entity == "Dishcare.Dishwasher.Setting.SilenceOnDemandDefaultTime"
    assert number.device_class is NumberDeviceClass.DURATION
    assert number.native_unit_of_measurement == UnitOfTime.SECONDS
    # min/max/step deliberately not hard coded: HCNumber reads them from the entity
    assert number.native_min_value is None
    assert number.native_max_value is None

    sensor = next(
        item
        for item in available["sensor"]
        if item.key == "sensor_silence_on_demand_remaining_time"
    )
    assert sensor.entity == "Dishcare.Dishwasher.Status.SilenceOnDemandRemainingTime"
    assert sensor.device_class is SensorDeviceClass.DURATION

    switch = next(item for item in available["switch"] if item.key == "switch_eco_dry")
    assert switch.entity == "Dishcare.Dishwasher.Option.EcoDry"
    assert switch.device_class is SwitchDeviceClass.SWITCH


async def test_silence_on_demand_default_time_follows_access(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the duration Number tracks a read-write -> read -> read-write change."""
    appliance = await mock_homeconnect_appliance(description=SILENCE_ON_DEMAND_PROFILE)
    entity = appliance.entities["Dishcare.Dishwasher.Setting.SilenceOnDemandDefaultTime"]
    description = next(
        item
        for item in entity_descriptions.get_available_entities(appliance)["number"]
        if item.key == "number_silence_on_demand_default_time"
    )

    assert entity_is_available(entity, description.available_access)

    await entity.update({"access": Access.READ})
    assert not entity_is_available(entity, description.available_access)

    await entity.update({"access": Access.READ_WRITE})
    assert entity_is_available(entity, description.available_access)


OVEN_WATER_TANK_PROFILE = {
    "status": [
        {
            "access": "read",
            "available": True,
            "uid": 8001,
            "name": "Cooking.Oven.Status.WaterTankUnplugged",
        },
        {
            "access": "read",
            "available": True,
            "uid": 8002,
            "name": "Cooking.Oven.Status.WaterTankEmpty",
        },
    ],
}


async def test_oven_water_tank_is_an_event_sensor(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """
    Test the oven water tank description does not crash as a plain sensor.

    A static HCSensorEntityDescription with entities= instead of entity= leaves
    HCEntity._entity as None. HCSensor.__init__ and HCSensor.native_value both
    read self._entity directly, so the "sensor" platform crashes on setup and
    again on every state read. The fix is architectural, not a None-guard: the
    description belongs under "event_sensor", like its grouped sibling generated
    in generate_hob_zones.
    """
    appliance = await mock_homeconnect_appliance(description=OVEN_WATER_TANK_PROFILE)
    appliance.info = {"deviceID": "test_device_id"}
    available = entity_descriptions.get_available_entities(appliance)

    description = next(
        item for item in available["event_sensor"] if item.key == "sensor_oven_water_tank"
    )
    assert not any(item.key == "sensor_oven_water_tank" for item in available["sensor"])

    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=MagicMock(),
    )
    sensor = HCEventSensor(description, runtime_data)

    unplugged = appliance.entities["Cooking.Oven.Status.WaterTankUnplugged"]
    empty = appliance.entities["Cooking.Oven.Status.WaterTankEmpty"]

    await unplugged.update({"value": True})
    await empty.update({"value": False})
    assert sensor.native_value == "unplugged"

    await unplugged.update({"value": False})
    await empty.update({"value": True})
    assert sensor.native_value == "empty"

    await empty.update({"value": False})
    assert sensor.native_value == "ok"


OVEN_PROGRAM_TIME_PROFILE = DeviceDescription(
    status=[
        EntityDescription(
            uid=9001,
            name="Cooking.Oven.Status.Cavity.001.ProgramProgress",
            available=True,
            access=Access.READ,
        ),
    ],
    option=[
        EntityDescription(
            uid=9002, name="BSH.Common.Option.ProgramProgress", available=True, access=Access.READ
        ),
        EntityDescription(
            uid=9003,
            name="BSH.Common.Option.RemainingProgramTime",
            available=True,
            access=Access.READ,
        ),
        EntityDescription(
            uid=9004,
            name="BSH.Common.Option.ElapsedProgramTime",
            available=True,
            access=Access.READ,
        ),
    ],
)


async def test_oven_program_time_sensors_reset_on_terminal_state(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the reset flag turns on when an oven cavity status entity is present."""
    appliance = await mock_homeconnect_appliance(description=OVEN_PROGRAM_TIME_PROFILE)

    assert generate_program_progress(appliance).reset_when_operation_state_terminal
    assert generate_remaining_program_time(appliance).reset_when_operation_state_terminal
    assert generate_elapsed_program_time(appliance).reset_when_operation_state_terminal
    # Progress/elapsed have no legitimate non-zero preview value in Ready,
    # unlike remaining time (a preview of the selected program's duration).
    assert generate_program_progress(appliance).also_reset_when_ready
    assert generate_elapsed_program_time(appliance).also_reset_when_ready
    assert not generate_remaining_program_time(appliance).also_reset_when_ready


async def test_non_oven_program_time_sensors_keep_default_behavior(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the reset flag stays off for a device without an oven cavity, e.g. a dishwasher."""
    description = DeviceDescription(option=OVEN_PROGRAM_TIME_PROFILE["option"])
    appliance = await mock_homeconnect_appliance(description=description)

    assert not generate_program_progress(appliance).reset_when_operation_state_terminal
    assert not generate_remaining_program_time(appliance).reset_when_operation_state_terminal
    assert not generate_elapsed_program_time(appliance).reset_when_operation_state_terminal
    assert not generate_program_progress(appliance).also_reset_when_ready
    assert not generate_elapsed_program_time(appliance).also_reset_when_ready


# UIDs and names from the EX851LYV5E profile.
HOB_ELAPSED_TIME_PROFILE = DeviceDescription(
    status=[
        EntityDescription(
            uid=8203,
            name="Cooking.Hob.Status.Zone.100.OperationState",
            available=True,
            access=Access.READ,
        ),
        EntityDescription(
            uid=8209,
            name="Cooking.Hob.Status.Zone.100.ElapsedProgramTime",
            available=True,
            access=Access.READ,
        ),
    ],
    option=[
        EntityDescription(
            uid=528, name="BSH.Common.Option.ElapsedProgramTime", available=True, access=Access.READ
        ),
    ],
)


async def test_hob_elapsed_time_resets_on_terminal_state(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """
    Test the hob elapsed time sensors reset on a terminal state, not on Ready.

    Seen on EX851LYV5E: the hob went from Run to Inactive and kept sending 1770 s
    for the zone and the appliance. Via Ready it sent 0 itself, so Ready needs no
    overlay.
    """
    appliance = await mock_homeconnect_appliance(description=HOB_ELAPSED_TIME_PROFILE)

    elapsed = generate_elapsed_program_time(appliance)
    assert elapsed.reset_when_operation_state_terminal
    assert not elapsed.also_reset_when_ready

    zone_descriptions = {item.key: item for item in generate_hob_zones(appliance)["sensor"]}
    zone_elapsed = zone_descriptions["sensor_hob_zone_100_elapsed_program_time"]
    assert zone_elapsed.reset_when_operation_state_terminal
    assert not zone_elapsed.also_reset_when_ready
    assert not zone_descriptions[
        "sensor_hob_zone_100_operationstate"
    ].reset_when_operation_state_terminal


def _speed_perfect_option(name: str, uid: int) -> dict:
    return {
        "access": "readwrite",
        "available": True,
        "uid": uid,
        "name": name,
    }


COMMON_SPEED_PERFECT = "LaundryCare.Common.Option.SpeedPerfect"
WASHER_SPEED_PERFECT = "LaundryCare.Washer.Option.SpeedPerfect"


async def test_washer_only_speed_perfect_keeps_existing_key(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test a washer without the Common option keeps its established key."""
    appliance = await mock_homeconnect_appliance(
        description={"option": [_speed_perfect_option(WASHER_SPEED_PERFECT, 7001)]}
    )
    available = entity_descriptions.get_available_entities(appliance)

    switch = next(item for item in available["switch"] if item.entity == WASHER_SPEED_PERFECT)
    assert switch.key == "switch_laundry_speed_perfect"


async def test_speed_perfect_descriptions_have_unique_keys(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test a washer listing both gets two keys, the Washer one disabled."""
    appliance = await mock_homeconnect_appliance(
        description={
            "option": [
                _speed_perfect_option(COMMON_SPEED_PERFECT, 7002),
                _speed_perfect_option(WASHER_SPEED_PERFECT, 7003),
            ]
        }
    )
    available = entity_descriptions.get_available_entities(appliance)

    speed_perfect = [
        item
        for item in available["switch"]
        if item.entity in (COMMON_SPEED_PERFECT, WASHER_SPEED_PERFECT)
    ]
    assert len({item.key for item in speed_perfect}) == 2
    assert {item.entity: item.entity_registry_enabled_default for item in speed_perfect} == {
        COMMON_SPEED_PERFECT: True,
        WASHER_SPEED_PERFECT: False,
    }


async def test_wg66b2ak1_washer_switches(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the real WG66B2AK1 profile gets the new entities and one enabled SpeedPerfect."""
    path = Path(__file__).parent / "fixtures/wg66b2ak1_washer.json"
    description = json.loads(path.read_text())["entry_data"]["description"]
    appliance = await mock_homeconnect_appliance(description=description)
    available = entity_descriptions.get_available_entities(appliance)

    switches = {item.entity: item for item in available["switch"]}
    assert "LaundryCare.Washer.Option.EISA" in switches
    assert "LaundryCare.Washer.Setting.EnableDrumCleanReminder" in switches
    assert switches[COMMON_SPEED_PERFECT].entity_registry_enabled_default
    assert not switches[WASHER_SPEED_PERFECT].entity_registry_enabled_default
    assert "sensor_total_runtime" in {item.key for item in available["sensor"]}


def test_hood_ambient_light_color_select_description() -> None:
    """Test the ambient light color preset Select uses the raw device enum."""
    description = next(
        item
        for item in COOKING_ENTITY_DESCRIPTIONS["select"]
        if item.key == "select_hood_ambient_light_color"
    )

    assert description.entity == "BSH.Common.Setting.AmbientLightColor"
    assert description.has_state_translation is True


def test_hood_color_temperature_select_description() -> None:
    """Test the light color temperature preset Select uses the raw device enum."""
    description = next(
        item
        for item in COOKING_ENTITY_DESCRIPTIONS["select"]
        if item.key == "select_hood_color_temperature"
    )

    assert description.entity == "Cooking.Hood.Setting.ColorTemperature"
    assert description.has_state_translation is True
    assert description.entity_category == EntityCategory.CONFIG


def test_hood_setting_selects_use_raw_device_enum() -> None:
    """Test the hood setting Selects map to their Setting with translated states."""
    selects = {
        item.key: item for item in COOKING_ENTITY_DESCRIPTIONS["select"] if not callable(item)
    }
    expected = {
        "select_hood_ventilation_startup": "Cooking.Hood.Setting.VentilationStartupSetting",
        "select_hood_ventilation_shutdown": "Cooking.Hood.Setting.VentilationShutdownSetting",
        "select_hood_ventilation_profile": "Cooking.Hood.Setting.VentilationProfileOperating",
        "select_hood_filter_notification": (
            "Cooking.Hood.Setting.FilterSaturationNotificationInterval"
        ),
    }
    for key, entity in expected.items():
        assert selects[key].entity == entity
        assert selects[key].has_state_translation is True
        assert selects[key].entity_category == EntityCategory.CONFIG


def test_hood_interval_numbers_match_their_setting() -> None:
    """Test the interval on/off Numbers read the Setting their name says."""
    numbers = {item.key: item.entity for item in COOKING_ENTITY_DESCRIPTIONS["number"]}

    assert numbers["number_hood_interval_on"] == "Cooking.Hood.Setting.IntervalTimeOn"
    assert numbers["number_hood_interval_off"] == "Cooking.Hood.Setting.IntervalTimeOff"


def test_hood_favorite_functionality_select_only_for_hoods() -> None:
    """Test the favorite button Select is offered for hoods only."""
    generators = [
        item
        for item in COOKING_ENTITY_DESCRIPTIONS["select"]
        if callable(item) and "favorite" in item.__qualname__
    ]
    assert len(generators) == 2
    entities = {
        "BSH.Common.Setting.Favorite.001.Functionality": None,
        "BSH.Common.Setting.Favorite.002.Functionality": None,
    }

    hood = SimpleNamespace(info={"type": "Hood"}, entities=entities)
    keys = [generate(hood).key for generate in generators]
    assert keys == [
        "select_hood_favorite_001_functionality",
        "select_hood_favorite_002_functionality",
    ]
    assert all(generate(hood).entity_category == EntityCategory.CONFIG for generate in generators)

    for appliance_type in ("Oven", "Dishwasher"):
        other = SimpleNamespace(info={"type": appliance_type}, entities=entities)
        assert all(generate(other) is None for generate in generators)

    empty_hood = SimpleNamespace(info={"type": "Hood"}, entities={})
    assert all(generate(empty_hood) is None for generate in generators)


def test_favorite_trigger_sensors_not_created_for_hoods() -> None:
    """Test the favorite button Binary Sensors exist on a hob but not on a hood."""
    generators = [
        item
        for item in COMMON_ENTITY_DESCRIPTIONS["binary_sensor"]
        if callable(item) and "favorite" in item.__qualname__
    ]
    assert len(generators) == 2
    entities = {
        "BSH.Common.Event.Favorite.001.ExternalTrigger": None,
        "BSH.Common.Event.Favorite.002.ExternalTrigger": None,
    }

    hood = SimpleNamespace(info={"type": "Hood"}, entities=entities)
    assert all(generate(hood) is None for generate in generators)

    hob = SimpleNamespace(info={"type": "Hob"}, entities=entities)
    hob_descriptions = [generate(hob) for generate in generators]
    assert [item.key for item in hob_descriptions] == [
        "binary_sensor_favorite_001",
        "binary_sensor_favorite_002",
    ]
    assert all(item.entity_registry_enabled_default for item in hob_descriptions)

    empty = SimpleNamespace(info={"type": "Hob"}, entities={})
    assert all(generate(empty) is None for generate in generators)


def test_hood_regenerative_carbon_filter_sensors() -> None:
    """Test the two new regenerative carbon filter percentage sensors."""
    keys = {
        "sensor_regenerative_carbon_filter_life_cycle": (
            "Cooking.Hood.Status.RegenerativeCarbonFilterLifeCycle"
        ),
        "sensor_regenerative_carbon_filter_saturation": (
            "Cooking.Hood.Status.RegenerativeCarbonFilterSaturation"
        ),
    }
    for key, entity in keys.items():
        description = next(
            item for item in COOKING_ENTITY_DESCRIPTIONS["sensor"] if item.key == key
        )
        assert description.entity == entity
        assert description.native_unit_of_measurement == PERCENTAGE


def test_hood_filter_event_binary_sensors_disabled_by_default() -> None:
    """Test the two remaining filter lifetime sensors (rest folded into the message sensor)."""
    keys_to_entities = {
        "binary_sensor_hood_regenerative_carbon_filter_lifetime_exceeded": (
            "Cooking.Common.Event.Hood.RegenerativeCarbonFilterLifeTimeExceeded"
        ),
        "binary_sensor_hood_regenerative_carbon_filter_lifetime_nearly_exceeded": (
            "Cooking.Common.Event.Hood.RegenerativeCarbonFilterLifeTimeNearlyExceeded"
        ),
    }
    by_key = {
        item.key: item
        for item in COOKING_ENTITY_DESCRIPTIONS["binary_sensor"]
        if item.key.startswith("binary_sensor_hood_")
    }
    assert set(by_key) == set(keys_to_entities)
    for key, entity in keys_to_entities.items():
        description = by_key[key]
        assert description.entity == entity
        assert description.device_class is BinarySensorDeviceClass.PROBLEM
        assert description.value_on == {"Present", "Confirmed"}
        assert description.value_off == {"Off"}
        assert description.entity_registry_enabled_default is False
        assert description.entity_category is EntityCategory.DIAGNOSTIC


HOOD_FILTER_MESSAGE_PROFILE = DeviceDescription(
    event=[
        EntityDescription(
            uid=uid,
            name=name,
            enumeration={"0": "Off", "1": "Present", "2": "Confirmed"},
        )
        for uid, name in enumerate(
            (
                "Cooking.Common.Event.Hood.CarbonFilterMaxSaturationReached",
                "Cooking.Common.Event.Hood.GreaseFilterMaxSaturationReached",
            ),
            start=1,
        )
    ],
)


async def test_hood_filter_message_shows_most_saturated_filter(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the hood filter message sensor shows the most saturated filter, else none."""
    appliance = await mock_homeconnect_appliance(description=HOOD_FILTER_MESSAGE_PROFILE)
    appliance.info = {"deviceID": "test_device_id"}
    available = entity_descriptions.get_available_entities(appliance)
    description = next(
        item for item in available["event_sensor"] if item.key == "sensor_hood_filter_message"
    )
    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=MagicMock(),
    )
    sensor = HCEventSensor(description, runtime_data)
    carbon = appliance.entities["Cooking.Common.Event.Hood.CarbonFilterMaxSaturationReached"]
    grease = appliance.entities["Cooking.Common.Event.Hood.GreaseFilterMaxSaturationReached"]

    for event in (carbon, grease):
        await event.update({"value": 0})
    assert sensor.native_value == "none"

    await grease.update({"value": 1})
    assert sensor.native_value == "grease_filter_saturated"

    await carbon.update({"value": 1})
    assert sensor.native_value == "carbon_filter_saturated"


def test_hood_filter_message_states_translated() -> None:
    """Test every hood filter message state has an English and German text."""
    root = Path(__file__).parent.parent / "custom_components" / "homeconnect_ws" / "translations"
    keys = [key for _, key in (*HOOD_FILTER_MESSAGES, *SOFTWARE_MESSAGES)] + ["none"]
    for language in ("en", "de"):
        translation = json.loads((root / f"{language}.json").read_text(encoding="utf-8"))
        states = translation["entity"]["sensor"]["sensor_hood_filter_message"]["state"]
        assert set(states) == set(keys), language


def _settings(*entries: tuple) -> DeviceDescription:
    return DeviceDescription(
        setting=[
            EntityDescription(
                uid=uid,
                name=name,
                available=True,
                access=Access.READ_WRITE,
                **({"enumeration": enumeration} if enumeration else {}),
            )
            for uid, name, enumeration in entries
        ]
    )


# UIDs, names and enumerations from the EX851LYV5E profile.
HOB_SETTINGS_PROFILE = _settings(
    (524, "BSH.Common.Setting.ChildLock", None),
    (
        4352,
        "Cooking.Hob.Setting.AutomaticKeyLock",
        {"0": "Deactivated", "1": "Activated", "2": "KeyLockFunctionDeactivated"},
    ),
    (
        4353,
        "Cooking.Hob.Setting.BuzzerBeepLevel",
        {"0": "AllOff", "1": "AcknowledgeOff", "2": "WarningMalOff", "3": "AllActive"},
    ),
    (
        4354,
        "Cooking.Hob.Setting.EnergyConsumptionIndication",
        {"0": "IndicationOff", "1": "IndicationOn"},
    ),
    (4356, "Cooking.Hob.Setting.AutomaticTimer", None),
    (
        4358,
        "Cooking.Hob.Setting.EndTimerSignalduration",
        {"1": "10seconds", "2": "30seconds", "3": "60seconds"},
    ),
    (4369, "Cooking.Hob.Setting.BridgeZoneMode", {"0": "SplitMode", "1": "JoinMode"}),
    (4360, "Cooking.Hob.Setting.PowerManagement", {"0": "Off", "10": "1000W", "90": "9000W"}),
    (
        4375,
        "Cooking.Hob.Setting.HoodAutomaticStart",
        {"0": "Off", "1": "AutomaticMode", "2": "ManualMode"},
    ),
    (
        4377,
        "Cooking.Hob.Setting.HoodAfterRun",
        {"0": "Off", "1": "AutomaticMode", "2": "ManualMode", "3": "DoNothing"},
    ),
    (4378, "Cooking.Hob.Setting.HoodAutomaticLightOn", {"0": "Off", "1": "On"}),
    (4379, "Cooking.Hob.Setting.HoodAutomaticLightOff", {"0": "Off", "1": "On"}),
    (
        4380,
        "Cooking.Hob.Setting.PowerMoveModeDefaultValueFrontLeft",
        {"0": "Off", "1": "KeepWarm", "2": "10", "10": "50", "18": "90", "20": "Boost1"},
    ),
    (
        4381,
        "Cooking.Hob.Setting.PowerMoveModeDefaultValueMiddleLeft",
        {"0": "Off", "1": "KeepWarm", "2": "10", "10": "50", "18": "90", "20": "Boost1"},
    ),
    (
        4382,
        "Cooking.Hob.Setting.PowerMoveModeDefaultValueRearLeft",
        {"0": "Off", "1": "KeepWarm", "2": "10", "10": "50", "18": "90", "20": "Boost1"},
    ),
    (
        4383,
        "Cooking.Hob.Setting.PowerMoveModeDefaultValueFrontRight",
        {"0": "Off", "1": "KeepWarm", "2": "10", "10": "50", "18": "90", "20": "Boost1"},
    ),
    (
        4384,
        "Cooking.Hob.Setting.PowerMoveModeDefaultValueMiddleRight",
        {"0": "Off", "1": "KeepWarm", "2": "10", "10": "50", "18": "90", "20": "Boost1"},
    ),
    (
        4385,
        "Cooking.Hob.Setting.PowerMoveModeDefaultValueRearRight",
        {"0": "Off", "1": "KeepWarm", "2": "10", "10": "50", "18": "90", "20": "Boost1"},
    ),
)

# UIDs, names and enumerations from the HB774G1B1 profile.
OVEN_SETTINGS_PROFILE = _settings(
    (524, "BSH.Common.Setting.ChildLock", None),
    (
        4354,
        "Cooking.Oven.Setting.ClockDisplay",
        {"3": "AnalogClock", "5": "DigitalClock", "6": "DigitalClockAndDate"},
    ),
    (4357, "Cooking.Oven.Setting.DisplayBrandLogo", None),
    (4366, "Cooking.Oven.Setting.TeloscopicSlideOutRefited", None),
    (4425, "Cooking.Oven.Setting.ClockPrompt", {"0": "Off", "1": "On", "2": "OnEnergySaving"}),
    (4392, "Cooking.Oven.Setting.CountUpTimer", {"0": "NotShown", "1": "FromStart"}),
    (4394, "Cooking.Oven.Setting.Dishes", {"0": "All", "1": "NoPork", "2": "KosherOnly"}),
    (
        4398,
        "Cooking.Oven.Setting.ConfigureChildLock",
        {"0": "Deactivated", "1": "Activated", "2": "ActivatedWithDoorlock"},
    ),
    (4411, "Cooking.Oven.Setting.FastPreHeat", None),
    (4427, "Cooking.Oven.Setting.RegionalDishes", {"0": "All", "1": "European", "2": "British"}),
    (
        4428,
        "Cooking.Oven.Setting.StartupMenu",
        {"0": "MainMenue", "1": "HeatingModes", "5": "Dishes", "10": "Favorites"},
    ),
    (4432, "Cooking.Oven.Setting.CavityIllumination", {"0": "On", "1": "RestrictedOn", "2": "Off"}),
)


async def test_hob_settings_follow_the_app(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the hob settings become config entities, with the ChildLock switch kept."""
    appliance = await mock_homeconnect_appliance(description=HOB_SETTINGS_PROFILE)
    entities = entity_descriptions.get_available_entities(appliance)

    assert {item.key for item in entities["select"]} == {
        "select_hob_automatic_key_lock",
        "select_hob_bridge_zone_mode",
        "select_hob_buzzer_beep_level",
        "select_hob_energy_consumption_indication",
        "select_hob_end_timer_signal_duration",
        "select_hob_power_management",
        "select_hob_hood_automatic_start",
        "select_hob_hood_after_run",
        "select_hob_hood_automatic_light_on",
        "select_hob_hood_automatic_light_off",
        "select_hob_power_move_front_left",
        "select_hob_power_move_middle_left",
        "select_hob_power_move_rear_left",
        "select_hob_power_move_front_right",
        "select_hob_power_move_middle_right",
        "select_hob_power_move_rear_right",
    }
    assert [item.key for item in entities["switch"]] == ["switch_child_lock"]
    timer = next(item for item in entities["number"] if item.key == "number_hob_automatic_timer")
    assert timer.mode is NumberMode.SLIDER


async def test_oven_settings_follow_the_app(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the oven settings become config entities, with the ChildLock switch kept."""
    appliance = await mock_homeconnect_appliance(description=OVEN_SETTINGS_PROFILE)
    entities = entity_descriptions.get_available_entities(appliance)

    assert {item.key for item in entities["select"]} == {
        "select_oven_child_lock_setting",
        "select_oven_clock_display",
        "select_oven_clock_prompt",
        "select_oven_count_up_timer",
        "select_oven_dishes",
        "select_oven_regional_dishes",
        "select_oven_startup_menu",
        "select_oven_cavity_illumination",
    }
    assert {item.key for item in entities["switch"]} == {
        "switch_child_lock",
        "switch_oven_display_brand_logo",
        "switch_oven_fast_pre_heat_setting",
        "switch_oven_telescopic_slide_out",
    }


# UIDs, names and types from the HB774G1B1 profile.
OVEN_EVENT_UIDS = (
    (6118, "CavityTemperatureTooHigh"),
    (6115, "OvenLockWhileCoolingDown"),
    (6119, "OperatingTimeLimitReached"),
    (6127, "ForceFlushing"),
    (6548, "ErrorCodeE0502"),
    (6418, "ErrorDoorLatch"),
    (6414, "ApplianceModuleError"),
    (6420, "ErrorPermanentButtonPressing"),
    (6399, "OpenDoor"),
    (6117, "SubsequentCookingRequest"),
    (6343, "InsertFoodNow"),
    (6340, "TurnFoodNow"),
    (6339, "TurnJointNow"),
    (6123, "RegularPreheatFinished"),
    (6114, "FastPreheatFinished"),
    (6131, "AlarmClockElapsed"),
    (6120, "ProgramFinished"),
    (6121, "ProgramAborted"),
    (6555, "CloseDoor"),
    (6344, "InsertFoodLater"),
    (6342, "TurnFoodLater"),
    (6558, "CavityTemperatureTooHighInfo"),
    (6370, "LeaveDoorOpen"),
    (6553, "OpenDoorInfrequently"),
    (6559, "PyroRemoveAccessory"),
    (6561, "PyrolysisRemoveTank"),
    (6560, "AfterPyrolysisCleaning"),
    (6557, "EasyClean"),
    (6374, "WipeOutCavityEasyClean"),
    (6371, "PrepareDrying"),
    (6552, "ClockPermanentOn"),
    (6410, "IsNotShownAgain"),
)
OVEN_EVENT_PROFILE = DeviceDescription(
    event=[
        EntityDescription(
            uid=uid,
            name=f"Cooking.Oven.Event.Cavity.001.{name}",
            enumeration={"0": "Off", "1": "Present", "2": "Confirmed"},
        )
        for uid, name in OVEN_EVENT_UIDS
    ],
    status=[
        EntityDescription(
            uid=6396,
            name="Cooking.Oven.Status.Cavity.001.ProgramName",
            available=True,
            access=Access.READ,
        ),
        EntityDescription(
            uid=6096,
            name="Cooking.Oven.Status.Cavity.001.SetpointTemperature",
            available=True,
            access=Access.READ,
        ),
        EntityDescription(
            uid=6089,
            name="Cooking.Oven.Status.Cavity.001.Duration",
            available=True,
            access=Access.READ,
        ),
        EntityDescription(
            uid=6102,
            name="Cooking.Oven.Status.Cavity.001.FastPreHeat",
            available=True,
            access=Access.READ,
        ),
    ],
    option=[
        OptionDescription(
            uid=5126,
            name="Cooking.Oven.Option.Weight",
            available=True,
            access=Access.READ_WRITE,
            min=0,
            max=4500,
            stepSize=50,
        ),
    ],
)


async def test_oven_profile_entities_disabled_by_default(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the oven events become the message sensor, active by default, no per-event sensors."""
    appliance = await mock_homeconnect_appliance(description=OVEN_EVENT_PROFILE)
    entities = entity_descriptions.get_available_entities(appliance)

    binary = {item.key: item for item in entities["binary_sensor"]}
    assert set(binary) == {
        "binary_sensor_oven_alarm_clock_elapsed_001",
        "binary_sensor_oven_active_fast_preheat_001",
    }
    assert (
        binary["binary_sensor_oven_alarm_clock_elapsed_001"].entity_registry_enabled_default is True
    )

    message = next(
        item for item in entities["event_sensor"] if item.key == "sensor_oven_message_001"
    )
    assert len(message.entities) == len(OVEN_EVENT_UIDS)
    assert len(message.options) == len(OVEN_EVENT_UIDS) + 1
    assert message.options[-1] == "none"
    assert message.entity_registry_enabled_default is True

    sensors = {item.key: item for item in entities["sensor"]}
    assert sensors["sensor_oven_program_name_001"].device_class is None
    assert sensors["sensor_oven_program_name_001"].entity_registry_enabled_default is False

    weight = next(item for item in entities["number"] if item.key == "number_oven_weight")
    assert weight.device_class is NumberDeviceClass.WEIGHT
    assert weight.entity_registry_enabled_default is False


async def test_oven_message_shows_most_urgent_event(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the message sensor shows the most urgent active event, else none."""
    appliance = await mock_homeconnect_appliance(description=OVEN_EVENT_PROFILE)
    appliance.info = {"deviceID": "test_device_id"}
    available = entity_descriptions.get_available_entities(appliance)
    description = next(
        item for item in available["event_sensor"] if item.key == "sensor_oven_message_001"
    )
    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=MagicMock(),
    )
    sensor = HCEventSensor(description, runtime_data)
    finished = appliance.entities["Cooking.Oven.Event.Cavity.001.ProgramFinished"]
    request = appliance.entities["Cooking.Oven.Event.Cavity.001.SubsequentCookingRequest"]

    for event in (finished, request):
        await event.update({"value": 0})
    assert sensor.native_value == "none"

    await finished.update({"value": 1})
    assert sensor.native_value == "program_finished"

    await request.update({"value": 1})
    assert sensor.native_value == "subsequent_cooking_request"

    await request.update({"value": 2})
    await finished.update({"value": 0})
    assert sensor.native_value == "subsequent_cooking_request"


def test_oven_message_states_translated() -> None:
    """Test every oven message state and new name has an English and German text."""
    root = Path(__file__).parent.parent / "custom_components" / "homeconnect_ws" / "translations"
    keys = [key for _, key in (*OVEN_MESSAGES, *OVEN_FLAT_MESSAGES, *SOFTWARE_MESSAGES)] + ["none"]
    for language in ("en", "de"):
        translation = json.loads((root / f"{language}.json").read_text(encoding="utf-8"))
        states = translation["entity"]["sensor"]["sensor_oven_message"]["state"]
        assert set(states) == set(keys), language


DISHWASHER_MESSAGE_PROFILE = DeviceDescription(
    event=[
        EntityDescription(
            uid=uid,
            name=name,
            enumeration={"0": "Off", "1": "Present", "2": "Confirmed"},
        )
        for uid, name in enumerate(
            (
                "Dishcare.Dishwasher.Event.DrainPumpBlocked",
                "Dishcare.Dishwasher.Event.CheckFilterSystem",
                "Dishcare.Dishwasher.Event.MachineCareReminder",
                "BSH.Common.Event.LowWaterPressure",
            ),
            start=1,
        )
    ],
)


async def test_dishwasher_message_shows_most_urgent_event(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the dishwasher message sensor shows the most urgent active event, else none."""
    appliance = await mock_homeconnect_appliance(description=DISHWASHER_MESSAGE_PROFILE)
    appliance.info = {"deviceID": "test_device_id"}
    available = entity_descriptions.get_available_entities(appliance)
    description = next(
        item for item in available["event_sensor"] if item.key == "sensor_dishwasher_message"
    )
    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=MagicMock(),
    )
    sensor = HCEventSensor(description, runtime_data)
    blocked = appliance.entities["Dishcare.Dishwasher.Event.DrainPumpBlocked"]
    filter_check = appliance.entities["Dishcare.Dishwasher.Event.CheckFilterSystem"]
    care = appliance.entities["Dishcare.Dishwasher.Event.MachineCareReminder"]
    pressure = appliance.entities["BSH.Common.Event.LowWaterPressure"]

    for event in (blocked, filter_check, care, pressure):
        await event.update({"value": 0})
    assert sensor.native_value == "none"

    await care.update({"value": 1})
    assert sensor.native_value == "machine_care_reminder"

    await pressure.update({"value": 1})
    assert sensor.native_value == "low_water_pressure"

    await pressure.update({"value": 0})
    await filter_check.update({"value": 1})
    assert sensor.native_value == "check_filter_system"

    await blocked.update({"value": 1})
    assert sensor.native_value == "drain_pump_blocked"


async def test_low_water_pressure_binary_sensor_only_outside_dishwashers(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the dishwasher message sensor replaces the low water pressure binary sensor."""
    profile = DeviceDescription(
        event=[
            EntityDescription(
                uid=1,
                name="BSH.Common.Event.LowWaterPressure",
                enumeration={"0": "Off", "1": "Present", "2": "Confirmed"},
            )
        ],
    )
    for appliance_type, expected in (("Dishwasher", False), ("Washer", True)):
        appliance = await mock_homeconnect_appliance(description=profile)
        appliance.info = {"deviceID": "test_device_id", "type": appliance_type}
        available = entity_descriptions.get_available_entities(appliance)
        keys = {item.key for item in available["binary_sensor"]}
        assert ("binary_sensor_low_water_pressure" in keys) is expected, appliance_type


def test_dishwasher_message_states_translated() -> None:
    """Test every dishwasher message state has an English and German text."""
    root = Path(__file__).parent.parent / "custom_components" / "homeconnect_ws" / "translations"
    keys = [key for _, key in (*DISHWASHER_MESSAGES, *SOFTWARE_MESSAGES)] + ["none"]
    for language in ("en", "de"):
        translation = json.loads((root / f"{language}.json").read_text(encoding="utf-8"))
        states = translation["entity"]["sensor"]["sensor_dishwasher_message"]["state"]
        assert set(states) == set(keys), language


_EVENT_ENUM = {"0": "Off", "1": "Present", "2": "Confirmed"}
_SOFTWARE_EVENTS = [
    EntityDescription(uid=uid, name=name, enumeration=_EVENT_ENUM)
    for uid, name in (
        (593, "BSH.Common.Event.SoftwareDownloadAvailable"),
        (21, "BSH.Common.Event.SoftwareUpdateAvailable"),
        (595, "BSH.Common.Event.SoftwareUpdateSuccessful"),
    )
]

# UIDs, names and enumerations from the EX851LYV5E profile.
HOB_PROFILE_ADDITIONS = DeviceDescription(
    status=[
        EntityDescription(
            uid=572,
            name="BSH.Common.Status.StopWatchState",
            available=True,
            access=Access.READ,
            enumeration={"0": "Off", "1": "Running", "2": "Paused"},
        ),
        EntityDescription(
            uid=571, name="BSH.Common.Status.StopWatchTime", available=True, access=Access.READ
        ),
        EntityDescription(
            uid=550,
            name="BSH.Common.Status.WipeProtectionActive",
            available=True,
            access=Access.READ,
        ),
        EntityDescription(
            uid=8205,
            name="Cooking.Hob.Status.Zone.100.CookingSensorLevel",
            available=True,
            access=Access.READ,
            enumeration={"0": "Off", "60": "60dC", "65": "65dC", "1140": "140dF"},
        ),
    ],
    event=[
        EntityDescription(uid=uid, name=name, enumeration=_EVENT_ENUM)
        for uid, name in (
            (53248, "Cooking.Common.Event.ApplianceModuleError"),
            (53249, "Cooking.Common.Event.ApplianceOverheated"),
            (53252, "Cooking.Common.Event.ConfirmActionAtAppliance"),
        )
    ]
    + _SOFTWARE_EVENTS,
    command=[
        EntityDescription(
            uid=573,
            name="BSH.Common.Command.StopWatchStartPauseResume",
            available=True,
            access=Access.WRITE_ONLY,
        ),
        EntityDescription(
            uid=574,
            name="BSH.Common.Command.StopWatchReset",
            available=True,
            access=Access.WRITE_ONLY,
        ),
    ],
)

# UIDs and names from the HB774G1B1, EX851LYV5E and SX63HX52BE profiles.
COMMON_PROFILE_ADDITIONS = DeviceDescription(
    status=[
        EntityDescription(uid=uid, name=name, available=True, access=Access.READ)
        for uid, name in (
            (523, "BSH.Common.Status.RemoteControlActive"),
            (535, "BSH.Common.Status.LocalControlActive"),
            (5, "BSH.Common.Status.BackendConnected"),
            (557, "BSH.Common.Status.CustomerServiceConnectionAllowed"),
            (614, "BSH.Common.Status.ErrorCodesList"),
            (6104, "Cooking.Oven.Status.Cavity.001.Weight"),
            (6297, "Cooking.Oven.Status.Cavity.001.Startable"),
            (6298, "Cooking.Oven.Status.Cavity.001.Selectable"),
            (4099, "Cooking.Oven.Status.LastRemoteStartRelease"),
        )
    ],
    option=[
        OptionDescription(uid=uid, name=name, available=True, access=access)
        for uid, name, access in (
            (549, "BSH.Common.Option.RemainingProgramTimeIsEstimated", Access.READ),
            (2, "BSH.Common.Option.RemainingProgramTime.AutoCounting", Access.READ),
            (32772, "BSH.Common.Option.ProgramName", Access.READ),
            (632, "BSH.Common.Option.SmartEnergyService.SmartStartEnabled", Access.READ_WRITE),
        )
    ],
    setting=[
        EntityDescription(uid=547, name="BSH.Common.Setting.SynchronizeWithTimeServer"),
        EntityDescription(uid=514, name="BSH.Common.Setting.AllowConsumerInsights"),
        EntityDescription(
            uid=631, name="BSH.Common.Setting.SmartEnergyService.AutoSmartStartEnabled"
        ),
        EntityDescription(
            uid=533, name="BSH.Common.Setting.Language", enumeration={"7": "De", "9": "En"}
        ),
    ],
    event=[
        EntityDescription(uid=uid, name=name, enumeration=_EVENT_ENUM)
        for uid, name in (
            (46, "BSH.Common.Event.ConfirmPermanentRemoteStart"),
            (577, "BSH.Common.Event.ConnectLocalWiFi"),
            (559, "BSH.Common.Event.CustomerServiceRequest"),
        )
    ],
)


async def test_common_profile_additions_disabled_by_default(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the remaining profile entries become entities, disabled by default."""
    appliance = await mock_homeconnect_appliance(description=COMMON_PROFILE_ADDITIONS)
    entities = entity_descriptions.get_available_entities(appliance)
    new = {
        "binary_sensor": {
            "binary_sensor_remaining_time_auto_counting",
            "binary_sensor_oven_cavity_selectable_001",
            "binary_sensor_oven_cavity_startable_001",
        },
        "switch": {
            "switch_synchronize_with_time_server",
            "switch_auto_smart_start",
            "switch_smart_start",
        },
    }
    for platform, keys in new.items():
        by_key = {item.key: item for item in entities[platform]}
        assert keys <= set(by_key), platform
        for key in keys:
            assert by_key[key].entity_registry_enabled_default is False, key


# UIDs and names from the SX63HX52BE profile.
SMART_START_PROFILE = DeviceDescription(
    setting=[
        EntityDescription(
            uid=631,
            name="BSH.Common.Setting.SmartEnergyService.AutoSmartStartEnabled",
            available=True,
            access=Access.READ_WRITE,
        ),
    ],
    option=[
        OptionDescription(
            uid=632,
            name="BSH.Common.Option.SmartEnergyService.SmartStartEnabled",
            available=True,
            access=Access.READ_WRITE,
        ),
    ],
)


async def test_smart_start_switches_disabled_by_default(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the Smart Start switches, disabled by default."""
    appliance = await mock_homeconnect_appliance(description=SMART_START_PROFILE)
    entities = entity_descriptions.get_available_entities(appliance)

    by_key = {item.key: item for item in entities["switch"]}
    auto = by_key["switch_auto_smart_start"]
    smart_start = by_key["switch_smart_start"]
    assert auto.entity_category is EntityCategory.CONFIG
    assert smart_start.entity_category is None
    assert auto.entity_registry_enabled_default is False
    assert smart_start.entity_registry_enabled_default is False


_EVENT_ENUM = {"0": "Off", "1": "Present", "2": "Confirmed"}

# UIDs and names from the HS658GXS7 profile, which has no Cavity namespace.
FLAT_OVEN_PROFILE = DeviceDescription(
    status=[
        EntityDescription(
            uid=4100,
            name="Cooking.Oven.Status.MeatprobePlugged",
            available=True,
            access=Access.READ,
        ),
    ],
    event=[
        EntityDescription(
            uid=4611, name="Cooking.Oven.Event.WaterContainerEmpty", enumeration=_EVENT_ENUM
        ),
        EntityDescription(
            uid=4612, name="Cooking.Oven.Event.PreheatFinished", enumeration=_EVENT_ENUM
        ),
        EntityDescription(
            uid=4621, name="Cooking.Oven.Event.EcolysisRequired", enumeration=_EVENT_ENUM
        ),
    ],
    setting=[
        EntityDescription(
            uid=4360,
            name="Cooking.Oven.Setting.NightDimout",
            available=True,
            access=Access.READ_WRITE,
        ),
        EntityDescription(
            uid=4361,
            name="Cooking.Oven.Setting.OperationAfterRestart",
            available=True,
            access=Access.READ_WRITE,
            enumeration={"0": "MainMenue", "1": "HeatingModes", "4": "SteamModes", "5": "Dishes"},
        ),
        EntityDescription(
            uid=4365,
            name="Cooking.Oven.Setting.SoundVolume",
            available=True,
            access=Access.READ_WRITE,
            min=0,
            max=4,
        ),
    ],
    option=[
        EntityDescription(
            uid=5121,
            name="Cooking.Oven.Option.MeatProbeTemperature",
            available=True,
            access=Access.READ_WRITE,
            min=30,
            max=99,
        ),
    ],
)


async def test_flat_oven_profile(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test an oven without Cavity namespace gets its message sensor, meat probe and settings."""
    appliance = await mock_homeconnect_appliance(description=FLAT_OVEN_PROFILE)
    entities = entity_descriptions.get_available_entities(appliance)

    message = next(item for item in entities["event_sensor"] if item.key == "sensor_oven_message")
    assert tuple(message.entities) == (
        "Cooking.Oven.Event.WaterContainerEmpty",
        "Cooking.Oven.Event.PreheatFinished",
        "Cooking.Oven.Event.EcolysisRequired",
    )
    assert message.options == [
        "water_container_empty",
        "regular_preheat_finished",
        "ecolysis_required",
        "none",
    ]
    assert "binary_sensor_oven_meatprobe_plugged" in {
        item.key for item in entities["binary_sensor"]
    }
    assert {"number_oven_meatprobe_temperature", "number_oven_sound_volume"} <= {
        item.key for item in entities["number"]
    }
    assert "select_oven_operation_after_restart" in {item.key for item in entities["select"]}
    assert "switch_oven_night_dimout" in {item.key for item in entities["switch"]}


async def test_cavity_oven_keeps_single_meatprobe_plugged_sensor(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test an oven with Cavity names does not get a second meat probe plug sensor."""
    profile = DeviceDescription(
        status=[
            EntityDescription(
                uid=4100,
                name="Cooking.Oven.Status.MeatprobePlugged",
                available=True,
                access=Access.READ,
            ),
            EntityDescription(
                uid=4200,
                name="Cooking.Oven.Status.Cavity.001.MeatprobePlugged",
                available=True,
                access=Access.READ,
            ),
        ],
    )
    appliance = await mock_homeconnect_appliance(description=profile)
    entities = entity_descriptions.get_available_entities(appliance)

    keys = [item.key for item in entities["binary_sensor"] if "meatprobe_plugged" in item.key]
    assert keys == ["binary_sensor_oven_cavity_meatprobe_plugged_001"]


async def test_child_lock_switch_without_child_lock_select(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test appliances without a child lock select keep the ChildLock switch."""
    appliance = await mock_homeconnect_appliance(
        description=_settings((524, "BSH.Common.Setting.ChildLock", None))
    )
    entities = entity_descriptions.get_available_entities(appliance)

    assert [item.key for item in entities["switch"]] == ["switch_child_lock"]


async def test_fridge_ice_maker_and_display_lock_switches(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the numbered ice maker and display lock switches follow the profile."""
    common = "Refrigeration.Common.Setting."
    appliance = await mock_homeconnect_appliance(
        description=_settings(
            (1, f"{common}IceMaker.001.Enabled", None),
            (2, f"{common}AutoDisplayLock", None),
        )
    )
    entities = entity_descriptions.get_available_entities(appliance)

    switches = {item.key: item for item in entities["switch"]}
    assert sorted(switches) == ["switch_auto_display_lock", "switch_ice_maker_1"]
    assert switches["switch_ice_maker_1"].entity == f"{common}IceMaker.001.Enabled"
    assert switches["switch_auto_display_lock"].entity_category is EntityCategory.CONFIG
    assert all(item.entity_registry_enabled_default for item in switches.values())


async def test_allow_backend_connection_switch(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test AllowBackendConnection becomes a config switch."""
    # UID and name from the SX63HX52BE profile.
    appliance = await mock_homeconnect_appliance(
        description=_settings((3, "BSH.Common.Setting.AllowBackendConnection", None))
    )
    entities = entity_descriptions.get_available_entities(appliance)

    switch = next(
        item for item in entities["switch"] if item.key == "switch_allow_backend_connection"
    )
    assert switch.entity == "BSH.Common.Setting.AllowBackendConnection"
    assert switch.entity_category is EntityCategory.CONFIG
    assert not switch.entity_registry_enabled_default


async def test_acknowledge_event_button_oven(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test AcknowledgeEvent becomes a button for an Oven."""
    # UID and name from the HB774G1B1 profile.
    description = DeviceDescription(
        info={"type": "Oven"},
        command=[
            EntityDescription(
                uid=6,
                name="BSH.Common.Command.AcknowledgeEvent",
                available=True,
                access=Access.WRITE_ONLY,
            ),
        ],
    )
    appliance = await mock_homeconnect_appliance(description=description)
    entities = entity_descriptions.get_available_entities(appliance)

    button = next(item for item in entities["button"] if item.key == "button_acknowledge_event")
    assert button.entity == "BSH.Common.Command.AcknowledgeEvent"
    assert button.press_value is None
    assert button.entity_registry_enabled_default


async def test_acknowledge_event_button_coffeemaker(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test AcknowledgeEvent becomes a button for a CoffeeMaker."""
    description = DeviceDescription(
        info={"type": "CoffeeMaker"},
        command=[
            EntityDescription(
                uid=6,
                name="BSH.Common.Command.AcknowledgeEvent",
                available=True,
                access=Access.WRITE_ONLY,
            ),
        ],
    )
    appliance = await mock_homeconnect_appliance(description=description)
    entities = entity_descriptions.get_available_entities(appliance)

    button = next(item for item in entities["button"] if item.key == "button_acknowledge_event")
    assert button.entity == "BSH.Common.Command.AcknowledgeEvent"
    assert button.press_value is None
    assert button.entity_registry_enabled_default


@pytest.mark.parametrize(
    ("appliance_type", "created"),
    [
        ("Dishwasher", True),
        ("Hob", True),
        ("Hood", True),
        ("Washer", True),
        ("Dryer", True),
        ("WasherDryer", True),
        ("Refrigerator", False),
    ],
)
async def test_acknowledge_event_button_by_type(
    mock_homeconnect_appliance: MockApplianceType, appliance_type: str, *, created: bool
) -> None:
    """Test AcknowledgeEvent becomes a disabled button on the listed appliance types."""
    description = DeviceDescription(
        info={"type": appliance_type},
        command=[
            EntityDescription(
                uid=6,
                name="BSH.Common.Command.AcknowledgeEvent",
                available=True,
                access=Access.WRITE_ONLY,
            ),
        ],
    )
    appliance = await mock_homeconnect_appliance(description=description)
    entities = entity_descriptions.get_available_entities(appliance)

    buttons = [item for item in entities["button"] if item.key == "button_acknowledge_event"]
    assert bool(buttons) is created
    if created:
        assert buttons[0].entity_registry_enabled_default


async def test_alarm_clock_numbers_convert_into_every_duration_unit(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """The alarm clock maximum survives the unit conversion Home Assistant applies."""
    description = DeviceDescription(
        setting=[
            EntityDescription(
                uid=6135,
                name="Cooking.Oven.Setting.Cavity.001.AlarmClock",
                available=True,
                access=Access.READ_WRITE,
            ),
        ],
        event=[
            EntityDescription(
                uid=6131,
                name="Cooking.Oven.Event.Cavity.001.AlarmClockElapsed",
                enumeration={"0": "Off", "1": "Present", "2": "Confirmed"},
            ),
        ],
    )
    appliance = await mock_homeconnect_appliance(description=description)
    entities = entity_descriptions.get_available_entities(appliance)

    alarms = [item for item in entities["number"] if "alarm_clock" in item.key]
    assert {item.key for item in alarms} == {"number_oven_setting_001_alarm_clock"}
    assert alarms[0].zero_when_event_present
    assert alarms[0].entities == ["Cooking.Oven.Event.Cavity.001.AlarmClockElapsed"]
    for item in alarms:
        # Same steps as NumberEntity._convert_to_state_value.
        text = str(item.native_max_value)
        precision = len(text) - text.index(".") - 1 if "." in text else 0
        for unit in DurationConverter.VALID_UNITS:
            converted = DurationConverter.converter_factory(UnitOfTime.SECONDS, unit)(
                item.native_max_value
            )
            ceil_decimal(converted, precision)


# NEFF T58PL6EX2, uid 4409: names and raw keys from the debug log and the diagnostics
# excerpt in the issue (08.11.2026). The access was read in an earlier capture and
# readwrite during the test.
HOB_VENTILATION_ENUM = {
    "0": "Off",
    "1": "Automatic",
    **{str(10 + level): f"Level{level:02d}" for level in range(1, 18)},
    "95": "BoostLevel1",
    "96": "BoostLevel2",
    "101": "AfterRun",
}
HOB_VENTILATION_PROFILE = {
    "setting": [
        {
            "access": "read",
            "available": True,
            "uid": 4409,
            "name": "Cooking.Hob.Setting.Ventilation",
            "enumeration": HOB_VENTILATION_ENUM,
        },
    ],
}
# Values notified in the log, from 13:22:30 to 13:23:43
HOB_VENTILATION_LOG = (
    (12, "level02"),
    (15, "level05"),
    (17, "level07"),
    (18, "level08"),
    (19, "level09"),
    (21, "level11"),
    (95, "boostlevel1"),
    (96, "boostlevel2"),
    (27, "level17"),
    (21, "level11"),
    (18, "level08"),
    (17, "level07"),
    (11, "level01"),
    (0, "off"),
)


async def test_hob_ventilation_sensor_follows_the_hob(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the ventilation sensor follows the values the hob reported."""
    appliance = await mock_homeconnect_appliance(description=HOB_VENTILATION_PROFILE)
    available = entity_descriptions.get_available_entities(appliance)
    entity = appliance.entities["Cooking.Hob.Setting.Ventilation"]

    sensor = next(item for item in available["sensor"] if item.key == "sensor_hob_ventilation")
    assert sensor.device_class is SensorDeviceClass.ENUM
    assert sensor.entity_category is None
    select = next(item for item in available["select"] if item.key == "select_hob_ventilation")

    # With access read the select is unavailable, the sensor is not.
    assert entity_is_available(entity, sensor.available_access)
    assert not entity_is_available(entity, select.available_access)

    appliance.info["deviceID"] = "test_hob"
    runtime = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=MagicMock(),
    )
    hc_sensor = HCSensor(sensor, runtime)
    assert hc_sensor.options == [name.lower() for name in HOB_VENTILATION_ENUM.values()]

    # The hob switched the access to readwrite during the test.
    await entity.update({"access": "readwrite", "value": 0})
    assert entity_is_available(entity, sensor.available_access)
    assert entity_is_available(entity, select.available_access)

    for raw, state in HOB_VENTILATION_LOG:
        await entity.update({"value": raw})
        assert hc_sensor.native_value == state, raw


def test_hob_ventilation_sensor_states_are_translated() -> None:
    """Test every ventilation level has a state text in en and de."""
    root = Path(entity_descriptions.__file__).parents[1] / "translations"
    keys = {name.lower() for name in HOB_VENTILATION_ENUM.values()}
    for language in ("en", "de"):
        translation = json.loads((root / f"{language}.json").read_text(encoding="utf-8"))
        states = translation["entity"]["sensor"]["sensor_hob_ventilation"]["state"]
        assert set(states) == keys, language


def test_laundry_light_settings_only_create_lights() -> None:
    """Test the drum and door ring light settings have a light and no duplicate switch."""
    switches = {item.key for item in LAUNDRY_ENTITY_DESCRIPTIONS["switch"] if not callable(item)}
    lights = {item.key for item in LAUNDRY_ENTITY_DESCRIPTIONS["light"] if not callable(item)}

    assert {"switch_door_light_ring", "switch_drum_light"}.isdisjoint(switches)
    assert {"light_door_ring", "light_drum_light"} <= lights
    assert not any(
        item.entity_registry_enabled_default
        for item in LAUNDRY_ENTITY_DESCRIPTIONS["light"]
        if not callable(item)
    )


async def test_pause_resume_buttons_off_by_default_on_coffeemaker(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Coffee makers never enable Pause and Resume, so the buttons start disabled."""
    description = DeviceDescription(
        info={"type": "CoffeeMaker"},
        command=[
            EntityDescription(
                uid=537,
                name="BSH.Common.Command.PauseProgram",
                available=False,
                access=Access.WRITE_ONLY,
            ),
            EntityDescription(
                uid=546,
                name="BSH.Common.Command.ResumeProgram",
                available=False,
                access=Access.WRITE_ONLY,
            ),
        ],
    )
    appliance = await mock_homeconnect_appliance(description=description)
    buttons = {
        item.key: item for item in entity_descriptions.get_available_entities(appliance)["button"]
    }

    assert not buttons["button_pause_program"].entity_registry_enabled_default
    assert not buttons["button_resume_program"].entity_registry_enabled_default


async def test_pause_resume_buttons_enabled_by_default_on_dishwasher(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Other appliance types keep Pause and Resume enabled."""
    description = DeviceDescription(
        info={"type": "Dishwasher"},
        command=[
            EntityDescription(
                uid=537,
                name="BSH.Common.Command.PauseProgram",
                available=True,
                access=Access.WRITE_ONLY,
            ),
            EntityDescription(
                uid=546,
                name="BSH.Common.Command.ResumeProgram",
                available=True,
                access=Access.WRITE_ONLY,
            ),
        ],
    )
    appliance = await mock_homeconnect_appliance(description=description)
    buttons = {
        item.key: item for item in entity_descriptions.get_available_entities(appliance)["button"]
    }

    assert buttons["button_pause_program"].entity_registry_enabled_default
    assert buttons["button_resume_program"].entity_registry_enabled_default


async def test_hob_extraction_entities_of_ex807lx67e(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Test the carbon filter and ventilation entities with entries of an EX807LX67E profile."""
    description = json.loads((Path(__file__).parent / "fixtures/ex807lx67e_hob.json").read_text())
    appliance = await mock_homeconnect_appliance(
        description=description["entry_data"]["description"]
    )

    available = entity_descriptions.get_available_entities(appliance)

    keys = {item.key for items in available.values() for item in items}
    assert {
        "sensor_carbon_filter_saturation",
        "button_hood_carbon_filter_reset",
        "select_hob_air_circulation_mode",
        "select_hob_air_quality_sensor_sensitivity",
        "select_hob_ventilation_automatic_start",
        "select_hob_ventilation_after_run",
    } <= keys
    options = {option for item in available["event_sensor"] for option in item.options or []}
    assert {"carbon_filter_saturated", "carbon_filter_nearly_saturated"} <= options
