"""Tests for the night light: payload building, the API call and the entities."""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock

from homeassistant.components.light import ATTR_BRIGHTNESS, ATTR_RGB_COLOR
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.smart_envi.api import (
    EnviApiClient,
    EnviApiError,
    build_night_light_setting,
    night_light_mode,
)
from custom_components.smart_envi.const import BASE_URL, DOMAIN

from .conftest import DEVICE_ID, DEVICE_STATE, PASSWORD, SERIAL, USERNAME

# As a real heater reported it, in On mode
CURRENT = {
    "auto": False,
    "on": True,
    "off": False,
    "brightness": 1,
    "color": {"r": 255, "g": 2, "b": 0},
}


def test_night_light_mode() -> None:
    """The mode is whichever one of the three flags is true."""
    assert night_light_mode(CURRENT) == "on"
    assert night_light_mode({**CURRENT, "on": False, "auto": True}) == "auto"
    assert night_light_mode({**CURRENT, "on": False, "off": True}) == "off"
    assert night_light_mode({**CURRENT, "auto": True}) is None  # two flags set
    assert night_light_mode({}) is None
    assert night_light_mode(None) is None


def test_build_setting_changes_only_what_is_asked() -> None:
    """A mode change keeps brightness and colour, with exactly one mode flag set."""
    assert build_night_light_setting(CURRENT, mode="auto") == {
        "auto": True,
        "on": False,
        "off": False,
        "brightness": 1,
        "color": {"r": 255, "g": 2, "b": 0},
    }
    assert build_night_light_setting(CURRENT, brightness=60, color=(0, 80, 255)) == {
        "auto": False,
        "on": True,
        "off": False,
        "brightness": 60,
        "color": {"r": 0, "g": 80, "b": 255},
    }


def test_build_setting_clamps_values() -> None:
    setting = build_night_light_setting(CURRENT, brightness=500, color=(300, -5, 128))
    assert setting["brightness"] == 100
    assert setting["color"] == {"r": 255, "g": 0, "b": 128}
    assert build_night_light_setting(CURRENT, brightness=0)["brightness"] == 1


def test_build_setting_rejects_unknown_mode() -> None:
    with pytest.raises(ValueError):
        build_night_light_setting(CURRENT, mode="party")


async def test_set_night_light_setting_patches_its_endpoint(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The change goes to night-light-setting as a flat body, like the Envi app sends."""
    url = f"{BASE_URL}/device/night-light-setting/{DEVICE_ID}"
    # Envi's real answer to a successful change: no 'data' key
    aioclient_mock.patch(
        url, json={"status": "success", "statusCode": 200, "msgCode": 1030, "msg": ""}
    )
    client = EnviApiClient(async_get_clientsession(hass), USERNAME, PASSWORD)
    client.token = "test-token"
    setting = build_night_light_setting(CURRENT, mode="off")

    caplog.set_level(logging.WARNING)
    await client.set_night_light_setting(DEVICE_ID, setting)

    assert aioclient_mock.call_count == 1
    method, called_url, body, _ = aioclient_mock.mock_calls[0]
    assert method == "PATCH"
    assert str(called_url) == url
    assert body == setting
    assert "missing 'data'" not in caplog.text


async def test_set_night_light_setting_raises_on_rejection(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.patch(
        f"{BASE_URL}/device/night-light-setting/{DEVICE_ID}",
        status=400,
        json={"status": "error", "msgCode": 5011, "msg": "not allowed"},
    )
    client = EnviApiClient(async_get_clientsession(hass), USERNAME, PASSWORD)
    client.token = "test-token"
    with pytest.raises(EnviApiError):
        await client.set_night_light_setting(DEVICE_ID, CURRENT)


async def _setup(hass: HomeAssistant, config_entry) -> tuple[str, str]:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    light = registry.async_get_entity_id(
        "light", DOMAIN, f"{DOMAIN}_{SERIAL}_night_light"
    )
    select = registry.async_get_entity_id(
        "select", DOMAIN, f"{DOMAIN}_{SERIAL}_night_light_mode"
    )
    assert light is not None
    assert select is not None
    return light, select


async def test_entities_show_the_heater_setting(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    light, select = await _setup(hass, config_entry)

    state = hass.states.get(light)
    assert state.state == STATE_ON
    assert state.attributes[ATTR_BRIGHTNESS] == 128  # Envi 50 of 100
    assert state.attributes[ATTR_RGB_COLOR] == (255, 2, 0)
    assert state.attributes["mode"] == "on"
    assert hass.states.get(select).state == "on"


async def test_auto_mode_shows_light_off(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    mock_client.get_device_state.return_value = {
        **DEVICE_STATE,
        "night_light_setting": {**CURRENT, "on": False, "auto": True},
    }
    light, select = await _setup(hass, config_entry)

    assert hass.states.get(light).state == STATE_OFF
    assert hass.states.get(light).attributes["mode"] == "auto"
    assert hass.states.get(select).state == "auto"


async def test_turn_on_sends_brightness_and_colour(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    light, select = await _setup(hass, config_entry)

    await hass.services.async_call(
        "light",
        "turn_on",
        {ATTR_ENTITY_ID: light, ATTR_BRIGHTNESS: 255, ATTR_RGB_COLOR: (0, 80, 255)},
        blocking=True,
    )

    mock_client.set_night_light_setting.assert_awaited_once_with(
        DEVICE_ID,
        {
            "auto": False,
            "on": True,
            "off": False,
            "brightness": 100,
            "color": {"r": 0, "g": 80, "b": 255},
        },
    )
    state = hass.states.get(light)
    assert state.attributes[ATTR_BRIGHTNESS] == 255
    assert state.attributes[ATTR_RGB_COLOR] == (0, 80, 255)


async def test_turn_off_shows_off_straight_away(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    """The heater is slow to report a change, so the sent setting is shown at once."""
    light, select = await _setup(hass, config_entry)

    await hass.services.async_call(
        "light", "turn_off", {ATTR_ENTITY_ID: light}, blocking=True
    )

    sent = mock_client.set_night_light_setting.await_args.args[1]
    assert (sent["auto"], sent["on"], sent["off"]) == (False, False, True)
    assert sent["brightness"] == 50  # unchanged
    assert hass.states.get(light).state == STATE_OFF
    assert hass.states.get(select).state == "off"


async def test_select_auto(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    light, select = await _setup(hass, config_entry)

    await hass.services.async_call(
        "select",
        "select_option",
        {ATTR_ENTITY_ID: select, "option": "auto"},
        blocking=True,
    )

    sent = mock_client.set_night_light_setting.await_args.args[1]
    assert (sent["auto"], sent["on"], sent["off"]) == (True, False, False)
    assert hass.states.get(select).state == "auto"
    assert hass.states.get(light).state == STATE_OFF


async def test_rejected_change_keeps_state(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    light, select = await _setup(hass, config_entry)
    mock_client.set_night_light_setting.side_effect = EnviApiError("nope")

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            "light", "turn_off", {ATTR_ENTITY_ID: light}, blocking=True
        )

    assert hass.states.get(light).state == STATE_ON
    assert hass.states.get(select).state == "on"


async def test_heater_without_night_light_gets_no_entities(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    mock_client.get_device_state.return_value = {
        k: v for k, v in DEVICE_STATE.items() if k != "night_light_setting"
    }
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.async_entity_ids("light") == []
    assert hass.states.async_entity_ids("select") == []
