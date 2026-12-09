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
    create_entities,
    error_decorator,
    is_access_only_command,
    pending_acknowledge_event_uid,
    pending_subsequent_cooking_uid,
    start_coffee_favorite_with_fallback,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback
    from homeconnect_websocket.entities import ActiveProgram, Command

    from . import HCConfigEntry
    from .entity_descriptions.descriptions_definitions import HCButtonEntityDescription

PARALLEL_UPDATES = 0

COFFEE_MAKER_TYPE = "CoffeeMaker"
COFFEE_FAVORITE_PREFIX = "BSH.Common.Program.Favorite."
OVEN_TYPE = "Oven"
REJECT_EVENT = "BSH.Common.Command.RejectEvent"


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

    @error_decorator
    async def async_press(self) -> None:
        press_value = self.entity_description.press_value
        if press_value is None:
            if self.entity_description.entity == REJECT_EVENT:
                press_value = pending_subsequent_cooking_uid(self._runtime_data)
                error = "no_pending_decision"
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
        program = self._runtime_data.appliance.selected_program
        appliance_type = self._runtime_data.appliance.info.get("type")
        is_coffee_favorite = appliance_type == COFFEE_MAKER_TYPE and program.name.startswith(
            COFFEE_FAVORITE_PREFIX
        )
        if is_coffee_favorite or appliance_type == OVEN_TYPE:
            # A Siemens coffee maker answered 400 to the start of a favorite, and a
            # Bosch oven (HNG6764B6) to the start of any program, when the payload
            # carried values for unavailable options (on the oven the meat probe
            # temperature without a probe plugged in). Only these get the single
            # retry, everything else keeps the plain start.
            await start_coffee_favorite_with_fallback(program)
        else:
            await program.start()
