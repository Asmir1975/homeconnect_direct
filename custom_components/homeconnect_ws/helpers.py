"""Helper functions."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Never

from aiohttp import ClientConnectionError
from homeassistant.const import CONF_DESCRIPTION
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.service import async_extract_config_entry_ids
from homeassistant.helpers.translation import async_get_translations
from homeconnect_websocket.entities import (
    Access,
    EventHandling,
    Execution,
    Option,
    SelectedProgram,
    Setting,
)
from homeconnect_websocket.errors import (
    AccessError,
    CodeResponsError,
    DisconnectedError,
    NotConnectedError,
)
from homeconnect_websocket.helpers import TYPE_MAPPING

from .const import DOMAIN, SOFTWARE_EVENT_PREFIX
from .program_names import FAVORITE_PREFIX, program_labels

if TYPE_CHECKING:
    import re
    from collections.abc import Callable, Coroutine

    from homeassistant.core import HomeAssistant, ServiceCall
    from homeconnect_websocket import HomeAppliance
    from homeconnect_websocket.entities import DeviceDescription, Program
    from homeconnect_websocket.entities import Entity as HcEntity

    from . import HCConfigEntry, HCData
    from .entity import HCEntity

_LOGGER = logging.getLogger(__name__)

HTTP_BAD_REQUEST = 400
_START_RESOURCE = "/ro/activeProgram"
_OPERATION_STATE = "BSH.Common.Status.OperationState"
_STEAM_LEVEL = "Cooking.Oven.Option.SteamAssistLevel"
_STEAM_BOOST = "Cooking.Oven.Option.SteamBoost"
_SELECTED_PROGRAM = "BSH.Common.Root.SelectedProgram"
_BASE_PROGRAM = "BSH.Common.Option.BaseProgram"
# Seen up to 3.3 s from the request to the SelectedProgram update (HBG774KB1).
_SELECTION_TIMEOUT = 10
# Seen on HR776G1B1: a start with these options changes them in a running program too.
_SENT_WITH_START = (
    "Cooking.Oven.Option.SetpointTemperature",
    "BSH.Common.Option.Duration",
    _STEAM_LEVEL,
    _STEAM_BOOST,
)


def create_entities(
    entities_classes: dict[str, type[HCEntity]], runtime_data: HCData
) -> set[HCEntity]:
    """Create entities from entity_descriptions."""
    entities = set()
    for entity_key, entity_class in entities_classes.items():
        if entity_key in runtime_data.available_entity_descriptions:
            for entity_description in runtime_data.available_entity_descriptions[entity_key]:
                if getattr(entity_description, "create_when_reported", False) is True:
                    continue
                _LOGGER.debug("Creating Entity %s", entity_description.key)
                try:
                    entity = entity_class(
                        entity_description=entity_description, runtime_data=runtime_data
                    )
                except Exception:
                    _LOGGER.exception("Failed to create Entity %s", entity_description.key)
                else:
                    entities.add(entity)
    return entities


def merge_dicts(*args: dict[str, list]) -> dict[str, list]:
    """Merge multiple dictionaries of type dict[str, list]."""
    out_dict: dict[str, list] = {}
    for in_dict in args:
        for key, value in in_dict.items():
            if key not in out_dict:
                out_dict[key] = value
            else:
                out_dict[key].extend(value)
    return out_dict


@dataclass
class EntityMatch:
    """Returned by get_entities_from_regex."""

    entity: str
    groups: tuple[str]


def get_entities_from_regex(appliance: HomeAppliance, pattern: re.Pattern) -> list[EntityMatch]:
    """Get all entities matching the pattern."""
    return [
        EntityMatch(entity=entity, groups=match.groups())
        for entity in appliance.entities
        if (match := pattern.match(entity))
    ]


def get_groups_from_regex(appliance: HomeAppliance, pattern: re.Pattern) -> set[tuple[str]]:
    """Get all regex groups matching the pattern."""
    groups = set()
    for entity in appliance.entities:
        if (match := pattern.match(entity)) and match.groups() not in groups:
            groups.add(match.groups())
    return groups


async def get_config_entry_from_call(
    hass: HomeAssistant, service_call: ServiceCall
) -> HCConfigEntry | None:
    """Get the config entry from a service call."""
    config_entry_ids = await async_extract_config_entry_ids(service_call)
    for config_entry_id in config_entry_ids:
        config_entry = hass.config_entries.async_get_entry(config_entry_id)
        if config_entry.domain == DOMAIN:
            return config_entry
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_appliance")


def subsequent_cooking_events(runtime_data: HCData) -> list[HcEntity]:
    """Get the oven's questions for subsequent cooking."""
    return [
        event
        for name, event in runtime_data.appliance.events.items()
        if name.startswith("Cooking.Oven.Event.") and name.endswith(".SubsequentCookingRequest")
    ]


def pending_subsequent_cooking_uid(runtime_data: HCData) -> int | None:
    """Get the uid of the question for subsequent cooking, if the oven asks it."""
    for event in subsequent_cooking_events(runtime_data):
        if event.value == "Present":
            return event.uid
    return None


def acknowledge_events(runtime_data: HCData) -> list[HcEntity]:
    """Get the events the profile marks as answered by an acknowledge, software last."""
    description = runtime_data.coordinator.config_entry.data.get(CONF_DESCRIPTION, {})
    events = []
    software = []
    for event in description.get("event", ()):
        name = event.get("name")
        entity = runtime_data.appliance.events.get(name)
        if event.get("handling") == EventHandling.ACKNOWLEDGE and entity is not None:
            (software if name.startswith(SOFTWARE_EVENT_PREFIX) else events).append(entity)
    # The profile lists these first, a real message must not wait behind them.
    return events + software


def pending_acknowledge_event_uid(runtime_data: HCData) -> int | None:
    """Get the uid of the first event that waits for an acknowledge, if any."""
    for entity in acknowledge_events(runtime_data):
        if entity.value == "Present":
            return entity.uid
    return None


def steam_shot_events(runtime_data: HCData) -> list[HcEntity]:
    """Get the oven's prompts to release the steam boost."""
    return [
        event
        for event in acknowledge_events(runtime_data)
        if event.name.startswith("Cooking.Oven.Event.") and event.name.endswith(".ApplySteamShot")
    ]


def pending_steam_shot_uid(runtime_data: HCData) -> int | None:
    """Get the uid of the steam boost prompt, if the oven waits for it."""
    for event in steam_shot_events(runtime_data):
        if event.value == "Present":
            return event.uid
    return None


# Seen on Bosch washers and dryers: Pause, Resume and Abort only change their access in
# a program, the available flag stays as it was.
_LAUNDRY_TYPES = ("Washer", "Dryer", "WasherDryer")
_IDOS_ACTIVE_OPTIONS = frozenset(
    f"LaundryCare.Washer.Option.{name}"
    for name in ("IDos1Active", "IDos2Active", "IDos1.Active", "IDos2.Active")
)
_ACCESS_ONLY_COMMANDS = (
    "BSH.Common.Command.AbortProgram",
    "BSH.Common.Command.PauseProgram",
    "BSH.Common.Command.ResumeProgram",
)


def start_options_without_idos(
    program: Program, options: dict[int, Any] | None = None
) -> dict[int, Any]:
    """
    Return every writable option for a start, leaving out the i-DOS switches.

    The washer sets i-DOS per program itself. Given options are kept as they are.
    """
    result = dict(options or {})
    result.update(
        {
            option.uid: option.value_shadow
            for option in program.options
            if option.access == Access.READ_WRITE
            and option.uid not in result
            and option.name not in _IDOS_ACTIVE_OPTIONS
        }
    )
    return result


async def start_selected_program(appliance: HomeAppliance, options: dict[int, Any]) -> None:
    """Start the selected program with the given options."""
    program = appliance.selected_program
    if appliance.info.get("type") in ("Washer", "WasherDryer"):
        await program.start(start_options_without_idos(program, options), override_options=True)
    else:
        await program.start(options)


def is_access_only_command(appliance: HomeAppliance, entity_name: str | None) -> bool:
    """Whether the entity is a program command of a laundry appliance, switched by access."""
    return entity_name in _ACCESS_ONLY_COMMANDS and appliance.info.get("type") in _LAUNDRY_TYPES


def entity_is_available(
    entity: HcEntity, available_access: tuple[Access], *, ignore_available: bool = False
) -> bool:
    """Check is HC entity is available."""
    available = True
    if hasattr(entity, "available") and not ignore_available:
        available &= entity.available

    if hasattr(entity, "access"):
        available &= entity.access in available_access
    return available


def is_option(entity: HcEntity | None) -> bool:
    """Whether entity is a program Option or SelectedProgram, regardless of its current access."""
    return isinstance(entity, Option | SelectedProgram)


def is_locked_option(entity: HcEntity | None) -> bool:
    """
    Whether entity is a program Option or SelectedProgram currently locked read-only.

    Home Connect locks some Options, and the program selector itself (e.g. during
    Delayed Start), to read-only while a program runs, rather than making them
    unapplicable; the official app shows these as visible-but-disabled, not hidden.
    Access.NONE ("not applicable at all") is unaffected and stays genuinely unavailable.
    """
    return isinstance(entity, Option | SelectedProgram) and entity.access == Access.READ


_WRITABLE_ACCESS = frozenset({Access.READ_WRITE, Access.WRITE_ONLY})


def writable_in_profile(description: DeviceDescription | dict, name: str | None) -> bool:
    """Whether the appliance profile describes the Setting `name` as writable."""
    for setting in description.get("setting", ()):
        if setting.get("name") == name:
            return str(setting.get("access", "")).lower() in _WRITABLE_ACCESS
    return False


def is_locked_setting(entity: HcEntity | None) -> bool:
    """
    Whether entity is a Setting currently read-only.

    Ovens such as the HS658GXS7 switch PowerState, ChildLock and other Settings to
    Access.READ for 15 to 20 seconds on every operation state change (door opened,
    paused, started, switched off) and back to READWRITE afterwards. Whether that is
    a temporary lock is decided by the caller against the profile, see
    writable_in_profile().
    """
    return isinstance(entity, Setting) and entity.access == Access.READ


def ensure_writable(entity: HcEntity | None) -> None:
    """Raise a clear error instead of attempting a write a read-only entity will reject."""
    if is_locked_option(entity) or is_locked_setting(entity):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="read_only",
        )


# Options left out of a write through SelectedProgram, the oven did not need them.
_WRITE_THROUGH_SKIPPED = frozenset(
    {"BSH.Common.Option.StartInRelative", "Cooking.Oven.Option.FastPreHeat"}
)


def _oven_with_full_option_set(runtime_data: HCData) -> bool:
    """Whether the description marks SelectedProgram of an oven with fullOptionSet."""
    description = runtime_data.coordinator.config_entry.data.get(CONF_DESCRIPTION, {})
    return runtime_data.appliance.info.get("type") == "Oven" and bool(
        description.get("selectedProgram", {}).get("fullOptionSet")
    )


def _whole_number(value: Any) -> Any:
    """Send 160 and not 160.0, the oven answers 400 to the float."""
    return int(value) if isinstance(value, float) and value.is_integer() else value


def full_option_set_select_options(
    runtime_data: HCData, program: Program
) -> dict[int, str | int | float | bool]:
    """
    Writable profile defaults to send when selecting a program on an oven with fullOptionSet.

    The oven answers an empty option list with 526. Other appliances and ovens
    without the flag get no options and keep the empty list.
    """
    if not _oven_with_full_option_set(runtime_data):
        return {}
    description = runtime_data.coordinator.config_entry.data[CONF_DESCRIPTION]
    program_description = next(
        (item for item in description.get("program", []) if item["uid"] == program.uid), None
    )
    if program_description is None:
        return {}
    definitions = {item["uid"]: item for item in description.get("option", [])}
    options: dict[int, str | int | float | bool] = {}
    for member in program_description.get("options", []):
        if member.get("access") != "readwrite" or not member.get("available", True):
            continue
        definition = definitions.get(member["refUID"], {})
        default = member.get("default", definition.get("default"))
        if default is not None:
            convert = TYPE_MAPPING.get(definition.get("protocolType"), lambda value: value)
            options[member["refUID"]] = _whole_number(convert(default))
    return options


def without_unavailable_options(runtime_data: HCData, options: dict[int, Any]) -> dict[int, Any]:
    """Leave out options the oven reports as not writable or not available right now."""
    entities = runtime_data.appliance.entities_uid
    return {
        uid: value
        for uid, value in options.items()
        if (option := entities.get(uid)) is None
        or (option.access == Access.READ_WRITE and option.available)
    }


async def write_through_selected_program(
    runtime_data: HCData, entity: HcEntity, value: float
) -> bool:
    """Change one option of the selected program with a SelectedProgram write."""
    program = runtime_data.appliance.selected_program
    if program is None or not _oven_with_full_option_set(runtime_data):
        return False
    options: dict[int, Any] = {}
    for option in program.options:
        if (
            option.access != Access.READ_WRITE
            or not option.available
            or option.name in _WRITE_THROUGH_SKIPPED
        ):
            continue
        current = value if option.uid == entity.uid else option.value_shadow
        if current is not None:
            options[option.uid] = _whole_number(current)
    if entity.uid not in options:
        return False
    _LOGGER.debug(
        "Writing %s answered 527, selecting %s with %s", entity.name, program.name, options
    )
    await program.select(options, override_options=True)
    return True


def _favorite_over(appliance: HomeAppliance, program: Program) -> Program | None:
    """Return the selected favorite if it is built on this heating mode."""
    current = appliance.selected_program
    base = appliance.entities.get(_BASE_PROGRAM)
    if (
        current is None
        or base is None
        or not current.name.startswith(FAVORITE_PREFIX)
        or base.value_raw != program.uid
    ):
        return None
    return current


async def _program_text(hass: HomeAssistant | None, runtime_data: HCData, name: str) -> str:
    """Return the program name as the program select shows it."""
    mapping = next(
        (
            description.mapping
            for description in runtime_data.available_entity_descriptions.get("program", [])
            if description.key == "select_program"
        ),
        {},
    )
    label = program_labels(runtime_data.appliance, mapping).get(name, name)
    if hass is None:
        return label
    translations = await async_get_translations(hass, hass.config.language, "entity", [DOMAIN])
    return translations.get(f"component.{DOMAIN}.entity.select.select_program.state.{label}", label)


async def _favorite_kept(
    hass: HomeAssistant | None, runtime_data: HCData, favorite: Program, program: Program
) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="favorite_kept",
        translation_placeholders={
            "favorite": await _program_text(hass, runtime_data, favorite.name),
            "program": await _program_text(hass, runtime_data, program.name),
        },
    )


async def select_unless_favorite_stays(
    hass: HomeAssistant | None,
    runtime_data: HCData,
    program: Program,
    send: Callable[[], Coroutine[Any, Any, None]],
) -> None:
    """
    Send a program selection and say so when an oven stays with a favorite.

    Seen on HB774G1B1 and HBG774KB1: a favorite keeps the selection when its own
    heating mode is requested. The oven answers without an error, after standby it
    brings the favorite back.
    """
    appliance = runtime_data.appliance
    entity = appliance.entities.get(_SELECTED_PROGRAM)
    if (
        appliance.info.get("type") != "Oven"
        or entity is None
        or _BASE_PROGRAM not in appliance.entities
    ):
        await send()
        return
    if favorite := _favorite_over(appliance, program):
        # Nothing is sent: options would be applied to the favorite.
        raise await _favorite_kept(hass, runtime_data, favorite, program)

    answered = asyncio.Event()

    def settled() -> bool:
        return (
            appliance.selected_program is program or _favorite_over(appliance, program) is not None
        )

    async def on_update(_: HcEntity) -> None:
        if settled():
            answered.set()

    entity.register_callback(on_update)
    try:
        await send()
        if not settled():
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(_SELECTION_TIMEOUT):
                    await answered.wait()
    finally:
        entity.unregister_callback(on_update)
    if favorite := _favorite_over(appliance, program):
        raise await _favorite_kept(hass, runtime_data, favorite, program)


def start_option_entities(appliance: HomeAppliance, entity: HcEntity) -> list[HcEntity]:
    """Get the entities an option sent with the start has to follow."""
    names = (_OPERATION_STATE, _STEAM_LEVEL, _STEAM_BOOST)
    return [
        appliance.entities[name]
        for name in names
        if name in appliance.entities and appliance.entities[name] is not entity
    ]


def start_option_running(appliance: HomeAppliance) -> bool | None:
    """Tell if a program runs (True), the oven is idle (False) or neither (None)."""
    operation_state = appliance.entities.get(_OPERATION_STATE)
    if operation_state is None or operation_state.value is None:
        return False
    state = str(operation_state.value).lower()
    if state == "run":
        return True
    if state in ("inactive", "ready"):
        return False
    return None


async def write_with_start(runtime_data: HCData, entity: HcEntity, value: Any) -> None:
    """
    Keep an option for the next start, or send the start again while a program runs.

    Seen on HR776G1B1: the oven takes the steam level and the steam boost with the
    program start, also in a running program, and runs either a level or the boost.
    """
    appliance = runtime_data.appliance
    values = {entity.name: value}
    if entity.name == _STEAM_LEVEL and value:
        values[_STEAM_BOOST] = False
    elif entity.name == _STEAM_BOOST and value:
        values[_STEAM_LEVEL] = 0

    if start_option_running(appliance):
        program = appliance.active_program
        members = {option.name: option for option in program.options} if program else {}
        if entity.name not in members:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="read_only")
        options = {}
        for name in _SENT_WITH_START:
            if name in members:
                current = values.get(name, members[name].value_shadow)
                if current is not None:
                    options[members[name].uid] = _whole_number(current)
        await program.start(options, override_options=True)
        return

    for name, kept in values.items():
        option = appliance.entities.get(name)
        if option is not None:
            option._value_shadow = kept  # noqa: SLF001
            await option.update({})


async def start_coffee_favorite_with_fallback(program: Program) -> None:
    """
    Start a program, retrying once without unavailable options after a 400.

    Used for coffee makers and ovens. The first attempt is the unchanged
    default start. Some coffee makers answer 400 when the favorite's options include
    values for currently unavailable options (suspected cause on a Siemens TP713D09).
    A Bosch oven (HNG6764B6) answers 400 when the start carries
    Cooking.Oven.Option.MeatProbeTemperature while no probe is plugged in and the oven
    reports that option as unavailable. Only such a 400 on the start resource is
    retried, once; any other error, timeout or disconnect is not, since the appliance
    might already have started.
    """
    try:
        await program.start()
    except CodeResponsError as exc:
        if exc.code != HTTP_BAD_REQUEST or exc.resource != _START_RESOURCE:
            raise
        writable = {
            option.uid: option.value_shadow
            for option in program.options
            if option.access == Access.READ_WRITE
        }
        reduced = {
            option.uid: option.value_shadow
            for option in program.options
            if option.access == Access.READ_WRITE
            and option.available is not False
            and option.value_shadow is not None
        }
        if reduced == writable:
            raise
        _LOGGER.debug("Start of %s answered 400, retrying with available options", program.name)
        await program.start(reduced, override_options=True)


def error_decorator[T](func: Callable[..., Coroutine[T]]) -> Callable[..., Coroutine[T]]:
    """Catches HomeConnect Errors and raise HomeAssistantError."""

    async def wrap(*args: Any, **kwargs: Any) -> Any:
        try:
            return await func(*args, **kwargs)
        except AccessError:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="access_error",
            ) from None
        except CodeResponsError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="code_respons",
                translation_placeholders={"message": exc.message},
            ) from None
        except NotConnectedError, DisconnectedError, ClientConnectionError:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="not_connected",
            ) from None
        except TimeoutError:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_timeout",
            ) from None

    return wrap


def _invalid(message: str) -> Never:
    """Raise a user-facing validation error without any appliance write."""
    raise ValueError(message)


def _numeric_bound(definition: dict, key: str, name: str) -> float | None:
    """Decode numeric catalog metadata, which HA may persist as strings."""
    raw = definition.get(key)
    if raw is None:
        return None
    if isinstance(raw, bool):
        _invalid(f"Invalid catalog {key} for option: {name}")
    try:
        number = float(raw)
    except TypeError, ValueError:
        _invalid(f"Invalid catalog {key} for option: {name}")
    if not math.isfinite(number):
        _invalid(f"Invalid catalog {key} for option: {name}")
    return number


def _validate_value(
    name: str,
    value: str | float | bool,  # noqa: FBT001 - this is an option value, not a flag
    definition: dict,
    enumeration: dict | None,
    *,
    strict_catalog: bool,
) -> str | int | float | bool:
    """Validate and encode one explicit option value."""
    if enumeration:
        enum = {int(key): label for key, label in enumeration.items()}
        if isinstance(value, str) and value in enum.values():
            value = next(key for key, label in enum.items() if label == value)
        elif type(value) is not int or value not in enum:
            _invalid(f"Invalid enum value for option: {name}")
    else:
        types = {"Boolean": (bool,), "Integer": (int,), "String": (str,), "Float": (int, float)}
        kind = definition.get("protocolType")
        if (strict_catalog or kind in types) and type(value) not in types.get(kind, ()):
            _invalid(f"Invalid {kind or 'untyped'} value for option: {name}")
    if type(value) in (int, float):
        if not math.isfinite(value):
            _invalid(f"Finite number required for option: {name}")
        minimum = _numeric_bound(definition, "min", name)
        maximum = _numeric_bound(definition, "max", name)
        if minimum is not None and value < minimum:
            _invalid(f"Value below minimum for option: {name}")
        if maximum is not None and value > maximum:
            _invalid(f"Value above maximum for option: {name}")
        step = _numeric_bound(definition, "stepSize", name)
        if strict_catalog and step is not None and step <= 0:
            _invalid(f"Invalid catalog stepSize for option: {name}")
        if step is not None and step > 0:
            offset = (value - (minimum or 0)) / step
            if not math.isfinite(offset) or not math.isclose(offset, round(offset), abs_tol=1e-8):
                _invalid(f"Value does not match step for option: {name}")
    return value


def _available_program(appliance: HomeAppliance, program_key: str) -> Program:
    program = appliance.programs.get(program_key)
    if program is None or not program.available:
        _invalid(f"Program is unknown or unavailable: {program_key}")
    return program


def prepare_program_start(
    appliance: HomeAppliance,
    description: DeviceDescription,
    program_key: str,
    requested_options: dict[str, str | int | float | bool],
) -> tuple[Program, dict[int, str | int | float | bool]]:
    """
    Resolve names and validate values; never issue a preliminary write.

    Validate against the target program's description, not another selected
    program's context-dependent access flags. The appliance remains authoritative
    for additional dynamic constraints when receiving the single start request.
    """
    program = _available_program(appliance, program_key)
    if program.execution not in ("startonly", "selectandstart"):
        _invalid(f"Program does not support start: {program_key}")

    return program, encode_program_options(appliance, description, program, requested_options)


def encode_program_options(
    appliance: HomeAppliance,
    description: DeviceDescription,
    program: Program,
    requested_options: dict[str, str | int | float | bool],
    *,
    strict_catalog: bool = False,
) -> dict[int, str | int | float | bool]:
    """
    Encode explicit options using the target program's membership and permissions.

    Keep strict_catalog=False for start_program_with_options so existing start
    behavior is unchanged; select_program_with_options enables strict_catalog to
    require complete option definitions, types, and positive step sizes.
    """
    program_description = next(
        (item for item in (description.get("program") or ()) if item.get("uid") == program.uid),
        None,
    )
    if program_description is None:
        _invalid("Target program description is missing")

    members = {item.get("refUID"): item for item in (program_description.get("options") or ())}
    definitions = {item.get("uid"): item for item in (description.get("option") or ())}
    result = {}
    for name, value in requested_options.items():
        option = appliance.options.get(name)
        member = members.get(option.uid) if option is not None else None
        if member is None:
            _invalid(f"Option does not belong to target program: {name}")
        if strict_catalog and option.uid not in definitions:
            _invalid(f"Option description is missing: {name}")
        definition = {**definitions.get(option.uid, {}), **member}
        access = definition.get("access")
        if strict_catalog:
            access = str(access).lower()
        if not definition.get("available", True) or access not in _WRITABLE_ACCESS:
            _invalid(f"Option is not writable for target program: {name}")

        result[option.uid] = _validate_value(
            name, value, definition, option.enum, strict_catalog=strict_catalog
        )
    return result


def prepare_program_selection(
    runtime_data: HCData, program_key: str, requested_options: dict[str, str | int | float | bool]
) -> tuple[Program, dict[int, str | int | float | bool]]:
    """Resolve an explicit selection against the target program and the live selector."""
    appliance = runtime_data.appliance
    description = runtime_data.coordinator.config_entry.data.get(CONF_DESCRIPTION)
    if not isinstance(description, dict):
        _invalid("Appliance description is missing")
    program = _available_program(appliance, program_key)
    if program.execution not in (Execution.SELECT_ONLY, Execution.SELECT_AND_START):
        _invalid(f"Program does not support selection: {program_key}")

    root = description.get("selectedProgram")
    if not isinstance(root, dict):
        _invalid("Program selector description is missing")
    selector = appliance.entities.get(root.get("name", "BSH.Common.Root.SelectedProgram"))
    if (
        not isinstance(selector, SelectedProgram)
        or selector.available is not True
        or str(selector.access).lower() not in _WRITABLE_ACCESS
    ):
        _invalid("The appliance is not accepting program selections")
    options = encode_program_options(
        appliance, description, program, requested_options, strict_catalog=True
    )
    if _oven_with_full_option_set(runtime_data):
        options = {uid: _whole_number(value) for uid, value in options.items()}
    return program, options
