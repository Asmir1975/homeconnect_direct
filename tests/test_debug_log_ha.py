"""Home Assistant's debug logging switch for the integration drives the cleaned log."""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING

import pytest
from custom_components.homeconnect_ws.const import (
    DEBUG_LOG_DIR,
    DEBUG_LOG_PREFIX,
    DOMAIN,
    EXPORT_DIR,
)
from homeassistant.components.logger.helpers import (
    DATA_LOGGER,
    LoggerSetting,
    LogPersistance,
    LogSettingsType,
)
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .const import MOCK_CONFIG_DATA

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from homeassistant.core import HomeAssistant

# Line shape from a real /ni/info answer, made-up values.
NI_INFO = (
    '{"resource":"/ni/info","data":[{"ssid":"HomeNetwork","rssi":-51,'
    '"euiAddress":"02:00:00:AA:BB:CC","ipV4":{"ipAddress":"192.0.2.10"}}]}'
)
SOCKET = "homeconnect_websocket.hc_socket"


@pytest.fixture(autouse=True)
def _restore_levels() -> Iterator[None]:
    """Logger levels are process wide, keep them out of other tests."""
    names = ("", "custom_components.homeconnect_ws", "homeconnect_websocket")
    levels = {name: logging.getLogger(name).level for name in names}
    yield
    for name, level in levels.items():
        logging.getLogger(name).setLevel(level)


async def _set_level(
    hass: HomeAssistant,
    level: str,
    domain: str = DOMAIN,
    persistence: LogPersistance = LogPersistance.NONE,
) -> None:
    """Do what the integration page's debug logging button does."""
    await hass.data[DATA_LOGGER].settings.async_update(
        hass,
        domain,
        LoggerSetting(level=level, persistence=persistence, type=LogSettingsType.INTEGRATION),
    )
    await hass.async_block_till_done()


async def _setup_entry(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data=MOCK_CONFIG_DATA)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    # Debug off saves the diagnosis, a real session always has service versions.
    entry.runtime_data.appliance.session.service_versions = {"ro": 1}


def _logs(folder: Path) -> list[Path]:
    return sorted(folder.glob(f"{DEBUG_LOG_PREFIX}*"))


def _notified(hass: HomeAssistant) -> str:
    return hass.data["persistent_notification"][f"{DOMAIN}_debug_log"]["message"]


@pytest.mark.usefixtures("mock_appliance", "patch_entity_description")
async def test_button_writes_cleaned_log(hass: HomeAssistant, tmp_path: Path) -> None:
    """Each switch on gets its own file, the notice names it, old files stay."""
    hass.config.config_dir = str(tmp_path)
    folder = tmp_path / EXPORT_DIR / DEBUG_LOG_DIR
    assert await async_setup_component(hass, "logger", {})
    await _setup_entry(hass)
    assert not await hass.async_add_executor_job(folder.exists)

    await _set_level(hass, "DEBUG")
    # The button covers both of our loggers through the manifest.
    assert logging.getLogger("homeconnect_websocket").isEnabledFor(logging.DEBUG)
    logging.getLogger(SOCKET).debug(
        "Received wss://%s/homeconnect: %s", MOCK_CONFIG_DATA["host"], NI_INFO
    )
    # Another integration's switch does not end our file.
    await _set_level(hass, "DEBUG", domain="zeroconf")
    logging.getLogger(SOCKET).debug("still on")
    # The button sets the level back, an INFO line would no longer pass.
    await _set_level(hass, "WARNING")

    (first,) = await hass.async_add_executor_job(_logs, folder)
    assert f"config/{EXPORT_DIR}/{DEBUG_LOG_DIR}/{first.name}" in _notified(hass)
    text = await hass.async_add_executor_job(first.read_text)
    for secret in ("HomeNetwork", "02:00:00:AA:BB:CC", "192.0.2.10", "1.2.3.4"):
        assert secret not in text
    assert "Debug log start" in text
    assert "Received wss://<Fake_vib ip4-public-1.1>/homeconnect" in text
    assert "still on" in text
    assert text.rstrip().endswith("Debug log end")
    logging.getLogger(SOCKET).warning("after the end")

    # Second switch on in the same minute: a new file with a unique name.
    await _set_level(hass, "DEBUG")
    logging.getLogger(SOCKET).debug("second run")
    await _set_level(hass, "NOTSET")
    files = await hass.async_add_executor_job(_logs, folder)
    assert len(files) == 2
    second = next(path for path in files if path != first)
    assert f"config/{EXPORT_DIR}/{DEBUG_LOG_DIR}/{second.name}" in _notified(hass)
    assert await hass.async_add_executor_job(first.read_text) == text
    assert "second run" in await hass.async_add_executor_job(second.read_text)


@pytest.mark.parametrize(
    "logger_config",
    [
        {"logs": {"custom_components.homeconnect_ws": "debug", "homeconnect_websocket": "debug"}},
        {"default": "debug"},
    ],
)
@pytest.mark.usefixtures("mock_appliance", "patch_entity_description")
async def test_yaml_debug_writes_nothing(
    hass: HomeAssistant, tmp_path: Path, logger_config: dict
) -> None:
    """Debug only from configuration.yaml or the set_level action makes no folder."""
    hass.config.config_dir = str(tmp_path)
    assert await async_setup_component(hass, "logger", {"logger": logger_config})
    await _setup_entry(hass)
    assert logging.getLogger("homeconnect_websocket").isEnabledFor(logging.DEBUG)
    await hass.services.async_call(
        "logger", "set_level", {"homeconnect_websocket": "debug"}, blocking=True
    )
    await hass.async_block_till_done()
    logging.getLogger(SOCKET).debug("yaml only")
    assert not await hass.async_add_executor_job((tmp_path / EXPORT_DIR).exists)


@pytest.mark.usefixtures("mock_appliance", "patch_entity_description")
async def test_restart_goes_on_in_newest_file(hass: HomeAssistant, tmp_path: Path) -> None:
    """Still on after a restart: the newest file gets a new header, no new file."""
    folder = tmp_path / EXPORT_DIR / DEBUG_LOG_DIR
    folder.mkdir(parents=True)
    older = folder / f"{DEBUG_LOG_PREFIX}20261201_0800.log"
    newest = folder / f"{DEBUG_LOG_PREFIX}20261202_0900.log"
    older.write_text("older\n", encoding="utf-8")
    newest.write_text("newest\n", encoding="utf-8")
    os.utime(older, (1_000_000, 1_000_000))
    hass.config.config_dir = str(tmp_path)
    assert await async_setup_component(hass, "logger", {})
    # As loaded after a restart: switch on, kept for this start.
    await _set_level(hass, "DEBUG", persistence=LogPersistance.ONCE)

    await _setup_entry(hass)
    logging.getLogger(SOCKET).debug("after restart")
    await _set_level(hass, "NOTSET")

    assert await hass.async_add_executor_job(_logs, folder) == [older, newest]
    assert await hass.async_add_executor_job(older.read_text) == "older\n"
    text = await hass.async_add_executor_job(newest.read_text)
    assert text.startswith("newest\n")
    assert "Debug log start" in text
    assert "after restart" in text
    assert f"config/{EXPORT_DIR}/{DEBUG_LOG_DIR}/{newest.name}" in _notified(hass)
