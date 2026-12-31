"""Button entities."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError
from homeconnect_websocket.entities import Entity, Execution
from homeconnect_websocket.errors import AccessError

from .const import DOMAIN
from .entity import HCEntity
from .helpers import (
    acknowledge_events,
    create_entities,
    error_decorator,
    is_access_only_command,
    pending_acknowledge_event_uid,
    pending_steam_shot_uid,
    pending_subsequent_cooking_uid,
    start_coffee_favorite_with_fallback,
    start_options_without_idos,
    steam_shot_events,
    subsequent_cooking_events,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback
    from homeconnect_websocket.entities import ActiveProgram, Command

    from . import HCConfigEntry, HCData
    from .entity_descriptions.descriptions_definitions import HCButtonEntityDescription

PARALLEL_UPDATES = 0

COFFEE_MAKER_TYPE = "CoffeeMaker"
OVEN_TYPE = "Oven"
WASHER_TYPE = "Washer"
WASHER_DRYER_TYPE = "WasherDryer"
REJECT_EVENT = "BSH.Common.Command.RejectEvent"
ACKNOWLEDGE_EVENT = "BSH.Common.Command.AcknowledgeEvent"
ACCEPT_EVENT_KEY = "button_accept_event"
STEAM_SHOT_KEY = "button_apply_steam_shot"


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    config_entry: HCConfigEntry,
    async_add_entites: AddEntitiesCallback,
) -> None:
    """Set up button platform."""
    entities = create_entities(
        {"button": HCButton, "start_button": HCStartButton}, config_entry.runtime_data
    )
    async_add_entites(entities)


class HCButton(HCEntity, ButtonEntity):
    """Abort Button Entity."""

    _entity: Command
    entity_description: HCButtonEntityDescription
    _needs_event: bool = False
    _answers_question: bool = False
    _applies_steam_shot: bool = False

    def __init__(self, entity_description: HCButtonEntityDescription, runtime_data: HCData) -> None:
        super().__init__(entity_description, runtime_data)
        self._answers_question = (
            entity_description.entity == REJECT_EVENT or entity_description.key == ACCEPT_EVENT_KEY
        )
        self._applies_steam_shot = entity_description.key == STEAM_SHOT_KEY
        self._needs_event = (
            entity_description.entity == ACKNOWLEDGE_EVENT
            and not self._answers_question
            and not self._applies_steam_shot
        )
        if self._needs_event:
            # Follow the events so the button state changes with them.
            self._entities.extend(acknowledge_events(runtime_data))
        elif self._answers_question:
            self._entities.extend(subsequent_cooking_events(runtime_data))
        elif self._applies_steam_shot:
            self._entities.extend(steam_shot_events(runtime_data))

    @property
    def available(self) -> bool:
        available = super().available
        if self._needs_event:
            available &= pending_acknowledge_event_uid(self._runtime_data) is not None
        elif self._answers_question:
            available &= pending_subsequent_cooking_uid(self._runtime_data) is not None
        elif self._applies_steam_shot:
            available &= pending_steam_shot_uid(self._runtime_data) is not None
        return available

    @error_decorator
    async def async_press(self) -> None:
        press_value = self.entity_description.press_value
        if press_value is None:
            if self._answers_question:
                press_value = pending_subsequent_cooking_uid(self._runtime_data)
                error = (
                    "no_pending_decision"
                    if self.entity_description.entity == REJECT_EVENT
                    else "no_pending_question"
                )
            elif self._applies_steam_shot:
                press_value = pending_steam_shot_uid(self._runtime_data)
                error = "no_pending_event"
            else:
                press_value = pending_acknowledge_event_uid(self._runtime_data)
                error = "no_pending_event"
            if press_value is None:
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key=error)
        if is_access_only_command(self._runtime_data.appliance, self.entity_description.entity):
            if self._entity.access not in self.entity_description.available_access:
                raise AccessError
            # The command class refuses a press while available is false.
            await Entity.set_value_raw(self._entity, press_value)
            return
        await self._entity.set_value(press_value)


class HCStartButton(HCEntity, ButtonEntity):
    """Start Button Entity."""

    _entity: ActiveProgram
    entity_description: HCButtonEntityDescription

    @property
    def available(self) -> bool:
        available = super().available
        available &= self._runtime_data.appliance.selected_program is not None
        if self._runtime_data.appliance.selected_program is not None:
            available &= (
                self._runtime_data.appliance.selected_program.execution
                == Execution.SELECT_AND_START
            )
        return available

    @error_decorator
    async def async_press(self) -> None:
        # Seen on HB774G1B1: a click on start right after typing the duration came while
        # the duration was still being written, the oven ran with the old one.
        async with self._runtime_data.write_lock:
            await self._start()

    async def _start(self) -> None:
        program = self._runtime_data.appliance.selected_program
        appliance_type = self._runtime_data.appliance.info.get("type")
        if appliance_type in (COFFEE_MAKER_TYPE, OVEN_TYPE):
            # Siemens coffee makers (favorites, and normal programs on an EQ.9 plus) and
            # a Bosch oven (HNG6764B6) answered 400 when the start carried values for
            # unavailable options (on the oven the meat probe temperature without a
            # probe plugged in). Only these get the single retry, everything else keeps
            # the plain start.
            await start_coffee_favorite_with_fallback(program)
        elif appliance_type in (WASHER_TYPE, WASHER_DRYER_TYPE):
            options = start_options_without_idos(program)
            if appliance_type == WASHER_TYPE:
                # A Siemens washer (WM14VGHCFG) starts but answers 501 when the start
                # carries an option it does not offer right now (Load.Half).
                unavailable = {o.uid for o in program.options if o.available is False}
                options = {uid: v for uid, v in options.items() if uid not in unavailable}
            await program.start(options, override_options=True)
        else:
            await program.start()
