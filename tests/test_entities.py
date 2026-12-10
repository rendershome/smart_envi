"""Tests for the heater, schedule sensor and schedule calendar entities."""
from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM
import pytest

from custom_components.smart_envi.const import DOMAIN

from .conftest import DEVICE_ID, DEVICE_STATE, SCHEDULE, SERIAL


def _entity_id(hass: HomeAssistant, platform: str, unique_id: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    assert entity_id is not None, unique_id
    return entity_id


async def _setup(hass: HomeAssistant, config_entry) -> None:
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()


@pytest.fixture
def celsius_heater(mock_client: AsyncMock) -> AsyncMock:
    """A heater set to Celsius in the Envi app, as all real heaters seen so far are."""
    mock_client.get_device_state.return_value = {
        **DEVICE_STATE,
        "temperature_unit": "C",
        "ambient_temperature": 18,
        "current_temperature": 20,
    }
    return mock_client


async def test_celsius_heater_reports_native_unit(
    hass: HomeAssistant, celsius_heater: AsyncMock, config_entry
) -> None:
    """A °C heater shows its own values, with no round trip through °F."""
    hass.config.units = METRIC_SYSTEM
    await _setup(hass, config_entry)

    state = hass.states.get(_entity_id(hass, "climate", f"{DOMAIN}_{SERIAL}"))
    assert state.attributes["current_temperature"] == 18
    assert state.attributes["temperature"] == 20
    assert state.attributes["min_temp"] == 10
    assert state.attributes["max_temp"] == 30


async def test_fahrenheit_heater_converts_to_display_unit(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry, caplog: pytest.LogCaptureFixture
) -> None:
    """Core's temperature_unit attribute matches the converted values shown."""
    hass.config.units = METRIC_SYSTEM
    mock_client.get_device_state.return_value = {
        **DEVICE_STATE,
        "temperature_unit": "F",
        "ambient_temperature": 68,
        "current_temperature": 77,
    }
    await _setup(hass, config_entry)

    state = hass.states.get(_entity_id(hass, "climate", f"{DOMAIN}_{SERIAL}"))
    assert state.attributes["current_temperature"] == 20
    assert state.attributes["temperature"] == 25
    assert state.attributes["temperature_unit"] == "°C"
    assert state.attributes["device_temperature_unit"] == "F"
    assert "deprecated" not in caplog.text


async def test_celsius_heater_set_temperature_sends_whole_degrees(
    hass: HomeAssistant, celsius_heater: AsyncMock, config_entry
) -> None:
    hass.config.units = METRIC_SYSTEM
    await _setup(hass, config_entry)
    entity_id = _entity_id(hass, "climate", f"{DOMAIN}_{SERIAL}")

    await hass.services.async_call(
        "climate", "set_temperature", {"entity_id": entity_id, "temperature": 21}, blocking=True
    )
    celsius_heater.set_temperature.assert_awaited_once_with(DEVICE_ID, 21)


@pytest.mark.parametrize(
    ("unit", "display", "shown", "sent"),
    [
        ("F", METRIC_SYSTEM, 21, 70),  # 69.8°F
        ("F", METRIC_SYSTEM, 20, 68),  # exactly 68°F
        ("F", METRIC_SYSTEM, 30, 86),  # the maximum
        ("C", US_CUSTOMARY_SYSTEM, 70, 21),  # 21.1°C
        ("C", METRIC_SYSTEM, 20.5, 21),  # halves round up
        ("F", US_CUSTOMARY_SYSTEM, 72, 72),  # no conversion
    ],
)
async def test_converted_temperature_is_sent_as_whole_degrees(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry, unit, display, shown, sent
) -> None:
    """Converting between °C and °F doesn't send the heater fractions of a degree."""
    hass.config.units = display
    mock_client.get_device_state.return_value = {**DEVICE_STATE, "temperature_unit": unit}
    await _setup(hass, config_entry)

    await hass.services.async_call(
        "climate",
        "set_temperature",
        {"entity_id": _entity_id(hass, "climate", f"{DOMAIN}_{SERIAL}"), "temperature": shown},
        blocking=True,
    )
    (device_id, temperature), _ = mock_client.set_temperature.await_args
    assert (device_id, temperature) == (DEVICE_ID, sent)
    assert isinstance(temperature, int)


async def test_offline_heater_is_unavailable(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    """When Envi says the heater is offline its last-known values aren't shown as current."""
    mock_client.get_device_state.return_value = {**DEVICE_STATE, "device_status": 0}
    await _setup(hass, config_entry)

    climate = hass.states.get(_entity_id(hass, "climate", f"{DOMAIN}_{SERIAL}"))
    assert climate.state == STATE_UNAVAILABLE
    online = hass.states.get(_entity_id(hass, "binary_sensor", f"{DOMAIN}_{SERIAL}_online"))
    assert online.state == "off"


async def test_next_schedule_change_sensor(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    await _setup(hass, config_entry)

    state = hass.states.get(_entity_id(hass, "sensor", f"{DOMAIN}_{SERIAL}_next_schedule_change"))
    assert datetime.fromisoformat(state.state) == datetime.fromisoformat("2026-10-12T01:00:00+00:00")
    assert state.attributes["title"] == "Overnight"
    assert state.attributes["temperature"] == 62


async def test_schedule_temperature(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    """The scheduled temperature shows wherever the heater's schedule does."""
    hass.config.units = US_CUSTOMARY_SYSTEM
    await _setup(hass, config_entry)

    sensor = hass.states.get(_entity_id(hass, "sensor", f"{DOMAIN}_{SERIAL}_schedule_temperature"))
    assert float(sensor.state) == 62
    name = hass.states.get(_entity_id(hass, "sensor", f"{DOMAIN}_{SERIAL}_schedule_name"))
    assert name.attributes["temperature"] == 62
    climate_id = _entity_id(hass, "climate", f"{DOMAIN}_{SERIAL}")
    assert hass.states.get(climate_id).attributes["schedule_temperature"] == 62

    mock_client.get_schedule_list.return_value = [SCHEDULE]
    response = await hass.services.async_call(
        DOMAIN, "get_schedule", {"entity_id": climate_id}, blocking=True, return_response=True
    )
    assert response["temperature"] == 62


async def test_next_schedule_change_empty_when_schedule_inactive(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    mock_client.get_device_state.return_value = {**DEVICE_STATE, "is_schedule_active": False}
    await _setup(hass, config_entry)

    state = hass.states.get(_entity_id(hass, "sensor", f"{DOMAIN}_{SERIAL}_next_schedule_change"))
    assert state.state == "unknown"


async def test_schedule_calendar(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry, freezer
) -> None:
    """The calendar shows the period in progress and lists the week's events."""
    freezer.move_to("2026-10-12T12:00:00-04:00")  # Monday noon in Toronto
    await _setup(hass, config_entry)
    entity_id = _entity_id(hass, "calendar", f"{DOMAIN}_{SERIAL}_schedule_calendar")

    state = hass.states.get(entity_id)
    assert state.state == "on"  # Sunday's overnight setpoint is still in effect
    assert state.attributes["message"] == "Overnight · 62°F"
    assert state.attributes["schedule_name"] == "Main Floor"

    response = await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": entity_id,
            "start_date_time": "2026-10-12T00:00:00-04:00",
            "end_date_time": "2026-10-13T00:00:00-04:00",
        },
        blocking=True,
        return_response=True,
    )
    events = response[entity_id]["events"]
    assert [(e["summary"], e["start"], e["end"]) for e in events] == [
        ("Overnight · 62°F", "2026-10-11T21:00:00-04:00", "2026-10-12T19:00:00-04:00"),
        ("Evenings · 68°F", "2026-10-12T19:00:00-04:00", "2026-10-12T21:00:00-04:00"),
        ("Overnight · 62°F", "2026-10-12T21:00:00-04:00", "2026-10-13T19:00:00-04:00"),
    ]


async def test_schedules_fetched_once_per_interval(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    """Device polls don't re-fetch the schedule list every time."""
    await _setup(hass, config_entry)
    coordinator = hass.data[DOMAIN][f"{DOMAIN}_coordinator_{config_entry.entry_id}"]

    await coordinator.async_refresh()
    await coordinator.async_refresh()
    assert mock_client.get_schedule_list.await_count == 1


async def test_freeze_protect_and_child_lock_read_as_shown_in_app(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry
) -> None:
    """The settings are plain booleans: false is off, as the Envi app shows it."""
    await _setup(hass, config_entry)

    # The fixture has freeze_protect_setting False and child_lock_setting True
    freeze = hass.states.get(_entity_id(hass, "binary_sensor", f"{DOMAIN}_{SERIAL}_freeze_protect"))
    child_lock = hass.states.get(_entity_id(hass, "binary_sensor", f"{DOMAIN}_{SERIAL}_child_lock"))
    assert freeze.state == "off"
    assert child_lock.state == "on"

    climate = hass.states.get(_entity_id(hass, "climate", f"{DOMAIN}_{SERIAL}"))
    assert climate.attributes["freeze_protect"] is False
    assert climate.attributes["child_lock"] is True
