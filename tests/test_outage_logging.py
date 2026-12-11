"""An outage is logged when it starts and when it ends, not on every poll."""
from __future__ import annotations

from collections.abc import Generator
import logging
from unittest.mock import AsyncMock, patch

import aiohttp
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.smart_envi.api import EnviApiError
from custom_components.smart_envi.const import BASE_URL, DOMAIN

from .conftest import DEVICE_ID, DEVICE_STATE

LOGIN = f"{BASE_URL}/auth/login"
DEVICE_LIST = f"{BASE_URL}/device/list"
DEVICE = f"{BASE_URL}/device/{DEVICE_ID}"
SCHEDULE_LIST = f"{BASE_URL}/schedule/list"


@pytest.fixture(autouse=True)
def no_waiting() -> Generator[None]:
    """Skip the waits between retries."""
    with patch("custom_components.smart_envi.api.asyncio.sleep", new=AsyncMock()):
        yield


def _mock_envi(
    aioclient_mock: AiohttpClientMocker, broken_url: str = "", **failure
) -> None:
    """Answer every request normally, except that broken_url fails."""
    aioclient_mock.clear_requests()
    if broken_url:
        aioclient_mock.get(broken_url, **failure)  # the first match wins
    aioclient_mock.post(LOGIN, json={"status": "success", "data": {"token": "token"}})
    for url, data in (
        (DEVICE_LIST, [{"id": int(DEVICE_ID)}]),
        (DEVICE, DEVICE_STATE),
        (SCHEDULE_LIST, []),
    ):
        aioclient_mock.get(url, json={"status": "success", "data": data})


async def _setup(hass: HomeAssistant, config_entry):
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return hass.data[DOMAIN][f"{DOMAIN}_coordinator_{config_entry.entry_id}"]


async def _poll(hass: HomeAssistant, coordinator, caplog: pytest.LogCaptureFixture) -> list:
    """Poll once and return what was logged, leaving out debug and setup messages."""
    caplog.clear()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    return [r for r in caplog.records if "smart_envi" in r.name and r.levelno > logging.DEBUG]


@pytest.mark.parametrize("url", [DEVICE_LIST, DEVICE])
@pytest.mark.parametrize(
    "failure",
    [
        {"status": 503},
        {"status": 429},
        {"status": 404},
        {"exc": aiohttp.ClientConnectionError("no connection")},
        {"exc": TimeoutError()},
        {"text": "<html>Down for maintenance</html>"},
        {"json": {"status": "error", "msg": "Something broke"}},
    ],
)
async def test_outage_is_logged_once(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry,
    caplog: pytest.LogCaptureFixture,
    url: str,
    failure: dict,
) -> None:
    _mock_envi(aioclient_mock)
    coordinator = await _setup(hass, config_entry)

    _mock_envi(aioclient_mock, url, **failure)

    records = await _poll(hass, coordinator, caplog)
    assert not coordinator.last_update_success
    assert [r for r in records if r.levelno == logging.ERROR]
    assert len(records) <= 2  # a failed heater also gets a warning that names it
    assert not any(r.exc_info for r in records)

    for _ in range(3):
        assert await _poll(hass, coordinator, caplog) == []

    _mock_envi(aioclient_mock)
    records = await _poll(hass, coordinator, caplog)
    assert coordinator.last_update_success
    assert any("recovered" in r.getMessage() for r in records)
    assert all(r.levelno == logging.INFO for r in records)


async def test_failing_login_is_logged_once(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Every poll logs in again when there's no token, so this can repeat too."""
    _mock_envi(aioclient_mock)
    coordinator = await _setup(hass, config_entry)

    coordinator.client.token = None
    aioclient_mock.clear_requests()
    aioclient_mock.post(LOGIN, exc=aiohttp.ClientConnectionError("no connection"))
    records = await _poll(hass, coordinator, caplog)
    assert len(records) == 1
    assert not records[0].exc_info
    assert await _poll(hass, coordinator, caplog) == []


async def test_failing_schedules_are_logged_once(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry, caplog: pytest.LogCaptureFixture
) -> None:
    """The heaters still update when only the schedule list can't be read."""
    mock_client.get_schedule_list.side_effect = EnviApiError("no answer")
    coordinator = await _setup(hass, config_entry)
    assert "Could not refresh schedules" in caplog.text
    assert await _poll(hass, coordinator, caplog) == []
    assert coordinator.last_update_success


async def test_unexpected_error_is_logged_once_with_its_traceback(
    hass: HomeAssistant, mock_client: AsyncMock, config_entry, caplog: pytest.LogCaptureFixture
) -> None:
    """A bug in the integration still leaves enough in the log to find it."""
    coordinator = await _setup(hass, config_entry)
    mock_client.fetch_all_device_ids.side_effect = KeyError("bug")
    records = await _poll(hass, coordinator, caplog)
    assert any(r.exc_info for r in records)
    assert await _poll(hass, coordinator, caplog) == []


async def test_setup_failure_says_why(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry
) -> None:
    """Home Assistant shows the reason on the integration's page."""
    aioclient_mock.post(LOGIN, exc=aiohttp.ClientConnectionError("no connection"))
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY
    assert "no connection" in config_entry.reason
