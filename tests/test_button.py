"""Tests for button entity."""

from __future__ import annotations

from copy import deepcopy
from typing import TYPE_CHECKING
from unittest.mock import Mock, call, patch

import pytest
from custom_components.homeconnect_ws import coordinator
from custom_components.homeconnect_ws.const import DOMAIN
from custom_components.homeconnect_ws.entity_descriptions.common import generate_start_button
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN
from homeassistant.components.button import SERVICE_PRESS
from homeassistant.const import ATTR_ENTITY_ID, ATTR_FRIENDLY_NAME, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeconnect_websocket.errors import CodeResponsError
from homeconnect_websocket.message import Action, Message
from homeconnect_websocket.testutils import MockAppliance

from . import setup_config_entry
from .const import DEVICE_DESCRIPTION, MOCK_CONFIG_DATA

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


async def test_setup(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,  # noqa: ARG001
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test setting up entity."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)

    state = hass.states.get("button.fake_brand_homeappliance_activeprogram")
    assert state
    assert state.name == "Fake_brand HomeAppliance ActiveProgram"
    assert state.attributes[ATTR_FRIENDLY_NAME] == "Fake_brand HomeAppliance ActiveProgram"

    state = hass.states.get("button.fake_brand_homeappliance_abortprogram")
    assert state
    assert state.name == "Fake_brand HomeAppliance AbortProgram"
    assert state.attributes[ATTR_FRIENDLY_NAME] == "Fake_brand HomeAppliance AbortProgram"


async def test_start(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test pressing start button."""
    entity_id = "button.fake_brand_homeappliance_activeprogram"
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.SelectedProgram"].update({"value": 500})
    await hass.async_block_till_done()

    await hass.services.async_call(
        domain=BUTTON_DOMAIN,
        service=SERVICE_PRESS,
        service_data={ATTR_ENTITY_ID: entity_id},
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/activeProgram",
            action=Action.POST,
            data={
                "program": 500,
                "options": [{"uid": 401, "value": None}, {"uid": 402, "value": None}],
            },
        )
    )


async def test_abort(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test pressing abort button."""
    entity_id = "button.fake_brand_homeappliance_abortprogram"
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)

    await hass.services.async_call(
        domain=BUTTON_DOMAIN,
        service=SERVICE_PRESS,
        service_data={ATTR_ENTITY_ID: entity_id},
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data={"uid": 300, "value": True},
        )
    )


async def test_abort_rejected_by_appliance_becomes_homeassistant_error(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test pressing abort when the appliance rejects it does not raise a raw traceback."""
    entity_id = "button.fake_brand_homeappliance_abortprogram"
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    mock_appliance.session.send_sync.side_effect = CodeResponsError(400, "/ro/values")

    with pytest.raises(HomeAssistantError) as exc_info:
        await hass.services.async_call(
            domain=BUTTON_DOMAIN,
            service=SERVICE_PRESS,
            service_data={ATTR_ENTITY_ID: entity_id},
            blocking=True,
        )

    assert exc_info.value.translation_key == "code_respons"


ACTIVE_PROGRAM = "BSH.Common.Root.ActiveProgram"
SELECTED_PROGRAM = "BSH.Common.Root.SelectedProgram"


@pytest.fixture
def pending_program_appliance(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> MockAppliance:
    """Build a profile with execution unavailable until the handshake."""
    description = deepcopy(DEVICE_DESCRIPTION)
    description["activeProgram"]["name"] = ACTIVE_PROGRAM
    description["selectedProgram"]["name"] = SELECTED_PROGRAM
    for program in description["program"]:
        program["execution"] = getattr(request, "param", "none")
    appliance = MockAppliance(description, "host", "mock_app", "mock_app_id", "PSK_KEY")
    appliance.session.connected = True
    monkeypatch.setattr(coordinator, "HomeAppliance", Mock(return_value=appliance))
    monkeypatch.setattr(coordinator.HomeConnectCoordinator, "connected", True)
    return appliance


def test_create_start_button_before_execution_is_known(
    pending_program_appliance: MockAppliance,
) -> None:
    """A NONE profile must not permanently lose its start button at setup."""
    description = generate_start_button(pending_program_appliance)
    assert description is not None
    assert description.key == "button_start_program"
    assert description.entity == ACTIVE_PROGRAM


async def test_execution_update_refreshes_start_button(
    hass: HomeAssistant,
    pending_program_appliance: MockAppliance,
) -> None:
    """Refresh HA state when only the selected program execution changes."""
    appliance = pending_program_appliance
    await appliance.entities[SELECTED_PROGRAM].update({"value": 500})
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{appliance.info['deviceID']}-button_start_program"
    )
    assert entity_id is not None
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    await appliance.programs["Test.Program.Program1"].update({"execution": "SELECTANDSTART"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNKNOWN


@pytest.mark.parametrize("pending_program_appliance", ["none", "selectandstart"], indirect=True)
@pytest.mark.parametrize("blocked_execution", ["none", "startonly", "selectonly"])
async def test_execution_changes_preserve_start_restrictions(
    hass: HomeAssistant,
    pending_program_appliance: MockAppliance,
    blocked_execution: str,
) -> None:
    """Execution updates must not bypass access or start unsupported modes."""
    appliance = pending_program_appliance
    program = appliance.programs["Test.Program.Program1"]
    await appliance.entities[SELECTED_PROGRAM].update({"value": 500})
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    entity_id = er.async_get(hass).async_get_entity_id(
        "button", DOMAIN, f"{appliance.info['deviceID']}-button_start_program"
    )
    assert entity_id is not None
    await program.update({"execution": "selectandstart"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNKNOWN
    await program.update({"execution": blocked_execution})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    await program.update({"execution": "selectandstart"})
    await appliance.entities[ACTIVE_PROGRAM].update({"access": "read"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    await appliance.entities[ACTIVE_PROGRAM].update({"access": "readwrite"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNKNOWN
    assert all(
        request.args[0].action == Action.GET
        for request in appliance.session.send_sync.await_args_list
    )


async def test_selected_program_changes_after_initial_none(
    hass: HomeAssistant,
    pending_program_appliance: MockAppliance,
) -> None:
    """Follow the newly selected program and preserve connection checks."""
    appliance = pending_program_appliance
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    entity_id = er.async_get(hass).async_get_entity_id(
        "button", DOMAIN, f"{appliance.info['deviceID']}-button_start_program"
    )
    assert entity_id is not None
    await appliance.programs["Test.Program.Program1"].update({"execution": "selectandstart"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    await appliance.entities[SELECTED_PROGRAM].update({"value": 500})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNKNOWN
    await appliance.entities[SELECTED_PROGRAM].update({"value": 501})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    await appliance.programs["Test.Program.Program2"].update({"execution": "selectandstart"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNKNOWN
    entry.runtime_data.coordinator.connected = False
    appliance.session.connected = False
    entry.runtime_data.coordinator.async_set_updated_data(None)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    appliance.session.connected = True
    await appliance.programs["Test.Program.Program2"].update({"execution": "selectandstart"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNKNOWN
    await appliance.entities[SELECTED_PROGRAM].update({"value": 0})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    assert all(
        request.args[0].action == Action.GET
        for request in appliance.session.send_sync.await_args_list
    )


async def test_execution_callbacks_survive_reload(
    hass: HomeAssistant,
    pending_program_appliance: MockAppliance,
) -> None:
    """Keep the same entity and working callbacks after unloading and reloading."""
    appliance = pending_program_appliance
    await appliance.entities[SELECTED_PROGRAM].update({"value": 500})
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    registry = er.async_get(hass)
    unique_id = f"{appliance.info['deviceID']}-button_start_program"
    entity_id = registry.async_get_entity_id("button", DOMAIN, unique_id)
    assert entity_id is not None
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    await appliance.programs["Test.Program.Program1"].update({"execution": "selectandstart"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert registry.async_get_entity_id("button", DOMAIN, unique_id) == entity_id
    assert hass.states.get(entity_id).state == STATE_UNKNOWN
    await appliance.programs["Test.Program.Program1"].update({"execution": "none"})
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    assert all(
        request.args[0].action == Action.GET
        for request in appliance.session.send_sync.await_args_list
    )


@pytest.mark.parametrize("missing_root", [ACTIVE_PROGRAM, SELECTED_PROGRAM])
def test_none_profile_requires_program_roots(
    pending_program_appliance: MockAppliance,
    missing_root: str,
) -> None:
    """Do not add a new NONE button whose backing program root is missing."""
    del pending_program_appliance.entities[missing_root]
    assert generate_start_button(pending_program_appliance) is None


@pytest.mark.parametrize("pending_program_appliance", ["startonly", "selectonly"], indirect=True)
def test_no_button_for_unsupported_execution(
    pending_program_appliance: MockAppliance,
) -> None:
    """Keep START_ONLY and SELECT_ONLY profiles outside the new creation path."""
    assert generate_start_button(pending_program_appliance) is None


def test_no_button_without_programs(pending_program_appliance: MockAppliance) -> None:
    """An appliance with no programs still has no start button."""
    pending_program_appliance.programs.clear()
    assert generate_start_button(pending_program_appliance) is None


@pytest.mark.parametrize("pending_program_appliance", ["none", "selectandstart"], indirect=True)
async def test_read_only_hob_start_stays_disabled(
    hass: HomeAssistant,
    pending_program_appliance: MockAppliance,
) -> None:
    """The new NONE creation path must preserve the read-only hob exception."""
    appliance = pending_program_appliance
    appliance.info["type"] = "Hob"
    await appliance.entities[ACTIVE_PROGRAM].update({"access": "read"})
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "button", DOMAIN, f"{appliance.info['deviceID']}-button_start_program"
    )
    assert entity_id is not None
    assert registry.async_get(entity_id).disabled_by is er.RegistryEntryDisabler.INTEGRATION


FAVORITE = "BSH.Common.Program.Favorite.001"
NORMAL = "BSH.Common.Program.Coffee.CaffeLatte"


async def _press_start(
    hass: HomeAssistant,
    entity_id: str,
    mock_appliance: MockAppliance,
    *,
    appliance_type: str = "CoffeeMaker",
    program_name: str = FAVORITE,
) -> None:
    # Type and name are set only for the press: the type also steers which entities get
    # created, and the name must not disturb the entity setup.
    program = mock_appliance.selected_program
    assert program is not None
    with (
        patch.dict(mock_appliance.info, {"type": appliance_type}),
        patch.object(program, "_name", program_name),
    ):
        await hass.services.async_call(
            domain=BUTTON_DOMAIN,
            service=SERVICE_PRESS,
            service_data={ATTR_ENTITY_ID: entity_id},
            blocking=True,
        )


def _start_message(options: list[dict], program: int = 500) -> Message:
    return Message(
        resource="/ro/activeProgram",
        action=Action.POST,
        data={"program": program, "options": options},
    )


async def _setup_program(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    *,
    unavailable: bool = True,
) -> str:
    entity_id = "button.fake_brand_homeappliance_activeprogram"
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Option1"].update({"value": 5})
    await mock_appliance.entities["Test.Option2"].update({"value": 7, "available": not unavailable})
    await mock_appliance.entities["Test.SelectedProgram"].update({"value": 500})
    await hass.async_block_till_done()
    return entity_id


@pytest.mark.parametrize(
    ("appliance_type", "sent"),
    [
        ("Washer", [{"uid": 401, "value": 5}]),
        ("Dishwasher", [{"uid": 401, "value": 5}, {"uid": 402, "value": 7}]),
    ],
)
async def test_washer_start_leaves_out_unavailable_options(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
    appliance_type: str,
    sent: list[dict],
) -> None:
    """Only a washer start leaves out options that are unavailable right now."""
    entity_id = await _setup_program(hass, mock_appliance)

    await _press_start(hass, entity_id, mock_appliance, appliance_type=appliance_type)

    mock_appliance.session.send_sync.assert_awaited_once_with(_start_message(sent))


@pytest.mark.parametrize("code", [400, 501])
async def test_washer_start_error_is_raised_without_a_retry(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
    code: int,
) -> None:
    """The washer may already run after an error, so the start is sent only once."""
    entity_id = await _setup_program(hass, mock_appliance)
    mock_appliance.session.send_sync.side_effect = CodeResponsError(code, "/ro/activeProgram")

    with pytest.raises(HomeAssistantError):
        await _press_start(hass, entity_id, mock_appliance, appliance_type="Washer")

    assert mock_appliance.session.send_sync.await_count == 1


async def test_favorite_start_unchanged_when_it_works(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """A favorite start that succeeds sends the unchanged payload once."""
    entity_id = await _setup_program(hass, mock_appliance)

    await _press_start(hass, entity_id, mock_appliance)

    mock_appliance.session.send_sync.assert_awaited_once_with(
        _start_message([{"uid": 401, "value": 5}, {"uid": 402, "value": 7}])
    )


async def test_favorite_start_retries_once_without_unavailable_options(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """A 400 on the start resource is retried once without unavailable options."""
    entity_id = await _setup_program(hass, mock_appliance)
    mock_appliance.session.send_sync.side_effect = [
        CodeResponsError(400, "/ro/activeProgram"),
        None,
    ]

    await _press_start(hass, entity_id, mock_appliance)

    assert mock_appliance.session.send_sync.await_args_list == [
        call(_start_message([{"uid": 401, "value": 5}, {"uid": 402, "value": 7}])),
        call(_start_message([{"uid": 401, "value": 5}])),
    ]


async def test_favorite_start_second_400_is_raised_after_two_requests(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """A second 400 stays a visible failure, no third request is sent."""
    entity_id = await _setup_program(hass, mock_appliance)
    mock_appliance.session.send_sync.side_effect = CodeResponsError(400, "/ro/activeProgram")

    with pytest.raises(HomeAssistantError):
        await _press_start(hass, entity_id, mock_appliance)

    assert mock_appliance.session.send_sync.await_count == 2


async def test_favorite_start_no_retry_when_nothing_to_drop(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """With every option available and set, a 400 is raised without a retry."""
    entity_id = await _setup_program(hass, mock_appliance, unavailable=False)
    mock_appliance.session.send_sync.side_effect = CodeResponsError(400, "/ro/activeProgram")

    with pytest.raises(HomeAssistantError):
        await _press_start(hass, entity_id, mock_appliance)

    assert mock_appliance.session.send_sync.await_count == 1


async def test_favorite_start_keeps_option_with_unknown_availability(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """An option whose availability is unknown (None) is not treated as unavailable."""
    entity_id = await _setup_program(hass, mock_appliance)
    await mock_appliance.entities["Test.Option1"].update({"available": False})
    mock_appliance.entities["Test.Option2"]._available = None
    mock_appliance.session.send_sync.side_effect = [
        CodeResponsError(400, "/ro/activeProgram"),
        None,
    ]

    await _press_start(hass, entity_id, mock_appliance)

    assert mock_appliance.session.send_sync.await_args_list == [
        call(_start_message([{"uid": 401, "value": 5}, {"uid": 402, "value": 7}])),
        call(_start_message([{"uid": 402, "value": 7}])),
    ]


async def test_normal_coffee_program_retries_once_without_unavailable_options(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """A normal coffee program gets the same single retry as a favorite."""
    entity_id = await _setup_program(hass, mock_appliance)
    mock_appliance.session.send_sync.side_effect = [
        CodeResponsError(400, "/ro/activeProgram"),
        None,
    ]

    await _press_start(hass, entity_id, mock_appliance, program_name=NORMAL)

    assert mock_appliance.session.send_sync.await_args_list == [
        call(_start_message([{"uid": 401, "value": 5}, {"uid": 402, "value": 7}])),
        call(_start_message([{"uid": 401, "value": 5}])),
    ]


async def test_other_appliance_type_400_is_not_retried(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Outside coffee makers a 400 stays a plain failure, even for a favorite."""
    entity_id = await _setup_program(hass, mock_appliance)
    mock_appliance.session.send_sync.side_effect = CodeResponsError(400, "/ro/activeProgram")

    with pytest.raises(HomeAssistantError):
        await _press_start(hass, entity_id, mock_appliance, appliance_type="HomeAppliance")

    assert mock_appliance.session.send_sync.await_count == 1


async def test_oven_program_start_retries_once_without_unavailable_options(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """On an oven any program start is retried once without unavailable options."""
    entity_id = await _setup_program(hass, mock_appliance)
    mock_appliance.session.send_sync.side_effect = [
        CodeResponsError(400, "/ro/activeProgram"),
        None,
    ]

    await _press_start(hass, entity_id, mock_appliance, appliance_type="Oven", program_name=NORMAL)

    assert mock_appliance.session.send_sync.await_args_list == [
        call(_start_message([{"uid": 401, "value": 5}, {"uid": 402, "value": 7}])),
        call(_start_message([{"uid": 401, "value": 5}])),
    ]


async def test_oven_program_start_no_retry_when_nothing_to_drop(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """On an oven with every option available, a 400 is raised without a retry."""
    entity_id = await _setup_program(hass, mock_appliance, unavailable=False)
    mock_appliance.session.send_sync.side_effect = CodeResponsError(400, "/ro/activeProgram")

    with pytest.raises(HomeAssistantError):
        await _press_start(
            hass, entity_id, mock_appliance, appliance_type="Oven", program_name=NORMAL
        )

    assert mock_appliance.session.send_sync.await_count == 1


@pytest.mark.parametrize(
    "error",
    [
        CodeResponsError(404, "/ro/activeProgram"),
        CodeResponsError(400, "/ro/selectedProgram"),
        TimeoutError(),
    ],
    ids=["other_code", "other_resource", "timeout"],
)
async def test_favorite_start_only_retries_a_400_on_the_start_resource(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
    error: Exception,
) -> None:
    """Other codes, other resources and timeouts are never retried."""
    entity_id = await _setup_program(hass, mock_appliance)
    mock_appliance.session.send_sync.side_effect = error

    with pytest.raises(HomeAssistantError):
        await _press_start(hass, entity_id, mock_appliance)

    assert mock_appliance.session.send_sync.await_count == 1


@pytest.mark.parametrize("appliance_type", ["Washer", "WasherDryer"])
@pytest.mark.parametrize("idos", ["IDos1Active", "IDos2Active", "IDos1.Active", "IDos2.Active"])
async def test_laundry_start_leaves_out_idos(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
    appliance_type: str,
    idos: str,
) -> None:
    """A washer sets i-DOS per program itself, so the start does not carry it."""
    entity_id = await _setup_program(hass, mock_appliance, unavailable=False)

    with patch.object(
        mock_appliance.entities["Test.Option2"], "_name", f"LaundryCare.Washer.Option.{idos}"
    ):
        await _press_start(hass, entity_id, mock_appliance, appliance_type=appliance_type)

    mock_appliance.session.send_sync.assert_awaited_once_with(
        _start_message([{"uid": 401, "value": 5}])
    )
