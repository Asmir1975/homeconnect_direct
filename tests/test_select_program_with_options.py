"""Exercise explicit selections through HA with the websocket library's mock transport."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.const import DOMAIN
from homeassistant.const import CONF_DESCRIPTION
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeconnect_websocket.errors import CodeResponsError, DisconnectedError
from pytest_homeassistant_custom_component.common import MockConfigEntry

if TYPE_CHECKING:
    from unittest.mock import AsyncMock

    from homeassistant.core import HomeAssistant
    from homeconnect_websocket.testutils import MockApplianceType

HOB = "Cooking.Hob.Program.PowerLevelMode"
HOT_AIR = "Cooking.Oven.Program.HeatingMode.HotAir"
ZONE = "Cooking.Hob.Option.ZoneSelector"
HEAT = "Cooking.Hob.Option.PowerLevel"
JOIN = "Cooking.Hob.Option.JoinZone"
DURATION = "BSH.Common.Option.Duration"
TEMPERATURE = "Cooking.Oven.Option.SetpointTemperature"
SELECTED = "BSH.Common.Root.SelectedProgram"
RESOURCE = "/ro/selectedProgram"
type Target = tuple[MockConfigEntry, str]


@pytest.fixture
async def target(
    hass: HomeAssistant,
    request: pytest.FixtureRequest,
    mock_homeconnect_appliance: MockApplianceType,
    mock_setup_entry: AsyncMock,
) -> Target:
    """Register a device and load the real HA actions with a fixture appliance."""
    filename = getattr(request, "param", "ex851lyv5e_hob.json")
    fixture = json.loads((Path(__file__).parent / "fixtures" / filename).read_text())
    description = fixture.get("entry_data", {}).get("description", fixture)
    appliance = await mock_homeconnect_appliance(description=description)
    appliance.session.connected = True
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_DESCRIPTION: description})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    mock_setup_entry.assert_awaited_once()
    entry.runtime_data = HCData(appliance, {}, {}, Mock(config_entry=entry))
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "test-appliance")}
    )
    return entry, device.id


async def select(hass: HomeAssistant, device: str, options: dict, program: str = HOB) -> None:
    """Use the same HA action and payload as an automation."""
    await hass.services.async_call(
        DOMAIN,
        "select_program_with_options",
        {"device_id": device, "program": program, "options": options},
        blocking=True,
    )


async def test_hob_packet(hass: HomeAssistant, target: Target) -> None:
    """Select one zone even when the previous program reported different option access."""
    entry, device = target
    appliance = entry.runtime_data.appliance
    await appliance.programs[HOB].update({"execution": "selectonly"})
    await appliance.entities[SELECTED].update({"access": "writeonly"})
    await appliance.options[DURATION].update({"access": "read", "available": False, "max": 60})
    await select(hass, device, {ZONE: "FrontLeft", HEAT: "15", DURATION: 180, JOIN: False})
    appliance.session.send_sync.assert_awaited_once()
    message = appliance.session.send_sync.await_args.args[0]
    assert (message.action, message.resource) == ("POST", RESOURCE)
    assert message.data == {
        "program": 12289,
        "options": [
            {"uid": 5122, "value": 100},
            {"uid": 5123, "value": 3},
            {"uid": 548, "value": 180},
            {"uid": 5129, "value": False},
        ],
    }
    assert message.data["options"][-1]["value"] is False


@pytest.mark.parametrize("target", ["cm836gnb6_select.json"], indirect=True)
@pytest.mark.parametrize(
    ("options", "wire"),
    [
        ({}, []),
        ({TEMPERATURE: 180.0}, [{"uid": 5120, "value": 180}]),
        ({TEMPERATURE: 180.5}, [{"uid": 5120, "value": 180.5}]),
    ],
)
async def test_explicit_oven_options(
    hass: HomeAssistant, target: Target, options: dict, wire: list[dict]
) -> None:
    """A fullOptionSet oven gets only supplied values, with its accepted JSON number format."""
    entry, device = target
    await select(hass, device, options, HOT_AIR)
    send = entry.runtime_data.appliance.session.send_sync
    send.assert_awaited_once()
    message = send.await_args.args[0]
    assert message.resource == RESOURCE
    assert json.dumps(message.data["options"]) == json.dumps(wire)


@pytest.mark.parametrize("target", ["cm836gnb6_select.json"], indirect=True)
async def test_existing_start_wire_format(hass: HomeAssistant, target: Target) -> None:
    """Sharing the encoder preserves the original explicit start and its float encoding."""
    entry, device = target
    await hass.services.async_call(
        DOMAIN,
        "start_program_with_options",
        {"device_id": device, "program": HOT_AIR, "options": {TEMPERATURE: 180.0}},
        blocking=True,
    )
    send = entry.runtime_data.appliance.session.send_sync
    send.assert_awaited_once()
    message = send.await_args.args[0]
    assert message.resource == "/ro/activeProgram"
    assert json.dumps(message.data["options"]) == '[{"uid": 5120, "value": 180.0}]'


@pytest.mark.parametrize(
    ("entity", "update"),
    [
        (HOB, {"execution": "startonly"}),
        (HOB, {"execution": "none"}),
        (HOB, {"available": False}),
        (SELECTED, {"access": "read"}),
        (SELECTED, {"access": "none"}),
        (SELECTED, {"available": False}),
    ],
)
async def test_blocked_selection(
    hass: HomeAssistant, target: Target, entity: str, update: dict
) -> None:
    """Live locks and start-only programs reject selection before any write."""
    entry, device = target
    appliance = entry.runtime_data.appliance
    await appliance.entities[entity].update(update)
    with pytest.raises(ServiceValidationError):
        await select(hass, device, {})
    appliance.session.send_sync.assert_not_awaited()


@pytest.mark.parametrize(
    "options",
    [
        {HEAT: "Unknown"},
        {DURATION: True},
        {DURATION: 30000},
        {"BSH.Common.Option.RemainingProgramTime": 60},
        {TEMPERATURE: 180},
    ],
)
async def test_invalid_target_option(hass: HomeAssistant, target: Target, options: dict) -> None:
    """Reject foreign, read-only, and invalid values before contacting the appliance."""
    entry, device = target
    with pytest.raises(ServiceValidationError):
        await select(hass, device, options)
    entry.runtime_data.appliance.session.send_sync.assert_not_awaited()


@pytest.mark.parametrize(
    "metadata", [{"protocolType": "Object"}, {"protocolType": None}, {"stepSize": 0}]
)
async def test_unusable_option_metadata(
    hass: HomeAssistant, target: Target, metadata: dict
) -> None:
    """Incomplete type or step information must not bypass validation."""
    entry, device = target
    duration = next(o for o in entry.data[CONF_DESCRIPTION]["option"] if o["name"] == DURATION)
    duration.update(metadata)
    with pytest.raises(ServiceValidationError):
        await select(hass, device, {DURATION: 60})
    entry.runtime_data.appliance.session.send_sync.assert_not_awaited()


async def test_offline(hass: HomeAssistant, target: Target) -> None:
    """The coordinator can still look available during reconnect grace."""
    entry, device = target
    appliance = entry.runtime_data.appliance
    appliance.session.connected = False
    with pytest.raises(HomeAssistantError) as err:
        await select(hass, device, {})
    assert err.value.translation_key == "not_connected"
    appliance.session.send_sync.assert_not_awaited()


async def test_unloaded_entry(hass: HomeAssistant, target: Target) -> None:
    """An unloaded device can still be targeted from the HA device registry."""
    unloaded = MockConfigEntry(domain=DOMAIN)
    unloaded.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=unloaded.entry_id, identifiers={(DOMAIN, "unloaded-appliance")}
    )
    with pytest.raises(HomeAssistantError) as err:
        await select(hass, device.id, {})
    assert err.value.translation_key == "not_connected"
    entry, _ = target
    entry.runtime_data.appliance.session.send_sync.assert_not_awaited()


@pytest.mark.parametrize("target", ["cm836gnb6_select.json"], indirect=True)
async def test_step_offset_overflow_is_rejected(hass: HomeAssistant, target: Target) -> None:
    """A huge float value overflowing the step division fails validation cleanly."""
    entry, device = target
    temp = next(o for o in entry.data[CONF_DESCRIPTION]["option"] if o["name"] == TEMPERATURE)
    temp.pop("max", None)
    temp["stepSize"] = 0.01
    with pytest.raises(ServiceValidationError):
        await select(hass, device, {TEMPERATURE: 1e308}, HOT_AIR)
    entry.runtime_data.appliance.session.send_sync.assert_not_awaited()


@pytest.mark.parametrize("missing", ["selectedProgram", "program", "option"])
@pytest.mark.parametrize("mode", ["delete", "none"])
async def test_missing_description(
    hass: HomeAssistant, target: Target, missing: str, mode: str
) -> None:
    """Live entities alone cannot establish target program membership or permissions."""
    entry, device = target
    if mode == "delete":
        del entry.data[CONF_DESCRIPTION][missing]
    else:
        entry.data[CONF_DESCRIPTION][missing] = None
    with pytest.raises(ServiceValidationError):
        await select(hass, device, {ZONE: "FrontLeft"})
    entry.runtime_data.appliance.session.send_sync.assert_not_awaited()


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (TimeoutError(), "command_timeout"),
        (DisconnectedError(), "not_connected"),
        (ConnectionResetError(), "not_connected"),
        (CodeResponsError(526, RESOURCE), "select_program_error"),
    ],
)
async def test_failed_selection(
    hass: HomeAssistant, target: Target, error: Exception, key: str
) -> None:
    """Expose the appliance or transport error after exactly one selection attempt."""
    entry, device = target
    send = entry.runtime_data.appliance.session.send_sync
    send.side_effect = error
    with pytest.raises(HomeAssistantError) as err:
        await select(hass, device, {DURATION: 180})
    assert err.value.translation_key == key
    if isinstance(error, CodeResponsError):
        assert err.value.translation_placeholders == {"code": "526", "resource": RESOURCE}
    send.assert_awaited_once()
    assert send.await_args.args[0].resource == RESOURCE
