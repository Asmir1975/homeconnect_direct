"""Home Connect Coordinator."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from copy import deepcopy
from typing import TYPE_CHECKING

from aiohttp import WSServerHandshakeError
from homeassistant.const import CONF_DESCRIPTION, CONF_DEVICE_ID, CONF_HOST
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeconnect_websocket import (
    AllreadyConnectedError,
    ConnectionFailedError,
    ConnectionState,
    HCHandshakeError,
    HomeAppliance,
)

from .const import (
    CONF_AES_IV,
    CONF_PSK,
    CONNECT_FAILURES_BEFORE_NOTICE,
    INITIAL_CONNECT_BACKOFF,
    MAX_CONNECT_BACKOFF,
    MAX_RECONECT_TIME,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from . import HCConfigEntry

_LOGGER = logging.getLogger(__name__)


def _library_logger(config_entry: HCConfigEntry) -> logging.Logger:
    """Name the appliance in the library's log lines, unique for two of one model."""
    vib = config_entry.data[CONF_DESCRIPTION].get("info", {}).get("vib") or "Appliance"
    label = re.sub(r"[^A-Za-z0-9-]", "_", f"{vib}_{config_entry.entry_id[-6:].lower()}")
    return logging.getLogger(f"homeconnect_websocket.{label}")


class HomeConnectCoordinator(DataUpdateCoordinator):
    """My custom coordinator."""

    config_entry: HCConfigEntry
    appliance: HomeAppliance
    _connecting: bool = True
    _reconnecting: bool = False
    _reconnect_timer: asyncio.TimerHandle | None = None
    connected: bool = False

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: HCConfigEntry,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            # Name of the data. For logging purposes.
            name=config_entry.data["description"]["info"]["vib"],
            config_entry=config_entry,
            always_update=True,
        )
        self.appliance = HomeAppliance(
            description=deepcopy(config_entry.data[CONF_DESCRIPTION]),
            host=config_entry.data[CONF_HOST],
            app_name="Homeassistant",
            app_id=config_entry.data[CONF_DEVICE_ID],
            psk64=config_entry.data[CONF_PSK],
            iv64=config_entry.data.get(CONF_AES_IV, None),
            connection_callback=self._connection_state_callback,
            logger=_library_logger(config_entry),
        )
        self.disconnect_time = time.time()
        if not self.appliance.info:
            msg = "Appliance has no device info"
            raise ConfigEntryError(msg)

    async def close(self) -> None:
        self._connecting = False
        self._cancel_reconnect_timer()
        await self.appliance.close()

    async def _async_setup(self) -> None:
        self.config_entry.async_create_background_task(
            self.hass, self._connect(), f"homeconnect_ws_{self.name}"
        )

    def _log_refusal(self, notices: int, started: float) -> int:
        """Log a refused connection (HTTP 503) and return the notices given so far."""
        host = self.config_entry.data[CONF_HOST]
        if notices == 0:
            self.logger.warning("Can't connect to %s (HTTP 503), retrying", host)
            return 1
        if notices == 1 and time.monotonic() - started >= MAX_RECONECT_TIME:
            self.logger.warning(
                "Still can't connect to %s after 5 minutes, retrying. If this continues, "
                "switch off the appliance's power briefly while it is not in use.",
                host,
            )
            return 2
        self.logger.debug("Can't connect to %s, retrying", host)
        return notices

    async def _connect(self) -> None:
        self.logger.debug(
            "Connecting to %s", self.config_entry.data[CONF_DESCRIPTION]["info"].get("vib")
        )
        failures = 0
        refusal_notices = 0
        started = time.monotonic()
        backoff = INITIAL_CONNECT_BACKOFF
        while self._connecting:
            try:
                await self.appliance.connect()
                if self.appliance.session.connected:
                    self.connected = True
                    self.async_set_updated_data(None)
                    return
            except (ConnectionFailedError, HCHandshakeError, WSServerHandshakeError) as exc:
                await self.appliance.close()
                failures += 1
                msg = f"Can't connect to {self.config_entry.data[CONF_HOST]}, retrying"
                if isinstance(exc, WSServerHandshakeError) and exc.status == 503:
                    refusal_notices = self._log_refusal(refusal_notices, started)
                elif failures == 1:
                    self.logger.warning(msg)
                elif failures == CONNECT_FAILURES_BEFORE_NOTICE:
                    self.logger.warning(
                        "Can't connect to %s, still retrying",
                        self.config_entry.data[CONF_HOST],
                    )
                else:
                    self.logger.debug(msg)
            except AllreadyConnectedError:
                await self.appliance.close()
                msg = f"Already connected to {self.config_entry.data[CONF_HOST]}"
                self.logger.error(msg)  # noqa: TRY400
                return
            except Exception:
                await self.appliance.close()
                msg = f"Can't connect to {self.config_entry.data[CONF_HOST]}"
                self.logger.exception(msg)
            # Wait before the next attempt so an unreachable device does not cause a
            # tight connect/close loop. Skip the wait if close() ended the loop.
            if self._connecting:
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, MAX_CONNECT_BACKOFF)

    async def _async_update_data(self) -> None:
        return None

    async def _connection_state_callback(self, event: ConnectionState) -> None:
        if event == ConnectionState.RECONNECTING:
            if not self._reconnecting:
                self._reconnecting = True
                reconnect_timeout = int(self.hass.loop.time()) + MAX_RECONECT_TIME
                self._reconnect_timer = self.hass.loop.call_at(
                    reconnect_timeout, self._connection_reconnect_callback
                )

        elif event == ConnectionState.CONNECTED:
            self.connected = True
            if self._reconnecting:
                self.logger.debug(
                    "Reconnected to %s",
                    self.config_entry.data[CONF_DESCRIPTION]["info"].get("vib"),
                )
                self._reconnecting = False
            self._cancel_reconnect_timer()

        elif event == ConnectionState.CLOSED:
            self.connected = False
            self._cancel_reconnect_timer()

        self.async_set_updated_data(None)

    def _cancel_reconnect_timer(self) -> None:
        # A stale timer from an earlier disconnect must not fire during a later
        # one and mark the coordinator disconnected before that cycle's own
        # grace period elapsed.
        if self._reconnect_timer is not None:
            self._reconnect_timer.cancel()
            self._reconnect_timer = None

    def _connection_reconnect_callback(self) -> None:
        self._reconnect_timer = None
        if not self.appliance.session.connected:
            self.connected = False
            self.async_set_updated_data(None)
