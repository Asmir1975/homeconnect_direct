"""Entities of ovens with two cavities are named after the cavity position."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import Mock

import pytest
from custom_components.homeconnect_ws import coordinator
from custom_components.homeconnect_ws.const import DOMAIN
from homeassistant.const import CONF_DESCRIPTION
from homeassistant.helpers import entity_registry as er
from homeconnect_websocket.entities import Access, DeviceDescription, EntityDescription
from homeconnect_websocket.testutils import MockAppliance

from . import setup_config_entry
from .const import MOCK_APPLIANCE_INFO, MOCK_CONFIG_DATA

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


def _description(positions: dict[str, str]) -> DeviceDescription:
    """Cavities 140 and 230 with the names and uids of an MBA578BS7B."""
    status = [
        EntityDescription(
            uid=uid,
            name=f"Cooking.Oven.Status.Cavity.{cavity}.CurrentTemperature",
            protocolType="Float",
            access=Access.READ,
            available=True,
        )
        for uid, cavity in ((6215, "140"), (6254, "230"))
    ]
    status += [
        EntityDescription(
            uid=uid,
            name=f"Cooking.Oven.Status.Cavity.{cavity}.CavitySelector",
            protocolType="Integer",
            contentType="enumeration",
            enumeration=positions,
            access=Access.READ,
            available=True,
        )
        for uid, cavity in ((6207, "140"), (6246, "230"))
    ]
    event = [
        EntityDescription(
            uid=uid,
            name=f"Cooking.Oven.Event.Cavity.{cavity}.ProgramFinished",
            protocolType="Integer",
            contentType="enumeration",
            enumeration={"0": "Off", "1": "Present", "2": "Confirmed"},
            access=Access.READ,
            available=True,
        )
        for uid, cavity in ((6179, "140"), (6159, "230"))
    ]
    return DeviceDescription(info=MOCK_APPLIANCE_INFO, status=status, event=event)


BOTH = {"140": "Bottom", "230": "Top"}


@pytest.mark.parametrize(
    ("language", "positions", "expected"),
    [
        ("en", BOTH, ("Current Temperature Bottom", "Current Temperature Top", "Message Top")),
        ("de", BOTH, ("Aktuelle Temperatur unten", "Aktuelle Temperatur oben", "Meldung oben")),
        # One cavity without a known position: both keep their number
        (
            "de",
            {"230": "Top"},
            ("Aktuelle Temperatur 140", "Aktuelle Temperatur 230", "Meldung 230"),
        ),
    ],
)
async def test_cavity_position_in_names(
    hass: HomeAssistant,
    monkeypatch: pytest.MonkeyPatch,
    language: str,
    positions: dict[str, str],
    expected: tuple[str, str, str],
) -> None:
    """The position comes from the device description, the selector has no value here."""
    hass.config.language = language
    description = _description(positions)
    appliance = MockAppliance(description, "host", "mock_app", "mock_app_id", None, None)
    appliance.session.connected = True
    monkeypatch.setattr(coordinator, "HomeAppliance", Mock(return_value=appliance))
    monkeypatch.setattr(coordinator.HomeConnectCoordinator, "connected", True)
    assert await setup_config_entry(hass, {**MOCK_CONFIG_DATA, CONF_DESCRIPTION: description})

    registry = er.async_get(hass)
    names = tuple(
        registry.async_get(
            registry.async_get_entity_id(
                "sensor", DOMAIN, f"{MOCK_APPLIANCE_INFO['deviceID']}-{key}"
            )
        ).original_name
        for key in (
            "sensor_oven_current_temperature_140",
            "sensor_oven_current_temperature_230",
            "sensor_oven_message_230",
        )
    )
    assert names == expected
