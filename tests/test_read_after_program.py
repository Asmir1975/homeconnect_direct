"""The machine care counter is read once after a program, the appliance does not report it."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock

import pytest
from custom_components.homeconnect_ws.entity_descriptions.dishcare import (
    DISHCARE_ENTITY_DESCRIPTIONS,
)
from custom_components.homeconnect_ws.sensor import HCSensor
from homeconnect_websocket import CodeResponsError, DisconnectedError, HomeAppliance
from homeconnect_websocket.message import Action, Message

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

COUNTER = 4145
STATE = 552
POWER = 539
DESCRIPTION = {
    "info": {"deviceID": "dishwasher", "type": "Dishwasher"},
    "status": [
        {
            "uid": COUNTER,
            "name": "Dishcare.Dishwasher.Status.MachineCareReminder.RemainingProgramRuns",
            "protocolType": "Integer",
            "access": "read",
            "available": True,
        },
        {
            "uid": STATE,
            "name": "BSH.Common.Status.OperationState",
            "protocolType": "Integer",
            "enumeration": {
                "0": "Inactive",
                "1": "Ready",
                "3": "Run",
                "6": "Finished",
                "8": "Aborting",
            },
            "access": "read",
            "available": True,
        },
        {
            "uid": POWER,
            "name": "BSH.Common.Status.Other",
            "protocolType": "Integer",
            "access": "read",
            "available": True,
        },
    ],
}


class Dishwasher:
    """Appliance with the sensor, values arrive like from the socket."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.appliance = HomeAppliance(DESCRIPTION, "host", "app", "id", "cHNr", "aXY=")
        self.appliance.session = MagicMock(connected=True, send_sync=AsyncMock())
        runtime_data = SimpleNamespace(
            appliance=self.appliance, coordinator=MagicMock(connected=True), device_info=None
        )
        description = next(
            item
            for item in DISHCARE_ENTITY_DESCRIPTIONS["sensor"]
            if getattr(item, "key", "") == "sensor_machine_care_reminder"
        )
        self.sensor = HCSensor(description, runtime_data)
        self.sensor.hass = hass
        self.sensor.async_write_ha_state = MagicMock()
        self.read = self.appliance.session.send_sync

    async def notify(self, uid: int, value: int) -> None:
        await self.appliance._message_handler(
            Message(
                resource="/ro/values",
                action=Action.NOTIFY,
                data=[{"uid": uid, "value": value}],
            )
        )
        await asyncio.sleep(0.01)


@pytest.fixture
async def dishwasher(hass: HomeAssistant) -> Dishwasher:
    """Set up an idle dishwasher with the counter at 1."""
    device = Dishwasher(hass)
    await device.notify(COUNTER, 1)
    await device.notify(STATE, 1)
    await device.sensor.async_added_to_hass()
    device.read.return_value = Message(
        resource="/ro/allMandatoryValues",
        action=Action.RESPONSE,
        data=[{"uid": COUNTER, "value": 0}, {"uid": POWER, "value": 7}],
    )
    return device


@pytest.mark.parametrize("end", [(6, 1), (8, 1), (0,), (1,)])
async def test_reads_once_after_the_program(dishwasher: Dishwasher, end: tuple[int]) -> None:
    """One read per program, nothing at the start, other values stay untouched."""
    await dishwasher.notify(STATE, 3)
    dishwasher.read.assert_not_awaited()
    for state in end:
        await dishwasher.notify(STATE, state)
    dishwasher.read.assert_awaited_once()
    assert dishwasher.read.await_args.args[0].resource == "/ro/allMandatoryValues"
    assert dishwasher.sensor.native_value == 0
    dishwasher.sensor.async_write_ha_state.assert_called()
    assert dishwasher.appliance.entities_uid[POWER].value is None


async def test_no_read_without_a_program(dishwasher: Dishwasher) -> None:
    """The appliance repeats its idle state, that is no finished program."""
    for state in (1, 0, 1):
        await dishwasher.notify(STATE, state)
    dishwasher.read.assert_not_awaited()


@pytest.mark.parametrize(
    "error", [TimeoutError(), DisconnectedError(), CodeResponsError(400, "/ro/allMandatoryValues")]
)
async def test_failed_read_keeps_the_value(
    dishwasher: Dishwasher, error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    """A refused or lost read changes nothing."""
    dishwasher.read.side_effect = error
    await dishwasher.notify(STATE, 3)
    await dishwasher.notify(STATE, 6)
    assert dishwasher.sensor.native_value == 1
    assert not [item for item in caplog.records if item.levelname in ("WARNING", "ERROR")]


async def test_no_read_while_disconnected_or_removed(dishwasher: Dishwasher) -> None:
    """Nothing is sent without a connection or after the sensor is gone."""
    dishwasher.appliance.session.connected = False
    await dishwasher.notify(STATE, 3)
    await dishwasher.notify(STATE, 1)
    dishwasher.appliance.session.connected = True
    dishwasher.sensor._call_on_remove_callbacks()
    await dishwasher.notify(STATE, 3)
    await dishwasher.notify(STATE, 1)
    dishwasher.read.assert_not_awaited()
