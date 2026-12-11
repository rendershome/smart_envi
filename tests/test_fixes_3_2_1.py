"""Tests for the v3.2.1 fixes: on/off labels, stale readings, set_temperature's mode, get_schedule."""
from __future__ import annotations

import logging
from unittest.mock import AsyncMock

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
import pytest

from custom_components.smart_envi.api import EnviApiError
from custom_components.smart_envi.const import DOMAIN

from .conftest import DEVICE_ID, DEVICE_STATE, SERIAL

OTHER_ID = "67890"
OTHER_SERIAL = "SN456"


def _entity_id(hass: HomeAssistant, platform: str, suffix: str = "", serial: str = SERIAL) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(
        platform, DOMAIN, f"{DOMAIN}_{serial}{suffix}"
    )
    assert entity_id is not None, (platform, suffix)
    return entity_id


async def _setup(hass: HomeAssistant, config_entry):
    """Set up the entry and return its coordinator."""
    hass.config.units = US_CUSTOMARY_SYSTEM
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return hass.data[DOMAIN][f"{DOMAIN}_coordinator_{config_entry.entry_id}"]


def _unavailable(hass: HomeAssistant, config_entry) -> dict[str, bool]:
    """Every entity with a state, and whether it is unavailable."""
    entries = er.async_entries_for_config_entry(er.async_get(hass), config_entry.entry_id)
    return {
        e.entity_id: state.state == STATE_UNAVAILABLE
        for e in entries
        if (state := hass.states.get(e.entity_id))
    }


# --- Child Lock and Freeze Protection labels ---


@pytest.mark.parametrize("suffix", ["_child_lock", "_freeze_protect"])
async def test_settings_show_as_on_or_off(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry, suffix: str
) -> None:
    """Their device classes would word on and off the wrong way round, so they have none."""
    await _setup(hass, config_entry)
    state = hass.states.get(_entity_id(hass, "binary_sensor", suffix))
    assert "device_class" not in state.attributes


# --- Stale readings ---


async def test_unreadable_heater_is_unavailable_until_it_recovers(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry, caplog: pytest.LogCaptureFixture
) -> None:
    """Old values aren't shown as current when the list loads but the heater doesn't."""
    coordinator = await _setup(hass, config_entry)
    before = _unavailable(hass, config_entry)
    assert before and not any(before.values())

    caplog.clear()
    mock_client.get_device_state.side_effect = EnviApiError("no answer")
    for _ in range(3):
        await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert not coordinator.last_update_success
    assert all(_unavailable(hass, config_entry).values())
    errors = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 1  # once per outage, not once per poll
    assert not any(r.exc_info for r in caplog.records if r.levelno > logging.DEBUG)

    mock_client.get_device_state.side_effect = None
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert _unavailable(hass, config_entry) == before


async def test_one_unreadable_heater_does_not_affect_the_other(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    other = {**DEVICE_STATE, "id": int(OTHER_ID), "serial_no": OTHER_SERIAL, "name": "Bedroom"}
    readable = {DEVICE_ID: DEVICE_STATE, OTHER_ID: other}

    async def read(device_id: str) -> dict:
        if device_id not in readable:
            raise EnviApiError("no answer")
        return dict(readable[device_id])

    mock_client.fetch_all_device_ids.return_value = [DEVICE_ID, OTHER_ID]
    mock_client.get_device_state.side_effect = read
    coordinator = await _setup(hass, config_entry)

    del readable[OTHER_ID]
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    ent_reg = er.async_get(hass)
    for entity_id, unavailable in _unavailable(hass, config_entry).items():
        assert unavailable == (OTHER_SERIAL in ent_reg.async_get(entity_id).unique_id), entity_id

    readable[OTHER_ID] = other
    await coordinator.async_refresh_device(OTHER_ID)
    await hass.async_block_till_done()
    assert not any(_unavailable(hass, config_entry).values())


async def test_empty_heater_list_makes_heaters_unavailable(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    coordinator = await _setup(hass, config_entry)
    mock_client.fetch_all_device_ids.return_value = []
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert all(_unavailable(hass, config_entry).values())


# --- set_temperature with a mode ---


def _writes(client: AsyncMock) -> list[tuple]:
    """Every change sent to the heater, in order."""
    return [
        (name, *args)
        for name, args, _ in client.method_calls
        if name in ("set_state", "set_temperature")
    ]


@pytest.mark.parametrize(
    ("extra", "expected"),
    [
        ({}, [("set_temperature", DEVICE_ID, 70)]),
        (
            {"hvac_mode": "heat"},
            [("set_state", DEVICE_ID, 1), ("set_temperature", DEVICE_ID, 70)],
        ),
        (
            {"hvac_mode": "off"},
            [("set_temperature", DEVICE_ID, 70), ("set_state", DEVICE_ID, 0)],
        ),
    ],
)
async def test_set_temperature_with_mode(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry, extra: dict, expected: list
) -> None:
    await _setup(hass, config_entry)
    await hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": _entity_id(hass, "climate"), "temperature": 70, **extra},
        blocking=True,
    )
    assert _writes(mock_client) == expected


async def test_set_temperature_rejects_a_mode_the_heater_lacks(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    """Rejected before anything is sent, rather than switching the heater off."""
    await _setup(hass, config_entry)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "climate",
            "set_temperature",
            {"entity_id": _entity_id(hass, "climate"), "temperature": 70, "hvac_mode": "cool"},
            blocking=True,
        )
    assert _writes(mock_client) == []


# --- get_schedule ---


async def _get_schedule(hass: HomeAssistant) -> dict:
    return await hass.services.async_call(
        DOMAIN,
        "get_schedule",
        {"entity_id": _entity_id(hass, "climate")},
        blocking=True,
        return_response=True,
    )


async def test_get_schedule(hass: HomeAssistant, mock_client: AsyncMock, config_entry) -> None:
    await _setup(hass, config_entry)
    response = await _get_schedule(hass)

    times = response.pop("times")
    assert response == {
        "device_id": DEVICE_ID,
        "schedule_id": 777,
        "enabled": True,
        "name": "Main Floor",
        "temperature": 62,
        "temperature_unit": "F",
        "timezone": "America/Toronto",
        "next_change": "2026-10-12T01:00:00.000Z",
        "trigger_time": "01:00",
        "day": "monday",
    }
    assert len(times) == 14
    assert times[0] == {
        "day": "monday", "time": "19:00:00", "temperature": 68, "title": "Evenings",
    }


async def test_get_schedule_without_one(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    mock_client.get_device_state.return_value = {
        **DEVICE_STATE, "schedule": None, "is_schedule_active": False,
    }
    await _setup(hass, config_entry)
    response = await _get_schedule(hass)
    assert response["schedule_id"] is None
    assert response["enabled"] is False
    assert response["times"] == []


async def test_get_schedule_fails_when_the_times_cannot_be_read(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    """Better an error than a schedule that looks empty."""
    await _setup(hass, config_entry)
    mock_client.get_schedule_list.side_effect = EnviApiError("no answer")
    with pytest.raises(HomeAssistantError):
        await _get_schedule(hass)
