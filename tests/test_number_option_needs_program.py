"""Option number on an oven that answers 527 while no program is selected."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, PropertyMock, patch

import pytest
from custom_components.homeconnect_ws import HCData, entity_descriptions
from custom_components.homeconnect_ws.number import HCNumber
from homeassistant.const import CONF_DESCRIPTION
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeconnect_websocket.errors import CodeResponsError

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockApplianceType

SETPOINT_TEMPERATURE = "number_oven_setpoint_temperature"
ALARM_CLOCK = "number_setting_alarm_clock"


async def oven_number(mock_homeconnect_appliance: MockApplianceType, key: str) -> HCNumber:
    """Make a number entity of the HSG636XS6 oven."""
    data = json.loads((Path(__file__).parent / "fixtures/hsg636xs6_oven.json").read_text())
    description = data["entry_data"]["description"]
    appliance = await mock_homeconnect_appliance(description=description)
    coordinator = MagicMock(connected=True)
    coordinator.config_entry.data = {CONF_DESCRIPTION: description}
    coordinator.config_entry.options = {}
    available = entity_descriptions.get_available_entities(appliance)
    runtime = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=coordinator,
    )
    return HCNumber(next(item for item in available["number"] if item.key == key), runtime)


def answer_527(number: HCNumber) -> AsyncMock:
    """Let the oven answer 527 to the value write."""
    return patch.object(
        number._entity, "set_value", AsyncMock(side_effect=CodeResponsError(527, "/ro/values"))
    )


def selected(number: HCNumber, program: MagicMock | None) -> PropertyMock:
    """Report the selected program of the appliance."""
    return patch.object(
        type(number._runtime_data.appliance),
        "selected_program",
        new_callable=PropertyMock,
        return_value=program,
    )


async def test_option_without_program_says_select_a_program(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """527 with no program selected names the missing program."""
    number = await oven_number(mock_homeconnect_appliance, SETPOINT_TEMPERATURE)

    with answer_527(number), selected(number, None), pytest.raises(ServiceValidationError) as err:
        await number.async_set_native_value(170)

    assert err.value.translation_key == "option_needs_program"


async def test_option_with_program_is_written_through_the_selection(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """527 with a selected program still goes through SelectedProgram first."""
    number = await oven_number(mock_homeconnect_appliance, SETPOINT_TEMPERATURE)
    write_through = AsyncMock(return_value=True)

    with (
        answer_527(number),
        selected(number, MagicMock()),
        patch(
            "custom_components.homeconnect_ws.number.write_through_selected_program", write_through
        ),
    ):
        await number.async_set_native_value(170)

    write_through.assert_awaited_once()


async def test_setting_keeps_the_appliance_message(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Settings do not depend on a program, their 527 keeps the generic message."""
    number = await oven_number(mock_homeconnect_appliance, ALARM_CLOCK)

    with answer_527(number), selected(number, None), pytest.raises(HomeAssistantError) as err:
        await number.async_set_native_value(60)

    assert err.value.translation_key == "code_respons"
