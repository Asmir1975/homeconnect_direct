"""Base Entity."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.const import CONF_DESCRIPTION
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.translation import async_get_cached_translations
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeconnect_websocket.entities import Access, Setting

from .const import DOMAIN, OVEN_CAVITY_POSITIONS
from .helpers import (
    entity_is_available,
    is_access_only_command,
    is_locked_option,
    is_locked_setting,
    is_option,
    writable_in_profile,
)

if TYPE_CHECKING:
    from homeassistant.helpers.device_registry import DeviceInfo
    from homeconnect_websocket.entities import Entity as HcEntity

    from . import HCData
    from .entity_descriptions.descriptions_definitions import (
        ExtraAttributeDict,
        HCEntityDescription,
    )

_LOGGER = logging.getLogger(__name__)


class HCEntity(CoordinatorEntity, Entity):
    """Base Entity."""

    entity_description: HCEntityDescription
    _attr_has_entity_name = True
    _entity: HcEntity | None = None
    _entities: list[HcEntity]
    _extra_attributes: list[ExtraAttributeDict]
    _has_callback: bool = False
    _lockable_setting: bool = False

    def __init__(
        self,
        entity_description: HCEntityDescription,
        runtime_data: HCData,
    ) -> None:
        super().__init__(runtime_data.coordinator)
        self._runtime_data = runtime_data
        self.entity_description = entity_description
        self._attr_unique_id = f"{runtime_data.appliance.info['deviceID']}-{entity_description.key}"
        self._attr_device_info: DeviceInfo = runtime_data.device_info
        if entity_description.translation_key is None:
            self._attr_translation_key = entity_description.key
        position = (entity_description.translation_placeholders or {}).get("group_name", "").strip()
        if position in OVEN_CAVITY_POSITIONS:
            self._attr_translation_placeholders = {
                "group_name": f" {self._position_name(position)}"
            }

        self._entities = []
        self._extra_attributes = []
        if entity_description.entity:
            self._entity = self._runtime_data.appliance.entities[entity_description.entity]
            self._entities.append(self._runtime_data.appliance.entities[entity_description.entity])
        if entity_description.entities:
            for entity_name in entity_description.entities:
                self._entities.append(self._runtime_data.appliance.entities[entity_name])
        available_access = entity_description.available_access
        if (
            available_access is not None
            and Access.READ not in available_access
            and isinstance(self._entity, Setting)
            and writable_in_profile(
                runtime_data.coordinator.config_entry.data.get(CONF_DESCRIPTION, {}),
                entity_description.entity,
            )
        ):
            # A writable Setting the appliance may lock read-only for a moment.
            self._lockable_setting = True
        if entity_description.extra_attributes:
            for extra_attribute in entity_description.extra_attributes:
                if extra_attribute["entity"] in self._runtime_data.appliance.entities:
                    self._extra_attributes.append(extra_attribute)

    def _position_name(self, position: str) -> str:
        """Return the translated position of an oven cavity."""
        hass = self.coordinator.hass
        translations = async_get_cached_translations(hass, hass.config.language, "entity", DOMAIN)
        key = f"component.{DOMAIN}.entity.sensor.sensor_oven_cavity_selector.state"
        return translations.get(f"{key}.{position.lower()}", position)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        for entity in self._entities:
            entity.register_callback(self.callback)

    async def async_will_remove_from_hass(self) -> None:
        for entity in self._entities:
            entity.unregister_callback(self.callback)

    @property
    def available(self) -> bool:
        # Fall back to session.connected so reconnects and the initial load before the
        # coordinator callback don't show unavailable. The 300 s timeout still applies.
        conn = (
            self._runtime_data.coordinator.connected
            or self._runtime_data.appliance.session.connected
        )
        available_access = self.entity_description.available_access
        if available_access is not None and self._is_locked():
            # Home Connect shows a locked Option as visible-but-disabled rather
            # than hiding it; Access.READ means "still readable", so widen the
            # check instead of going unavailable and hiding the current value.
            # The same holds for a writable Setting the appliance locks for a moment.
            available_access = (*available_access, Access.READ)
        ignore_available = is_access_only_command(
            self._runtime_data.appliance, self.entity_description.entity
        )
        return conn and entity_is_available(
            self._entity, available_access, ignore_available=ignore_available
        )

    @property
    def extra_state_attributes(self) -> dict:
        extra_state_attributes = {}
        if is_option(self._entity):
            # Always present (not just when locked) so a template/custom card
            # can rely on it existing rather than treating "missing" as false.
            extra_state_attributes["readonly"] = is_locked_option(self._entity)
        elif self._lockable_setting:
            extra_state_attributes["readonly"] = is_locked_setting(self._entity)
        for description in self._extra_attributes:
            entity = self._runtime_data.appliance.entities[description["entity"]]
            if "value_fn" in description:
                try:
                    extra_state_attributes[description["name"]] = description["value_fn"](entity)
                except Exception as exc:
                    _LOGGER.debug(
                        "Failed to set extra attribute %s for %s: %s",
                        description["name"],
                        self.entity_description.key,
                        str(exc),
                        exc_info=True,
                    )
                    extra_state_attributes[description["name"]] = None
            else:
                extra_state_attributes[description["name"]] = entity.value
        return extra_state_attributes

    def _is_locked(self) -> bool:
        """Whether the entity is a locked Option or a temporarily locked writable Setting."""
        if is_locked_option(self._entity):
            return True
        return self._lockable_setting and is_locked_setting(self._entity)

    async def callback(self, _: HcEntity) -> None:
        if not self._has_callback:
            self._has_callback = True
            try:
                self.async_write_ha_state()
            finally:
                self._has_callback = False
