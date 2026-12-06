"""Program select on an oven that answers 516 while an unavailable option is sent."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, Mock

import pytest
from custom_components.homeconnect_ws import HCData, entity_descriptions
from custom_components.homeconnect_ws.const import DOMAIN
from custom_components.homeconnect_ws.select import HCProgram
from homeassistant.const import CONF_DESCRIPTION
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeconnect_websocket.errors import CodeResponsError
from homeconnect_websocket.message import Action, Message
from pytest_homeassistant_custom_component.common import MockConfigEntry

if TYPE_CHECKING:
    from collections.abc import Callable
    from unittest.mock import AsyncMock

    from homeassistant.core import HomeAssistant
    from homeconnect_websocket import HomeAppliance
    from homeconnect_websocket.testutils import MockApplianceType

HOT_AIR = "Cooking.Oven.Program.HeatingMode.HotAir"
MEAT_PROBE = 5121
ALL_OPTIONS = [
    {"uid": 5121, "value": 60},
    {"uid": 5120, "value": 160},
    {"uid": 548, "value": 60},
    {"uid": 5123, "value": False},
    {"uid": 5125, "value": 0},
    {"uid": 558, "value": 0},
]
# Sent by the HSG636XS6 when the meat probe is plugged in.
PROBE_PLUGGED = [
    {"uid": 5123, "parentUID": 262, "available": False, "access": "READWRITE"},
    {"uid": 548, "parentUID": 262, "available": False, "access": "READWRITE"},
    {"uid": 558, "parentUID": 262, "available": False, "access": "READWRITE"},
    {"uid": 5121, "parentUID": 262, "available": True, "access": "READWRITE"},
]


@pytest.fixture
def oven_description() -> dict:
    """Load the HSG636XS6 description, MeatProbeTemperature is not available there."""
    data = json.loads((Path(__file__).parent / "fixtures/hsg636xs6_oven.json").read_text())
    return data["entry_data"]["description"]


def oven_answering(appliance: HomeAppliance, rule: Callable[[set[int]], int | None]) -> None:
    """Answer a program write with the code the rule returns for the sent uids."""

    async def send_sync(message: Message) -> None:
        if code := rule({option["uid"] for option in message.data["options"]}):
            raise CodeResponsError(code, message.resource)

    appliance.session.send_sync.side_effect = send_sync


def sent_options(appliance: HomeAppliance) -> list[list[dict]]:
    """Return the options of every message the appliance received."""
    return [call.args[0].data["options"] for call in appliance.session.send_sync.await_args_list]


async def select_hot_air(appliance: HomeAppliance, description: dict) -> None:
    """Select HotAir through the program select."""
    coordinator = MagicMock(connected=True)
    coordinator.config_entry.data = {CONF_DESCRIPTION: description}
    coordinator.config_entry.options = {}
    runtime = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=entity_descriptions.get_available_entities(appliance),
        coordinator=coordinator,
    )
    selects = (
        HCProgram(item, runtime) for item in runtime.available_entity_descriptions["program"]
    )
    select = next(select for select in selects if HOT_AIR in select._labels())
    await select.async_select_option(select._labels()[HOT_AIR])


async def test_retry_without_meat_probe(
    oven_description: dict,
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """No probe plugged in: the second select leaves out MeatProbeTemperature."""
    appliance = await mock_homeconnect_appliance(description=oven_description)
    oven_answering(appliance, lambda sent: 516 if MEAT_PROBE in sent else None)

    await select_hot_air(appliance, oven_description)

    without_probe = [option for option in ALL_OPTIONS if option["uid"] != MEAT_PROBE]
    assert json.dumps(sent_options(appliance)) == json.dumps([ALL_OPTIONS, without_probe])


async def test_retry_with_meat_probe(
    oven_description: dict,
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Probe plugged in: it stays, Duration, FastPreHeat and StartInRelative are left out."""
    appliance = await mock_homeconnect_appliance(description=oven_description)
    await appliance._message_handler(
        Message(resource="/ro/descriptionChange", action=Action.NOTIFY, data=PROBE_PLUGGED)
    )
    oven_answering(appliance, lambda sent: 516 if sent & {548, 5123, 558} else None)

    await select_hot_air(appliance, oven_description)

    with_probe = [option for option in ALL_OPTIONS if option["uid"] in (5121, 5120, 5125)]
    assert json.dumps(sent_options(appliance)) == json.dumps([ALL_OPTIONS, with_probe])


async def test_accepted_select_is_sent_once(
    oven_description: dict,
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """The first select keeps the full list, an accepted one is not repeated."""
    appliance = await mock_homeconnect_appliance(description=oven_description)

    await select_hot_air(appliance, oven_description)

    assert sent_options(appliance) == [ALL_OPTIONS]


async def test_second_516_is_raised(
    oven_description: dict,
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """There is only one retry."""
    appliance = await mock_homeconnect_appliance(description=oven_description)
    oven_answering(appliance, lambda _sent: 516)

    with pytest.raises(HomeAssistantError):
        await select_hot_air(appliance, oven_description)

    assert len(sent_options(appliance)) == 2


async def test_no_retry_when_all_options_are_available(
    oven_description: dict,
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Nothing to leave out: the error is raised after a single select."""
    appliance = await mock_homeconnect_appliance(description=oven_description)
    await appliance._message_handler(
        Message(
            resource="/ro/descriptionChange",
            action=Action.NOTIFY,
            data=[{"uid": MEAT_PROBE, "parentUID": 262, "available": True}],
        )
    )
    oven_answering(appliance, lambda _sent: 516)

    with pytest.raises(HomeAssistantError):
        await select_hot_air(appliance, oven_description)

    assert sent_options(appliance) == [ALL_OPTIONS]


@pytest.mark.parametrize("code", [400, 526])
async def test_no_retry_after_other_codes(
    oven_description: dict,
    mock_homeconnect_appliance: MockApplianceType,
    code: int,
) -> None:
    """Only 516 leads to a second select."""
    appliance = await mock_homeconnect_appliance(description=oven_description)
    oven_answering(appliance, lambda _sent: code)

    with pytest.raises(HomeAssistantError):
        await select_hot_air(appliance, oven_description)

    assert sent_options(appliance) == [ALL_OPTIONS]


async def test_no_retry_without_full_option_set(
    oven_description: dict,
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """Ovens without fullOptionSet send no options and get no second select."""
    description = deepcopy(oven_description)
    description["selectedProgram"]["fullOptionSet"] = False
    appliance = await mock_homeconnect_appliance(description=description)
    oven_answering(appliance, lambda _sent: 516)

    with pytest.raises(HomeAssistantError):
        await select_hot_air(appliance, description)

    assert sent_options(appliance) == [[]]


@pytest.mark.parametrize(
    ("action", "resource", "error"),
    [
        ("select_program_with_options", "/ro/selectedProgram", "select_program_error"),
        ("start_program_with_options", "/ro/activeProgram", "start_program_error"),
    ],
)
async def test_actions_do_not_retry(  # noqa: PLR0913, PLR0917
    hass: HomeAssistant,
    oven_description: dict,
    mock_homeconnect_appliance: MockApplianceType,
    mock_setup_entry: AsyncMock,
    action: str,
    resource: str,
    error: str,
) -> None:
    """Both actions send the given options once and report the 516."""
    appliance = await mock_homeconnect_appliance(description=oven_description)
    appliance.session.connected = True
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_DESCRIPTION: oven_description})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    mock_setup_entry.assert_awaited_once()
    entry.runtime_data = HCData(appliance, {}, {}, Mock(config_entry=entry))
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, "test-oven")}
    )
    oven_answering(appliance, lambda _sent: 516)
    options = {appliance.entities_uid[item["uid"]].name: item["value"] for item in ALL_OPTIONS}

    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN,
            action,
            {"device_id": device.id, "program": HOT_AIR, "options": options},
            blocking=True,
        )

    assert err.value.translation_key == error
    appliance.session.send_sync.assert_awaited_once()
    assert appliance.session.send_sync.await_args.args[0].resource == resource
    assert sent_options(appliance) == [ALL_OPTIONS]
