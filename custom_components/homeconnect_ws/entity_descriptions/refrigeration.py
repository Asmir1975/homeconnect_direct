"""Description for Cooking Entities."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.number import NumberDeviceClass, NumberMode
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.components.switch import SwitchDeviceClass
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfTime,
)
from homeconnect_websocket.entities import Access

from .descriptions_definitions import (
    HCBinarySensorEntityDescription,
    HCButtonEntityDescription,
    HCLightEntityDescription,
    HCNumberEntityDescription,
    HCSelectEntityDescription,
    HCSensorEntityDescription,
    HCSwitchEntityDescription,
    _EntityDescriptionsDefinitionsType,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeconnect_websocket import HomeAppliance


def generate_internal_light(appliance: HomeAppliance) -> HCLightEntityDescription | None:
    """Get internal light description."""
    power = "Refrigeration.Common.Setting.Light.Internal.Power"
    brightness = "Refrigeration.Common.Setting.Light.Internal.Brightness"
    if power not in appliance.entities:
        return None
    # Seen on T36IR905SP and T18IF905SP: the light cannot be switched.
    if appliance.entities[power].access == Access.READ_STATIC:
        return None

    return HCLightEntityDescription(
        key="light_internal",
        entity=power,
        brightness_entity=brightness if brightness in appliance.entities else None,
        entity_category=EntityCategory.CONFIG,
    )


def generate_internal_light_brightness(
    appliance: HomeAppliance,
) -> HCNumberEntityDescription | None:
    """Get internal light brightness description."""
    power = "Refrigeration.Common.Setting.Light.Internal.Power"
    brightness = "Refrigeration.Common.Setting.Light.Internal.Brightness"
    if brightness not in appliance.entities:
        return None

    return HCNumberEntityDescription(
        key="number_light_internal_brightness",
        entity=brightness,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.AUTO,
        step=1,
        entity_category=EntityCategory.CONFIG,
        entity_registry_enabled_default=power not in appliance.entities,
    )


def generate_setpoint(
    key: str,
    entity: str,
    unit: UnitOfTemperature,
    translation_key: str | None = None,
) -> Callable[[HomeAppliance], HCNumberEntityDescription | None]:
    """
    Register a setpoint in one temperature unit.

    Descriptions are generated before connecting, so the stored profile cannot tell which
    unit the appliance uses (seen on T36IR905SP and T18IF905SP: the profile marks the Celsius
    setpoints available, the appliance runs on Fahrenheit). Both units are therefore
    registered and enabled, the unit select shows which pair the appliance reports.
    """

    def generate(appliance: HomeAppliance) -> HCNumberEntityDescription | None:
        if appliance.entities.get(entity) is None:
            return None
        return HCNumberEntityDescription(
            key=key,
            translation_key=translation_key or key,
            entity=entity,
            native_unit_of_measurement=unit,
            device_class=NumberDeviceClass.TEMPERATURE,
            mode=NumberMode.AUTO,
            step=1,
        )

    return generate


REFRIGERATION_ENTITY_DESCRIPTIONS: _EntityDescriptionsDefinitionsType = {
    "binary_sensor": [
        HCBinarySensorEntityDescription(
            key="binary_sensor_chiller_common_door_state",
            entity="Refrigeration.Common.Status.Door.ChillerCommon",
            value_on={"Open"},
            value_off={"Closed"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_freezer_door_state",
            entity="Refrigeration.Common.Status.Door.Freezer",
            value_on={"Open"},
            value_off={"Closed"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_fridge_door_state",
            entity="Refrigeration.Common.Status.Door.Refrigerator",
            value_on={"Open"},
            value_off={"Closed"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_chiller_common_door_state",
            entity="Refrigeration.FridgeFreezer.Status.ChillerCommon",
            value_on={"Open"},
            value_off={"Closed"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_freezer_door_state",
            entity="Refrigeration.FridgeFreezer.Status.DoorFreezer",
            value_on={"Open"},
            value_off={"Closed"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_fridge_door_state",
            entity="Refrigeration.FridgeFreezer.Status.DoorRefrigerator",
            value_on={"Open"},
            value_off={"Closed"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_door_alarm_chiller_common",
            entity="Refrigeration.FridgeFreezer.Event.DoorAlarmChillerCommon",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_door_alarm_freezer",
            entity="Refrigeration.FridgeFreezer.Event.DoorAlarmFreezer",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_door_alarm_fridge",
            entity="Refrigeration.FridgeFreezer.Event.DoorAlarmRefrigerator",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_door_alarm_chiller_common",
            entity="Refrigeration.Common.Event.Door.AlarmChillerCommon",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_door_alarm_freezer",
            entity="Refrigeration.Common.Event.Door.AlarmFreezer",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_door_alarm_fridge",
            entity="Refrigeration.Common.Event.Door.AlarmRefrigerator",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_temperature_alarm_freezer",
            entity="Refrigeration.FridgeFreezer.Event.TemperatureAlarmFreezer",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_temperature_alarm_freezer",
            entity="Refrigeration.Common.Event.Freezer.TemperatureAlarm",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_refrigerator_defrost",
            entity="Refrigeration.Common.Status.Freezer.Defrost",
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_water_filter_full",
            entity="Refrigeration.Common.Event.Dispenser.WaterFilterFull",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_refrigerator_defrost",
            entity="Refrigeration.FridgeFreezer.Status.DefrostFreezer",
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_freezer_appliance_error",
            entity="Refrigeration.FridgeFreezer.Event.ApplianceError",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_freezer_low_voltage",
            entity="Refrigeration.FridgeFreezer.Event.LowVoltageHint",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_freezer_appliance_error",
            entity="Refrigeration.Common.Event.ApplianceError",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_freezer_low_voltage",
            entity="Refrigeration.Common.Event.LowVoltageHint",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_temperature_alarm_chiller_common",
            entity="Refrigeration.Common.Event.ChillerCommon.TemperatureAlarm",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_ice_hopper_full",
            entity="Refrigeration.Common.Status.Dispenser.IceHopperFull",
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_water_filter_almost_full",
            entity="Refrigeration.Common.Event.Dispenser.WaterFilterAlmostFull",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_water_tank_empty",
            entity="Refrigeration.Common.Event.Dispenser.WaterTankEmpty",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_ice_hopper_empty",
            entity="Refrigeration.Common.Event.Dispenser.EmptyIceHopper",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_quick_ice_bin_full",
            entity="Refrigeration.Common.Event.IceMaker.QuickIceBinFull",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_ice_hopper_presence",
            entity="Refrigeration.Common.Status.Dispenser.IceHopperPresence",
            entity_category=EntityCategory.DIAGNOSTIC,
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_ice_expired",
            entity="Refrigeration.Common.Event.Dispenser.IceExpired",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_water_expired",
            entity="Refrigeration.Common.Event.WaterExpired",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
        HCBinarySensorEntityDescription(
            key="binary_sensor_party_mode_empty_ice_hopper",
            entity="Refrigeration.Common.Event.Dispenser.PartyModeEmptyIceHopper",
            entity_category=EntityCategory.DIAGNOSTIC,
            device_class=BinarySensorDeviceClass.PROBLEM,
            entity_registry_enabled_default=False,
            value_on={"Present", "Confirmed"},
            value_off={"Off"},
        ),
    ],
    "sensor": [
        HCSensorEntityDescription(
            key="sensor_temperature_ambient",
            entity="Refrigeration.FridgeFreezer.Status.TemperatureAmbient",
            device_class=SensorDeviceClass.TEMPERATURE,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        ),
        HCSensorEntityDescription(
            key="sensor_temperature_ambient",
            entity="Refrigeration.Common.Status.TemperatureAmbient",
            device_class=SensorDeviceClass.TEMPERATURE,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        ),
        HCSensorEntityDescription(
            key="sensor_temperature_memory_freezer",
            entity="Refrigeration.Common.Status.Freezer.MemoryTemperature",
            device_class=SensorDeviceClass.TEMPERATURE,
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        ),
        HCSensorEntityDescription(
            key="sensor_water_filter_saturation",
            entity="Refrigeration.Common.Status.Dispenser.WaterFilterSaturation",
            native_unit_of_measurement=PERCENTAGE,
            state_class=SensorStateClass.MEASUREMENT,
        ),
    ],
    "button": [
        HCButtonEntityDescription(
            key="button_water_filter_reset",
            entity="Refrigeration.Common.Command.Dispenser.WaterFilterReset",
            entity_category=EntityCategory.CONFIG,
        ),
        HCButtonEntityDescription(
            key="button_refrigerator_open_door",
            entity="BSH.Common.Command.OpenDoor",
        ),
    ],
    "number": [
        HCNumberEntityDescription(
            key="number_sabbath_mode_duration",
            entity="Refrigeration.Common.Setting.SabbathModeDuration",
            device_class=NumberDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            entity_category=EntityCategory.CONFIG,
            mode=NumberMode.SLIDER,
            enforce_step=True,
        ),
        HCNumberEntityDescription(
            key="number_door_assistant_timeout_freezer",
            entity="Refrigeration.Common.Setting.Door.AssistantTimeoutFreezer",
            device_class=NumberDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            entity_category=EntityCategory.CONFIG,
            mode=NumberMode.AUTO,
            enforce_step=True,
        ),
        HCNumberEntityDescription(
            key="number_door_assistant_timeout_fridge",
            entity="Refrigeration.Common.Setting.Door.AssistantTimeoutFridge",
            device_class=NumberDeviceClass.DURATION,
            native_unit_of_measurement=UnitOfTime.SECONDS,
            entity_category=EntityCategory.CONFIG,
            mode=NumberMode.AUTO,
            enforce_step=True,
        ),
        HCNumberEntityDescription(
            key="number_setpoint_freezer",
            entity="Refrigeration.FridgeFreezer.Setting.SetpointTemperatureFreezer",
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            device_class=NumberDeviceClass.TEMPERATURE,
            mode=NumberMode.AUTO,
            step=1,
        ),
        HCNumberEntityDescription(
            key="number_setpoint_refrigerator",
            entity="Refrigeration.FridgeFreezer.Setting.SetpointTemperatureRefrigerator",
            native_unit_of_measurement=UnitOfTemperature.CELSIUS,
            device_class=NumberDeviceClass.TEMPERATURE,
            mode=NumberMode.AUTO,
            step=1,
        ),
        generate_setpoint(
            "number_setpoint_freezer",
            "Refrigeration.Common.Setting.Freezer.SetpointTemperature",
            UnitOfTemperature.CELSIUS,
        ),
        generate_setpoint(
            "number_setpoint_freezer_fahrenheit",
            "Refrigeration.Common.Setting.Freezer.SetpointTemperatureFahrenheit",
            UnitOfTemperature.FAHRENHEIT,
        ),
        generate_setpoint(
            "number_setpoint_refrigerator",
            "Refrigeration.Common.Setting.Refrigerator.SetpointTemperature",
            UnitOfTemperature.CELSIUS,
        ),
        generate_setpoint(
            "number_setpoint_refrigerator_fahrenheit",
            "Refrigeration.Common.Setting.Refrigerator.SetpointTemperatureFahrenheit",
            UnitOfTemperature.FAHRENHEIT,
        ),
        # This is only available when the `ChillerCommon.Preset` is `custom`.
        generate_setpoint(
            "number_setpoint_chiller_common",
            "Refrigeration.Common.Setting.ChillerCommon.SetpointTemperature",
            UnitOfTemperature.CELSIUS,
        ),
        # This is only available when the `ChillerCommon.Preset` is `custom`.
        generate_setpoint(
            "number_setpoint_chiller_common_fahrenheit",
            "Refrigeration.Common.Setting.ChillerCommon.SetpointTemperatureFahrenheit",
            UnitOfTemperature.FAHRENHEIT,
        ),
        generate_internal_light_brightness,
    ],
    "switch": [
        HCSwitchEntityDescription(
            key="switch_freezer_auto_super",
            entity="Refrigeration.Common.Setting.Appliance.AutoSuper",
            device_class=SwitchDeviceClass.SWITCH,
            entity_category=EntityCategory.CONFIG,
        ),
        HCSwitchEntityDescription(
            key="switch_super_freezer",
            entity="Refrigeration.FridgeFreezer.Setting.SuperModeFreezer",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_super_freezer",
            entity="Refrigeration.Common.Setting.Freezer.SuperMode",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_super_refrigerator",
            entity="Refrigeration.FridgeFreezer.Setting.SuperModeRefrigerator",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_super_refrigerator",
            entity="Refrigeration.Common.Setting.Refrigerator.SuperMode",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_eco",
            entity="Refrigeration.FridgeFreezer.Setting.EcoMode",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_eco",
            entity="Refrigeration.Common.Setting.EcoMode",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_vacation",
            entity="Refrigeration.FridgeFreezer.Setting.VacationMode",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_vacation",
            entity="Refrigeration.Common.Setting.VacationMode",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_quick_ice",
            entity="Refrigeration.Common.Setting.IceMaker.QuickIceEnabled",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_ice_maker_1",
            entity="Refrigeration.Common.Setting.IceMaker.001.Enabled",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_ice_maker_2",
            entity="Refrigeration.Common.Setting.IceMaker.002.Enabled",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_auto_display_lock",
            entity="Refrigeration.Common.Setting.AutoDisplayLock",
            device_class=SwitchDeviceClass.SWITCH,
            entity_category=EntityCategory.CONFIG,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_dispenser_enabled",
            entity="Refrigeration.Common.Setting.Dispenser.Enabled",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_sabbath_mode",
            entity="Refrigeration.Common.Setting.SabbathMode",
            device_class=SwitchDeviceClass.SWITCH,
            entity_category=EntityCategory.CONFIG,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_door_assistant_freezer",
            entity="Refrigeration.Common.Setting.Door.AssistantFreezer",
            device_class=SwitchDeviceClass.SWITCH,
            entity_category=EntityCategory.CONFIG,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_door_assistant_fridge",
            entity="Refrigeration.Common.Setting.Door.AssistantFridge",
            device_class=SwitchDeviceClass.SWITCH,
            entity_category=EntityCategory.CONFIG,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigeration_light_theater_mode",
            entity="Refrigeration.Common.Setting.Light.Internal.EnableTheaterMode",
            device_class=SwitchDeviceClass.SWITCH,
            entity_category=EntityCategory.CONFIG,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_sabbath_mode",
            entity="Refrigeration.FridgeFreezer.Setting.SabbathMode",
            device_class=SwitchDeviceClass.SWITCH,
            entity_category=EntityCategory.CONFIG,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_fresh_mode",
            entity="Refrigeration.FridgeFreezer.Setting.FreshMode",
            device_class=SwitchDeviceClass.SWITCH,
            entity_category=EntityCategory.CONFIG,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_fresh_mode",
            entity="Refrigeration.Common.Setting.FreshMode",
            device_class=SwitchDeviceClass.SWITCH,
        ),
        HCSwitchEntityDescription(
            key="switch_refrigerator_dispenser_party_mode",
            entity="Refrigeration.Common.Setting.Dispenser.PartyMode",
            device_class=SwitchDeviceClass.SWITCH,
        ),
    ],
    "select": [
        HCSelectEntityDescription(
            key="select_dispenser_function",
            entity="Refrigeration.Common.Setting.Dispenser.Function",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
        ),
        HCSelectEntityDescription(
            key="select_refrigerator_door_assistant_freezer_trigger",
            entity="Refrigeration.Common.Setting.Door.AssistantTriggerFreezer",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
        ),
        HCSelectEntityDescription(
            key="select_refrigerator_door_assistant_freezer_force",
            entity="Refrigeration.Common.Setting.Door.AssistantForceFreezer",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
        ),
        HCSelectEntityDescription(
            key="select_refrigerator_door_assistant_fridge_trigger",
            entity="Refrigeration.Common.Setting.Door.AssistantTriggerFridge",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
        ),
        HCSelectEntityDescription(
            key="select_refrigerator_door_assistant_fridge_force",
            entity="Refrigeration.Common.Setting.Door.AssistantForceFridge",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
        ),
        HCSelectEntityDescription(
            key="select_chiller_common_preset",
            entity="Refrigeration.Common.Setting.ChillerCommon.Preset",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
        ),
        # This is only available when the `ChillerCommon.Preset` is `custom`.
        HCSelectEntityDescription(
            key="select_chiller_left_humidity",
            entity="Refrigeration.Common.Setting.ChillerLeft.Humidity",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
        ),
        # This is only available when the `ChillerCommon.Preset` is `custom`.
        HCSelectEntityDescription(
            key="select_chiller_right_humidity",
            entity="Refrigeration.Common.Setting.ChillerRight.Humidity",
            device_class=SensorDeviceClass.ENUM,
            has_state_translation=True,
        ),
    ],
    "light": [
        generate_internal_light,
        HCLightEntityDescription(
            key="light_logo",
            entity="Refrigeration.Common.Setting.Light.Logo.Power",
            entity_category=EntityCategory.CONFIG,
        ),
    ],
}
