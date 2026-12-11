"""DataUpdateCoordinator for Smart Envi integration."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    EnviApiClient,
    EnviApiError,
    EnviAuthenticationError,
    EnviDeviceError,
    build_night_light_setting,
)
from .const import DOMAIN, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

# Schedules change rarely, so fetch them less often than device state.
SCHEDULE_REFRESH_INTERVAL = timedelta(minutes=10)


class EnviDataUpdateCoordinator(DataUpdateCoordinator):
    """Class to manage fetching Envi device data."""

    def __init__(
        self, 
        hass: HomeAssistant, 
        client: EnviApiClient, 
        entry_id: str,
        scan_interval: timedelta | None = None
    ) -> None:
        """Initialize the coordinator.
        
        Args:
            hass: Home Assistant instance
            client: Envi API client
            entry_id: Config entry ID
            scan_interval: Update interval (defaults to SCAN_INTERVAL constant)
        """
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=scan_interval or SCAN_INTERVAL,
        )
        self.client = client
        self.entry_id = entry_id
        self.device_data: dict[str, dict] = {}
        self.device_ids: list[str] = []
        # Heaters whose cached data is old because their last read failed
        self._unread_device_ids: set[str] = set()
        # Heaters that had entities made for them when the integration started:
        # those it could read then. None until the first read succeeds.
        self._known_device_ids: set[str] | None = None
        self.schedules: dict[int, dict] = {}
        self._schedules_fetched_at: datetime | None = None
        self._schedules_failing = False

    async def _async_update_data(self) -> dict[str, dict]:
        """Fetch data from Envi API.

        This method fetches device IDs first, then fetches data for all devices
        in parallel. If some devices fail, the others still update; the failed ones
        keep their cached data but show as unavailable (see is_device_current).

        Returns:
            Dictionary mapping device_id to device data
            
        Raises:
            ConfigEntryAuthFailed: If Envi rejects the stored credentials
            UpdateFailed: If API errors occur, or no heater could be read
        """
        try:
            # Always fetch device IDs first to handle new devices
            device_ids_raw = await self.client.fetch_all_device_ids()
            # Ensure all device IDs are strings
            device_ids = [str(did) for did in device_ids_raw]
            _LOGGER.debug("Fetched %s device IDs: %s", len(device_ids), device_ids)
            
            if not device_ids:
                raise UpdateFailed("No devices found in Envi account")
            
            # Update device_ids list
            self.device_ids = device_ids

            # Fetch data for all devices in parallel using asyncio.gather
            device_data = {}
            tasks = []
            for device_id in device_ids:
                tasks.append(self._fetch_device_data_safe(device_id))
            
            results = await asyncio.gather(*tasks, return_exceptions=True)
            
            # Process results and handle failures gracefully
            successful_updates = 0
            failed_devices = []
            for i, device_id in enumerate(device_ids):
                result = results[i]
                if isinstance(result, Exception):
                    exc_type = type(result).__name__
                    exc_msg = str(result)
                    failed_devices.append((device_id, exc_type, exc_msg))
                    # Warn when a heater first fails, not on every poll after
                    first = device_id not in self._unread_device_ids
                    _LOGGER.log(
                        logging.WARNING if first else logging.DEBUG,
                        "Could not read heater %s: %s: %s",
                        device_id,
                        exc_type,
                        exc_msg,
                        exc_info=None if isinstance(result, EnviApiError) else result,
                    )
                    # Keep previous data: it still says which heater this is
                    if device_id in self.device_data:
                        device_data[device_id] = self.device_data[device_id]
                else:
                    device_data[device_id] = result
                    successful_updates += 1
                    if device_id in self._unread_device_ids:
                        _LOGGER.info("Heater %s can be read again", device_id)

            _LOGGER.debug(
                "Update completed with %s successful and %s failed devices",
                successful_updates,
                len(failed_devices),
            )

            # Store the data
            self.device_data = device_data
            self._unread_device_ids = {device_id for device_id, _, _ in failed_devices}

            if not successful_updates:
                _, exc_type, exc_msg = failed_devices[0]
                raise UpdateFailed(f"Could not read any heater: {exc_type}: {exc_msg}")

            self._async_reload_for_new_heaters(set(device_ids) - self._unread_device_ids)
            await self._async_refresh_schedules()

            return device_data

        except UpdateFailed:
            raise
        except EnviAuthenticationError as err:
            # Envi rejected the stored credentials (e.g. the password was
            # changed): ask the user to log in again instead of retrying.
            raise ConfigEntryAuthFailed(f"Authentication failed: {err}") from err
        except EnviApiError as err:
            # Home Assistant logs this once, and again when updates recover
            raise UpdateFailed(f"API error: {err}") from err
        except Exception as err:
            if self.last_update_success:
                _LOGGER.exception("Unexpected error during update")
            raise UpdateFailed(f"Unexpected error: {err}") from err

    def _async_reload_for_new_heaters(self, read_ids: set[str]) -> None:
        """Reload the integration when a heater it has no entities for can be read.

        Entities are made when the integration starts, so a reload adds them for
        a heater added in the Envi app. A heater removed and re-added there gets
        a new Envi id, so it reloads too; setup then moves its entities over.
        A heater that can't be read yet is left until it can.
        """
        if self._known_device_ids is None:
            self._known_device_ids = read_ids
            return
        new_ids = read_ids - self._known_device_ids
        if not new_ids:
            return
        self._known_device_ids |= new_ids
        _LOGGER.info(
            "Found heater %s, which has no entities yet; reloading to add them",
            ", ".join(sorted(new_ids)),
        )
        self.hass.config_entries.async_schedule_reload(self.entry_id)

    async def async_refresh_device(self, device_id: str) -> dict | None:
        """Manually refresh a specific device.
        
        This method fetches fresh data for a single device and updates the
        coordinator's cache. All entities listening to this coordinator will
        be notified of the update.
        
        Args:
            device_id: Device ID to refresh
            
        Returns:
            Updated device data dictionary, or None if refresh failed
        """
        device_id_str = str(device_id)
        try:
            data = await self.client.get_device_state(device_id_str)
            
            # Validate data
            if not data or not isinstance(data, dict):
                _LOGGER.warning("Invalid data received for device %s", device_id_str)
                return None
            
            self.device_data[device_id_str] = data
            self._unread_device_ids.discard(device_id_str)
            # Notify listeners that this device's data changed
            self.async_update_listeners()
            _LOGGER.debug("Successfully refreshed device %s", device_id_str)
            return data
        except EnviAuthenticationError as err:
            _LOGGER.error("Authentication failed while refreshing device %s: %s", device_id_str, err)
            return None
        except EnviApiError as err:
            _LOGGER.error("API error refreshing device %s: %s", device_id_str, err)
            return None
        except Exception as err:
            _LOGGER.error("Unexpected error refreshing device %s: %s", device_id_str, err, exc_info=True)
            return None

    async def _fetch_device_data_safe(self, device_id: str) -> dict:
        """Fetch device data and check that it is usable.
        
        This method is used by the coordinator to fetch individual device data
        in parallel. The coordinator logs and handles anything it raises
        (keeping cached data for failed devices).
        
        Args:
            device_id: Device ID to fetch data for
            
        Returns:
            Device data dictionary
            
        Raises:
            EnviDeviceError: If device data is invalid or device-specific error occurs
            EnviApiError: If API error occurs (retries handled by API client)
            Exception: For unexpected errors
        """
        device_id_str = str(device_id)
        data = await self.client.get_device_state(device_id_str)
        if not data or not isinstance(data, dict):
            raise EnviDeviceError(f"Invalid data for device {device_id_str}")
        _LOGGER.debug("Fetched data for device %s: %s", device_id_str, data.get("name", "Unknown"))
        return data

    async def _async_refresh_schedules(self) -> None:
        """Refresh the schedule list if it is stale. Failures keep the old list."""
        now = dt_util.utcnow()
        if (
            self._schedules_fetched_at is not None
            and now - self._schedules_fetched_at < SCHEDULE_REFRESH_INTERVAL
        ):
            return
        try:
            schedules = await self.client.get_schedule_list()
        except EnviApiError as err:
            _LOGGER.log(
                logging.DEBUG if self._schedules_failing else logging.WARNING,
                "Could not refresh schedules, keeping previous list: %s",
                err,
            )
            self._schedules_failing = True
            return
        self._schedules_failing = False
        self.schedules = {
            s["id"]: s for s in schedules if isinstance(s, dict) and s.get("id") is not None
        }
        self._schedules_fetched_at = now

    def get_device_schedule(self, device_id: str) -> dict | None:
        """Return the full schedule assigned to a device, if any."""
        data = self.get_device_data(device_id) or {}
        schedule = data.get("schedule")
        if not isinstance(schedule, dict):
            return None
        return self.schedules.get(schedule.get("schedule_id"))

    async def async_set_night_light(
        self,
        device_id: str,
        mode: str | None = None,
        brightness: int | None = None,
        color: tuple[int, int, int] | None = None,
    ) -> None:
        """Change a heater's night light and show the change straight away.

        The heater takes a few seconds to report a change, so once Envi accepts
        it the new setting goes into the cache and listeners are told; the next
        poll then confirms it.
        """
        device_id = str(device_id)
        data = self.get_device_data(device_id)
        if data is None:
            raise HomeAssistantError(f"No data for heater {device_id} yet")
        setting = build_night_light_setting(
            data.get("night_light_setting"), mode=mode, brightness=brightness, color=color
        )
        try:
            await self.client.set_night_light_setting(device_id, setting)
        except EnviApiError as err:
            raise HomeAssistantError(f"Failed to change the night light: {err}") from err
        self.device_data[device_id] = {**data, "night_light_setting": setting}
        self.async_set_updated_data(self.device_data)

    def is_device_current(self, device_id: str) -> bool:
        """Return whether a heater's data is from its latest read, not left over from an older one."""
        device_id = str(device_id)
        return device_id in self.device_data and device_id not in self._unread_device_ids

    def device_key(self, device_id: str) -> str:
        """Return the stable key for a heater: its serial number.

        Envi gives a heater a new device id whenever it is re-added in the Envi
        app, so entities and devices are keyed on the serial instead. Falls back
        to the device id when the serial isn't known yet.
        """
        data = self.get_device_data(device_id) or {}
        return str(data.get("serial_no") or device_id)

    def get_device_data(self, device_id: str) -> dict | None:
        """Get cached device data for a specific device.
        
        Args:
            device_id: Device ID to retrieve data for
            
        Returns:
            Cached device data dictionary, or None if device not found or not yet cached
        """
        return self.device_data.get(str(device_id))

