"""The steam shot button answers only the oven's steam prompt."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock

import pytest
from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.button import HCButton
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from homeassistant.const import CONF_DESCRIPTION
from homeassistant.exceptions import HomeAssistantError
from homeconnect_websocket.entities import DeviceDescription

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockApplianceType


def _event(uid: int, name: str) -> dict:
    return {
        "uid": uid,
        "name": f"Cooking.Oven.Event.Cavity.001.{name}",
        "protocolType": "Integer",
        "enumeration": {"0": "Off", "1": "Present", "2": "Confirmed"},
        "handling": "acknowledge",
    }


async def test_only_the_steam_prompt_is_answered(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Another waiting message is left alone, as seen on HSG7584B1."""
    command = {"uid": 6, "name": "BSH.Common.Command.AcknowledgeEvent", "available": True}
    description = {
        "info": {"type": "Oven"},
        "status": [],
        "setting": [],
        "option": [],
        "program": [],
        "event": [_event(6123, "RegularPreheatFinished"), _event(6582, "ApplySteamShot")],
        "command": [command | {"access": "writeonly", "protocolType": "Integer"}],
    }
    appliance = await mock_homeconnect_appliance(description=DeviceDescription(description))
    appliance.info = {"deviceID": "test_device_id", "type": "Oven"}
    available = get_available_entities(appliance)
    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=SimpleNamespace(
            connected=True,
            config_entry=SimpleNamespace(data={CONF_DESCRIPTION: description}),
        ),
    )
    (steam,) = (i for i in available["button"] if i.key == "button_apply_steam_shot")
    assert not steam.entity_registry_enabled_default
    button = HCButton(steam, runtime_data)
    button._entity.set_value = send = AsyncMock()

    await appliance._update_entities([{"uid": 6123, "value": 1}])
    assert not button.available
    with pytest.raises(HomeAssistantError):
        await button.async_press()
    send.assert_not_awaited()

    await appliance._update_entities([{"uid": 6582, "value": 1}])
    assert button.available
    await button.async_press()
    send.assert_awaited_once_with(6582)
