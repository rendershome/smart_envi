"""Tests for the Envi API client."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
import logging
from unittest.mock import AsyncMock, patch

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.smart_envi.api import (
    EnviApiClient,
    EnviApiError,
    EnviAuthenticationError,
    _parse_retry_after,
)
from custom_components.smart_envi.const import BASE_URL, ENDPOINTS, MAX_RETRY_DELAY

from .conftest import PASSWORD, USERNAME


async def test_authenticate_reports_server_message(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A rejected login surfaces Envi's msg/msgCode and never logs the password."""
    aioclient_mock.post(
        f"{BASE_URL}/{ENDPOINTS['auth_login']}",
        status=400,
        json={"msgCode": 5010, "msg": "Incorrect login credentials"},
    )
    client = EnviApiClient(async_get_clientsession(hass), USERNAME, PASSWORD)

    caplog.set_level(logging.DEBUG)
    with pytest.raises(
        EnviAuthenticationError, match="Incorrect login credentials"
    ) as exc:
        await client.authenticate()

    assert "HTTP 400" in str(exc.value)
    assert "5010" in str(exc.value)
    assert "Incorrect login credentials" in caplog.text
    assert PASSWORD not in caplog.text
    assert client.token is None


def _logged_in_client(hass: HomeAssistant) -> EnviApiClient:
    client = EnviApiClient(async_get_clientsession(hass), USERNAME, PASSWORD)
    client.token = "test-token"
    return client


async def test_schedule_list_without_schedules_is_empty(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A 400 with msgCode 5042 (API v1's answer for no schedules) is an empty list."""
    aioclient_mock.get(
        f"{BASE_URL}/{ENDPOINTS['schedule_list']}",
        status=400,
        json={
            "status": "error",
            "msgCode": 5042,
            "msg": "Press \u201c+\u201d button to create a new schedule",
        },
    )

    assert await _logged_in_client(hass).get_schedule_list() == []
    assert "ERROR" not in caplog.text


async def test_empty_schedule_list(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """API v2 answers an account with no schedules with an empty list."""
    aioclient_mock.get(
        f"{BASE_URL}/{ENDPOINTS['schedule_list']}",
        json={
            "status": "success",
            "statusCode": 200,
            "msgCode": 1040,
            "msg": "Schedule list fetched successfully",
            "data": [],
        },
    )

    assert await _logged_in_client(hass).get_schedule_list() == []


async def test_uses_api_v2() -> None:
    """Every call goes to API v2, as the Envi app's do."""
    assert BASE_URL == "https://app-apis.enviliving.com/apis/v2"


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ([{"id": 47, "name": "Heater"}, {"id": 48}], ["47", "48"]),
        ([{"name": "No id"}, {"id": 48}], ["48"]),
        ([], []),
    ],
)
async def test_device_list(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, data, expected
) -> None:
    """Ids come back as strings; entries without one are skipped."""
    aioclient_mock.get(
        f"{BASE_URL}/{ENDPOINTS['device_list']}",
        json={"status": "success", "data": data},
    )

    assert await _logged_in_client(hass).fetch_all_device_ids() == expected


@pytest.mark.parametrize(
    "body",
    [
        {"status": "success"},
        {"status": "success", "data": None},
        {"status": "success", "data": {"devices": [{"id": 47}]}},
        {"status": "success", "data": [{"device_id": 47}]},
        {"status": "success", "data": ["47"]},
    ],
)
async def test_unreadable_device_list_raises(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, body: dict
) -> None:
    """A list in an unexpected format is an error, not an account with no heaters."""
    aioclient_mock.get(f"{BASE_URL}/{ENDPOINTS['device_list']}", json=body)

    with pytest.raises(EnviApiError, match="Invalid device list format"):
        await _logged_in_client(hass).fetch_all_device_ids()


async def test_schedule_list_other_bad_request_still_raises(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Only the no-schedules answer is treated as an empty list."""
    aioclient_mock.get(
        f"{BASE_URL}/{ENDPOINTS['schedule_list']}",
        status=400,
        json={"status": "error", "msgCode": 4000, "msg": "Something else"},
    )

    with pytest.raises(EnviApiError, match="Something else") as exc:
        await _logged_in_client(hass).get_schedule_list()
    assert exc.value.msg_code == 4000


@pytest.mark.parametrize("status", [429, 500, 503])
async def test_login_outage_is_not_an_auth_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status: int
) -> None:
    """Envi failing to answer a login must not look like rejected credentials."""
    aioclient_mock.post(
        f"{BASE_URL}/{ENDPOINTS['auth_login']}",
        status=status,
        json={"msg": "Service unavailable"},
    )
    client = EnviApiClient(async_get_clientsession(hass), USERNAME, PASSWORD)

    with pytest.raises(EnviApiError) as exc:
        await client.authenticate()
    assert not isinstance(exc.value, EnviAuthenticationError)


async def test_login_network_error_is_not_an_auth_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A network failure during login is a connection problem, not bad credentials."""
    aioclient_mock.post(
        f"{BASE_URL}/{ENDPOINTS['auth_login']}", exc=aiohttp.ClientError("boom")
    )
    client = EnviApiClient(async_get_clientsession(hass), USERNAME, PASSWORD)

    with pytest.raises(EnviApiError) as exc:
        await client.authenticate()
    assert not isinstance(exc.value, EnviAuthenticationError)


def test_parse_retry_after() -> None:
    """Retry-After is read as seconds or as an HTTP date."""
    now = datetime.now(UTC)
    assert _parse_retry_after("7", 2) == 7
    assert _parse_retry_after(None, 2) == 2
    assert _parse_retry_after("", 2) == 2
    assert _parse_retry_after("soon", 2) == 2
    assert _parse_retry_after(format_datetime(now - timedelta(minutes=1), usegmt=True), 2) == 0
    in_30s = _parse_retry_after(format_datetime(now + timedelta(seconds=30), usegmt=True), 2)
    assert 25 <= in_30s <= 30


async def test_rate_limit_with_http_date_retry_after(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A Retry-After date is waited out instead of crashing the request."""
    retry_at = datetime.now(UTC) + timedelta(seconds=30)
    aioclient_mock.get(
        f"{BASE_URL}/{ENDPOINTS['schedule_list']}",
        status=429,
        headers={"Retry-After": format_datetime(retry_at, usegmt=True)},
    )

    with (
        patch("custom_components.smart_envi.api.asyncio.sleep", new=AsyncMock()) as sleep,
        pytest.raises(EnviApiError, match="Rate limited"),
    ):
        await _logged_in_client(hass).get_schedule_list()

    assert sleep.await_count > 0
    for call in sleep.await_args_list:
        assert 0 < call.args[0] <= min(30, MAX_RETRY_DELAY)
