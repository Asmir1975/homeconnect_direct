"""Tests for light entity."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import DEFAULT, call

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_BRIGHTNESS_PCT,
    ATTR_COLOR_MODE,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_RGB_COLOR,
    ATTR_SUPPORTED_COLOR_MODES,
    SERVICE_TURN_ON,
    ColorMode,
)
from homeassistant.components.light import (
    DOMAIN as LIGHT_DOMAIN,
)
from homeassistant.components.light.const import DEFAULT_MAX_KELVIN, DEFAULT_MIN_KELVIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_FRIENDLY_NAME,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
)
from homeassistant.util.color import value_to_brightness
from homeconnect_websocket.message import Action, Message

from . import setup_config_entry
from .const import MOCK_CONFIG_DATA

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeconnect_websocket.testutils import MockAppliance


async def test_setup(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test setting up entity."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_1")
    assert state
    assert state.name == "Fake_brand HomeAppliance Light.1"
    assert state.attributes[ATTR_FRIENDLY_NAME] == "Fake_brand HomeAppliance Light.1"
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.ONOFF
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.ONOFF]

    state = hass.states.get("light.fake_brand_homeappliance_light_2")
    assert state
    assert state.name == "Fake_brand HomeAppliance Light.2"
    assert state.attributes[ATTR_FRIENDLY_NAME] == "Fake_brand HomeAppliance Light.2"
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.BRIGHTNESS
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.BRIGHTNESS]

    state = hass.states.get("light.fake_brand_homeappliance_light_3")
    assert state
    assert state.name == "Fake_brand HomeAppliance Light.3"
    assert state.attributes[ATTR_FRIENDLY_NAME] == "Fake_brand HomeAppliance Light.3"
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.COLOR_TEMP
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.COLOR_TEMP]

    state = hass.states.get("light.fake_brand_homeappliance_light_4")
    assert state
    assert state.name == "Fake_brand HomeAppliance Light.4"
    assert state.attributes[ATTR_FRIENDLY_NAME] == "Fake_brand HomeAppliance Light.4"
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.RGB
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.RGB]


async def test_update_on_off(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test On/Off."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)

    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_1")
    assert state.state == STATE_ON

    await mock_appliance.entities["Test.Lighting"].update({"value": False})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_1")
    assert state.state == STATE_OFF


async def test_on(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test Set On/Off."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": False})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_1",
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 108, "value": True}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()


async def test_update_brightness(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test Brightness."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_2")
    assert state.state == STATE_ON
    assert state.attributes[ATTR_BRIGHTNESS] == 255  # 100%

    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 2})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_2")
    assert state.attributes[ATTR_BRIGHTNESS] == 5  # 2%

    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 50})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_2")
    assert state.attributes[ATTR_BRIGHTNESS] == 128  # 50%

    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 3})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_2")
    assert state.attributes[ATTR_BRIGHTNESS] == 8  # 3%


async def test_set_brightness(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test Brightness."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 2})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_2",
            ATTR_BRIGHTNESS_PCT: 100,
        },
        blocking=True,
    )
    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 109, "value": 100}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_2",
            ATTR_BRIGHTNESS_PCT: 50,
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 109, "value": 50}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_2",
            ATTR_BRIGHTNESS_PCT: 2,
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 109, "value": 2}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_2",
            ATTR_BRIGHTNESS_PCT: 1,
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 109, "value": 2}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()


async def test_set_brightness_every_percent(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test every brightness percentage reaches the appliance unchanged."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 50})
    await hass.async_block_till_done()

    sent = []
    for percent in range(1, 101):
        await hass.services.async_call(
            LIGHT_DOMAIN,
            SERVICE_TURN_ON,
            {
                ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_2",
                ATTR_BRIGHTNESS_PCT: percent,
            },
            blocking=True,
        )
        sent.append(mock_appliance.session.send_sync.await_args.args[0].data[0]["value"])
    # The fixture's minimum is 2.
    assert sent == [max(percent, 2) for percent in range(1, 101)]


async def test_update_color_temp(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test Color temp."""
    mock_appliance.entities.pop("Cooking.Hood.Setting.ColorTemperature")
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 100})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_3")
    assert state.state == STATE_ON
    assert state.attributes[ATTR_BRIGHTNESS] == 255  # 100%
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == DEFAULT_MAX_KELVIN  # 100%

    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 0})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_3")
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == DEFAULT_MIN_KELVIN  # 0%

    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 50})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_3")
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == 4267  # 50%


async def test_set_color_temp(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test Color temp."""
    mock_appliance.entities.pop("Cooking.Hood.Setting.ColorTemperature")
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 0})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_3",
            ATTR_COLOR_TEMP_KELVIN: DEFAULT_MAX_KELVIN,
        },
        blocking=True,
    )
    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 110, "value": 100}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_3",
            ATTR_COLOR_TEMP_KELVIN: DEFAULT_MIN_KELVIN,
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 110, "value": 0}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_3",
            ATTR_COLOR_TEMP_KELVIN: 4268,
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 110, "value": 50}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()


async def test_set_brightness_color_temp(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test Brightness and Color temp."""
    mock_appliance.entities.pop("Cooking.Hood.Setting.ColorTemperature")
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": False})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 0})
    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 0})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_3",
            ATTR_BRIGHTNESS_PCT: 100,
            ATTR_COLOR_TEMP_KELVIN: DEFAULT_MAX_KELVIN,
        },
        blocking=True,
    )

    assert mock_appliance.session.send_sync.await_args_list == [
        call(Message(resource="/ro/values", action=Action.POST, data={"uid": 108, "value": True})),
        call(
            Message(
                resource="/ro/values",
                action=Action.POST,
                data=[{"uid": 109, "value": 100}, {"uid": 110, "value": 100}],
            )
        ),
    ]
    mock_appliance.session.send_sync.reset_mock()

    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 100})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_3",
            ATTR_BRIGHTNESS_PCT: 2,
            ATTR_COLOR_TEMP_KELVIN: DEFAULT_MIN_KELVIN,
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[
                {"uid": 109, "value": 2},
                {"uid": 110, "value": 0},
            ],
        )
    )


async def test_update_color_temp_unknown_value(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test Color temp when the Appliance has not reported a value yet."""
    mock_appliance.entities.pop("Cooking.Hood.Setting.ColorTemperature")
    # Appliance never reported a value for this Setting
    mock_appliance.entities["Test.LightingColorTempPercent"]._value = None
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_3")
    assert state.state == STATE_ON
    assert state.attributes[ATTR_BRIGHTNESS] == 255
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] is None


async def test_update_color_temp_inverted_unknown_value(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test inverted Color temp when the Appliance has not reported a value yet."""
    # Appliance never reported a value for this Setting
    mock_appliance.entities["Test.LightingColorTempPercent"]._value = None
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_3")
    assert state.state == STATE_ON
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] is None


async def test_update_color_temp_inverted(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test Color temp."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 0})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_3")
    assert state.state == STATE_ON
    assert state.attributes[ATTR_BRIGHTNESS] == 255  # 100%
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == DEFAULT_MAX_KELVIN  # 0%

    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 100})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_3")
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == DEFAULT_MIN_KELVIN  # 100%

    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 50})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_3")
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] == 4267  # 50%


async def test_set_color_temp_inverted(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test Color temp."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 100})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_3",
            ATTR_COLOR_TEMP_KELVIN: DEFAULT_MAX_KELVIN,
        },
        blocking=True,
    )
    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 110, "value": 0}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_3",
            ATTR_COLOR_TEMP_KELVIN: DEFAULT_MIN_KELVIN,
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 110, "value": 100}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_3",
            ATTR_COLOR_TEMP_KELVIN: 4267,
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 110, "value": 50}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()


async def test_set_brightness_color_temp_inverted(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test Brightness and Color temp."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": False})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 0})
    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 0})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_3",
            ATTR_BRIGHTNESS_PCT: 100,
            ATTR_COLOR_TEMP_KELVIN: DEFAULT_MAX_KELVIN,
        },
        blocking=True,
    )

    assert mock_appliance.session.send_sync.await_args_list == [
        call(Message(resource="/ro/values", action=Action.POST, data={"uid": 108, "value": True})),
        call(
            Message(
                resource="/ro/values",
                action=Action.POST,
                data=[{"uid": 109, "value": 100}, {"uid": 110, "value": 0}],
            )
        ),
    ]
    mock_appliance.session.send_sync.reset_mock()

    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await mock_appliance.entities["Test.LightingColorTempPercent"].update({"value": 0})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_3",
            ATTR_BRIGHTNESS_PCT: 2,
            ATTR_COLOR_TEMP_KELVIN: DEFAULT_MIN_KELVIN,
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[
                {"uid": 109, "value": 2},
                {"uid": 110, "value": 100},
            ],
        )
    )


async def test_update_color(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test update RGB."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingCustomColor"].update({"value": "#ff0000"})
    await mock_appliance.entities["Test.LightingColor"].update({"value": 1})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_4")
    assert state.state == STATE_ON
    assert state.attributes[ATTR_BRIGHTNESS] == 255  # 100%
    assert state.attributes[ATTR_RGB_COLOR] == (255, 0, 0)

    await mock_appliance.entities["Test.LightingCustomColor"].update({"value": "#7f0000"})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_4")
    assert state.state == STATE_ON
    assert state.attributes[ATTR_BRIGHTNESS] == 127  # 100%
    assert state.attributes[ATTR_RGB_COLOR] == (255, 0, 0)


async def test_set_color(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test set RGB."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingCustomColor"].update({"value": "#ff0000"})
    await mock_appliance.entities["Test.LightingColor"].update({"value": 1})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_4",
            ATTR_BRIGHTNESS: 127,
        },
        blocking=True,
    )
    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 111, "value": "#7f0000"}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_4",
            ATTR_RGB_COLOR: (0, 255, 0),
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 111, "value": "#00ff00"}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_4",
            ATTR_RGB_COLOR: (0, 255, 0),
            ATTR_BRIGHTNESS_PCT: 50,
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 111, "value": "#008000"}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()

    await mock_appliance.entities["Test.LightingCustomColor"].update({"value": "#800000"})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_4",
            ATTR_RGB_COLOR: (0, 0, 255),
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 111, "value": "#000080"}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()

    await mock_appliance.entities["Test.LightingColor"].update({"value": 33})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_4",
            ATTR_BRIGHTNESS_PCT: 50,
        },
        blocking=True,
    )
    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 111, "value": "#800000"}, {"uid": 112, "value": 1}],
        )
    )
    mock_appliance.session.send_sync.reset_mock()


async def test_turn_on_brightness_falls_back_when_rgb_preset_active(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """
    Adjusting brightness while a color preset is active writes to Brightness.

    A preset leaves the custom-color Setting unavailable but does not clear
    its last known value (BSH.Common.Setting.AmbientLightCustomColor on a
    real hood), so the RGB write path can't be used. Without this fallback the
    write branches both fall through and an empty message goes out, which
    the appliance rejects outright (WriteRequest UnknownUID).
    """
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingCustomColor"].update({"value": "#800000"})
    await mock_appliance.entities["Test.LightingColor"].update({"value": 33})
    await mock_appliance.entities["Test.LightingCustomColor"].update({"available": False})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 40})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_5",
            ATTR_BRIGHTNESS_PCT: 50,
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 109, "value": 50}],
        )
    )


async def test_turn_on_explicit_color_while_rgb_unavailable_sends_nothing(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """An explicit color request must not silently turn into a brightness write."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingCustomColor"].update({"value": "#800000"})
    await mock_appliance.entities["Test.LightingColor"].update({"value": 33})
    await mock_appliance.entities["Test.LightingCustomColor"].update({"available": False})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 40})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_5",
            ATTR_RGB_COLOR: (0, 255, 0),
        },
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_not_awaited()


async def test_turn_on_sends_nothing_when_message_is_empty(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """A turn_on that resolves to no writable data must not hit the appliance."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingCustomColor"].update({"value": "#800000"})
    await mock_appliance.entities["Test.LightingColor"].update({"value": 33})
    await mock_appliance.entities["Test.LightingCustomColor"].update({"available": False})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_5"},
        blocking=True,
    )

    mock_appliance.session.send_sync.assert_not_awaited()


async def test_brightness_and_rgb_color_ignore_stale_value_when_rgb_unavailable(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """The displayed brightness/color must not show a stale custom color."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingCustomColor"].update({"value": "#800000"})
    await mock_appliance.entities["Test.LightingColor"].update({"value": 33})
    await mock_appliance.entities["Test.LightingCustomColor"].update({"available": False})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 40})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_5")
    assert ATTR_RGB_COLOR not in state.attributes
    assert state.attributes[ATTR_BRIGHTNESS] == value_to_brightness((1, 100), 40)


async def test_turn_on_when_brightness_is_unavailable(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test the brightness is written after switching on, once it is available."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": False})
    brightness = mock_appliance.entities["Test.LightingBrightness"]
    brightness._value = None
    await brightness.update({"available": False})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_2")
    assert state
    assert state.state == STATE_OFF
    assert state.attributes[ATTR_BRIGHTNESS] is None

    async def release_brightness(message: Message) -> object:
        # LC91KLT60 releases the brightness Setting after switching on.
        if message.data == {"uid": 108, "value": True}:
            await brightness.update({"available": True, "value": 100})
        return DEFAULT

    mock_appliance.session.send_sync.side_effect = release_brightness
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_2",
            ATTR_BRIGHTNESS_PCT: 10,
        },
        blocking=True,
    )
    assert mock_appliance.session.send_sync.await_args_list == [
        call(Message(resource="/ro/values", action=Action.POST, data={"uid": 108, "value": True})),
        call(Message(resource="/ro/values", action=Action.POST, data=[{"uid": 109, "value": 10}])),
    ]


async def test_turn_on_when_rgb_is_unavailable(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test an unavailable RGB value does not block a plain turn on."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": False})
    color = mock_appliance.entities["Test.LightingCustomColor"]
    color._value = None
    await color.update({"available": False})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_4")
    assert state
    assert state.state == STATE_OFF

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_4"},
        blocking=True,
    )
    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(
            resource="/ro/values",
            action=Action.POST,
            data=[{"uid": 108, "value": True}],
        )
    )


async def test_set_color_when_rgb_setting_unavailable(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """An explicit colour must not be written while the colour Setting is unavailable."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": False})
    color = mock_appliance.entities["Test.LightingCustomColor"]
    color._value = None
    await color.update({"available": False})
    await mock_appliance.entities["Test.LightingColor"].update({"available": False})
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_4",
            ATTR_RGB_COLOR: (0, 255, 0),
            ATTR_BRIGHTNESS: 127,
        },
        blocking=True,
    )
    sent = [
        entry["uid"]
        for call in mock_appliance.session.send_sync.await_args_list
        for entry in call.args[0].data
    ]
    assert color.uid not in sent
    assert mock_appliance.entities["Test.LightingColor"].uid not in sent
    assert mock_appliance.entities["Test.Lighting"].uid in sent


async def test_light_unavailable_when_power_is_unavailable(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test availability still follows the power entity."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": False, "available": False})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_2")
    assert state
    assert state.state == STATE_UNAVAILABLE


async def test_color_temp_unavailable_falls_back_to_brightness(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """
    Test an unusable color temperature Setting is not offered as a feature.

    The Neff D98IPT2S0 declares Cooking.Hood.Setting.ColorTemperaturePercent as
    available="false" but with initValue=50, so the Setting carries a value the
    appliance will not accept.
    """
    mock_appliance.entities.pop("Cooking.Hood.Setting.ColorTemperature")
    color_temp = mock_appliance.entities["Test.LightingColorTempPercent"]
    await color_temp.update({"available": False, "value": 50})

    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_3")
    assert state.state == STATE_ON
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.BRIGHTNESS]
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.BRIGHTNESS
    # Home Assistant drops the attribute entirely once the mode no longer offers it
    assert ATTR_COLOR_TEMP_KELVIN not in state.attributes
    assert state.attributes[ATTR_BRIGHTNESS] == 255

    # Home Assistant drops color temperature for a light that does not offer it,
    # so nothing must reach the Setting the appliance marked unavailable.
    mock_appliance.session.send_sync.reset_mock()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {
            ATTR_ENTITY_ID: "light.fake_brand_homeappliance_light_3",
            ATTR_COLOR_TEMP_KELVIN: 4000,
        },
        blocking=True,
    )
    sent = [
        entry["uid"]
        for call in mock_appliance.session.send_sync.await_args_list
        for entry in call.args[0].data
    ]
    assert color_temp.uid not in sent


async def test_brightness_unavailable_at_setup_keeps_dimming(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """
    Test a brightness Setting that is only unavailable while the light is off.

    Appliances report LightingBrightness as unavailable whenever the light is
    off. The entity descriptions are built once per setup, so dimming must not
    be dropped just because Home Assistant happened to start at that moment.
    """
    await mock_appliance.entities["Test.LightingBrightness"].update({"available": False})

    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update(
        {"value": 100, "available": True}
    )
    await hass.async_block_till_done()

    state = hass.states.get("light.fake_brand_homeappliance_light_2")
    assert state.state == STATE_ON
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.BRIGHTNESS]
    assert state.attributes[ATTR_BRIGHTNESS] == 255


async def test_color_temp_direct_turn_on_skips_unusable_setting(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """
    Test a direct turn_on call does not reach an unusable color temperature Setting.

    Home Assistant strips the parameter for a light reporting BRIGHTNESS, but the
    entity must not build the payload when called directly either.
    """
    mock_appliance.entities.pop("Cooking.Hood.Setting.ColorTemperature")
    color_temp = mock_appliance.entities["Test.LightingColorTempPercent"]
    await color_temp.update({"available": False, "value": 50})

    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await hass.async_block_till_done()

    entity = hass.data["entity_components"][LIGHT_DOMAIN].get_entity(
        "light.fake_brand_homeappliance_light_3"
    )
    mock_appliance.session.send_sync.reset_mock()
    await entity.async_turn_on(**{ATTR_COLOR_TEMP_KELVIN: 4000})

    sent = [
        item["uid"]
        for call in mock_appliance.session.send_sync.await_args_list
        for item in call.args[0].data
    ]
    assert color_temp.uid not in sent


async def test_color_temp_availability_changes_at_runtime(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """Test the offered color mode follows the color temperature Setting at runtime."""
    mock_appliance.entities.pop("Cooking.Hood.Setting.ColorTemperature")
    color_temp = mock_appliance.entities["Test.LightingColorTempPercent"]
    entity_id = "light.fake_brand_homeappliance_light_3"

    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 100})
    await color_temp.update({"value": 50})
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.COLOR_TEMP]
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] is not None

    await color_temp.update({"available": False})
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.BRIGHTNESS]
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.BRIGHTNESS
    assert ATTR_COLOR_TEMP_KELVIN not in state.attributes

    await color_temp.update({"available": True})
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.COLOR_TEMP]
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.COLOR_TEMP
    assert state.attributes[ATTR_COLOR_TEMP_KELVIN] is not None


async def test_rgb_locked_offers_brightness_only(
    hass: HomeAssistant,
    mock_appliance: MockAppliance,
    patch_entity_description: None,  # noqa: ARG001
) -> None:
    """A light with a locked color Setting offers no color until it is released."""
    assert await setup_config_entry(hass, MOCK_CONFIG_DATA)
    entity_id = "light.fake_brand_homeappliance_light_5"
    color = mock_appliance.entities["Test.LightingCustomColor"]
    await mock_appliance.entities["Test.Lighting"].update({"value": True})
    await mock_appliance.entities["Test.LightingBrightness"].update({"value": 40})
    await color.update({"value": "#800000", "available": False})
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.BRIGHTNESS]
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.BRIGHTNESS

    # Home Assistant drops the color and keeps the brightness.
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: entity_id, ATTR_RGB_COLOR: (0, 255, 0), ATTR_BRIGHTNESS_PCT: 24},
        blocking=True,
    )
    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(resource="/ro/values", action=Action.POST, data=[{"uid": 109, "value": 24}])
    )

    await color.update({"available": True})
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.RGB]
    assert state.attributes[ATTR_COLOR_MODE] == ColorMode.RGB

    # Switching off locks both Settings, a color can only switch the light on.
    await color.update({"available": False})
    await mock_appliance.entities["Test.LightingBrightness"].update({"available": False})
    await mock_appliance.entities["Test.Lighting"].update({"value": False})
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state.state == STATE_OFF
    assert state.attributes[ATTR_SUPPORTED_COLOR_MODES] == [ColorMode.BRIGHTNESS]

    mock_appliance.session.send_sync.reset_mock()
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {ATTR_ENTITY_ID: entity_id, ATTR_RGB_COLOR: (0, 255, 0), ATTR_BRIGHTNESS_PCT: 50},
        blocking=True,
    )
    mock_appliance.session.send_sync.assert_awaited_once_with(
        Message(resource="/ro/values", action=Action.POST, data=[{"uid": 108, "value": True}])
    )
