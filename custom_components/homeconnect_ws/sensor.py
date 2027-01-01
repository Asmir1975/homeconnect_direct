"""Sensor entities."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

from aiohttp.client_exceptions import ClientConnectionResetError
from homeassistant.components.sensor import SensorEntity
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeconnect_websocket import CodeResponsError, DisconnectedError, NotConnectedError
from homeconnect_websocket.message import Message

from .const import DOMAIN
from .entity import HCEntity
from .helpers import create_entities, entity_is_available
from .program_names import favorite_name_settings, program_labels

_LOGGER = logging.getLogger(__name__)

if TYPE_CHECKING:
    import asyncio

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback
    from homeconnect_websocket.entities import Entity as HcEntity

    from . import HCConfigEntry, HCData
    from .entity_descriptions.descriptions_definitions import HCSensorEntityDescription

PARALLEL_UPDATES = 0

# HCWiFI is the only polling entity on this platform. The appliance is
# stationary, so an hourly signal-strength refresh is sufficient.
SCAN_INTERVAL = timedelta(hours=1)

_OPERATION_STATE_ENTITY = "BSH.Common.Status.OperationState"
_WIFI_STATUS_ENTITY = "BSH.Common.Status.WiFiSignalStrength"
# Some appliances (confirmed: an oven whose post-program display prompt is left
# unanswered) never reset ProgramProgress/RemainingProgramTime/ElapsedProgramTime after
# a program ends. "Ready" is excluded: a freshly selected program shows its estimated
# remaining time as a preview. Progress and elapsed time have no such preview, so they
# reset on "ready" too (also_reset_when_ready).
_RESET_OPERATION_STATES = frozenset({"finished", "inactive", "error", "aborting"})
_PROGRAM_OVER_STATES = frozenset({"finished", "ready", "inactive"})


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: HCConfigEntry,
    async_add_entites: AddEntitiesCallback,
) -> None:
    """Set up sensor platform."""
    entities = create_entities(
        {
            "sensor": HCSensor,
            "event_sensor": HCEventSensor,
            "active_program": HCActiveProgram,
            "wifi": HCWiFI,
            "host": HCHost,
        },
        config_entry.runtime_data,
    )
    async_add_entites(entities)
    _add_when_reported(hass, config_entry, async_add_entites)


def _add_when_reported(
    hass: HomeAssistant,
    config_entry: HCConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the sensors that need a first value, known ones right away."""
    runtime_data = config_entry.runtime_data
    registry = er.async_get(hass)
    for description in runtime_data.available_entity_descriptions.get("sensor", []):
        if getattr(description, "create_when_reported", False) is not True:
            continue
        unique_id = f"{runtime_data.appliance.info['deviceID']}-{description.key}"
        if registry.async_get_entity_id(Platform.SENSOR, DOMAIN, unique_id):
            async_add_entities([HCSensor(description, runtime_data)])
        else:
            _add_with_first_value(config_entry, description, async_add_entities)


def _add_with_first_value(
    config_entry: HCConfigEntry,
    description: HCSensorEntityDescription,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the sensor as soon as the Appliance lets it be read and sends a value."""
    runtime_data = config_entry.runtime_data
    source = runtime_data.appliance.entities[description.entity]
    added = False

    @callback
    def add_if_reported() -> None:
        nonlocal added
        if (
            not added
            and source.value is not None
            and entity_is_available(source, description.available_access)
            and (description.value_fn is None or description.value_fn(source) is not None)
        ):
            added = True
            async_add_entities([HCSensor(description, runtime_data)])

    async def on_update(_: HcEntity) -> None:
        add_if_reported()

    source.register_callback(on_update)
    config_entry.async_on_unload(lambda: source.unregister_callback(on_update))
    add_if_reported()


class HCSensor(HCEntity, SensorEntity):
    """Sensor Entity."""

    entity_description: HCSensorEntityDescription
    _program_over: bool = True

    def __init__(
        self,
        entity_description: HCSensorEntityDescription,
        runtime_data: HCData,
    ) -> None:
        super().__init__(entity_description, runtime_data)

        if self._entity.enum and not entity_description.value_fn:
            if self.entity_description.has_state_translation:
                self._attr_options = [str(value).lower() for value in self._entity.enum.values()]
            else:
                self._attr_options = [str(value) for value in self._entity.enum.values()]

        if entity_description.reset_when_operation_state_terminal:
            # OperationState changes must reach this entity's callback too, or
            # native_value below goes stale until an unrelated update fires.
            operation_state = self._runtime_data.appliance.entities.get(_OPERATION_STATE_ENTITY)
            if operation_state is not None and operation_state not in self._entities:
                self._entities.append(operation_state)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        operation_state = self._runtime_data.appliance.entities.get(_OPERATION_STATE_ENTITY)
        if self.entity_description.read_after_program and operation_state is not None:
            self._program_over = self._is_program_over(operation_state)
            operation_state.register_callback(self._on_operation_state)
            self.async_on_remove(
                lambda: operation_state.unregister_callback(self._on_operation_state)
            )

    @staticmethod
    def _is_program_over(operation_state: HcEntity) -> bool:
        # No value yet counts as over, the connect reads all values anyway.
        value = operation_state.value
        return value is None or str(value).lower() in _PROGRAM_OVER_STATES

    async def _on_operation_state(self, operation_state: HcEntity) -> None:
        was_over = self._program_over
        self._program_over = self._is_program_over(operation_state)
        if self._program_over and not was_over:
            await self._read_value()

    async def _read_value(self) -> None:
        """Read the values and take over only the one of this sensor."""
        session = self._runtime_data.appliance.session
        if not session.connected:
            return
        try:
            response = await session.send_sync(Message(resource="/ro/allMandatoryValues"))
        except (
            ClientConnectionResetError,
            CodeResponsError,
            DisconnectedError,
            NotConnectedError,
            TimeoutError,
        ) as exc:
            _LOGGER.debug("Reading %s failed: %r", self.entity_description.key, exc)
            return
        for item in response.data or ():
            if item.get("uid") == self._entity.uid and "value" in item:
                await self._entity.update({"value": item["value"]})

    def _should_reset_to_zero(self) -> bool:
        if not self.entity_description.reset_when_operation_state_terminal:
            return False
        operation_state = self._runtime_data.appliance.entities.get(_OPERATION_STATE_ENTITY)
        if operation_state is None:
            return False
        value = str(operation_state.value or "").lower()
        if value in _RESET_OPERATION_STATES:
            return True
        return self.entity_description.also_reset_when_ready and value == "ready"

    @property
    def available(self) -> bool:
        if self._should_reset_to_zero():
            # The oven can mark this entity unavailable on the same terminal transition;
            # bypass that device-side gate so the overlaid 0 is shown.
            return (
                self._runtime_data.coordinator.connected
                or self._runtime_data.appliance.session.connected
            )
        return super().available

    @property
    def native_value(self) -> int | float | str:
        if self._should_reset_to_zero():
            return 0
        if self._entity.value is None:
            return None
        if self.entity_description.value_fn:
            return self.entity_description.value_fn(self._entity)
        if self._entity.enum and self.entity_description.has_state_translation:
            return str(self._entity.value).lower()
        return self._entity.value


class HCEventSensor(HCEntity, SensorEntity):
    """Event Sensor Entity."""

    entity_description: HCSensorEntityDescription

    @property
    def native_value(self) -> str:
        if self.entity_description.options:
            for entity, value in zip(self._entities, self.entity_description.options, strict=False):
                if (entity.enum is not None and entity.value in {"Present", "Confirmed"}) or (
                    entity.enum is None and bool(entity.value)
                ):
                    return value
        return self.entity_description.options[-1]

    @property
    def available(self) -> bool:
        # Keeps the last message through a short reconnect, like HCEntity
        return (
            self._runtime_data.coordinator.connected
            or self._runtime_data.appliance.session.connected
        )


class HCActiveProgram(HCSensor):
    """Active Program Sensor Entity."""

    entity_description: HCSensorEntityDescription

    def __init__(
        self,
        entity_description: HCSensorEntityDescription,
        runtime_data: HCData,
    ) -> None:
        super().__init__(entity_description, runtime_data)
        # Favorite names arrive after setup, observe them so the labels follow.
        self._entities.extend(
            favorite_name_settings(runtime_data.appliance, entity_description.mapping)
        )

    def _labels(self) -> dict[str, str]:
        return program_labels(self._runtime_data.appliance, self.entity_description.mapping)

    @property
    def options(self) -> list[str]:
        return list(self._labels().values())

    @property
    def native_value(self) -> str | None:
        if self._runtime_data.appliance.active_program:
            name = self._runtime_data.appliance.active_program.name
            return self._labels().get(name, name)
        return None


class HCWiFI(HCEntity, SensorEntity):
    """WiFi signal sensor polled from the appliance network endpoint."""

    _update_after_connect_task: asyncio.Task | None = None

    @property
    def should_poll(self) -> bool:
        """Enable polling despite HCEntity inheriting CoordinatorEntity."""
        return True

    def __init__(
        self,
        entity_description: HCSensorEntityDescription,
        runtime_data: HCData,
    ) -> None:
        super().__init__(entity_description, runtime_data)
        self._was_connected = runtime_data.appliance.session.connected

    async def async_added_to_hass(self) -> None:
        """Fetch the first value immediately after the entity is added."""
        await super().async_added_to_hass()
        self.async_on_remove(self._cancel_update_after_connect_task)
        await self.async_update()
        self._was_connected = self._runtime_data.appliance.session.connected
        self.async_write_ha_state()

    def _cancel_update_after_connect_task(self) -> None:
        if self._update_after_connect_task is not None:
            self._update_after_connect_task.cancel()

    @callback
    def _handle_coordinator_update(self) -> None:
        """Fetch WiFi data when the appliance finishes connecting."""
        connected = self._runtime_data.appliance.session.connected
        refresh_after_connect = connected and not self._was_connected
        self._was_connected = connected
        super()._handle_coordinator_update()
        if refresh_after_connect:
            self._update_after_connect_task = self.hass.async_create_task(
                self._async_update_after_connect()
            )

    async def _async_update_after_connect(self) -> None:
        """Refresh and write the WiFi state after connecting."""
        await self.async_update()
        self.async_write_ha_state()

    @property
    def _has_network_service(self) -> bool:
        """Unknown until the first handshake, then as the appliance lists it."""
        services = self._runtime_data.appliance.session.service_versions
        return not services or "ni" in services

    @property
    def native_value(self) -> int | None:
        """Use the status where the appliance has no network service."""
        if self._has_network_service:
            return self._attr_native_value
        status = self._runtime_data.appliance.entities.get(_WIFI_STATUS_ENTITY)
        return None if status is None else status.value

    async def async_update(self) -> None:
        if not self._runtime_data.appliance.session.connected:
            _LOGGER.debug("WiFi update skipped: not connected")
            return
        if not self._has_network_service:
            return
        try:
            network_info = await self._runtime_data.appliance.get_network_config()
            if network_info and isinstance(network_info, list) and "rssi" in network_info[0]:
                self._attr_native_value = network_info[0]["rssi"]
            else:
                _LOGGER.debug("WiFi update failed: unexpected response format: %s", network_info)
        except ClientConnectionResetError:
            _LOGGER.debug("WiFi update failed: Connection reset")
        except NotConnectedError:
            _LOGGER.debug("WiFi update failed: Not connected")
        except TimeoutError, DisconnectedError:
            _LOGGER.debug("WiFi update failed: Timed out waiting for a response")
        except CodeResponsError as exc:
            _LOGGER.debug("WiFi update failed: %s", exc)


class HCHost(HCEntity, SensorEntity):
    """Address Home Assistant uses to reach the appliance."""

    @property
    def available(self) -> bool:
        return True

    @property
    def native_value(self) -> str:
        return self._runtime_data.coordinator.config_entry.data[CONF_HOST]
