import asyncio
import base64
import json
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import aiohttp
from aiohttp import ClientError, ClientTimeout

from .const import (
    BASE_URL,
    ENDPOINTS,
    MAX_RETRIES,
    INITIAL_RETRY_DELAY,
    MAX_RETRY_DELAY,
    NO_SCHEDULES_MSG_CODE,
)

_LOGGER = logging.getLogger(__name__)

# Retry configuration
RETRYABLE_STATUS_CODES = (429, 500, 502, 503, 504)  # Rate limit and server errors
RETRYABLE_EXCEPTIONS = (aiohttp.ClientError, asyncio.TimeoutError)


def _parse_retry_after(value: str | None, default: float) -> float:
    """Return the wait in seconds that a Retry-After header asks for.

    The header is either a number of seconds or an HTTP date. Anything
    missing or unreadable gives the default.
    """
    if not value:
        return default
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return default
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def _redact_sensitive_data(text: str) -> str:
    """Redact sensitive data like tokens from log output.
    
    Args:
        text: Text to redact
        
    Returns:
        Text with sensitive values replaced by [REDACTED]
    """
    # Redact JWT tokens (long base64 strings after "token":)
    text = re.sub(r'"token"\s*:\s*"[^"]{20,}"', '"token": "[REDACTED]"', text)
    # Redact any long alphanumeric strings that look like tokens
    text = re.sub(r'\b[A-Za-z0-9_-]{40,}\b', '[REDACTED]', text)
    return text


def parse_api_bool(value, default: bool) -> bool:
    """Read an Envi on/off setting such as child_lock_setting or freeze_protect_setting.

    These are plain booleans: false means the feature is off, as the Envi app
    shows it. Accepts bool, 0/1 and "true"/"false"; None or anything else
    gives the default.
    """
    if isinstance(value, bool):
        return value
    if value in (1, "1", "true", "True"):
        return True
    if value in (0, "0", "false", "False"):
        return False
    return default


NIGHT_LIGHT_MODES = ("auto", "on", "off")
NIGHT_LIGHT_MIN_BRIGHTNESS = 1
NIGHT_LIGHT_MAX_BRIGHTNESS = 100


def night_light_mode(setting: dict | None) -> str | None:
    """Return a night_light_setting's mode: "auto", "on", "off", or None if unclear.

    Envi reports the mode as three flags, exactly one of them true.
    """
    if not isinstance(setting, dict):
        return None
    active = [mode for mode in NIGHT_LIGHT_MODES if setting.get(mode) is True]
    return active[0] if len(active) == 1 else None


def build_night_light_setting(
    current: dict | None,
    mode: str | None = None,
    brightness: int | None = None,
    color: tuple[int, int, int] | None = None,
) -> dict:
    """Build the full body for a night light change, as the Envi app sends it.

    Envi expects all five fields every time, so anything not being changed is
    taken from the current setting. Brightness is clamped to 1-100 and each
    colour channel to 0-255.
    """
    current = current if isinstance(current, dict) else {}
    mode = mode or night_light_mode(current) or "off"
    if mode not in NIGHT_LIGHT_MODES:
        raise ValueError(f"Unknown night light mode: {mode}")

    if brightness is None:
        brightness = current.get("brightness", NIGHT_LIGHT_MAX_BRIGHTNESS)
    brightness = max(
        NIGHT_LIGHT_MIN_BRIGHTNESS, min(NIGHT_LIGHT_MAX_BRIGHTNESS, int(brightness))
    )

    if color is None:
        old = current.get("color") if isinstance(current.get("color"), dict) else {}
        color = (old.get("r", 255), old.get("g", 255), old.get("b", 255))
    r, g, b = (max(0, min(255, int(channel))) for channel in color)

    return {
        **{flag: flag == mode for flag in NIGHT_LIGHT_MODES},
        "brightness": brightness,
        "color": {"r": r, "g": g, "b": b},
    }


class EnviApiError(Exception):
    """Base exception for Envi API errors.

    msg_code is Envi's msgCode for the failure, when the response had one.
    """

    def __init__(self, message: str = "", msg_code: int | str | None = None) -> None:
        super().__init__(message)
        self.msg_code = msg_code


class EnviAuthenticationError(EnviApiError):
    """Raised when authentication fails."""
    pass


class EnviDeviceError(EnviApiError):
    """Raised when device operations fail."""
    pass


class EnviApiClient:
    def __init__(
        self, 
        session: aiohttp.ClientSession, 
        username: str, 
        password: str,
        api_timeout: int = 15
    ):
        """Initialize Envi API client.
        
        Args:
            session: aiohttp session
            username: Envi account username
            password: Envi account password
            api_timeout: API request timeout in seconds (default: 15)
        """
        self.session = session
        self.username = username
        self.password = password
        self.base_url = BASE_URL
        self.token: str | None = None
        self.token_expires: datetime | None = None
        self._refresh_lock = asyncio.Lock()
        self.timeout = ClientTimeout(total=api_timeout)

    async def authenticate(self) -> None:
        """Authenticate with the Envi API and obtain an access token.
        
        Creates a unique device_id for each authentication attempt to avoid
        conflicts. The token expiration is parsed from the JWT token if available,
        otherwise defaults to 365 days.
        
        Raises:
            EnviAuthenticationError: If Envi rejects the credentials
            EnviApiError: If Envi can't be reached or answers with a 429 or 5xx
        """
        fresh_device_id = f"ha_{uuid.uuid4().hex}"
        payload = {
            "username": self.username,
            "password": self.password,
            "login_type": 1,
            "device_id": fresh_device_id,
            "device_type": "homeassistant",
        }
        url = f"{self.base_url}/{ENDPOINTS['auth_login']}"
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "HomeAssistant-Envi/1.0",
        }
        _LOGGER.debug("Envi login attempt - device_id: %s", fresh_device_id)
        try:
            async with self.session.post(url, json=payload, headers=headers, timeout=self.timeout) as resp:
                resp_text = await resp.text()
                _LOGGER.debug("Envi login HTTP %s - %s", resp.status, _redact_sensitive_data(resp_text[:500]))
                if resp.status != 200:
                    # The body is e.g. {"msgCode":5010,"msg":"Incorrect login credentials"};
                    # surface msg/msgCode only, never the request payload (it holds the password).
                    try:
                        body = json.loads(resp_text)
                    except ValueError:
                        body = {}
                    if not isinstance(body, dict):
                        body = {}
                    msg = body.get("msg") or "no message"
                    msg_code = body.get("msgCode")
                    message = f"Login failed (HTTP {resp.status}, msgCode {msg_code}): {msg}"
                    # A 429 or 5xx means Envi couldn't answer, not that the
                    # credentials are wrong, so it must not trigger reauth.
                    if resp.status == 429 or resp.status >= 500:
                        raise EnviApiError(message, msg_code)
                    raise EnviAuthenticationError(message, msg_code)
                data = json.loads(resp_text)
                if data.get("status") != "success":
                    msg = data.get("msg", "unknown error")
                    raise EnviAuthenticationError(f"Envi rejected login: {msg}")
                token = data["data"]["token"]
                self.token = token
                jwt_exp = self._parse_jwt_expiry(token) if token else None
                self.token_expires = jwt_exp or (datetime.now(timezone.utc) + timedelta(hours=24))
                _LOGGER.info(
                    "Envi login successful - token valid until %s",
                    self.token_expires.strftime("%Y-%m-%d %H:%M"),
                )
        except EnviApiError as err:
            # Keep the server's reason instead of hiding it behind a generic message.
            self.token = None
            self.token_expires = None
            _LOGGER.error("Envi authentication failed: %s", err)
            raise
        except Exception as err:
            # Network errors, timeouts and unreadable answers: Envi couldn't be
            # reached, which says nothing about the credentials.
            self.token = None
            self.token_expires = None
            _LOGGER.error("Envi authentication failed", exc_info=True)
            raise EnviApiError(f"Could not log in to Envi: {err}") from err

    def _parse_jwt_expiry(self, token: str) -> datetime | None:
        """Extract real expiry from JWT token."""
        try:
            payload_part = token.split(".")[1]
            payload_part += "=" * (-len(payload_part) % 4)
            claims = json.loads(base64.urlsafe_b64decode(payload_part))
            exp = claims.get("exp")
            if exp:
                return datetime.fromtimestamp(int(exp), tz=timezone.utc)
        except Exception as e:
            _LOGGER.debug("Failed to parse JWT expiry: %s", e)
        return None

    def _validate_response(self, data: dict, endpoint: str) -> None:
        """Validate API response structure.
        
        Args:
            data: Response data dictionary
            endpoint: API endpoint name for error context
            
        Raises:
            EnviApiError: If response structure is invalid
        """
        if not isinstance(data, dict):
            raise EnviApiError(f"Invalid response format from {endpoint}: expected dict, got {type(data).__name__}")
        
        # For device list endpoint, check for 'data' key
        if "device/list" in endpoint:
            if "data" not in data:
                _LOGGER.warning("Device list response missing 'data' key: %s", data.keys())
        
        # For device endpoints, check for 'data' key
        if endpoint.startswith("device/") and not endpoint.endswith("/list"):
            if "data" not in data:
                _LOGGER.warning("Device response missing 'data' key: %s", data.keys())

    async def _request(self, method: str, endpoint: str, **kwargs) -> dict:
        """Internal request with automatic token refresh, retry logic, and error handling.
        
        Implements:
        - Automatic token refresh
        - Retry with exponential backoff for transient errors
        - Rate limiting protection (429 handling)
        - Comprehensive error handling
        """
        if self.token is None:
            await self.authenticate()

        if (
            self.token_expires
            and datetime.now(timezone.utc) >= self.token_expires - timedelta(minutes=5)
        ):
            async with self._refresh_lock:
                if datetime.now(timezone.utc) >= self.token_expires - timedelta(minutes=5):
                    await self.authenticate()

        headers = kwargs.pop("headers", {}) or {}
        headers.update({
            "Authorization": f"Bearer {self.token}",
            "Accept": "application/json",
        })
        kwargs["headers"] = headers
        url = f"{self.base_url}/{endpoint}"

        # Retry loop with exponential backoff
        last_exception = None
        for attempt in range(MAX_RETRIES + 1):
            try:
                async with self.session.request(method.upper(), url, timeout=self.timeout, **kwargs) as resp:
                    # Handle authentication errors (always retry once)
                    if resp.status in (401, 403):
                        if attempt == 0:  # Only retry auth errors once
                            _LOGGER.info("Token expired - refreshing automatically")
                            async with self._refresh_lock:
                                await self.authenticate()
                                headers["Authorization"] = f"Bearer {self.token}"
                                kwargs["headers"] = headers
                            continue  # Retry the request
                        else:
                            _LOGGER.error("Authentication failed after retry")
                            self.token = None
                            self.token_expires = None
                            raise EnviAuthenticationError("Authentication failed")
                    
                    # Handle rate limiting (429)
                    if resp.status == 429:
                        retry_after = _parse_retry_after(
                            resp.headers.get("Retry-After"),
                            INITIAL_RETRY_DELAY * (2 ** attempt),
                        )
                        if attempt < MAX_RETRIES:
                            _LOGGER.warning(
                                "Rate limited (429). Retrying after %s seconds (attempt %s/%s)",
                                retry_after, attempt + 1, MAX_RETRIES + 1
                            )
                            await asyncio.sleep(min(retry_after, MAX_RETRY_DELAY))
                            continue
                        else:
                            _LOGGER.error("Rate limited (429) - max retries exceeded")
                            raise EnviApiError("Rate limited - too many requests")
                    
                    # Handle server errors (retryable)
                    if resp.status in RETRYABLE_STATUS_CODES:
                        if attempt < MAX_RETRIES:
                            delay = min(INITIAL_RETRY_DELAY * (2 ** attempt), MAX_RETRY_DELAY)
                            _LOGGER.warning(
                                "Server error %s. Retrying after %s seconds (attempt %s/%s)",
                                resp.status, delay, attempt + 1, MAX_RETRIES + 1
                            )
                            await asyncio.sleep(delay)
                            continue
                        else:
                            _LOGGER.error("Server error %s - max retries exceeded", resp.status)
                            resp.raise_for_status()
                    
                    # Don't raise on 400 - we want to handle it ourselves
                    if resp.status == 400:
                        data = await resp.json()
                        msg = data.get("msg", "Bad Request")
                        msg_code = data.get("msgCode", "unknown")
                        # Callers log it: some 400s are expected answers (see get_schedule_list)
                        _LOGGER.debug("API returned 400 Bad Request: %s (code: %s)", msg, msg_code)
                        raise EnviApiError(f"Bad Request: {msg} (code: {msg_code})", msg_code=msg_code)
                    
                    resp.raise_for_status()
                    data = await resp.json()
                    
                    # Validate response structure. Only reads carry 'data': a
                    # successful write answers with just status and msg.
                    if method.upper() == "GET":
                        self._validate_response(data, endpoint)
                    
                    # Check API-level success status (some endpoints may not use status field)
                    api_status = data.get("status")
                    if api_status is not None and api_status != "success":
                        msg = data.get("msg", "Unknown error")
                        msg_code = data.get("msgCode", "unknown")
                        _LOGGER.warning("API returned error: %s (code: %s)", msg, msg_code)
                        raise EnviApiError(f"API error: {msg} (code: {msg_code})", msg_code=msg_code)
                    
                    return data
                    
            except RETRYABLE_EXCEPTIONS as err:
                last_exception = err
                if attempt < MAX_RETRIES:
                    delay = min(INITIAL_RETRY_DELAY * (2 ** attempt), MAX_RETRY_DELAY)
                    _LOGGER.warning(
                        "Network error during API request: %s. Retrying after %s seconds (attempt %s/%s)",
                        err, delay, attempt + 1, MAX_RETRIES + 1
                    )
                    await asyncio.sleep(delay)
                    continue
                else:
                    _LOGGER.error("Network error - max retries exceeded: %s", err)
                    raise EnviApiError(f"Network error: {err}") from err
            except json.JSONDecodeError as err:
                _LOGGER.error("Invalid JSON response from API: %s", err)
                raise EnviApiError("Invalid response from API") from err
        
        # If we exhausted retries, raise the last exception
        if last_exception:
            raise EnviApiError(f"Request failed after {MAX_RETRIES + 1} attempts: {last_exception}") from last_exception
        raise EnviApiError("Request failed - unknown error")

    def _validate_device_id(self, device_id: str) -> str:
        """Validate and normalize device ID.
        
        Args:
            device_id: Device identifier to validate
            
        Returns:
            Normalized device ID string
            
        Raises:
            EnviDeviceError: If device_id is invalid
        """
        if not device_id:
            raise EnviDeviceError("Device ID cannot be empty")
        if not isinstance(device_id, str):
            device_id = str(device_id)
        device_id = device_id.strip()
        if not device_id:
            raise EnviDeviceError("Device ID cannot be empty")
        return device_id

    async def fetch_all_device_ids(self) -> list[str]:
        """Fetch all device IDs with validation.

        Raises:
            EnviApiError: If the answer isn't a list of devices with ids. An
                empty list means the account has no heaters, so an answer that
                can't be read must not be reported as one.
        """
        data = await self._request("GET", ENDPOINTS["device_list"])
        device_list = data.get("data")

        if not isinstance(device_list, list):
            raise EnviApiError(
                f"Invalid device list format: expected list, got {type(device_list).__name__}"
            )

        device_ids = []
        for device in device_list:
            if not isinstance(device, dict):
                _LOGGER.warning("Invalid device entry: expected dict, got %s", type(device).__name__)
                continue
            device_id = device.get("id")
            if device_id:
                device_ids.append(str(device_id))
            else:
                _LOGGER.warning("Device entry missing 'id' field: %s", device)

        if device_list and not device_ids:
            raise EnviApiError("Invalid device list format: no entry has an id")
        return device_ids

    async def get_device_state(self, device_id: str) -> dict:
        """Get device state with validation."""
        device_id = self._validate_device_id(device_id)
        endpoint = ENDPOINTS["device_get"].format(device_id=device_id)
        data = await self._request("GET", endpoint)
        device_data = data.get("data", {})
        
        if not isinstance(device_data, dict):
            _LOGGER.error("Invalid device data format for device %s: expected dict, got %s", device_id, type(device_data).__name__)
            return {}
        
        # Validate required fields
        if "id" not in device_data and "serial_no" not in device_data:
            _LOGGER.warning("Device data missing identifier fields: %s", list(device_data.keys()))
        
        return device_data

    async def update_device(self, device_id: str, payload: dict) -> dict:
        """Update device temperature and/or state."""
        device_id = self._validate_device_id(device_id)
        endpoint = ENDPOINTS["device_update"].format(device_id=device_id)
        return await self._request("PATCH", endpoint, json=payload)

    async def set_temperature(self, device_id: str, temperature: float) -> dict:
        """Set target temperature for a device.
        
        Args:
            device_id: Device identifier
            temperature: Target temperature in the device's configured unit
            
        Returns:
            API response dictionary
            
        Raises:
            EnviApiError: If the API request fails
            EnviDeviceError: If device-specific error occurs
        """
        device_id = self._validate_device_id(device_id)
        endpoint = ENDPOINTS["device_update"].format(device_id=device_id)
        return await self._request("PATCH", endpoint, json={"temperature": temperature})

    async def set_state(self, device_id: str, state: int) -> dict:
        """Set device state (on/off).
        
        Args:
            device_id: Device identifier
            state: Device state (1 = on, 0 = off)
            
        Returns:
            API response dictionary
            
        Raises:
            EnviApiError: If the API request fails
            EnviDeviceError: If device-specific error occurs
        """
        device_id = self._validate_device_id(device_id)
        endpoint = ENDPOINTS["device_update"].format(device_id=device_id)
        return await self._request("PATCH", endpoint, json={"state": state})

    async def set_mode(self, device_id: str, mode: int) -> dict:
        """Set device mode (1 = heat, 3 = auto, etc.)."""
        device_id = self._validate_device_id(device_id)
        endpoint = ENDPOINTS["device_update"].format(device_id=device_id)
        return await self._request("PATCH", endpoint, json={"mode": mode})

    # Schedule Management
    async def get_schedule_list(self) -> list[dict]:
        """Get list of all schedules.
        
        Returns:
            List of schedule dictionaries, each containing:
            - id: Schedule ID
            - device_id: Associated device ID
            - name: Schedule name
            - enabled: Whether schedule is enabled
            - temperature: Target temperature
            - trigger_time: Time when schedule activates
            - day: Day of week (if applicable)
        """
        try:
            data = await self._request("GET", ENDPOINTS["schedule_list"])
        except EnviApiError as err:
            # API v1 answered an account without schedules with a 400
            if str(err.msg_code) == str(NO_SCHEDULES_MSG_CODE):
                return []
            raise
        schedule_list = data.get("data", [])
        if not isinstance(schedule_list, list):
            _LOGGER.warning("Invalid schedule list format: expected list, got %s", type(schedule_list).__name__)
            return []
        return schedule_list

    async def get_schedule(self, schedule_id: int) -> dict:
        """Get a specific schedule by ID.
        
        Args:
            schedule_id: Schedule ID to retrieve
            
        Returns:
            Schedule dictionary with schedule details
            
        Raises:
            EnviDeviceError: If schedule is not found
        """
        schedules = await self.get_schedule_list()
        for schedule in schedules:
            if isinstance(schedule, dict) and schedule.get("id") == schedule_id:
                return schedule
        raise EnviDeviceError(f"Schedule {schedule_id} not found")

    # Device Settings
    async def get_night_light_setting(self, device_id: str) -> dict:
        """Get night light settings for a device."""
        device_data = await self.get_device_state(device_id)
        return device_data.get("night_light_setting", {})

    async def set_night_light_setting(self, device_id: str, setting: dict) -> dict:
        """Send a full night light setting (see build_night_light_setting)."""
        device_id = self._validate_device_id(device_id)
        endpoint = ENDPOINTS["night_light"].format(device_id=device_id)
        return await self._request("PATCH", endpoint, json=setting)

    # The pilot light and display setters below send to update-temperature,
    # which only accepts temperature and state (msgCode 5011 for anything
    # else), so they don't work. Their real endpoints aren't known yet;
    # nothing calls them.
    async def get_pilot_light_setting(self, device_id: str) -> dict:
        """Get pilot light settings for a device."""
        device_data = await self.get_device_state(device_id)
        return device_data.get("pilot_light_setting", {})

    async def set_pilot_light_setting(
        self, device_id: str, brightness: int | None = None,
        always_on: bool | None = None, auto_dim: bool | None = None, auto_dim_time: int | None = None
    ) -> dict:
        """Update pilot light settings."""
        current = await self.get_pilot_light_setting(device_id)
        payload = {
            "brightness": brightness if brightness is not None else current.get("brightness"),
            "always_on": always_on if always_on is not None else current.get("always_on"),
            "auto_dim": auto_dim if auto_dim is not None else current.get("auto_dim"),
            "auto_dim_time": auto_dim_time if auto_dim_time is not None else current.get("auto_dim_time"),
        }
        # Use the working update endpoint
        endpoint = ENDPOINTS["device_update"].format(device_id=device_id)
        return await self._request("PATCH", endpoint, json={"pilot_light_setting": payload})

    async def get_display_setting(self, device_id: str) -> dict:
        """Get display settings for a device."""
        device_data = await self.get_device_state(device_id)
        return device_data.get("display_setting", {})

    async def set_display_setting(
        self, device_id: str, display_brightness: dict | None = None, timeout: dict | None = None
    ) -> dict:
        """Update display settings."""
        current = await self.get_display_setting(device_id)
        payload = {
            "display_brightness": display_brightness if display_brightness else current.get("display_brightness"),
            "timeout": timeout if timeout else current.get("timeout"),
        }
        # Use the working update endpoint
        endpoint = ENDPOINTS["device_update"].format(device_id=device_id)
        return await self._request("PATCH", endpoint, json={"display_setting": payload})

    # Utility Methods
    async def get_device_full_info(self, device_id: str) -> dict:
        """Get complete device information including all settings."""
        return await self.get_device_state(device_id)

    def convert_temperature(self, temperature: float, from_unit: str, to_unit: str) -> float:
        """Convert temperature between Celsius and Fahrenheit.
        
        Args:
            temperature: Temperature value to convert
            from_unit: Source unit ("C" or "F")
            to_unit: Target unit ("C" or "F")
            
        Returns:
            Converted temperature value
            
        Raises:
            ValueError: If from_unit or to_unit is not "C" or "F"
        """
        # Validate and normalize unit strings
        from_unit_upper = from_unit.upper().strip()
        to_unit_upper = to_unit.upper().strip()
        
        valid_units = {"C", "F"}
        if from_unit_upper not in valid_units:
            raise ValueError(f"Invalid source unit '{from_unit}'. Must be 'C' or 'F'")
        if to_unit_upper not in valid_units:
            raise ValueError(f"Invalid target unit '{to_unit}'. Must be 'C' or 'F'")
        
        # No conversion needed
        if from_unit_upper == to_unit_upper:
            return temperature
        
        # Perform conversion
        if from_unit_upper == "C" and to_unit_upper == "F":
            return (temperature * 9/5) + 32
        else:  # from_unit_upper == "F" and to_unit_upper == "C"
            return (temperature - 32) * 5/9

    async def test_connection(self) -> bool:
        """Test API connection."""
        try:
            await self.fetch_all_device_ids()
            return True
        except Exception:
            return False
