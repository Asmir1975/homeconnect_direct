"""Meat probe temperature of ovens that list it only under the cavity."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import pytest
from custom_components.homeconnect_ws import HCData, coordinator
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from custom_components.homeconnect_ws.number import HCNumber
from custom_components.homeconnect_ws.sensor import HCSensor
from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.number import (
    ATTR_MAX,
    ATTR_MIN,
    ATTR_VALUE,
    SERVICE_SET_VALUE,
)
from homeassistant.components.number import DOMAIN as NUMBER_DOMAIN
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import (
    ATTR_ENTITY_ID,
    CONF_UNIT_OF_MEASUREMENT,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeconnect_websocket.entities import Access, DeviceDescription, EntityDescription
from homeconnect_websocket.errors import CodeResponsError
from homeconnect_websocket.message import Action, Message
from homeconnect_websocket.testutils import MockAppliance

from . import setup_config_entry
from .const import MOCK_CONFIG_DATA

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeconnect_websocket.testutils import MockApplianceType

CAVITY_PROBE = "Cooking.Oven.Status.Cavity.001.CurrentMeatprobeTemperature"
GENERAL_PROBE = "Cooking.Oven.Status.CurrentMeatprobeTemperature"
KEY = "sensor_oven_cavity_meatprobe_temperature_001"
PLUGGED = "Cooking.Oven.Status.Cavity.001.MeatprobePlugged"
PLUGGED_KEY = "binary_sensor_oven_cavity_meatprobe_plugged_001"


def _status(uid: int, name: str) -> EntityDescription:
    return EntityDescription(
        uid=uid, name=name, protocolType="Float", access=Access.READ, available=True
    )


def _sensors(appliance_type: str, *statuses: EntityDescription) -> DeviceDescription:
    return DeviceDescription(info={"type": appliance_type}, status=list(statuses))


async def test_cavity_meatprobe_gets_a_sensor(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """The probe is only listed under Cavity.001: names and uids from the HR776GMB1 profile."""
    appliance = await mock_homeconnect_appliance(
        description=_sensors("Oven", _status(6086, CAVITY_PROBE))
    )
    sensors = {item.key: item for item in get_available_entities(appliance)["sensor"]}
    assert KEY in sensors
    assert sensors[KEY].entity == CAVITY_PROBE
    assert sensors[KEY].device_class is SensorDeviceClass.TEMPERATURE
    assert sensors[KEY].entity_registry_enabled_default


async def test_general_meatprobe_is_not_doubled(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """An oven that also has the general probe entity keeps only that sensor."""
    appliance = await mock_homeconnect_appliance(
        description=_sensors("Oven", _status(6086, CAVITY_PROBE), _status(4101, GENERAL_PROBE))
    )
    keys = [item.key for item in get_available_entities(appliance)["sensor"]]
    assert KEY not in keys
    assert "sensor_oven_current_meatprobe_temperature" in keys


async def test_oven_without_meatprobe_gets_no_sensor(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """No probe in the profile, no probe sensor."""
    appliance = await mock_homeconnect_appliance(
        description=_sensors(
            "Oven", _status(6090, "Cooking.Oven.Status.Cavity.001.CurrentTemperature")
        )
    )
    keys = [item.key for item in get_available_entities(appliance)["sensor"]]
    assert KEY not in keys


async def test_cavity_meatprobe_plugged_gets_a_sensor(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """The plug state is listed under Cavity.001 as well (HR776GMB1 profile)."""
    appliance = await mock_homeconnect_appliance(
        description=DeviceDescription(
            info={"type": "Oven"},
            status=[
                EntityDescription(
                    uid=6088,
                    name=PLUGGED,
                    protocolType="Boolean",
                    access=Access.READ,
                    available=True,
                )
            ],
        )
    )
    sensors = {item.key: item for item in get_available_entities(appliance)["binary_sensor"]}
    assert PLUGGED_KEY in sensors
    assert sensors[PLUGGED_KEY].entity == PLUGGED
    assert sensors[PLUGGED_KEY].device_class is BinarySensorDeviceClass.PLUG


async def test_target_temperature_comes_from_the_status(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """The target is the cavity status, only listed while cooking (HR776GMB1)."""
    name = "Cooking.Oven.Status.Server.Cavity.001.MeatProbeSetpointTemperatureCelsius"
    appliance = await mock_homeconnect_appliance(
        description=_sensors(
            "Oven",
            _status(2071, name),
            _status(6084, "Cooking.Oven.Status.Cavity.001.CurrentTemperature"),
        )
    )
    sensors = {item.key: item for item in get_available_entities(appliance)["sensor"]}
    description = sensors["sensor_oven_meatprobe_target_temperature_001"]
    assert description.entity == name
    assert description.device_class is SensorDeviceClass.TEMPERATURE
    assert description.entity_registry_enabled_default


PROBE_V2_ENUM = {"0": "Off", **{str(t): f"{t}dC" for t in range(30, 100)}}
PROBE_V2_STATUS = "Cooking.Oven.Status.Cavity.001.MeatProbeTemperatureV2"
PROBE_V2_OPTION = "Cooking.Oven.Option.MeatProbeTemperatureV2"
PROBE_V1_OPTION = "Cooking.Oven.Option.MeatProbeTemperature"
SERVER_TARGET = "Cooking.Oven.Status.Server.Cavity.001.MeatProbeSetpointTemperatureCelsius"


def _v2_oven_description(
    *, include_bounds: bool = True, access: Access = Access.READ_WRITE
) -> DeviceDescription:
    option_kwargs: dict[str, object] = {
        "uid": 5144,
        "name": PROBE_V2_OPTION,
        "protocolType": "Integer",
        "access": access,
        "available": True,
        "enumeration": PROBE_V2_ENUM,
    }
    if include_bounds:
        option_kwargs["min"] = 0
        option_kwargs["max"] = 99
    return DeviceDescription(
        info={"type": "Oven", "brand": "Bosch", "deviceID": "oven_1"},
        status=[
            _status(2071, SERVER_TARGET),
            EntityDescription(
                uid=6325,
                name=PROBE_V2_STATUS,
                protocolType="Integer",
                access=Access.READ,
                available=True,
                enumeration=PROBE_V2_ENUM,
            ),
            _status(6084, "Cooking.Oven.Status.Cavity.001.CurrentTemperature"),
        ],
        option=[EntityDescription(**option_kwargs)],
    )


async def _setup_v2_oven(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    *,
    include_bounds: bool = True,
    access: Access = Access.READ_WRITE,
) -> MockAppliance:
    appliance = MockAppliance(
        _v2_oven_description(include_bounds=include_bounds, access=access),
        "host",
        "mock_app",
        "mock_app_id",
        None,
        None,
    )
    appliance.session.connected = True
    monkeypatch.setattr(coordinator, "HomeAppliance", Mock(return_value=appliance))
    monkeypatch.setattr(coordinator.HomeConnectCoordinator, "connected", True)
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    appliance.session.send_sync.reset_mock()
    return appliance


async def test_target_temperature_prefers_v2_status_over_server_status(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """MeatProbeTemperatureV2 status stays available and maps Off->None, 53dC->53, unknown->None."""
    appliance = await mock_homeconnect_appliance(description=_v2_oven_description())
    available = get_available_entities(appliance)
    sensors = {item.key: item for item in available["sensor"]}
    description = sensors["sensor_oven_meatprobe_target_temperature_001"]
    assert description.entity == PROBE_V2_STATUS
    assert description.device_class is SensorDeviceClass.TEMPERATURE

    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=MagicMock(connected=True),
    )
    sensor = HCSensor(description, runtime_data)
    assert sensor.options is None

    await appliance.entities[PROBE_V2_STATUS].update({"value": 0})
    assert sensor.native_value is None

    await appliance.entities[PROBE_V2_STATUS].update({"value": 53})
    assert sensor.native_value == 53

    await appliance.entities[PROBE_V2_STATUS].update({"value": 15})
    assert sensor.native_value is None


async def test_meatprobe_v2_ha_service_and_state_lifecycle(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """HA setup, state updates, availability, explicit 0/temp writes, and fractional rejection."""
    appliance = await _setup_v2_oven(hass, monkeypatch)
    number_id = "number.bosch_oven_meatprobe_target_temperature"
    sensor_id = "sensor.bosch_oven_meatprobe_target_temperature"

    await appliance.entities[PROBE_V2_OPTION].update({"value": 63})
    await appliance.entities[PROBE_V2_STATUS].update({"value": 63})
    await hass.async_block_till_done()

    assert hass.states.get(number_id).state == "63"
    assert hass.states.get(sensor_id).state == "63"

    # Unrecognized raw values become unknown rather than bogus numeric temperatures.
    await appliance.entities[PROBE_V2_OPTION].update({"value": 15})
    await appliance.entities[PROBE_V2_STATUS].update({"value": 100})
    await hass.async_block_till_done()
    assert hass.states.get(number_id).state == STATE_UNKNOWN
    assert hass.states.get(sensor_id).state == STATE_UNKNOWN

    # Off (0) maps to 0 on the writable number and unknown on the read-only target sensor.
    await appliance.entities[PROBE_V2_OPTION].update({"value": 0})
    await appliance.entities[PROBE_V2_STATUS].update({"value": 0})
    await hass.async_block_till_done()
    assert hass.states.get(number_id).state == "0"
    assert hass.states.get(sensor_id).state == STATE_UNKNOWN

    # Unavailable transitions propagate to HA state.
    await appliance.entities[PROBE_V2_OPTION].update({"available": False})
    await appliance.entities[PROBE_V2_STATUS].update({"available": False})
    await hass.async_block_till_done()
    assert hass.states.get(number_id).state == STATE_UNAVAILABLE
    assert hass.states.get(sensor_id).state == STATE_UNAVAILABLE

    await appliance.entities[PROBE_V2_OPTION].update({"available": True, "value": 53})
    await hass.async_block_till_done()

    # Valid temperature and explicit 0 (Off) writes send raw integer payloads.
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: number_id, ATTR_VALUE: 59},
        blocking=True,
    )
    appliance.session.send_sync.assert_awaited_once_with(
        Message(resource="/ro/values", action=Action.POST, data={"uid": 5144, "value": 59})
    )

    appliance.session.send_sync.reset_mock()
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: number_id, ATTR_VALUE: 0},
        blocking=True,
    )
    appliance.session.send_sync.assert_awaited_once_with(
        Message(resource="/ro/values", action=Action.POST, data={"uid": 5144, "value": 0})
    )

    # Fractional native writes and out-of-enum integers are rejected before sending.
    for bad_value in (0.5, 15, 53.5):
        appliance.session.send_sync.reset_mock()
        with pytest.raises(ServiceValidationError) as err:
            await hass.services.async_call(
                NUMBER_DOMAIN,
                SERVICE_SET_VALUE,
                {ATTR_ENTITY_ID: number_id, ATTR_VALUE: bad_value},
                blocking=True,
            )
        assert err.value.translation_key == "invalid_enum_number"
        assert err.value.translation_placeholders == {
            "value": f"{bad_value:g}",
            "allowed": "0, 30-99",
            "unit": "°C",
        }
        appliance.session.send_sync.assert_not_awaited()


async def test_meatprobe_v2_fahrenheit_roundtrip_and_zero_guard(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fahrenheit display rounds back to the intended Celsius value without accidental Off."""
    appliance = await _setup_v2_oven(hass, monkeypatch)
    number_id = "number.bosch_oven_meatprobe_target_temperature"

    registry = er.async_get(hass)
    registry.async_update_entity_options(number_id, NUMBER_DOMAIN, {CONF_UNIT_OF_MEASUREMENT: "°F"})
    await appliance.entities[PROBE_V2_OPTION].update({"value": 63})
    await hass.async_block_till_done()

    # 63 °C displays as 145 °F; writing 145 °F back must send 63 °C (not truncated 62 °C).
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: number_id, ATTR_VALUE: 145},
        blocking=True,
    )
    appliance.session.send_sync.assert_awaited_once_with(
        Message(resource="/ro/values", action=Action.POST, data={"uid": 5144, "value": 63})
    )

    # Explicit 32 °F (exact 0 °C) turns Off; 32.5 °F must not round down to 0 (Off).
    appliance.session.send_sync.reset_mock()
    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: number_id, ATTR_VALUE: 32},
        blocking=True,
    )
    appliance.session.send_sync.assert_awaited_once_with(
        Message(resource="/ro/values", action=Action.POST, data={"uid": 5144, "value": 0})
    )

    appliance.session.send_sync.reset_mock()
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: number_id, ATTR_VALUE: 32.5},
            blocking=True,
        )
    assert err.value.translation_key == "invalid_enum_number"
    appliance.session.send_sync.assert_not_awaited()


async def test_meatprobe_v2_bounds_from_enum_and_readonly_and_527_fallback(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Missing bounds derive from enum keys; read-only blocks writes; 527 sends raw int."""
    appliance = await _setup_v2_oven(hass, monkeypatch, include_bounds=False)
    number_id = "number.bosch_oven_meatprobe_target_temperature"

    state = hass.states.get(number_id)
    assert state.attributes[ATTR_MIN] == 0
    assert state.attributes[ATTR_MAX] == 99

    # 527 write-through sends raw integer via write_through_selected_program.
    entity = appliance.entities[PROBE_V2_OPTION]
    with (
        patch.object(
            entity,
            "set_value_raw",
            AsyncMock(side_effect=CodeResponsError(527, "/ro/values")),
        ),
        patch(
            "custom_components.homeconnect_ws.number.write_through_selected_program",
            AsyncMock(return_value=True),
        ) as write_through,
    ):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: number_id, ATTR_VALUE: 59},
            blocking=True,
        )
    write_through.assert_awaited_once()
    assert write_through.call_args.args[1] is entity
    assert write_through.call_args.args[2] == 59

    # Read-only access rejects writes cleanly.
    await entity.update({"access": Access.READ})
    await hass.async_block_till_done()
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: number_id, ATTR_VALUE: 55},
            blocking=True,
        )
    assert err.value.translation_key == "read_only"


async def test_v1_v2_coexistence_mixed_cavities_and_non_celsius_guard(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """V1 option wins, mixed cavities pick V2/Server per cavity, non-dC enums are skipped."""
    # V1 + V2 option coexistence keeps only the V1 option.
    appliance = await mock_homeconnect_appliance(
        description=DeviceDescription(
            info={"type": "Oven", "deviceID": "oven_v1v2"},
            option=[
                EntityDescription(
                    uid=5121,
                    name=PROBE_V1_OPTION,
                    protocolType="Float",
                    access=Access.READ_WRITE,
                    available=True,
                    min=30,
                    max=99,
                ),
                EntityDescription(
                    uid=5144,
                    name=PROBE_V2_OPTION,
                    protocolType="Integer",
                    access=Access.READ_WRITE,
                    available=True,
                    min=0,
                    max=99,
                    enumeration=PROBE_V2_ENUM,
                ),
            ],
        )
    )
    numbers = [
        item
        for item in get_available_entities(appliance)["number"]
        if item.key == "number_oven_meatprobe_temperature"
    ]
    assert len(numbers) == 1
    assert numbers[0].entity == PROBE_V1_OPTION
    assert numbers[0].enum_as_number is False

    # Mixed cavities: Cavity.001 has V2, Cavity.002 has only Server status.
    cav2_server = "Cooking.Oven.Status.Server.Cavity.002.MeatProbeSetpointTemperatureCelsius"
    mixed = await mock_homeconnect_appliance(
        description=DeviceDescription(
            info={"type": "Oven", "deviceID": "oven_mixed"},
            status=[
                _status(2071, SERVER_TARGET),
                EntityDescription(
                    uid=6325,
                    name=PROBE_V2_STATUS,
                    protocolType="Integer",
                    access=Access.READ,
                    available=True,
                    enumeration=PROBE_V2_ENUM,
                ),
                _status(6084, "Cooking.Oven.Status.Cavity.001.CurrentTemperature"),
                _status(2072, cav2_server),
                _status(6085, "Cooking.Oven.Status.Cavity.002.CurrentTemperature"),
            ],
        )
    )
    mixed_sensors = {item.key: item for item in get_available_entities(mixed)["sensor"]}
    assert mixed_sensors["sensor_oven_meatprobe_target_temperature_001"].entity == PROBE_V2_STATUS
    assert mixed_sensors["sensor_oven_meatprobe_target_temperature_002"].entity == cav2_server

    # Non-Celsius (e.g. dF) or ordinal V2 enum falls back to Server status and skips V2 number.
    non_celsius_enum = {"0": "Off", "1": "Level1", "2": "Level2"}
    guarded = await mock_homeconnect_appliance(
        description=DeviceDescription(
            info={"type": "Oven", "deviceID": "oven_df"},
            status=[
                _status(2071, SERVER_TARGET),
                EntityDescription(
                    uid=6325,
                    name=PROBE_V2_STATUS,
                    protocolType="Integer",
                    access=Access.READ,
                    available=True,
                    enumeration=non_celsius_enum,
                ),
                _status(6084, "Cooking.Oven.Status.Cavity.001.CurrentTemperature"),
            ],
            option=[
                EntityDescription(
                    uid=5144,
                    name=PROBE_V2_OPTION,
                    protocolType="Integer",
                    access=Access.READ_WRITE,
                    available=True,
                    enumeration=non_celsius_enum,
                )
            ],
        )
    )
    guarded_entities = get_available_entities(guarded)
    guarded_sensors = {item.key: item for item in guarded_entities["sensor"]}
    assert guarded_sensors["sensor_oven_meatprobe_target_temperature_001"].entity == SERVER_TARGET
    assert all(
        item.key != "number_oven_meatprobe_temperature" for item in guarded_entities["number"]
    )

    # Direct HCNumber check confirms V1 numeric option is unaffected.
    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=get_available_entities(appliance),
        coordinator=MagicMock(connected=True),
    )
    v1_number = HCNumber(numbers[0], runtime_data)
    await appliance.entities[PROBE_V1_OPTION].update({"value": 60})
    assert v1_number.native_value == 60
