"""AcknowledgeEvent button sends the uid of the event that is waiting."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest
from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.button import HCButton
from custom_components.homeconnect_ws.entity import HCEntity
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from custom_components.homeconnect_ws.entity_descriptions.descriptions_definitions import (
    HCButtonEntityDescription,
)
from custom_components.homeconnect_ws.helpers import pending_acknowledge_event_uid
from homeassistant.const import CONF_DESCRIPTION
from homeassistant.exceptions import HomeAssistantError
from homeconnect_websocket.entities import Access, DeviceDescription, EntityDescription

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockApplianceType

PREFIX = "ConsumerProducts.CoffeeMaker.Event."

HANDLING = {
    "CleanBrewingUnitStep1": ("none", "hint"),
    "CleanBrewingUnitStep2": ("acknowledge", "hint"),
    "CleanBrewingUnitStep3": ("acknowledge", "hint"),
    "RefillEmptyWaterTank": ("decision", "hint"),
    "MilkTubeRemoved": ("none", "hint"),
    "HeaterError": ("none", "critical"),
}


def _runtime_data(events: dict[str, tuple[int, str]]) -> SimpleNamespace:
    description = {
        "event": [
            {
                "uid": uid,
                "name": PREFIX + name,
                "handling": HANDLING[name][0],
                "level": HANDLING[name][1],
            }
            for name, (uid, _) in events.items()
        ]
    }
    return SimpleNamespace(
        coordinator=SimpleNamespace(
            config_entry=SimpleNamespace(data={CONF_DESCRIPTION: description})
        ),
        appliance=SimpleNamespace(
            events={
                PREFIX + name: SimpleNamespace(uid=uid, value=value)
                for name, (uid, value) in events.items()
            }
        ),
    )


def test_picks_the_present_acknowledge_event() -> None:
    """Only an event that is Present and wants an acknowledge is picked."""
    runtime_data = _runtime_data(
        {
            "MilkTubeRemoved": (4689, "Off"),
            "RefillEmptyWaterTank": (4700, "Present"),
            "CleanBrewingUnitStep2": (4701, "Off"),
            "CleanBrewingUnitStep3": (4702, "Present"),
        }
    )
    assert pending_acknowledge_event_uid(runtime_data) == 4702


@pytest.mark.parametrize("state", ["Off", "Confirmed"])
def test_nothing_pending(state: str) -> None:
    """Off and Confirmed events need nothing."""
    runtime_data = _runtime_data({"CleanBrewingUnitStep2": (4701, state)})
    assert pending_acknowledge_event_uid(runtime_data) is None


def test_decision_and_plain_events_are_not_acknowledged() -> None:
    """Decision events and events without handling stay out."""
    runtime_data = _runtime_data(
        {"RefillEmptyWaterTank": (4700, "Present"), "CleanBrewingUnitStep1": (4717, "Present")}
    )
    assert pending_acknowledge_event_uid(runtime_data) is None


def _button(runtime_data: SimpleNamespace) -> tuple[HCButton, AsyncMock]:
    button = HCButton.__new__(HCButton)
    button._runtime_data = runtime_data
    button.entity_description = HCButtonEntityDescription(
        key="button_acknowledge_event", press_value=None
    )
    command = AsyncMock()
    button._entity = SimpleNamespace(set_value=command)
    return button, command


async def test_press_sends_the_uid_of_the_pending_event() -> None:
    """Pressing sends the uid of the waiting event."""
    button, command = _button(_runtime_data({"CleanBrewingUnitStep3": (4702, "Present")}))
    await button.async_press()
    command.assert_awaited_once_with(4702)


async def test_press_without_pending_event_raises() -> None:
    """Without a waiting event the press answers with an error and sends nothing."""
    button, command = _button(_runtime_data({"CleanBrewingUnitStep3": (4702, "Off")}))
    with pytest.raises(HomeAssistantError):
        await button.async_press()
    command.assert_not_awaited()


@pytest.mark.parametrize(
    ("value", "available"),
    [("Present", True), ("Off", False), ("Confirmed", False)],
)
def test_button_is_available_only_while_an_event_waits(value: str, *, available: bool) -> None:
    """The button is greyed out unless an acknowledge event is Present."""
    button, _ = _button(_runtime_data({"CleanBrewingUnitStep3": (4702, value)}))
    button._needs_event = True
    with patch.object(HCEntity, "available", new_callable=PropertyMock, return_value=True):
        assert button.available is available


def test_button_stays_unavailable_while_disconnected() -> None:
    """A waiting event does not make the button available without a connection."""
    button, _ = _button(_runtime_data({"CleanBrewingUnitStep3": (4702, "Present")}))
    button._needs_event = True
    with patch.object(HCEntity, "available", new_callable=PropertyMock, return_value=False):
        assert button.available is False


def test_software_events_are_acknowledged_last() -> None:
    """A real message is picked before a software event, whatever the profile order."""
    runtime_data = _runtime_data(
        {"CleanBrewingUnitStep2": (4701, "Present"), "CleanBrewingUnitStep3": (4702, "Present")}
    )
    software = "BSH.Common.Event.SoftwareUpdateAvailable"
    runtime_data.coordinator.config_entry.data[CONF_DESCRIPTION]["event"].insert(
        0, {"uid": 21, "name": software, "handling": "acknowledge", "level": "hint"}
    )
    runtime_data.appliance.events[software] = SimpleNamespace(uid=21, value="Present")
    assert pending_acknowledge_event_uid(runtime_data) == 4701

    runtime_data.appliance.events[PREFIX + "CleanBrewingUnitStep2"].value = "Off"
    runtime_data.appliance.events[PREFIX + "CleanBrewingUnitStep3"].value = "Off"
    assert pending_acknowledge_event_uid(runtime_data) == 21


async def test_button_follows_the_event(mock_homeconnect_appliance: MockApplianceType) -> None:
    """The real button switches with the event: off, present, off."""
    name = "ConsumerProducts.CoffeeMaker.Event.WaterTankNearlyEmpty"
    description = DeviceDescription(
        info={"type": "CoffeeMaker", "deviceID": "test_device_id"},
        command=[
            EntityDescription(
                uid=6,
                name="BSH.Common.Command.AcknowledgeEvent",
                available=True,
                access=Access.WRITE_ONLY,
            ),
        ],
        event=[
            EntityDescription(
                uid=4609,
                name=name,
                enumeration={"0": "Off", "1": "Present", "2": "Confirmed"},
                handling="acknowledge",
            ),
        ],
    )
    appliance = await mock_homeconnect_appliance(description=description)
    appliance.info = {"deviceID": "test_device_id", "type": "CoffeeMaker"}
    available = get_available_entities(appliance)
    button_description = next(
        item for item in available["button"] if item.key == "button_acknowledge_event"
    )
    coordinator = MagicMock()
    coordinator.config_entry.data = {
        CONF_DESCRIPTION: {
            "event": [{"uid": 4609, "name": name, "handling": "acknowledge", "level": "hint"}]
        }
    }
    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=coordinator,
    )
    button = HCButton(button_description, runtime_data)
    event = appliance.events[name]
    assert event in button._entities
    for value, expected in [(0, False), (1, True), (0, False), (2, False)]:
        await event.update({"value": value})
        assert button.available is expected
