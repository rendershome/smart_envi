"""Heaters added in the Envi app appear without reloading the integration by hand."""
from __future__ import annotations

from unittest.mock import AsyncMock

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.smart_envi.api import EnviApiError
from custom_components.smart_envi.const import DOMAIN

from .conftest import DEVICE_ID, DEVICE_STATE, SERIAL

NEW_ID = "67890"
NEW_SERIAL = "SN456"
NEW_STATE = {**DEVICE_STATE, "id": int(NEW_ID), "serial_no": NEW_SERIAL, "name": "Bedroom"}


def _account(mock_client: AsyncMock, heaters: dict[str, dict], unreadable: set[str] = frozenset()) -> None:
    """Make Envi list these heaters, by Envi id, and fail to read the unreadable ones."""
    async def read(device_id: str) -> dict:
        if device_id in unreadable:
            raise EnviApiError("no answer")
        return dict(heaters[device_id])

    mock_client.fetch_all_device_ids.return_value = list(heaters)
    mock_client.get_device_state.side_effect = read


async def _setup(hass: HomeAssistant, config_entry) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


async def _poll(hass: HomeAssistant, config_entry) -> None:
    coordinator = hass.data[DOMAIN][f"{DOMAIN}_coordinator_{config_entry.entry_id}"]
    await coordinator.async_refresh()
    await hass.async_block_till_done()


def _climate(hass: HomeAssistant, serial: str) -> str | None:
    return er.async_get(hass).async_get_entity_id("climate", DOMAIN, f"{DOMAIN}_{serial}")


def _setups(mock_client: AsyncMock) -> int:
    """How many times the integration has started: each start logs in."""
    return mock_client.authenticate.await_count


async def test_new_heater_appears_after_one_poll(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    _account(mock_client, {DEVICE_ID: DEVICE_STATE})
    await _setup(hass, config_entry)
    assert _climate(hass, NEW_SERIAL) is None

    _account(mock_client, {DEVICE_ID: DEVICE_STATE, NEW_ID: NEW_STATE})
    await _poll(hass, config_entry)

    new = _climate(hass, NEW_SERIAL)
    assert new is not None
    assert hass.states.get(new).state == "heat"
    assert hass.states.get(_climate(hass, SERIAL)).state == "heat"
    assert _setups(mock_client) == 2

    for _ in range(2):
        await _poll(hass, config_entry)
    assert _setups(mock_client) == 2  # no further reloads


async def test_readded_heater_keeps_its_entities(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    """Re-added in the Envi app: same serial, new Envi id."""
    _account(mock_client, {DEVICE_ID: DEVICE_STATE})
    await _setup(hass, config_entry)
    entity_id = _climate(hass, SERIAL)

    _account(mock_client, {NEW_ID: {**DEVICE_STATE, "id": int(NEW_ID)}})
    await _poll(hass, config_entry)

    assert _climate(hass, SERIAL) == entity_id
    assert hass.states.get(entity_id).state == "heat"
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), config_entry.entry_id)
    assert len(devices) == 1


async def test_heater_unreadable_at_startup_reloads_once_it_can_be_read(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    heaters = {DEVICE_ID: DEVICE_STATE, NEW_ID: NEW_STATE}
    _account(mock_client, heaters, unreadable={NEW_ID})
    await _setup(hass, config_entry)

    for _ in range(2):
        await _poll(hass, config_entry)
    assert _setups(mock_client) == 1

    _account(mock_client, heaters)
    await _poll(hass, config_entry)
    assert _setups(mock_client) == 2
    assert hass.states.get(_climate(hass, NEW_SERIAL)).state == "heat"


async def test_heater_that_stops_being_readable_does_not_reload(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    """It already has entities: they show as unavailable until it can be read."""
    heaters = {DEVICE_ID: DEVICE_STATE, NEW_ID: NEW_STATE}
    _account(mock_client, heaters)
    await _setup(hass, config_entry)

    _account(mock_client, heaters, unreadable={NEW_ID})
    await _poll(hass, config_entry)
    assert hass.states.get(_climate(hass, NEW_SERIAL)).state == STATE_UNAVAILABLE
    _account(mock_client, heaters)
    await _poll(hass, config_entry)

    assert _setups(mock_client) == 1
    assert hass.states.get(_climate(hass, NEW_SERIAL)).state == "heat"


async def test_removed_heater_does_not_reload(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    _account(mock_client, {DEVICE_ID: DEVICE_STATE, NEW_ID: NEW_STATE})
    await _setup(hass, config_entry)

    _account(mock_client, {DEVICE_ID: DEVICE_STATE})
    await _poll(hass, config_entry)
    _account(mock_client, {DEVICE_ID: DEVICE_STATE, NEW_ID: NEW_STATE})  # and back
    await _poll(hass, config_entry)

    assert _setups(mock_client) == 1
