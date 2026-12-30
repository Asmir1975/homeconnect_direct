"""Light entities."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from homeassistant.components.light import (
    ColorMode,
    LightEntity,
)
from homeassistant.components.light.const import DEFAULT_MAX_KELVIN, DEFAULT_MIN_KELVIN
from homeassistant.util.color import (
    brightness_to_value,
    color_rgb_to_hex,
    match_max_scale,
    rgb_hex_to_rgb_list,
    value_to_brightness,
)
from homeassistant.util.scaling import scale_ranged_value_to_int_range
from homeconnect_websocket.message import Action
from homeconnect_websocket.message import Message as HC_Message

from .entity import HCEntity
from .helpers import create_entities, entity_is_available, error_decorator

try:
    from homeassistant.components.light import LightServiceArgument
except ImportError:  # Home Assistant before the enum, e.g. the minimum 2026.4.4
    from homeassistant.components.light import (
        ATTR_BRIGHTNESS,
        ATTR_COLOR_TEMP_KELVIN,
        ATTR_RGB_COLOR,
    )
else:
    ATTR_BRIGHTNESS = LightServiceArgument.BRIGHTNESS
    ATTR_COLOR_TEMP_KELVIN = LightServiceArgument.COLOR_TEMP_KELVIN
    ATTR_RGB_COLOR = LightServiceArgument.RGB_COLOR

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback
    from homeconnect_websocket.entities import Entity as HcEntity

    from . import HCConfigEntry, HCData
    from .entity_descriptions.descriptions_definitions import HCLightEntityDescription

PARALLEL_UPDATES = 0

# LC91KLT60 released its brightness Setting about 0.2 s after the switch-on response.
_BRIGHTNESS_WAIT_STEPS = 20
_BRIGHTNESS_WAIT_INTERVAL = 0.1


async def async_setup_entry(
    hass: HomeAssistant,  # noqa: ARG001
    config_entry: HCConfigEntry,
    async_add_entites: AddEntitiesCallback,
) -> None:
    """Set up light platform."""
    entities = create_entities({"light": HCLight}, config_entry.runtime_data)
    async_add_entites(entities)


class HCLight(HCEntity, LightEntity):
    """Light Entity."""

    entity_description: HCLightEntityDescription
    _brightness_entity: HcEntity | None = None
    _color_temperature_entity: HcEntity | None = None
    _color_entity: HcEntity | None = None
    _color_mode_entity: HcEntity | None = None
    _color_temp_inverted: bool = False

    def __init__(
        self,
        entity_description: HCLightEntityDescription,
        runtime_data: HCData,
    ) -> None:
        super().__init__(entity_description, runtime_data)
        if entity_description.brightness_entity is not None:
            self._brightness_entity = self._runtime_data.appliance.entities[
                entity_description.brightness_entity
            ]
            self._entities.append(self._brightness_entity)

        if entity_description.color_temperature_entity is not None:
            self._color_temperature_entity = self._runtime_data.appliance.entities[
                entity_description.color_temperature_entity
            ]
            self._entities.append(self._color_temperature_entity)
            self._color_temp_inverted = (
                "Cooking.Hood.Setting.ColorTemperature" in self._runtime_data.appliance.entities
            )

        if entity_description.color_entity is not None:
            self._color_entity = self._runtime_data.appliance.entities[
                entity_description.color_entity
            ]
            self._entities.append(self._color_entity)

        if entity_description.color_mode_entity is not None:
            self._color_mode_entity = self._runtime_data.appliance.entities[
                entity_description.color_mode_entity
            ]
            self._entities.append(self._color_mode_entity)

        if self._color_entity:
            self._attr_supported_color_modes = {ColorMode.RGB}
            self._attr_color_mode = ColorMode.RGB
        elif self._color_temperature_entity and self._brightness_entity:
            self._attr_supported_color_modes = {ColorMode.COLOR_TEMP}
            self._attr_color_mode = ColorMode.COLOR_TEMP
            self._attr_max_color_temp_kelvin = DEFAULT_MAX_KELVIN
            self._attr_min_color_temp_kelvin = DEFAULT_MIN_KELVIN
        elif self._brightness_entity:
            self._attr_supported_color_modes = {ColorMode.BRIGHTNESS}
            self._attr_color_mode = ColorMode.BRIGHTNESS
        else:
            self._attr_supported_color_modes = {ColorMode.ONOFF}
            self._attr_color_mode = ColorMode.ONOFF

    @property
    def _color_temp_usable(self) -> bool:
        """
        Whether the Appliance currently offers the color temperature Setting.

        Some Appliances ship the Setting in their description but mark it
        unavailable, so offering ColorTemp would advertise a feature the
        Appliance rejects. Evaluated per state write rather than at setup,
        because entity descriptions are built once per config entry.
        """
        if self._color_temperature_entity is None:
            return False
        return entity_is_available(
            self._color_temperature_entity, self.entity_description.available_access
        )

    @property
    def _rgb_usable(self) -> bool:
        """
        Whether the Appliance currently offers the color Setting.

        Ambient lights report their color Setting as unavailable while the
        light is off, so writing a color then would hit a Setting the
        Appliance rejects with WriteRequest NotAvailable.
        """
        if self._color_entity is None:
            return False
        return entity_is_available(self._color_entity, self.entity_description.available_access)

    @property
    def _rgb_locked(self) -> bool:
        """
        Whether a dimmable RGB light can not take a color right now.

        Ambient lights lock their color Setting while a preset is active and
        while the light is off, so offering RGB would advertise a feature the
        Appliance rejects.
        """
        return (
            self._attr_color_mode == ColorMode.RGB
            and self._brightness_entity is not None
            and not self._rgb_usable
        )

    @property
    def supported_color_modes(self) -> set[ColorMode] | None:
        if self._attr_supported_color_modes == {ColorMode.COLOR_TEMP} and (
            not self._color_temp_usable
        ):
            return {ColorMode.BRIGHTNESS}
        if self._rgb_locked:
            return {ColorMode.BRIGHTNESS}
        return self._attr_supported_color_modes

    @property
    def color_mode(self) -> ColorMode | None:
        if self._attr_color_mode == ColorMode.COLOR_TEMP and not self._color_temp_usable:
            return ColorMode.BRIGHTNESS
        if self._rgb_locked:
            return ColorMode.BRIGHTNESS
        return self._attr_color_mode

    @property
    def is_on(self) -> bool | None:
        return bool(self._entity.value)

    @property
    def brightness(self) -> int | None:
        if (
            self._rgb_usable
            and self._color_entity is not None
            and self._color_entity.value is not None
        ):
            rgb = rgb_hex_to_rgb_list(self._color_entity.value.strip("#"))
            return max(rgb)
        if self._brightness_entity is not None and self._brightness_entity.value is not None:
            return value_to_brightness((1, 100), self._brightness_entity.value)
        return None

    @property
    def color_temp_kelvin(self) -> int | None:
        if (
            self._color_temperature_entity is not None
            and self._color_temperature_entity.value is not None
        ):
            if self._color_temp_inverted:
                return scale_ranged_value_to_int_range(
                    (101, 0),
                    (DEFAULT_MIN_KELVIN + 1, DEFAULT_MAX_KELVIN),
                    self._color_temperature_entity.value,
                )

            return scale_ranged_value_to_int_range(
                (1, 100),
                (DEFAULT_MIN_KELVIN + 1, DEFAULT_MAX_KELVIN),
                self._color_temperature_entity.value,
            )
        return None

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        if (
            self._rgb_usable
            and self._color_entity is not None
            and self._color_entity.value is not None
        ):
            rgb = rgb_hex_to_rgb_list(self._color_entity.value.strip("#"))
            return match_max_scale((255,), rgb)
        return None

    async def _switch_on_before_attributes(self, kwargs: dict[str, Any]) -> bool:
        """
        Switch the light on alone when it is off and a brightness is requested.

        LC91KLT60 accepts a brightness sent together with switching on, but
        restores 100 % once it is on. Its brightness Setting turns available
        only after switching on, so wait for that before writing it.
        """
        if (
            self._entity.value is True
            or self._brightness_entity is None
            or self._attr_color_mode not in (ColorMode.BRIGHTNESS, ColorMode.COLOR_TEMP)
            or not {ATTR_BRIGHTNESS, ATTR_COLOR_TEMP_KELVIN} & kwargs.keys()
        ):
            return False
        await self._entity.set_value(True)
        for _ in range(_BRIGHTNESS_WAIT_STEPS):
            if entity_is_available(
                self._brightness_entity, self.entity_description.available_access
            ):
                break
            await asyncio.sleep(_BRIGHTNESS_WAIT_INTERVAL)
        return True

    @error_decorator
    async def async_turn_on(self, **kwargs: Any) -> None:
        switched_on = await self._switch_on_before_attributes(kwargs)
        message = HC_Message(
            resource="/ro/values",
            action=Action.POST,
            data=[],
        )
        brightness = kwargs.get(ATTR_BRIGHTNESS, self.brightness)
        rgb = kwargs.get(ATTR_RGB_COLOR, self.rgb_color)

        if (
            self._attr_color_mode == ColorMode.RGB
            and self._rgb_usable
            and brightness is not None
            and rgb is not None
        ):
            rgb_with_brightness = tuple(color * brightness // 255 for color in rgb)
            message.data.append(
                {
                    "uid": self._color_entity.uid,
                    "value": "#" + color_rgb_to_hex(*rgb_with_brightness),
                }
            )
            if (
                self._color_mode_entity is not None
                and self._color_mode_entity.value != "CustomColor"
            ):
                color_mode_value = self._color_mode_entity._rev_enumeration["CustomColor"]  # noqa: SLF001
                message.data.append({"uid": self._color_mode_entity.uid, "value": color_mode_value})

        elif (
            self._attr_color_mode == ColorMode.RGB
            and not self._rgb_usable
            and ATTR_BRIGHTNESS in kwargs
            and ATTR_RGB_COLOR not in kwargs
            and self._brightness_entity is not None
            and entity_is_available(
                self._brightness_entity, self.entity_description.available_access
            )
        ):
            # The color Setting is unusable right now (e.g. a preset is active
            # instead of Custom), so the RGB branch above can't write. Falling
            # through here would send an empty message, which the appliance
            # rejects outright (WriteRequest UnknownUID) rather than ignoring.
            value_in_range = round(
                max(
                    brightness_to_value((1, 100), brightness),
                    self._brightness_entity.min,
                )
            )
            message.data.append({"uid": self._brightness_entity.uid, "value": value_in_range})

        elif (
            self._attr_color_mode in (ColorMode.BRIGHTNESS, ColorMode.COLOR_TEMP)
            and ATTR_BRIGHTNESS in kwargs
        ):
            # Round, truncating sent 23 for 24 % (LC91KLT60).
            value_in_range = round(
                max(
                    brightness_to_value((1, 100), brightness),
                    self._brightness_entity.min,
                )
            )
            message.data.append({"uid": self._brightness_entity.uid, "value": value_in_range})

        # Home Assistant already drops the parameter for a light that reports
        # BRIGHTNESS, but a direct call must not reach the unusable Setting either.
        if ATTR_COLOR_TEMP_KELVIN in kwargs and self._color_temp_usable:
            if self._color_temp_inverted:
                value_in_range = int(
                    scale_ranged_value_to_int_range(
                        (DEFAULT_MIN_KELVIN + 1, DEFAULT_MAX_KELVIN),
                        (101, 0),
                        kwargs[ATTR_COLOR_TEMP_KELVIN],
                    )
                )
            else:
                value_in_range = int(
                    scale_ranged_value_to_int_range(
                        (DEFAULT_MIN_KELVIN + 1, DEFAULT_MAX_KELVIN),
                        (1, 100),
                        kwargs[ATTR_COLOR_TEMP_KELVIN],
                    )
                )
            message.data.append(
                {"uid": self._color_temperature_entity.uid, "value": value_in_range}
            )

        if self._entity.value is not True and not switched_on:
            message.data.append({"uid": self._entity.uid, "value": True})
        if message.data:
            await self._runtime_data.appliance.session.send_sync(message)

    @error_decorator
    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._entity.set_value(False)
