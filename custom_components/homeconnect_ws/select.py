"""Select entities."""

from __future__ import annotations

from http import HTTPStatus
from typing import TYPE_CHECKING

from homeassistant.components.select import SelectEntity
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.translation import async_get_translations
from homeconnect_websocket.entities import Access, Execution
from homeconnect_websocket.errors import CodeResponsError
from homeconnect_websocket.message import Action, Message

from .coffee_quantity import selected_quantity_options
from .const import CONF_FILTER_UNSAVED_FAVORITES, DOMAIN
from .entity import HCEntity
from .entity_descriptions.common import POWER_OFF_STATE_NAMES
from .fan import SpeedMapping
from .helpers import (
    create_entities,
    ensure_writable,
    entity_is_available,
    error_decorator,
    full_option_set_select_options,
    select_unless_favorite_stays,
    start_option_entities,
    start_option_running,
    without_unavailable_options,
    write_with_start,
)
from .program_names import (
    favorite_name_settings,
    program_labels,
    selectable_program_labels,
    unsaved_favorite_slot,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback
    from homeconnect_websocket import HomeAppliance
    from homeconnect_websocket.entities import ActiveProgram, Program, SelectedProgram
    from homeconnect_websocket.entities import Entity as HcEntity

    from . import HCConfigEntry, HCData
    from .entity_descriptions.descriptions_definitions import (
        HCFanEntityDescription,
        HCSelectEntityDescription,
    )
PARALLEL_UPDATES = 0

_ACTIVE_PROGRAM_ACCESS = (Access.READ_WRITE, Access.WRITE_ONLY)
_SELECTED_PROGRAM_SUFFIX = ".SelectedProgram"
_OPERATION_STATE_ENTITY = "BSH.Common.Status.OperationState"
_INACTIVE_OPERATION_STATES = frozenset({"inactive", "ready"})
_POWER_STATE_ENTITY = "BSH.Common.Setting.PowerState"
HOOD_LEVEL_OFF = "off"
HOOD_LEVEL_BOOST = "boost"
_VENTING_BOOST_ENTITY = "Cooking.Common.Option.Hood.Boost"
_HOOD_VENTING_PROGRAM = "Cooking.Common.Program.Hood.Venting"
_HOOD_VENTING_LEVEL = "Cooking.Common.Option.Hood.VentingLevel"
_HOOD_INTENSIVE_LEVEL = "Cooking.Common.Option.Hood.IntensiveLevel"
# The stage a hood picks itself when switched on (observed on a Siemens LC91KLT60).
_HOOD_DEFAULT_VENTING_LEVEL = 2
# Rinse hold, auto and max sit at the top of the raw range.
_FIRST_MODE_VALUE = 253


def hood_venting_start_options(appliance: HomeAppliance, program: Program) -> dict[int, int] | None:
    """
    Get the options to start a hood's venting program from the program Select.

    The hood rejects the venting program without a fan stage. A running hood
    keeps its current stage, otherwise it starts at its own default stage.
    """
    if program.name != _HOOD_VENTING_PROGRAM:
        return None
    venting = appliance.entities.get(_HOOD_VENTING_LEVEL)
    stages = sorted(key for key in (venting.enum or {}) if key != 0) if venting else []
    if not stages:
        return None
    operation_state = appliance.entities.get(_OPERATION_STATE_ENTITY)
    running = (
        operation_state is not None
        and operation_state.value is not None
        and str(operation_state.value).lower() not in _INACTIVE_OPERATION_STATES
    )
    if running and venting.value_raw in stages:
        stage = venting.value_raw
    elif _HOOD_DEFAULT_VENTING_LEVEL in stages:
        stage = _HOOD_DEFAULT_VENTING_LEVEL
    else:
        stage = stages[0]
    options = {venting.uid: stage}
    intensive = appliance.entities.get(_HOOD_INTENSIVE_LEVEL)
    if intensive is not None:
        options[intensive.uid] = 0
    return options


def _option_order(item: tuple[int, str]) -> tuple[int, int]:
    """
    Order a device enum: plain values, then the "Ul" levels, then the modes from 253 on.

    The profile keeps the raw values as text, which would list 400 rpm after 1600 rpm.
    """
    key, value = item
    if str(value).startswith("Ul"):
        return (1, key)
    return (2 if key >= _FIRST_MODE_VALUE else 0, key)


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    config_entry: HCConfigEntry,
    async_add_entites: AddEntitiesCallback,
) -> None:
    """Set up select platform."""
    entities = create_entities(
        {
            "select": HCSelect,
            "coffee_quantity": HCCoffeeQuantitySelect,
            "program": HCProgram,
            "hood_level": HCHoodLevelSelect,
        },
        config_entry.runtime_data,
    )
    async_add_entites(entities)


class HCSelect(HCEntity, SelectEntity):
    """Select Entity."""

    entity_description: HCSelectEntityDescription
    _rev_options: dict[str, str]

    def __init__(
        self,
        entity_description: HCSelectEntityDescription,
        runtime_data: HCData,
    ) -> None:
        super().__init__(entity_description, runtime_data)

        self._rev_options = {}
        if entity_description.options:
            self._attr_options = entity_description.options
            # A curated options list is independent of min/max scoping, so
            # the reverse lookup keeps covering the full device enum.
            translatable_items = self._entity.enum.items() if self._entity.enum else []
        elif self._entity.enum:
            entity_min = self._entity.min
            entity_max = self._entity.max
            # Some enum members are reported but rejected on write (e.g. "off" outside
            # the writable range); exclude them here and from the reverse lookup below.
            writable_items = [
                (key, value)
                for key, value in sorted(self._entity.enum.items(), key=_option_order)
                if (entity_min is None or key >= entity_min)
                and (entity_max is None or key <= entity_max)
            ]
            self._attr_options = []
            if self.entity_description.has_state_translation:
                for _, value in writable_items:
                    self._attr_options.append(str(value).lower())
            else:
                for _, value in writable_items:
                    self._attr_options.append(str(value))
            translatable_items = writable_items
        else:
            translatable_items = []

        if self.entity_description.has_state_translation:
            for _, value in translatable_items:
                self._rev_options[str(value).lower()] = value

        if entity_description.sent_with_start:
            self._entities.extend(start_option_entities(runtime_data.appliance, self._entity))

    @property
    def available(self) -> bool:
        if (
            self.entity_description.sent_with_start
            and start_option_running(self._runtime_data.appliance) is None
        ):
            return False
        return super().available

    @property
    def current_option(self) -> str:
        entity_value = self._entity.value
        if self.entity_description.sent_with_start:
            # The value kept for the next start, the oven's own value once it reports one.
            entity_value = (self._entity.enum or {}).get(self._entity.value_shadow)
        if self.entity_description.has_state_translation:
            value = str(entity_value).lower()
            if value in self._attr_options:
                return value
        value = str(entity_value)
        if value in self._attr_options:
            return value
        return None

    @error_decorator
    async def async_select_option(self, option: str) -> None:
        ensure_writable(self._entity)
        if self._rev_options:
            option = self._rev_options[option]
        if self.entity_description.sent_with_start:
            raw = next(key for key, value in self._entity.enum.items() if value == option)
            await write_with_start(self._runtime_data, self._entity, raw)
            return
        await self._entity.set_value(option)


class HCCoffeeQuantitySelect(HCEntity, SelectEntity):
    """CoffeeMaker quantity options follow the selected beverage and profile."""

    entity_description: HCSelectEntityDescription

    def __init__(self, entity_description: HCSelectEntityDescription, runtime_data: HCData) -> None:
        super().__init__(entity_description, runtime_data)
        for name in ("BSH.Common.Root.SelectedProgram", "BSH.Common.Root.ActiveProgram"):
            entity = runtime_data.appliance.entities.get(name)
            if entity is not None:
                self._entities.append(entity)

    @property
    def options(self) -> list[str]:
        return [f"{value} ml" for value in selected_quantity_options(self._runtime_data)]

    @property
    def current_option(self) -> str | None:
        if self._entity.value is None:
            return None
        option = f"{int(self._entity.value)} ml"
        return option if option in self.options else None

    @property
    def available(self) -> bool:
        return super().available and bool(self.options)

    @error_decorator
    async def async_select_option(self, option: str) -> None:
        # A program change can invalidate an option while the HA dropdown is open.
        if option not in self.options:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_coffee_quantity"
            )
        ensure_writable(self._entity)
        try:
            await self._entity.set_value(int(option.removesuffix(" ml")))
        except CodeResponsError as exc:
            if exc.code != 400:
                raise
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="coffee_quantity_rejected"
            ) from None


class HCProgram(HCSelect):
    """Program select Entity."""

    _entity: SelectedProgram
    _active_program_entity: ActiveProgram | None = None

    def __init__(
        self,
        entity_description: HCSelectEntityDescription,
        runtime_data: HCData,
    ) -> None:
        super().__init__(entity_description, runtime_data)
        self._programs = entity_description.mapping
        # Favorite names arrive after setup, observe them so the labels follow.
        self._entities.extend(
            favorite_name_settings(runtime_data.appliance, self._programs, with_functionality=True)
        )
        if entity_description.entity and entity_description.entity.endswith(
            _SELECTED_PROGRAM_SUFFIX
        ):
            active_program_entity = (
                f"{entity_description.entity.removesuffix(_SELECTED_PROGRAM_SUFFIX)}.ActiveProgram"
            )
            self._active_program_entity = runtime_data.appliance.entities.get(active_program_entity)
            if self._active_program_entity:
                self._entities.append(self._active_program_entity)
        # Program.execution/available changes must reach this entity's callback too,
        # or the available property below goes stale until an unrelated update fires.
        for name in self._programs:
            program = runtime_data.appliance.programs.get(name)
            if program is not None and program not in self._entities:
                self._entities.append(program)

    def _labels(self) -> dict[str, str]:
        if self._runtime_data.coordinator.config_entry.options.get(
            CONF_FILTER_UNSAVED_FAVORITES, False
        ):
            return selectable_program_labels(self._runtime_data.appliance, self._programs)
        return program_labels(self._runtime_data.appliance, self._programs)

    @property
    def options(self) -> list[str] | None:
        return list(self._labels().values())

    @property
    def available(self) -> bool:
        if super().available:
            return True
        conn = (
            self._runtime_data.coordinator.connected
            or self._runtime_data.appliance.session.connected
        )
        if not conn or self._active_program_entity is None:
            return False
        return (
            entity_is_available(self._active_program_entity, _ACTIVE_PROGRAM_ACCESS)
            and self._programs_are_start_only()
        )

    def _programs_are_start_only(self) -> bool:
        programs: list[Program | None] = [
            self._runtime_data.appliance.programs.get(program) for program in self._programs
        ]
        return bool(programs) and all(
            program is not None
            and program.available is not False
            and program.execution == Execution.START_ONLY
            for program in programs
        )

    @property
    def current_option(self) -> str | None:
        current_program = self._runtime_data.appliance.selected_program
        if current_program is None and self._active_program_entity is not None:
            current_program = self._runtime_data.appliance.active_program

        if current_program:
            return self._labels().get(current_program.name, current_program.name)
        return None

    @error_decorator
    async def async_select_option(self, option: str) -> None:
        try:
            await self._select_program(option)
        except CodeResponsError as exc:
            if exc.code != HTTPStatus.BAD_REQUEST:
                raise
            # The appliance refuses a program it does not offer right now.
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="program_not_selectable",
                translation_placeholders={"program": await self._program_label(option)},
            ) from None

    async def _program_label(self, option: str) -> str:
        """Return the program name as the select shows it, the option itself if unknown."""
        if self.hass is None:
            return option
        translations = await async_get_translations(
            self.hass, self.hass.config.language, "entity", [DOMAIN]
        )
        key = f"component.{DOMAIN}.entity.select.{self.translation_key}.state.{option}"
        return translations.get(key, option)

    async def _select_program(self, option: str) -> None:
        program_by_label = {label: name for name, label in self._labels().items()}
        selected_program = self._runtime_data.appliance.programs[program_by_label[option]]
        if slot := unsaved_favorite_slot(self._runtime_data.appliance, selected_program.name):
            # The appliance answers 400 to an empty favorite slot; say why instead.
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="favorite_not_saved",
                translation_placeholders={"slot": slot},
            )
        if selected_program.execution in (Execution.SELECT_ONLY, Execution.SELECT_AND_START):
            # START_ONLY below writes ActiveProgram directly and has its own
            # read-only fallback; only this path actually writes SelectedProgram.
            ensure_writable(self._entity)
            # Don't carry option shadows from the previously selected program.
            options = full_option_set_select_options(self._runtime_data, selected_program)

            async def send() -> None:
                try:
                    await selected_program.select(options, override_options=True)
                except CodeResponsError as exc:
                    # 516 with an option the oven reports as unavailable: select without it.
                    retry = without_unavailable_options(self._runtime_data, options)
                    if exc.code != 516 or not retry or retry == options:
                        raise
                    await selected_program.select(retry, override_options=True)

            await select_unless_favorite_stays(
                self.hass, self._runtime_data, selected_program, send
            )
        elif selected_program.execution == Execution.START_ONLY:
            if venting_options := hood_venting_start_options(
                self._runtime_data.appliance, selected_program
            ):
                # Same payload as the fan and hood level entities.
                await selected_program.start(venting_options, override_options=True)
            elif entity_is_available(self._entity, self.entity_description.available_access):
                # SelectedProgram is writable: this payload predates the fallback below
                # and stays unchanged.
                await selected_program.start()
            else:
                # Read-only SelectedProgram fallback: suppress the library's READ_WRITE
                # option shadows (Program._build_options) for this call only.
                await selected_program.start(override_options=True)


class HCHoodLevelSelect(HCEntity, SelectEntity):
    """
    Single always-visible Hood level Select.

    Venting/Intensive are Program Options, not Settings, so this mirrors HCFan's write path
    (program.start over /ro/activeProgram, zeroing the other option, PowerState-off for
    "Off") instead of the generic HCSelect write, which would use the wrong resource.
    Options are the device's own enum names in lower case; "off" is our addition, the
    appliance has no selectable off stage.
    """

    entity_description: HCFanEntityDescription
    _speed_entities: dict[str, HcEntity]
    _speed_mapping: list[SpeedMapping]
    _venting_boost_entity: HcEntity | None = None

    def __init__(
        self,
        entity_description: HCFanEntityDescription,
        runtime_data: HCData,
    ) -> None:
        super().__init__(entity_description, runtime_data)
        self._speed_entities = {}
        self._speed_mapping = []
        speed = 0
        for entity_name in entity_description.entities:
            entity = self._runtime_data.appliance.entities[entity_name]
            self._speed_entities[entity_name] = entity
            for option in entity.enum:
                if option != 0:
                    speed += 1
                    self._speed_mapping.append(SpeedMapping(entity_name, option, speed))
        self._attr_options = [
            HOOD_LEVEL_OFF,
            *(
                self._speed_entities[m.entity_name].enum[m.entity_value].lower()
                for m in self._speed_mapping
            ),
        ]
        operation_state = self._runtime_data.appliance.entities.get(_OPERATION_STATE_ENTITY)
        if operation_state is not None and operation_state not in self._entities:
            self._entities.append(operation_state)

        # Boost zeroes both speed options; without this, current_option would show
        # HOOD_LEVEL_OFF while the hood runs Boost.
        self._venting_boost_entity = self._runtime_data.appliance.options.get(_VENTING_BOOST_ENTITY)
        if self._venting_boost_entity is not None:
            self._attr_options.append(HOOD_LEVEL_BOOST)
            if self._venting_boost_entity not in self._entities:
                self._entities.append(self._venting_boost_entity)

    @property
    def current_option(self) -> str:
        operation_state = self._runtime_data.appliance.entities.get(_OPERATION_STATE_ENTITY)
        if (
            operation_state is not None
            and str(operation_state.value or "").lower() in _INACTIVE_OPERATION_STATES
        ):
            return HOOD_LEVEL_OFF
        for speed in self._speed_mapping:
            entity = self._speed_entities[speed.entity_name]
            if entity.value_raw == speed.entity_value:
                return entity.enum[speed.entity_value].lower()
        if self._venting_boost_entity is not None and self._venting_boost_entity.value_raw:
            return HOOD_LEVEL_BOOST
        return HOOD_LEVEL_OFF

    @error_decorator
    async def async_select_option(self, option: str) -> None:
        if option == HOOD_LEVEL_OFF:
            await self._async_turn_off()
            return
        if option == HOOD_LEVEL_BOOST:
            await self._async_start_boost()
            return

        new_speed_entity: str | None = None
        new_speed_value: int | None = None
        for speed in self._speed_mapping:
            entity = self._speed_entities[speed.entity_name]
            if entity.enum[speed.entity_value].lower() == option:
                new_speed_entity = speed.entity_name
                new_speed_value = speed.entity_value
                break

        program = self._runtime_data.appliance.programs[self.entity_description.default_program]
        options = {
            entity.uid: (new_speed_value if entity.name == new_speed_entity else 0)
            for entity in self._speed_entities.values()
        }
        await program.start(options, override_options=True)

    async def _async_turn_off(self) -> None:
        power_state = self._runtime_data.appliance.entities.get(_POWER_STATE_ENTITY)
        off_value = None
        if power_state is not None:
            if power_state.min is not None and power_state.max is not None:
                settable = {
                    value
                    for key, value in (power_state.enum or {}).items()
                    if power_state.min <= key <= power_state.max
                }
            else:
                settable = set((power_state.enum or {}).values())
            off_value = next((name for name in POWER_OFF_STATE_NAMES if name in settable), None)

        if off_value is not None:
            await power_state.set_value(off_value)
            return

        data = [{"uid": entity.uid, "value": 0} for entity in self._speed_entities.values()]
        message = Message(
            resource="/ro/values",
            action=Action.POST,
            data=data,
        )
        await self._runtime_data.appliance.session.send_sync(message)

    async def _async_start_boost(self) -> None:
        # Mirrors HCFan._start_boost: zero every speed option, same entities as
        # a normal level write, and set Boost.
        program = self._runtime_data.appliance.programs[self.entity_description.default_program]
        options: dict[int, str | int | bool] = {
            entity.uid: 0 for entity in self._speed_entities.values()
        }
        options[self._venting_boost_entity.uid] = True
        await program.start(options, override_options=True)
