"""A start right after typing a number sends the new value."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock

import pytest
from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.button import HCStartButton
from custom_components.homeconnect_ws.entity_descriptions import get_available_entities
from custom_components.homeconnect_ws.number import HCNumber
from homeassistant.exceptions import HomeAssistantError
from homeconnect_websocket.entities import DeviceDescription
from homeconnect_websocket.errors import CodeResponsError
from homeconnect_websocket.message import Action, Message

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockApplianceType

FIXTURE = Path(__file__).parent / "fixtures" / "hb774g1b1_oven.json"
DURATION = "BSH.Common.Option.Duration"
CONTINUE = "Cooking.Oven.Program.SubsequentMode.ContinueCooking"


async def _oven(
    mock_homeconnect_appliance: MockApplianceType,
) -> tuple[HCNumber, HCStartButton, object]:
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    appliance = await mock_homeconnect_appliance(
        description=DeviceDescription(data["entry_data"]["description"])
    )
    appliance.info = {"deviceID": "test_device_id", "type": "Oven"}
    program = appliance.programs[CONTINUE]
    await appliance.entities["BSH.Common.Root.SelectedProgram"].update({"value": program.uid})
    await appliance.entities[DURATION].update({"value": 60, "access": "READWRITE"})
    available = get_available_entities(appliance)
    runtime_data = HCData(
        appliance=appliance,
        device_info=MagicMock(),
        available_entity_descriptions=available,
        coordinator=MagicMock(),
    )
    number = HCNumber(
        next(i for i in available["number"] if i.key == "number_duration"), runtime_data
    )
    start = HCStartButton(available["start_button"][0], runtime_data)
    return number, start, appliance


def _started_duration(messages: list[Message], uid: int) -> int:
    start = next(m for m in messages if m.resource == "/ro/activeProgram")
    data = start.data[0] if isinstance(start.data, list) else start.data
    return next(o["value"] for o in data["options"] if o["uid"] == uid)


async def test_start_sends_the_duration_still_being_written(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """The click that leaves the field is the one on start."""
    number, start, appliance = await _oven(mock_homeconnect_appliance)
    sent: list[Message] = []
    answer = asyncio.Event()

    async def send_sync(message: Message) -> Message:
        sent.append(message)
        if message.resource == "/ro/values":
            await answer.wait()
        return Message(resource=message.resource, action=Action.RESPONSE)

    appliance.session.send_sync = AsyncMock(side_effect=send_sync)
    write = asyncio.create_task(number.async_set_native_value(180))
    await asyncio.sleep(0)
    press = asyncio.create_task(start.async_press())
    for _ in range(5):
        await asyncio.sleep(0)
    assert [m.resource for m in sent] == ["/ro/values"]
    answer.set()
    await asyncio.gather(write, press)
    assert _started_duration(sent, appliance.entities[DURATION].uid) == 180


async def test_refused_number_does_not_block_later_starts(
    mock_homeconnect_appliance: MockApplianceType,
) -> None:
    """An error answer to the number frees the start again."""
    number, start, appliance = await _oven(mock_homeconnect_appliance)
    sent: list[Message] = []

    async def send_sync(message: Message) -> Message:
        sent.append(message)
        if message.resource == "/ro/values":
            raise CodeResponsError(400, message.resource)
        return Message(resource=message.resource, action=Action.RESPONSE)

    appliance.session.send_sync = AsyncMock(side_effect=send_sync)
    with pytest.raises(HomeAssistantError):
        await number.async_set_native_value(180)
    async with asyncio.timeout(1):
        await start.async_press()
    assert _started_duration(sent, appliance.entities[DURATION].uid) == 60
