"""
Write a cleaned debug log while debug logging of this integration is on.

The switch is Home Assistant's own "Enable debug logging" on the integration page.
"""

from __future__ import annotations

import asyncio
import logging
from logging.handlers import QueueHandler, QueueListener, RotatingFileHandler
from pathlib import Path
from queue import SimpleQueue
from typing import TYPE_CHECKING, Any

from homeassistant.components import persistent_notification
from homeassistant.components.logger.helpers import DATA_LOGGER
from homeassistant.const import EVENT_HOMEASSISTANT_CLOSE, EVENT_LOGGING_CHANGED
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .const import DEBUG_LOG_DIR, DEBUG_LOG_PREFIX, DOMAIN, EXPORT_DIR
from .diag_export import async_notify_saved, async_save_diagnostics
from .log_redact import (
    DATE_FORMAT,
    LOG_FORMAT,
    LOGGERS,
    OursFilter,
    Redactor,
    async_log_header,
    build_redactor,
)

if TYPE_CHECKING:
    from homeassistant.core import Event, HomeAssistant

MAX_BYTES = 25 * 1024 * 1024


class _CleanFormatter(logging.Formatter):
    def __init__(self, redact: Redactor) -> None:
        super().__init__(LOG_FORMAT, DATE_FORMAT)
        self._redact = redact

    def format(self, record: logging.LogRecord) -> str:
        return self._redact(super().format(record))


def _new_path(folder: Path, stamp: str) -> Path:
    path = folder / f"{DEBUG_LOG_PREFIX}{stamp}.log"
    number = 2
    while path.exists():
        path = folder / f"{DEBUG_LOG_PREFIX}{stamp}_{number}.log"
        number += 1
    return path


def _newest_path(folder: Path) -> Path | None:
    files = [path for path in folder.glob(f"{DEBUG_LOG_PREFIX}*.log") if path.is_file()]
    return max(files, key=lambda path: path.stat().st_mtime, default=None)


def _open(folder: Path, stamp: str, *, resume: bool) -> RotatingFileHandler:
    folder.mkdir(parents=True, exist_ok=True)
    path = (_newest_path(folder) if resume else None) or _new_path(folder, stamp)
    return RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=1, encoding="utf-8")


def _stop(listener: QueueListener) -> None:
    listener.stop()
    for handler in listener.handlers:
        handler.close()


def _button_on(hass: HomeAssistant) -> bool:
    """Debug set with the integration page's button, not only in configuration.yaml."""
    logger_data = hass.data.get(DATA_LOGGER)
    return (
        logger_data is not None
        and DOMAIN in logger_data.settings.async_get_integration_domains()
        and logging.getLogger(LOGGERS[0]).isEnabledFor(logging.DEBUG)
    )


class DebugLogFile:
    """One file per switch on, kept until the user deletes it."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Nothing is written until debug logging is turned on."""
        self._hass = hass
        self._folder = Path(hass.config.path(EXPORT_DIR, DEBUG_LOG_DIR))
        self._file_name = ""
        self._handler: QueueHandler | None = None
        self._listener: QueueListener | None = None
        self._lock = asyncio.Lock()

    async def async_sync(self, _event: Event | None = None, *, resume: bool = False) -> None:
        """Start or stop the file to match the switch."""
        async with self._lock:
            on = _button_on(self._hass)
            if on and self._handler is None:
                await self._async_start(resume=resume)
            elif not on and self._handler is not None:
                await self.async_stop(notify=True)

    async def _async_start(self, *, resume: bool) -> None:
        stamp = dt_util.now().strftime("%Y%m%d_%H%M")
        file_handler = await self._hass.async_add_executor_job(
            lambda: _open(self._folder, stamp, resume=resume)
        )
        self._file_name = Path(file_handler.baseFilename).name
        file_handler.setFormatter(_CleanFormatter(build_redactor(self._hass)))
        queue: SimpleQueue[logging.LogRecord] = SimpleQueue()
        self._listener = QueueListener(queue, file_handler)
        self._listener.start()
        self._handler = QueueHandler(queue)
        self._handler.addFilter(OursFilter())
        # On the root logger, so errors about us under other loggers come along.
        logging.getLogger().addHandler(self._handler)
        await async_log_header(self._hass)

    async def async_stop(self, *, notify: bool = False) -> None:
        """Close the file, tell the user which file to post."""
        if self._handler is None or self._listener is None:
            return
        # Straight to our handler: after debug off the level would drop an INFO line.
        logger = logging.getLogger(LOGGERS[0])
        self._handler.handle(
            logger.makeRecord(logger.name, logging.INFO, "", 0, "Debug log end", (), None)
        )
        logging.getLogger().removeHandler(self._handler)
        listener, self._listener, self._handler = self._listener, None, None
        await self._hass.async_add_executor_job(_stop, listener)
        if not notify:
            return
        translations = await async_get_translations(
            self._hass, self._hass.config.language, "exceptions", [DOMAIN]
        )
        message = translations.get(
            f"component.{DOMAIN}.exceptions.debug_log_written.message", "config/{file}"
        )
        persistent_notification.async_create(
            self._hass,
            message.replace("{file}", f"{EXPORT_DIR}/{DEBUG_LOG_DIR}/{self._file_name}"),
            notification_id=f"{DOMAIN}_debug_log",
        )
        # One diagnosis per appliance, as at the end of the log.
        entries = self._hass.config_entries.async_loaded_entries(DOMAIN)
        for entry in entries:
            await async_save_diagnostics(self._hass, entry)
        if entries:
            await async_notify_saved(self._hass)


async def async_setup_debug_log(hass: HomeAssistant) -> None:
    """Follow Home Assistant's debug logging switch for this integration."""
    debug_log = DebugLogFile(hass)

    async def _async_close(_event: Any) -> None:
        await debug_log.async_stop()

    hass.bus.async_listen(EVENT_LOGGING_CHANGED, debug_log.async_sync)
    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_CLOSE, _async_close)
    # Still on after a restart: go on in the newest file.
    await debug_log.async_sync(resume=True)
