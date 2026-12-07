"""Home Connect Coordinator."""

from __future__ import annotations

import asyncio
import logging
import time
from copy import deepcopy
from datetime import timedelta
from typing import TYPE_CHECKING

from aiohttp import WSServerHandshakeError
from homeassistant.const import CONF_DESCRIPTION, CONF_DEVICE_ID, CONF_HOST
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers.event import async_track_time_interval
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
    CONNECTION_CHECK_INTERVAL,
    INITIAL_CONNECT_BACKOFF,
    MAX_CONNECT_BACKOFF,
    MAX_RECONECT_TIME,
)

if TYPE_CHECKING:
    from datetime import datetime

    from homeassistant.core import HomeAssistant

    from . import HCConfigEntry

_LOGGER = logging.getLogger(__name__)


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
        self.config_entry.async_on_unload(
            async_track_time_interval(
                self.hass, self._check_connection, timedelta(seconds=CONNECTION_CHECK_INTERVAL)
            )
        )

    async def _connect(self) -> None:
        self.logger.debug(
            "Connecting to %s", self.config_entry.data[CONF_DESCRIPTION]["info"].get("vib")
        )
        failures = 0
        refusal_logged = False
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
                    if not refusal_logged:
                        self.logger.error(  # noqa: TRY400
                            "%s. A short power cycle of the appliance can help.", msg
                        )
                        refusal_logged = True
                    else:
                        self.logger.debug(msg)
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
                msg = f"Allready connected to {self.config_entry.data[CONF_HOST]}"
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
                self._start_reconnect_timer()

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

    @callback
    def _check_connection(self, _now: datetime) -> None:
        # The socket can close without a state callback. The session then stays
        # in CONNECTED, so start the grace period here.
        session = self.appliance.session
        if (
            self.connected
            and self._reconnect_timer is None
            and session.connection_state == ConnectionState.CONNECTED
            and not session.connected
        ):
            self._start_reconnect_timer()
            self.async_set_updated_data(None)

    def _start_reconnect_timer(self) -> None:
        if self._reconnect_timer is None:
            reconnect_timeout = int(self.hass.loop.time()) + MAX_RECONECT_TIME
            self._reconnect_timer = self.hass.loop.call_at(
                reconnect_timeout, self._connection_reconnect_callback
            )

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
            if self.appliance.session.connection_state == ConnectionState.CONNECTED:
                # Closed without a state callback, so no reconnect is running.
                self.logger.warning(
                    "Lost the connection to %s and no reconnect is running. "
                    "Reload the integration entry of this appliance to reconnect",
                    self.name,
                )
            self.async_set_updated_data(None)
