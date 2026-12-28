"""The accept button says yes to the oven's question for subsequent cooking."""

from __future__ import annotations

import json
from pathlib import Path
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

KEY = "button_accept_event"
QUESTION = "Cooking.Oven.Event.Cavity.001.SubsequentCookingRequest"
PREHEAT = "Cooking.Oven.Event.Cavity.001.RegularPreheatFinished"
FIXTURES = Path(__file__).parent / "fixtures"


async def _buttons(
    mock_homeconnect_appliance: MockApplianceType, fixture: str = "hb774g1b1_oven"
) -> tuple[dict[str, HCButton], object]:
    data = json.loads((FIXTURES / f"{fixture}.json").read_text(encoding="utf-8"))
    description = data["entry_data"]["description"]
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
    return {i.key: HCButton(i, runtime_data) for i in available["button"]}, appliance


async def test_press_accepts_the_pending_question(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Pressing acknowledges the uid of the question, nothing else."""
    buttons, appliance = await _buttons(mock_homeconnect_appliance)
    button = buttons[KEY]
    assert not button.entity_description.entity_registry_enabled_default
    button._entity.set_value = AsyncMock()
    await appliance.entities[PREHEAT].update({"value": 1})
    await appliance.entities[QUESTION].update({"value": 1})
    await button.async_press()
    button._entity.set_value.assert_awaited_once_with(6117)


@pytest.mark.parametrize("state", [0, 2])
async def test_press_without_open_question_raises(
    mock_homeconnect_appliance: MockApplianceType, state: int
) -> None:
    """Without the question nothing is sent, not even with another message waiting."""
    buttons, appliance = await _buttons(mock_homeconnect_appliance)
    button = buttons[KEY]
    button._entity.set_value = AsyncMock()
    await appliance.entities[PREHEAT].update({"value": 1})
    await appliance.entities[QUESTION].update({"value": state})
    with pytest.raises(HomeAssistantError) as exc:
        await button.async_press()
    assert exc.value.translation_key == "no_pending_question"
    button._entity.set_value.assert_not_awaited()


async def test_only_available_while_the_question_waits(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """The question enables accept and reject, but not the acknowledge button."""
    buttons, appliance = await _buttons(mock_homeconnect_appliance)
    await appliance.entities[QUESTION].update({"value": 0})
    assert not buttons[KEY].available
    await appliance.entities[QUESTION].update({"value": 1})
    assert buttons[KEY].available
    assert buttons["button_reject_event"].available
    assert not buttons["button_acknowledge_event"].available
    await appliance.entities[QUESTION].update({"value": 0})
    await appliance.entities[PREHEAT].update({"value": 1})
    assert not buttons[KEY].available
    assert buttons["button_acknowledge_event"].available


async def test_no_button_without_the_continue_program(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """HSG636XS6 asks the question but has no program to continue with."""
    buttons, _ = await _buttons(mock_homeconnect_appliance, "hsg636xs6_oven")
    assert KEY not in buttons
    assert "button_reject_event" in buttons
