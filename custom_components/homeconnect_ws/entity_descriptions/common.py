"""Description for BSH.Common Entities."""

from __future__ import annotations

import re
import sys
from typing import TYPE_CHECKING

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
)
from homeassistant.components.number import NumberDeviceClass, NumberMode
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.components.switch import SwitchDeviceClass
from homeassistant.const import (
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfTime,
)
from homeconnect_websocket.entities import Access, Execution

from .descriptions_definitions import (
    EntityDescriptions,
    HCBinarySensorEntityDescription,
    HCButtonEntityDescription,
    HCNumberEntityDescription,
    HCSelectEntityDescription,
    HCSensorEntityDescription,
    HCSwitchEntityDescription,
    _EntityDescriptionsDefinitionsType,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeconnect_websocket import HomeAppliance


POWER_SWITCH_VALUE_MAPINGS = (
    ("On", "MainsOff"),
    ("Standby", "MainsOff"),
    ("On", "Off"),
    ("On", "Standby"),
    ("Standby", "Off"),
)

POWER_OFF_STATE_NAMES = ("Off", "MainsOff")

# Care programs the appliance reports as unavailable are not offered for selection, but it
# still runs some of them itself (rinsing at switch-on), so the active program sensor keeps them.
_COFFEE_CARE_PREFIX = "ConsumerProducts.CoffeeMaker.Program.CleaningModes."


# Software update events, named the same on every appliance.
SOFTWARE_MESSAGES = (
    ("BSH.Common.Event.SoftwareUpdateAvailable", "software_update_available"),
    ("BSH.Common.Event.SoftwareDownloadAvailable", "software_download_available"),
    ("BSH.Common.Event.SoftwareUpdateSuccessful", "software_update_successful"),
)


def software_messages(appliance: HomeAppliance) -> list[tuple[str, str]]:
    """Get the software update messages the appliance describes."""
    return [(entity, key) for entity, key in SOFTWARE_MESSAGES if entity in appliance.entities]


def generate_start_button(appliance: HomeAppliance) -> EntityDescriptions:
    """Get Start Button description."""
    programs = list(
        filter(
            lambda program: (
                program.execution == Execution.SELECT_AND_START
                or (
                    program.execution == Execution.NONE
                    and "BSH.Common.Root.SelectedProgram" in appliance.entities
                )
            ),
            appliance.programs.values(),
        )
    )
    if len(programs) > 0 and "BSH.Common.Root.ActiveProgram" in appliance.entities:
        active_program = appliance.entities.get("BSH.Common.Root.ActiveProgram")
        return HCButtonEntityDescription(
            key="button_start_program",
            entity="BSH.Common.Root.ActiveProgram",
            # Selection and execution updates can both change availability.
            entities=[
                *(
                    ["BSH.Common.Root.SelectedProgram"]
                    if "BSH.Common.Root.SelectedProgram" in appliance.entities
                    else []
                ),
                *appliance.programs,
            ],
            entity_registry_enabled_default=not (
                appliance.info.get("type") == "Hob"
                and active_program is not None
                and active_program.access == Access.READ
            ),
        )
    return None


_READ_ONLY_POWER_STATE_TYPES = frozenset({"Hob", "FridgeFreezer", "Refrigerator", "Freezer"})


def generate_power_switch(appliance: HomeAppliance) -> EntityDescriptions:
    """Get Power switch description."""
    entity_descriptions = EntityDescriptions()
    if entity := appliance.entities.get("BSH.Common.Setting.PowerState"):
        if (
            appliance.info.get("type") in _READ_ONLY_POWER_STATE_TYPES
            and entity.access == Access.READ
        ):
            # Seen on EX851LYV5E, EX877HVC1E, KFI96AXEA, T36IR905SP and T18IF905SP: the state
            # cannot be written, the controls stayed unavailable. The power state sensor shows
            # the state.
            return entity_descriptions
        if entity.min and entity.max:
            # has min/max
            settable_states = set()
            for key, value in entity.enum.items():
                if int(key) >= entity.min and int(key) <= entity.max:
                    settable_states.add(value)
        else:
            settable_states = set(entity.enum.values())

        if len(settable_states) == 2:
            # only two power states
            for mapping in POWER_SWITCH_VALUE_MAPINGS:
                if settable_states == set(mapping):
                    entity_descriptions["switch"] = [
                        HCSwitchEntityDescription(
                            key="switch_power_state",
                            entity="BSH.Common.Setting.PowerState",
                            device_class=SwitchDeviceClass.SWITCH,
                            value_mapping=mapping,
                        )
                    ]

        entity_descriptions["select"] = [
            HCSelectEntityDescription(
                key="select_power_state",
                entity="BSH.Common.Setting.PowerState",
                options=[value.lower() for value in settable_states],
                has_state_translation=True,
            )
        ]
    return entity_descriptions


def generate_child_lock(appliance: HomeAppliance) -> HCSwitchEntityDescription | None:
    """
    Get the ChildLock switch.

    BSH.Common.Setting.ChildLock locks and unlocks the appliance right away. The selects
    next to it only configure the lock: Cooking.Hob.Setting.AutomaticKeyLock decides
    whether it engages by itself, Cooking.Oven.Setting.ConfigureChildLock which kind of
    lock is used. Seen on HB774G1B1: ChildLock is unavailable while that select is
    Deactivated and becomes available with the other two choices.
    """
    if "BSH.Common.Setting.ChildLock" not in appliance.entities:
        return None
    return HCSwitchEntityDescription(
        key="switch_child_lock",
        entity="BSH.Common.Setting.ChildLock",
        device_class=SwitchDeviceClass.SWITCH,
    )


# Devices where the button is offered. It sends the uid of the event that is
# currently Present and is only available while one is. Seen on an Oven (HB774G1B1),
# a CoffeeMaker (EQ.700, TP601E01) and a Dishwasher (SX63HX52BE). Off by default.
# On a Hob for the carbon filter messages in the profile of an EX807LX67E.
_ACKNOWLEDGE_EVENT_TYPES = frozenset(
    {"Oven", "CoffeeMaker", "Dishwasher", "Hob", "Hood", "Washer", "Dryer", "WasherDryer"}
)


def generate_acknowledge_event_button(appliance: HomeAppliance) -> HCButtonEntityDescription | None:
    """Get the AcknowledgeEvent button for appliance types where it answers a prompt."""
    if (
        appliance.info.get("type") not in _ACKNOWLEDGE_EVENT_TYPES
        or "BSH.Common.Command.AcknowledgeEvent" not in appliance.entities
    ):
        return None
    return HCButtonEntityDescription(
        key="button_acknowledge_event",
        entity="BSH.Common.Command.AcknowledgeEvent",
        press_value=None,
    )


def generate_reject_event_button(appliance: HomeAppliance) -> HCButtonEntityDescription | None:
    """Get the button that declines the oven's question for subsequent cooking."""
    if (
        appliance.info.get("type") != "Oven"
        or "BSH.Common.Command.RejectEvent" not in appliance.entities
        or not any(
            name.startswith("Cooking.Oven.Event.") and name.endswith(".SubsequentCookingRequest")
            for name in appliance.entities
        )
    ):
        return None
    return HCButtonEntityDescription(
        key="button_reject_event",
        entity="BSH.Common.Command.RejectEvent",
        press_value=None,
        entity_registry_enabled_default=False,
    )


def generate_accept_event_button(
    appliance: HomeAppliance,
) -> HCButtonEntityDescription | None:
    """Get the button that accepts the oven's question for subsequent cooking."""
    if (
        appliance.info.get("type") != "Oven"
        or "BSH.Common.Command.AcknowledgeEvent" not in appliance.entities
        or "Cooking.Oven.Program.SubsequentMode.ContinueCooking" not in appliance.programs
        or not any(
            name.startswith("Cooking.Oven.Event.") and name.endswith(".SubsequentCookingRequest")
            for name in appliance.entities
        )
    ):
        return None
    return HCButtonEntityDescription(
        key="button_accept_event",
        entity="BSH.Common.Command.AcknowledgeEvent",
        press_value=None,
        entity_registry_enabled_default=False,
    )


def generate_steam_shot_button(appliance: HomeAppliance) -> HCButtonEntityDescription | None:
    """Get the button that releases the steam boost once the oven asks for it."""
    if (
        appliance.info.get("type") != "Oven"
        or "BSH.Common.Command.AcknowledgeEvent" not in appliance.entities
        or not any(
            name.startswith("Cooking.Oven.Event.") and name.endswith(".ApplySteamShot")
            for name in appliance.entities
        )
    ):
        return None
    return HCButtonEntityDescription(
        key="button_apply_steam_shot",
        entity="BSH.Common.Command.AcknowledgeEvent",
        press_value=None,
        entity_registry_enabled_default=False,
    )


# Coffee makers never enable Pause and Resume, not even while paused.
_PROGRAM_CONTROL_DISABLED_TYPES = frozenset({"CoffeeMaker"})


def _program_control_button(
    key: str, entity: str
) -> Callable[[HomeAppliance], HCButtonEntityDescription | None]:
    """Get a button factory that is off by default on types that never enable it."""

    def generate(appliance: HomeAppliance) -> HCButtonEntityDescription | None:
        if entity not in appliance.entities:
            return None
        return HCButtonEntityDescription(
            key=key,
            entity=entity,
            entity_registry_enabled_default=appliance.info.get("type")
            not in _PROGRAM_CONTROL_DISABLED_TYPES,
        )

    return generate


generate_pause_program_button = _program_control_button(
    "button_pause_program", "BSH.Common.Command.PauseProgram"
)
generate_resume_program_button = _program_control_button(
    "button_resume_program", "BSH.Common.Command.ResumeProgram"
)


def _has_own_fridge_doors(appliance: HomeAppliance) -> bool:
    """
    Whether a fridge or freezer reports a state for each of its doors.

    Seen on KFI96AXEA: the general door state stays on "Open" while both doors
    are closed, so it is left out on a fridge freezer and only the doors of the
    compartments stay. Seen on T36IR905SP and T18IF905SP: with a single door both
    say the same, there the general door state is only off by default.
    """
    return any(
        door in appliance.entities
        for door in (
            "Refrigeration.Common.Status.Door.Freezer",
            "Refrigeration.Common.Status.Door.Refrigerator",
            "Refrigeration.FridgeFreezer.Status.DoorFreezer",
            "Refrigeration.FridgeFreezer.Status.DoorRefrigerator",
        )
    )


def generate_door_state_binary_sensor(
    appliance: HomeAppliance,
) -> HCBinarySensorEntityDescription | None:
    """Get the door binary sensor, unless the compartments have their own doors."""
    own_doors = _has_own_fridge_doors(appliance)
    if "BSH.Common.Status.DoorState" not in appliance.entities or (
        own_doors and appliance.info.get("type") == "FridgeFreezer"
    ):
        return None
    return HCBinarySensorEntityDescription(
        key="binary_sensor_door_state",
        entity="BSH.Common.Status.DoorState",
        value_on={"Open", "Ajar"},
        value_off={"Closed", "Locked"},
        entity_registry_enabled_default=not own_doors,
    )


def generate_door_state(appliance: HomeAppliance) -> HCSensorEntityDescription | None:
    """Get Door sensor description."""
    entity = appliance.entities.get("BSH.Common.Status.DoorState")
    own_doors = _has_own_fridge_doors(appliance)
    if (
        entity
        and len(entity.enum) > 2
        and not (own_doors and appliance.info.get("type") == "FridgeFreezer")
    ):
        return HCSensorEntityDescription(
            key="sensor_door_state",
            entity="BSH.Common.Status.DoorState",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
            entity_registry_enabled_default=not own_doors,
        )
    return None


def generate_program_aborted_binary_sensor(
    appliance: HomeAppliance,
) -> HCBinarySensorEntityDescription | None:
    """Get the ProgramAborted binary sensor, unless the dishwasher message sensor covers it."""
    if (
        appliance.info.get("type") == "Dishwasher"
        or "BSH.Common.Event.ProgramAborted" not in appliance.entities
    ):
        return None
    return HCBinarySensorEntityDescription(
        key="binary_sensor_program_aborted",
        entity="BSH.Common.Event.ProgramAborted",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_registry_enabled_default=False,
        value_on={"Present", "Confirmed"},
        value_off={"Off"},
    )


def generate_low_water_pressure_binary_sensor(
    appliance: HomeAppliance,
) -> HCBinarySensorEntityDescription | None:
    """Get the LowWaterPressure binary sensor, unless the dishwasher message sensor covers it."""
    if (
        appliance.info.get("type") == "Dishwasher"
        or "BSH.Common.Event.LowWaterPressure" not in appliance.entities
    ):
        return None
    return HCBinarySensorEntityDescription(
        key="binary_sensor_low_water_pressure",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity="BSH.Common.Event.LowWaterPressure",
        entity_registry_enabled_default=False,
        value_on={"Present"},
        value_off={"Off", "Confirmed"},
        entity_category=EntityCategory.DIAGNOSTIC,
    )


def generate_program(appliance: HomeAppliance) -> EntityDescriptions:
    """Get Door program select and sensor description."""
    pattern = re.compile(r"^BSH\.Common\.Program\.Favorite\.(.*)$")

    programs = {}
    selectable = set()

    for program, program_entity in appliance.programs.items():
        if not (
            appliance.info.get("type") == "CoffeeMaker"
            and program.startswith(_COFFEE_CARE_PREFIX)
            and program_entity.available is False
        ):
            selectable.add(program)
        if match := pattern.match(program):
            favorite_name_entity = appliance.settings.get(
                f"BSH.Common.Setting.Favorite.{match.groups()[0]}.Name"
            )
            if favorite_name_entity and favorite_name_entity.value:
                program_name = favorite_name_entity.value
            else:
                program_name = f"favorite_{match.groups()[0]}"
        else:
            program_name = program.lower().replace(".", "_")

        programs[program] = program_name

    # sort programs
    programs_keys = list(programs.keys())
    programs_keys.sort()
    sorted_programs = {i: programs[i] for i in programs_keys}
    selectable_programs = {i: name for i, name in sorted_programs.items() if i in selectable}

    descriptions = EntityDescriptions()
    if programs:
        descriptions["active_program"] = [
            HCSensorEntityDescription(
                key="sensor_active_program",
                entity="BSH.Common.Root.ActiveProgram",
                device_class=SensorDeviceClass.ENUM,
                has_state_translation=False,
                mapping=sorted_programs,
            )
        ]
        descriptions["program"] = [
            HCSelectEntityDescription(
                key="select_program",
                entity="BSH.Common.Root.SelectedProgram",
                has_state_translation=False,
                mapping=selectable_programs,
            )
        ]

    return descriptions


def _wifi_is_polled(appliance: HomeAppliance) -> bool:
    """Coffee makers and cooling appliances never report the WiFi status, ask the network info."""
    return "BSH.Common.Status.WiFiSignalStrength" not in appliance.entities or appliance.info.get(
        "type"
    ) in ("CoffeeMaker", "FridgeFreezer", "Refrigerator", "Freezer")


def generate_wifi(appliance: HomeAppliance) -> EntityDescriptions:
    """Get WiFi sensor description."""
    if _wifi_is_polled(appliance):
        return HCSensorEntityDescription(
            key="sensor_wifi_signal_strength",
            device_class=SensorDeviceClass.SIGNAL_STRENGTH,
            native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
            entity_category=EntityCategory.DIAGNOSTIC,
        )
    return None


def generate_wifi_status_sensor(appliance: HomeAppliance) -> HCSensorEntityDescription | None:
    """Get the WiFi sensor that follows the status the appliance reports."""
    if _wifi_is_polled(appliance):
        return None
    return HCSensorEntityDescription(
        key="sensor_wifi_signal_strength",
        entity="BSH.Common.Status.WiFiSignalStrength",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        entity_category=EntityCategory.DIAGNOSTIC,
    )


def generate_interior_illumination_binary_sensor(
    appliance: HomeAppliance,
) -> HCBinarySensorEntityDescription | None:
    """Get the light status, not for coffee makers: they list it but never report it."""
    if (
        appliance.info.get("type") == "CoffeeMaker"
        or "BSH.Common.Status.InteriorIlluminationActive" not in appliance.entities
    ):
        return None
    return HCBinarySensorEntityDescription(
        key="binary_sensor_interior_illumination",
        entity="BSH.Common.Status.InteriorIlluminationActive",
        entity_category=EntityCategory.DIAGNOSTIC,
    )


def generate_estimated_program_time_sensor(
    appliance: HomeAppliance,
) -> HCSensorEntityDescription | None:
    """Get the estimated program time, not for coffee makers: they list it but never report it."""
    if (
        appliance.info.get("type") == "CoffeeMaker"
        or "BSH.Common.Option.EstimatedTotalProgramTime" not in appliance.entities
    ):
        return None
    return HCSensorEntityDescription(
        key="sensor_estimated_remaining_program_time",
        entity="BSH.Common.Option.EstimatedTotalProgramTime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
    )


def generate_temperature_unit(appliance: HomeAppliance) -> HCSelectEntityDescription | None:
    """Get Temperature unit description."""
    entity = appliance.entities.get("BSH.Common.Setting.TemperatureUnit")
    if entity and len(entity.enum or {}) > 1:
        return HCSelectEntityDescription(
            key="select_temperature_unit",
            entity="BSH.Common.Setting.TemperatureUnit",
            device_class=SensorDeviceClass.ENUM,
            entity_category=EntityCategory.CONFIG,
            has_state_translation=True,
        )
    return None


_LAUNDRY_TYPES = frozenset({"Washer", "Dryer", "WasherDryer"})


def generate_liquid_volume_unit(appliance: HomeAppliance) -> HCSelectEntityDescription | None:
    """Expose the appliance's liquid volume unit when it offers a choice."""
    entity = appliance.entities.get("BSH.Common.Setting.LiquidVolumeUnit")
    if entity and len(entity.enum or {}) > 1:
        return HCSelectEntityDescription(
            key="select_liquid_volume_unit",
            entity="BSH.Common.Setting.LiquidVolumeUnit",
            entity_category=EntityCategory.CONFIG,
            has_state_translation=True,
            # Listed by washers, but never available on one.
            entity_registry_enabled_default=appliance.info.get("type") not in _LAUNDRY_TYPES,
        )
    return None


_OVEN_CAVITY_PATTERN = re.compile(r"^Cooking\.Oven\.Status\.Cavity\.\d+\..*$")


def _has_oven_cavity(appliance: HomeAppliance) -> bool:
    """Detect an oven by its cavity-scoped status entities."""
    return any(_OVEN_CAVITY_PATTERN.match(entity) for entity in appliance.entities)


_HOB_ZONE_PATTERN = re.compile(r"^Cooking\.Hob\.Status\.Zone\.\d+\..*$")


def _has_hob_zone(appliance: HomeAppliance) -> bool:
    """Detect a hob by its zone-scoped status entities."""
    return any(_HOB_ZONE_PATTERN.match(entity) for entity in appliance.entities)


def generate_remaining_program_time(appliance: HomeAppliance) -> HCSensorEntityDescription | None:
    """Get RemainingProgramTime sensor description."""
    if "BSH.Common.Option.RemainingProgramTime" not in appliance.entities:
        return None
    return HCSensorEntityDescription(
        key="sensor_remaining_program_time",
        entity="BSH.Common.Option.RemainingProgramTime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.HOURS,
        extra_attributes=[
            {
                "name": "Is Estimated",
                "entity": "BSH.Common.Option.RemainingProgramTimeIsEstimated",
            }
        ],
        # Confirmed on an oven: the post-program display prompt, if left
        # unanswered, can leave this stale forever instead of resetting it,
        # unlike e.g. a dishwasher which always resets it itself.
        reset_when_operation_state_terminal=_has_oven_cavity(appliance),
    )


def generate_elapsed_program_time(appliance: HomeAppliance) -> HCSensorEntityDescription | None:
    """Get ElapsedProgramTime sensor description."""
    if "BSH.Common.Option.ElapsedProgramTime" not in appliance.entities:
        return None
    is_oven = _has_oven_cavity(appliance)
    return HCSensorEntityDescription(
        key="sensor_elapsed_program_time",
        entity="BSH.Common.Option.ElapsedProgramTime",
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        suggested_unit_of_measurement=UnitOfTime.MINUTES,
        # Confirmed on a hob: switched off straight from Run to Inactive, it keeps
        # the last elapsed time. Via Ready it resets it itself.
        reset_when_operation_state_terminal=is_oven or _has_hob_zone(appliance),
        # Unlike remaining time, elapsed time has no legitimate non-zero
        # value before a program starts.
        also_reset_when_ready=is_oven,
    )


def generate_program_progress(appliance: HomeAppliance) -> HCSensorEntityDescription | None:
    """Get ProgramProgress sensor description."""
    if "BSH.Common.Option.ProgramProgress" not in appliance.entities:
        return None
    is_oven = _has_oven_cavity(appliance)
    return HCSensorEntityDescription(
        key="sensor_program_progress",
        entity="BSH.Common.Option.ProgramProgress",
        native_unit_of_measurement=PERCENTAGE,
        reset_when_operation_state_terminal=is_oven,
        # Unlike remaining time, progress has no legitimate non-zero value
        # before a program starts.
        also_reset_when_ready=is_oven,
    )


def _generate_favorite_trigger(
    slot: str,
) -> Callable[[HomeAppliance], HCBinarySensorEntityDescription | None]:
    """Get the Binary Sensor for a favorite button press sent to the smart home."""

    def generate(appliance: HomeAppliance) -> HCBinarySensorEntityDescription | None:
        entity = f"BSH.Common.Event.Favorite.{slot}.ExternalTrigger"
        # A hood tested locally never sent this event on a button press.
        if entity not in appliance.entities or appliance.info.get("type") == "Hood":
            return None
        return HCBinarySensorEntityDescription(
            key=f"binary_sensor_favorite_{slot}",
            entity=entity,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        )

    return generate


COMMON_ENTITY_DESCRIPTIONS: _EntityDescriptionsDefinitionsType = {
    "button": [
        generate_acknowledge_event_button,
        generate_reject_event_button,
        generate_accept_event_button,
        generate_steam_shot_button,
        HCButtonEntityDescription(
            key="button_abort_program",
            entity="BSH.Common.Command.AbortProgram",
        ),
        generate_pause_program_button,
        generate_resume_program_button,
        HCButtonEntityDescription(
            key="button_mains_power_off",
            entity="BSH.Common.Command.MainsPowerOff",
        ),
        HCButtonEntityDescription(
            key="button_stop_watch_start_pause_resume",
            entity="BSH.Common.Command.StopWatchStartPauseResume",
            entity_registry_enabled_default=False,
        ),
        HCButtonEntityDescription(
            key="button_stop_watch_reset",
            entity="BSH.Common.Command.StopWatchReset",
            entity_registry_enabled_default=False,
        ),
    ],
    "binary_sensor": [
        HCBinarySensorEntityDescription(
            key="binary_sensor_remaining_time_auto_counting",
            entity="BSH.Common.Option.RemainingProgramTime.AutoCounting",
            entity_registry_enabled_default=False,
        ),
        generate_door_state_binary_sensor,
        HCBinarySensorEntityDescription(
            key="binary_sensor_aqua_stop",
            device_class=BinarySensorDeviceClass.PROBLEM,
            entity="BSH.Common.Event.AquaStopOccured",
            entity_registry_enabled_default=False,
            value_on={"Present"},
            value_off={"Off", "Confirmed"},
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
        generate_low_water_pressure_binary_sensor,
        HCBinarySensorEntityDescription(
            key="binary_remote_start_allowed",
            entity="BSH.Common.Status.RemoteControlStartAllowed",
            entity_registry_enabled_default=False,
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
        HCBinarySensorEntityDescription(
            key="binary_local_control_active",
            entity="BSH.Common.Status.LocalControlActive",
            entity_registry_enabled_default=False,
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
        HCBinarySensorEntityDescription(
            key="binary_remote_control_active",
            entity="BSH.Common.Status.RemoteControlActive",
            entity_registry_enabled_default=False,
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
        generate_program_aborted_binary_sensor,
        HCBinarySensorEntityDescription(
            key="binary_sensor_program_finished",
            entity="BSH.Common.Event.ProgramFinished",
            entity_category=EntityCategory.DIAGNOSTIC,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        generate_interior_illumination_binary_sensor,
        HCBinarySensorEntityDescription(
            key="binary_sensor_alarm_clock_elapsed",
            entity="BSH.Common.Event.AlarmClockElapsed",
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        _generate_favorite_trigger("001"),
        _generate_favorite_trigger("002"),
    ],
    "select": [
        HCSelectEntityDescription(
            key="select_remote_control_level",
            entity="BSH.Common.Setting.RemoteControlLevel",
            entity_category=EntityCategory.CONFIG,
            has_state_translation=True,
        ),
        # cleanup: duplicate select_remote_control_level entry removed
        generate_temperature_unit,
        generate_liquid_volume_unit,
    ],
    "sensor": [
        HCSensorEntityDescription(
            key="sensor_stop_watch_state",
            entity="BSH.Common.Status.StopWatchState",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
            entity_registry_enabled_default=False,
        ),
        generate_remaining_program_time,
        generate_elapsed_program_time,
        generate_program_progress,
        HCSensorEntityDescription(
            key="sensor_water_forecast",
            entity="BSH.Common.Option.WaterForecast",
            native_unit_of_measurement=PERCENTAGE,
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
        HCSensorEntityDescription(
            key="sensor_energy_forecast",
            entity="BSH.Common.Option.EnergyForecast",
            native_unit_of_measurement=PERCENTAGE,
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
        HCSensorEntityDescription(
            key="sensor_operation_state",
            entity="BSH.Common.Status.OperationState",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
        ),
        HCSensorEntityDescription(
            key="sensor_start_in",
            entity="BSH.Common.Option.StartInRelative",
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            suggested_unit_of_measurement=UnitOfTime.HOURS,
            entity_registry_enabled_default=False,
        ),
        HCSensorEntityDescription(
            key="sensor_finish_in",
            entity="BSH.Common.Option.FinishInRelative",
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            suggested_unit_of_measurement=UnitOfTime.HOURS,
            entity_registry_enabled_default=False,
        ),
        HCSensorEntityDescription(
            key="sensor_count_started",
            entity="BSH.Common.Status.Program.All.Count.Started",
            entity_category=EntityCategory.DIAGNOSTIC,
            state_class=SensorStateClass.TOTAL_INCREASING,
            extra_attributes=[
                {
                    "name": "Last Start",
                    "entity": "BSH.Common.Status.ProgramSessionSummary.Latest",
                    "value_fn": lambda entity: (
                        entity.value["start"] if entity.value is not None else None
                    ),
                },
                {
                    "name": "Last End",
                    "entity": "BSH.Common.Status.ProgramSessionSummary.Latest",
                    "value_fn": lambda entity: (
                        entity.value["end"] if entity.value is not None else None
                    ),
                },
            ],
        ),
        HCSensorEntityDescription(
            key="sensor_count_completed",
            entity="BSH.Common.Status.Program.All.Count.Completed",
            entity_category=EntityCategory.DIAGNOSTIC,
            state_class=SensorStateClass.TOTAL_INCREASING,
        ),
        HCSensorEntityDescription(
            key="sensor_total_runtime",
            entity="BSH.Common.Status.Program.All.Time.Effective",
            device_class=SensorDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            suggested_unit_of_measurement=UnitOfTime.HOURS,
            entity_category=EntityCategory.DIAGNOSTIC,
            state_class=SensorStateClass.TOTAL_INCREASING,
        ),
        HCSensorEntityDescription(
            key="sensor_end_trigger",
            entity="BSH.Common.Status.ProgramRunDetail.EndTrigger",
            device_class=SensorDeviceClass.ENUM,
            entity_category=EntityCategory.DIAGNOSTIC,
            has_state_translation=True,
        ),
        HCSensorEntityDescription(
            key="sensor_power_state",
            entity="BSH.Common.Setting.PowerState",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
        ),
        HCSensorEntityDescription(
            key="sensor_flex_start",
            entity="BSH.Common.Status.FlexStart",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
        ),
        generate_estimated_program_time_sensor,
        generate_wifi_status_sensor,
        generate_door_state,
    ],
    "start_button": [generate_start_button],
    "switch": [
        generate_child_lock,
        HCSwitchEntityDescription(
            key="switch_allow_backend_connection",
            entity="BSH.Common.Setting.AllowBackendConnection",
            device_class=SwitchDeviceClass.SWITCH,
            entity_category=EntityCategory.CONFIG,
            entity_registry_enabled_default=False,
        ),
        HCSwitchEntityDescription(
            key="switch_synchronize_with_time_server",
            entity="BSH.Common.Setting.SynchronizeWithTimeServer",
            device_class=SwitchDeviceClass.SWITCH,
            entity_category=EntityCategory.CONFIG,
            entity_registry_enabled_default=False,
        ),
        HCSwitchEntityDescription(
            key="switch_auto_smart_start",
            entity="BSH.Common.Setting.SmartEnergyService.AutoSmartStartEnabled",
            device_class=SwitchDeviceClass.SWITCH,
            entity_category=EntityCategory.CONFIG,
            entity_registry_enabled_default=False,
        ),
        HCSwitchEntityDescription(
            key="switch_smart_start",
            entity="BSH.Common.Option.SmartEnergyService.SmartStartEnabled",
            device_class=SwitchDeviceClass.SWITCH,
            entity_registry_enabled_default=False,
        ),
    ],
    "number": [
        HCNumberEntityDescription(
            key="number_duration",
            entity="BSH.Common.Option.Duration",
            device_class=NumberDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            mode=NumberMode.AUTO,
        ),
        HCNumberEntityDescription(
            key="number_start_in",
            entity="BSH.Common.Option.StartInRelative",
            device_class=NumberDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            mode=NumberMode.AUTO,
        ),
        HCNumberEntityDescription(
            key="number_finish_in",
            entity="BSH.Common.Option.FinishInRelative",
            device_class=NumberDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            mode=NumberMode.AUTO,
        ),
        HCNumberEntityDescription(
            key="number_setting_alarm_clock",
            translation_key="number_setting_alarm_clock",
            entity="BSH.Common.Setting.AlarmClock",
            device_class=NumberDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            native_max_value=sys.float_info.max,
            mode=NumberMode.BOX,
        ),
    ],
    "event_sensor": [],
    "wifi": [generate_wifi],
    "host": [
        HCSensorEntityDescription(
            key="sensor_host",
            entity_category=EntityCategory.DIAGNOSTIC,
            entity_registry_enabled_default=False,
        ),
    ],
    "dynamic": [generate_power_switch, generate_program],
}
