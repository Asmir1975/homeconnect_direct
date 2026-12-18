"""Laundry progress that the appliance leaves at access none is still shown while running."""

from __future__ import annotations

import asyncio
import dataclasses
from copy import deepcopy
from unittest.mock import MagicMock

import pytest
from custom_components.homeconnect_ws import HCData
from custom_components.homeconnect_ws.entity_descriptions.common import (
    generate_program_progress,
)
from custom_components.homeconnect_ws.sensor import HCSensor
from homeconnect_websocket.testutils import MockAppliance

PROGRESS, REMAINING, OPERATION_STATE = 542, 544, 552
INACTIVE, READY, DELAYED_START, RUN, PAUSE, ACTION_REQUIRED = 0, 1, 2, 3, 4, 5
FINISHED, ERROR, ABORTING = 6, 7, 8

# Options and OperationState as in the WAX32K41AU profile, progress at access none
DESCRIPTION = {
    "activeProgram": {
        "access": "read",
        "available": True,
        "fullOptionSet": False,
        "name": "BSH.Common.Root.ActiveProgram",
        "uid": 256,
    },
    "command": [],
    "event": [],
    "info": {
        "brand": "BOSCH",
        "deviceID": "test",
        "model": "WAX32K41AU",
        "type": "Washer",
        "vib": "WAX32K41AU",
    },
    "option": [
        {
            "access": "read",
            "available": True,
            "contentType": "timeSpan",
            "initValue": "0",
            "min": "60",
            "name": "BSH.Common.Option.EstimatedTotalProgramTime",
            "protocolType": "Integer",
            "refCID": 16,
            "refDID": 130,
            "stepSize": "60",
            "uid": 531,
        },
        {
            "access": "none",
            "available": False,
            "contentType": "percent",
            "initValue": "0",
            "name": "BSH.Common.Option.ProgramProgress",
            "protocolType": "Float",
            "refCID": 17,
            "refDID": 160,
            "stepSize": "1",
            "uid": 542,
        },
        {
            "access": "read",
            "available": True,
            "contentType": "timeSpan",
            "initValue": "0",
            "max": "21600",
            "min": "0",
            "name": "BSH.Common.Option.RemainingProgramTime",
            "protocolType": "Integer",
            "refCID": 16,
            "refDID": 130,
            "stepSize": "60",
            "uid": 544,
        },
    ],
    "program": [],
    "selectedProgram": {
        "access": "readwrite",
        "available": True,
        "fullOptionSet": False,
        "name": "BSH.Common.Root.SelectedProgram",
        "uid": 257,
    },
    "setting": [],
    "status": [
        {
            "access": "read",
            "available": True,
            "contentType": "enumeration",
            "enumeration": {
                "0": "Inactive",
                "1": "Ready",
                "2": "DelayedStart",
                "3": "Run",
                "4": "Pause",
                "5": "ActionRequired",
                "6": "Finished",
                "7": "Error",
                "8": "Aborting",
            },
            "initValue": "0",
            "name": "BSH.Common.Status.OperationState",
            "protocolType": "Integer",
            "refCID": 3,
            "refDID": 128,
            "uid": 552,
        }
    ],
}


def _appliance(appliance_type: str = "Washer") -> MockAppliance:
    description = deepcopy(DESCRIPTION)
    description["info"]["type"] = appliance_type
    return MockAppliance(description, "host", "app", "id", "PSK")


def _progress(appliance: MockAppliance, *, flag: bool | None = None) -> HCSensor:
    """Progress sensor with its callbacks wired up, flag off gives the behavior before."""
    data = HCData(
        appliance=appliance,
        device_info={},
        available_entity_descriptions={},
        coordinator=MagicMock(connected=True),
    )
    description = generate_program_progress(appliance)
    if flag is not None:
        description = dataclasses.replace(description, available_during_program=flag)
    sensor = HCSensor(description, data)
    sensor.async_write_ha_state = MagicMock()
    for entity in sensor._entities:
        entity.register_callback(sensor.callback)
    return sensor


async def _send(appliance: MockAppliance, *data: dict, snapshot: bool = False) -> None:
    """Replay a message as the appliance sent it."""
    await appliance._update_entities(list(data), snapshot=snapshot)
    await asyncio.sleep(0)


async def _start(appliance: MockAppliance) -> None:
    """Program start as in the WAX32K41AU log, 542 stays at access none."""
    await _send(
        appliance,
        {"uid": PROGRESS, "value": 0},
        {"uid": REMAINING, "value": 2940},
        {"uid": OPERATION_STATE, "value": RUN},
    )


LOCKED = {"uid": PROGRESS, "access": "NONE", "available": False}
UNLOCKED = {"uid": PROGRESS, "access": "READ", "available": True}


def _steps(mode: str) -> list[tuple[str, list[dict], bool]]:
    """
    One appliance run per mode: (step, message, snapshot).

    readable: 542 is read during the program (dryers and washers in the logs).
    readable_pause_locked: like readable, but none in pause.
    locked: 542 stays none, values are still sent (WAX32K41AU).
    """
    unlock = [UNLOCKED] if mode != "locked" else []
    lock = [LOCKED] if mode != "locked" else []
    pause_lock = [LOCKED] if mode == "readable_pause_locked" else []
    pause_unlock = [UNLOCKED] if mode == "readable_pause_locked" else []
    access = "NONE" if mode == "locked" else "READ"
    return [
        (
            "ready, old value",
            [{"uid": PROGRESS, "value": 97}, {"uid": OPERATION_STATE, "value": READY}],
            False,
        ),
        ("delayed start", [{"uid": OPERATION_STATE, "value": DELAYED_START}], False),
        (
            "run starts",
            [
                *unlock,
                {"uid": PROGRESS, "value": 0},
                {"uid": REMAINING, "value": 2940},
                {"uid": OPERATION_STATE, "value": RUN},
            ],
            False,
        ),
        ("run, new value", [{"uid": PROGRESS, "value": 5}], False),
        ("pause", [*pause_lock, {"uid": OPERATION_STATE, "value": PAUSE}], False),
        ("resume", [*pause_unlock, {"uid": OPERATION_STATE, "value": RUN}], False),
        ("run after pause", [{"uid": PROGRESS, "value": 9}], False),
        ("action required", [{"uid": OPERATION_STATE, "value": ACTION_REQUIRED}], False),
        ("run after action required", [{"uid": OPERATION_STATE, "value": RUN}], False),
        (
            "reconnect in program",
            [
                {"uid": OPERATION_STATE, "value": RUN},
                {"uid": PROGRESS, "value": 12, "access": access, "available": mode != "locked"},
                {"uid": REMAINING, "value": 2400},
            ],
            True,
        ),
        ("run, last value", [{"uid": PROGRESS, "value": 100}], False),
        ("finished", [{"uid": OPERATION_STATE, "value": FINISHED}], False),
        ("finished, appliance locks", lock, False),
        ("ready", [{"uid": OPERATION_STATE, "value": READY}], False),
        ("next program, no value yet", [{"uid": OPERATION_STATE, "value": RUN}], False),
        ("next program, description only", [{"uid": PROGRESS, "available": True}], False),
        ("next program, first value", [*unlock, {"uid": PROGRESS, "value": 0}], False),
        ("error", [{"uid": OPERATION_STATE, "value": ERROR}], False),
        ("aborting", [{"uid": OPERATION_STATE, "value": ABORTING}], False),
        ("inactive", [{"uid": OPERATION_STATE, "value": INACTIVE}], False),
    ]


# Where the patched sensor differs while the appliance keeps 542 locked:
# only in Run, after a value of this program arrived.
SHOWN_WHEN_LOCKED = {
    "run starts",
    "run, new value",
    "resume",
    "run after pause",
    "run after action required",
    "reconnect in program",
    "run, last value",
    "next program, first value",
}


@pytest.mark.parametrize("appliance_type", ["Washer", "Dryer", "WasherDryer"])
@pytest.mark.parametrize("mode", ["readable", "readable_pause_locked", "locked"])
async def test_same_as_before_unless_locked_while_running(appliance_type: str, mode: str) -> None:
    """Readable progress behaves exactly as before; locked progress only shows while running."""
    appliance = _appliance(appliance_type)
    patched = _progress(appliance)
    before = _progress(appliance, flag=False)
    assert patched.entity_description.available_during_program

    for step, message, snapshot in _steps(mode):
        if message:
            await _send(appliance, *message, snapshot=snapshot)
        assert patched.native_value == before.native_value, step
        if mode == "locked" and step in SHOWN_WHEN_LOCKED:
            assert patched.available, step
            assert not before.available, step
        else:
            assert patched.available == before.available, step


async def test_same_first_value_waits_for_the_next_one() -> None:
    """A run that starts with the old value is shown with the next one."""
    appliance = _appliance()
    sensor = _progress(appliance)
    await _send(appliance, {"uid": PROGRESS, "value": 0})
    await _start(appliance)
    assert not sensor.available

    await _send(appliance, {"uid": PROGRESS, "value": 2})
    assert sensor.available
    assert sensor.native_value == 2


async def test_set_up_after_the_initial_values() -> None:
    """Created mid-program it waits for the next value."""
    appliance = _appliance()
    await _start(appliance)
    sensor = _progress(appliance)
    assert not sensor.available

    await _send(appliance, {"uid": PROGRESS, "value": 2})
    assert sensor.available


@pytest.mark.parametrize("appliance_type", ["Washer", "Dryer", "WasherDryer"])
async def test_laundry_types_use_it(appliance_type: str) -> None:
    """Washers, dryers and washer dryers."""
    appliance = _appliance(appliance_type=appliance_type)
    assert _progress(appliance).entity_description.available_during_program


@pytest.mark.parametrize("appliance_type", ["Dishwasher", "Oven", "CoffeeMaker"])
async def test_other_appliances_keep_the_access_check(appliance_type: str) -> None:
    """Other appliances follow the access as before."""
    appliance = _appliance(appliance_type=appliance_type)
    sensor = _progress(appliance)
    assert not sensor.entity_description.available_during_program
    await _start(appliance)
    await _send(appliance, {"uid": PROGRESS, "value": 2})
    assert not sensor.available
