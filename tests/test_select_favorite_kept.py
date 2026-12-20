"""An oven that stays with a favorite when its own heating mode is selected."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock

import custom_components.homeconnect_ws as integration
import pytest
from custom_components.homeconnect_ws import HCData, entity_descriptions, helpers
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import ServiceValidationError
from homeconnect_websocket.message import Action, Message

if TYPE_CHECKING:
    from homeconnect_websocket import HomeAppliance
    from homeconnect_websocket.testutils import MockApplianceType

TOP_BOTTOM = "Cooking.Oven.Program.HeatingMode.TopBottomHeating"
SELECTED = 257
BASE = 32773
FAVORITE = 32838
AIR_FRY = 8277


@pytest.fixture
def oven_description() -> dict:
    """Load the HB774G1B1 description with its favorites."""
    data = json.loads((Path(__file__).parent / "fixtures/hb774g1b1_oven.json").read_text())
    return data.get("entry_data", data).get("description", data)


async def report(appliance: HomeAppliance, values: dict[int, int]) -> None:
    """Let the oven report new values."""
    data = [{"uid": uid, "value": value} for uid, value in values.items()]
    await appliance._message_handler(
        Message(resource="/ro/values", action=Action.NOTIFY, data=data)
    )


async def oven(
    mock_homeconnect_appliance: MockApplianceType,
    description: dict,
    selected: int,
    base: int,
    reaction: int | None,
) -> tuple[HCData, list]:
    """Set up the oven, on a request it reports the reaction as SelectedProgram."""
    appliance = await mock_homeconnect_appliance(description=description)
    await report(appliance, {SELECTED: selected, BASE: base})
    sent: list = []

    async def send() -> None:
        sent.append(True)
        if reaction is not None:
            await report(appliance, {SELECTED: reaction})

    runtime = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=entity_descriptions.get_available_entities(appliance),
        coordinator=MagicMock(),
    )
    runtime.send = send
    return runtime, sent


async def select(runtime: HCData) -> None:
    """Select TopBottomHeating."""
    program = runtime.appliance.programs[TOP_BOTTOM]
    await helpers.select_unless_favorite_stays(None, runtime, program, runtime.send)


async def test_favorite_on_the_same_mode_sends_nothing(
    oven_description: dict, mock_homeconnect_appliance: MockApplianceType
) -> None:
    """The favorite is built on the requested mode: no request, an error at once."""
    program_uid = 8209
    runtime, sent = await oven(
        mock_homeconnect_appliance, oven_description, FAVORITE, program_uid, None
    )
    with pytest.raises(ServiceValidationError) as error:
        await select(runtime)
    assert error.value.translation_key == "favorite_kept"
    assert not sent


async def test_favorite_on_another_mode_switches(
    oven_description: dict, mock_homeconnect_appliance: MockApplianceType
) -> None:
    """A favorite on another mode leaves the selection as before."""
    runtime, sent = await oven(
        mock_homeconnect_appliance, oven_description, FAVORITE, AIR_FRY, 8209
    )
    await select(runtime)
    assert sent


async def test_favorite_back_after_standby(
    oven_description: dict, mock_homeconnect_appliance: MockApplianceType
) -> None:
    """After standby the oven brings the favorite back."""
    runtime, sent = await oven(mock_homeconnect_appliance, oven_description, 0, 8209, FAVORITE)
    with pytest.raises(ServiceValidationError) as error:
        await select(runtime)
    assert error.value.translation_key == "favorite_kept"
    assert sent


async def test_no_update_and_no_favorite_is_silent(
    oven_description: dict,
    mock_homeconnect_appliance: MockApplianceType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without an update and without a favorite there is no error."""
    monkeypatch.setattr(helpers, "_SELECTION_TIMEOUT", 0.01)
    runtime, sent = await oven(mock_homeconnect_appliance, oven_description, 0, 8209, None)
    await select(runtime)
    assert sent


async def test_action_sends_nothing_over_the_favorite(
    oven_description: dict,
    mock_homeconnect_appliance: MockApplianceType,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The action checks too, its options would be applied to the favorite."""
    runtime, _ = await oven(mock_homeconnect_appliance, oven_description, FAVORITE, 8209, None)
    program = runtime.appliance.programs[TOP_BOTTOM]
    entry = MagicMock(state=ConfigEntryState.LOADED, runtime_data=runtime)
    monkeypatch.setattr(integration, "get_config_entry_from_call", AsyncMock(return_value=entry))
    monkeypatch.setattr(integration, "prepare_program_selection", lambda *_: (program, {}))
    runtime.appliance.session.connected = True
    call = MagicMock(data={"program": TOP_BOTTOM, "options": []})
    hass = None

    with pytest.raises(ServiceValidationError) as error:
        await integration._handle_select_program_with_options(hass, call)

    assert error.value.translation_key == "favorite_kept"
    runtime.appliance.session.send_sync.assert_not_awaited()
