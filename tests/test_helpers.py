"""Helper functions."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest
from aiohttp import ClientConnectionResetError
from custom_components.homeconnect_ws.helpers import (
    EntityMatch,
    ensure_writable,
    error_decorator,
    get_entities_from_regex,
    get_groups_from_regex,
    is_locked_option,
    is_locked_setting,
    is_option,
    writable_in_profile,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeconnect_websocket.errors import DisconnectedError, NotConnectedError

from .const import DEVICE_DESCRIPTION

if TYPE_CHECKING:
    from homeconnect_websocket.testutils import MockApplianceType


async def test_get_entities_from_regex(mock_homeconnect_appliance: MockApplianceType) -> None:
    """Test get_entities_from_regex helper."""
    appliance = await mock_homeconnect_appliance(description=DEVICE_DESCRIPTION)
    pattern = re.compile(r"^Test\.RegEx\.(.*)\..*$")
    result = get_entities_from_regex(appliance, pattern)
    assert result == [
        EntityMatch(entity="Test.RegEx.001.Sensor", groups=("001",)),
        EntityMatch(entity="Test.RegEx.002.Sensor", groups=("002",)),
        EntityMatch(entity="Test.RegEx.001.Switch", groups=("001",)),
        EntityMatch(entity="Test.RegEx.002.Switch", groups=("002",)),
    ]


async def test_get_groups_from_regex(mock_homeconnect_appliance: MockApplianceType) -> None:
    """Test get_groups_from_regex helper."""
    appliance = await mock_homeconnect_appliance(description=DEVICE_DESCRIPTION)
    pattern = re.compile(r"^Test\.RegEx\.(.*)\..*$")
    result = get_groups_from_regex(appliance, pattern)
    assert result == {("001",), ("002",)}


async def test_error_decorator_timeout_becomes_homeassistant_error() -> None:
    """A bare asyncio TimeoutError from send_sync must not reach the frontend as-is."""

    @error_decorator
    async def raises_timeout() -> None:
        raise TimeoutError

    with pytest.raises(HomeAssistantError) as exc_info:
        await raises_timeout()

    assert exc_info.value.translation_key == "command_timeout"


@pytest.mark.parametrize(
    "error",
    [
        NotConnectedError(),
        DisconnectedError(),
        ClientConnectionResetError("Cannot write to closing transport"),
    ],
)
async def test_error_decorator_lost_connection_becomes_homeassistant_error(
    error: Exception,
) -> None:
    """Losing the connection during a command must not reach the frontend as-is."""

    @error_decorator
    async def raises_error() -> None:
        raise error

    with pytest.raises(HomeAssistantError) as exc_info:
        await raises_error()

    assert exc_info.value.translation_key == "not_connected"


async def test_is_locked_option(mock_homeconnect_appliance: MockApplianceType) -> None:
    """Only an Option with Access.READ counts as locked read-only."""
    appliance = await mock_homeconnect_appliance(description=DEVICE_DESCRIPTION)
    option = appliance.entities["Test.Option1"]
    setting = appliance.entities["Test.Switch"]

    await option.update({"access": "read"})
    assert is_locked_option(option) is True

    await option.update({"access": "readwrite"})
    assert is_locked_option(option) is False

    await option.update({"access": "none"})
    assert is_locked_option(option) is False

    await setting.update({"access": "read"})
    assert is_locked_option(setting) is False


async def test_is_option(mock_homeconnect_appliance: MockApplianceType) -> None:
    """is_option is true for an Option regardless of its current access."""
    appliance = await mock_homeconnect_appliance(description=DEVICE_DESCRIPTION)
    option = appliance.entities["Test.Option1"]
    setting = appliance.entities["Test.Switch"]

    for access in ("none", "read", "readwrite"):
        await option.update({"access": access})
        assert is_option(option) is True

    assert is_option(setting) is False


async def test_ensure_writable(mock_homeconnect_appliance: MockApplianceType) -> None:
    """ensure_writable raises only for a locked Option."""
    appliance = await mock_homeconnect_appliance(description=DEVICE_DESCRIPTION)
    option = appliance.entities["Test.Option1"]

    await option.update({"access": "readwrite"})
    ensure_writable(option)

    await option.update({"access": "read"})
    with pytest.raises(ServiceValidationError):
        ensure_writable(option)


async def test_is_locked_setting(mock_homeconnect_appliance: MockApplianceType) -> None:
    """Only a Setting with Access.READ counts as locked read-only."""
    appliance = await mock_homeconnect_appliance(description=DEVICE_DESCRIPTION)
    setting = appliance.entities["Test.Switch"]
    option = appliance.entities["Test.Option1"]

    await setting.update({"access": "read"})
    assert is_locked_setting(setting) is True

    await setting.update({"access": "readwrite"})
    assert is_locked_setting(setting) is False

    await option.update({"access": "read"})
    assert is_locked_setting(option) is False


def test_writable_in_profile() -> None:
    """The profile decides whether a Setting is writable, whatever the spelling of access."""
    assert writable_in_profile(DEVICE_DESCRIPTION, "Test.Switch") is True
    description = {
        "setting": [
            {"name": "Stored.ReadWrite", "access": "readWrite"},
            {"name": "Stored.WriteOnly", "access": "WRITEONLY"},
            {"name": "Stored.Read", "access": "read"},
        ]
    }
    assert writable_in_profile(description, "Stored.ReadWrite") is True
    assert writable_in_profile(description, "Stored.WriteOnly") is True
    assert writable_in_profile(description, "Stored.Read") is False
    assert writable_in_profile(description, "Not.In.Profile") is False
    assert writable_in_profile({}, "Test.Switch") is False


async def test_ensure_writable_setting(mock_homeconnect_appliance: MockApplianceType) -> None:
    """ensure_writable raises for a Setting the appliance reports as read-only."""
    appliance = await mock_homeconnect_appliance(description=DEVICE_DESCRIPTION)
    setting = appliance.entities["Test.Switch"]

    await setting.update({"access": "readwrite"})
    ensure_writable(setting)

    await setting.update({"access": "read"})
    with pytest.raises(ServiceValidationError):
        ensure_writable(setting)
