"""Custom services for Smart Envi integration."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry
from homeassistant.const import ATTR_ENTITY_ID

from .const import DOMAIN
from .api import EnviApiClient, EnviApiError, EnviDeviceError
from .schedule import event_temperature

if TYPE_CHECKING:
    from .coordinator import EnviDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)


def _get_device_id_from_entity(hass: HomeAssistant, entity_id: str) -> str | None:
    """Get device_id from entity using entity registry or fallback parsing.
    
    Args:
        hass: Home Assistant instance
        entity_id: Entity ID to look up
        
    Returns:
        Device ID string or None if not found
    """
    try:
        # Try using entity registry first (preferred method)
        registry = entity_registry.async_get(hass)
        if registry_entry := registry.async_get(entity_id):
            unique_id = registry_entry.unique_id
            # Extract the heater key from unique_id (format: "smart_envi_{key}")
            key = unique_id.removeprefix(f"{DOMAIN}_")
            # The key is the heater's serial; API calls need its current Envi id
            for name, coordinator in hass.data.get(DOMAIN, {}).items():
                if not name.startswith(f"{DOMAIN}_coordinator_"):
                    continue
                for device_id in coordinator.device_ids:
                    if coordinator.device_key(device_id) == key:
                        return device_id
            return key
    except Exception as e:
        _LOGGER.debug("Failed to get device_id from entity registry: %s", e)
    
    # Note: unique_id is only available from entity registry, not as a state attribute
    # No fallback needed as entity registry is the authoritative source
    return None


def _get_client_from_domain(hass: HomeAssistant) -> EnviApiClient | None:
    """Get the first available API client from domain data.
    
    Args:
        hass: Home Assistant instance
        
    Returns:
        EnviApiClient instance or None if not found
    """
    domain_data = hass.data.get(DOMAIN, {})
    for entry_id, client in domain_data.items():
        if entry_id != "services_setup" and isinstance(client, EnviApiClient):
            return client
    return None

async def async_setup_services(hass: HomeAssistant) -> None:
    """Set up custom services for Smart Envi integration."""
    
    async def refresh_all_heaters(call: ServiceCall) -> None:
        """Refresh all Smart Envi heaters."""
        _LOGGER.info("Refreshing all Smart Envi heaters")
        refreshed_count = 0
        failed_count = 0
        
        for entry_id, entry_client in hass.data.get(DOMAIN, {}).items():
            # The domain data also holds coordinators and the services flag
            if not isinstance(entry_client, EnviApiClient):
                continue
            try:
                coordinator_key = f"{DOMAIN}_coordinator_{entry_id}"
                coordinator = hass.data[DOMAIN].get(coordinator_key)
                if coordinator:
                    # Use coordinator to refresh all devices
                    await coordinator.async_refresh()
                    device_count = len(coordinator.device_ids)
                    refreshed_count += device_count
                    _LOGGER.info("Refreshed %s devices for entry %s", device_count, entry_id)
                else:
                    # Fallback to direct API calls if coordinator not available
                    client = hass.data[DOMAIN].get(entry_id)
                    if client:
                        device_ids = await client.fetch_all_device_ids()
                        for device_id in device_ids:
                            try:
                                await client.get_device_state(device_id)
                                refreshed_count += 1
                                _LOGGER.debug("Refreshed device %s", device_id)
                            except Exception as e:
                                failed_count += 1
                                _LOGGER.warning("Failed to refresh device %s: %s", device_id, e)
            except Exception as e:
                _LOGGER.error("Failed to refresh heaters for entry %s: %s", entry_id, e)
                failed_count += 1
        
        _LOGGER.info("Refresh complete: %s devices refreshed, %s failed", refreshed_count, failed_count)

    async def get_heater_schedule(call: ServiceCall) -> dict:
        """Get the current schedule for a Smart Envi heater.
        
        Args:
            call: Service call with entity_id
            
        Returns:
            Dictionary containing schedule information:
            - schedule_id: Schedule ID (if exists)
            - enabled: Whether schedule is enabled
            - name: Schedule name
            - times: List of schedule time entries (if available)
            - device_id: Associated device ID
            
        Raises:
            HomeAssistantError: If entity_id is missing, device_id cannot be determined,
                API client is unavailable, or schedule retrieval fails
        """
        entity_id = call.data.get(ATTR_ENTITY_ID)
        
        if not entity_id:
            raise HomeAssistantError("Entity ID is required")
        
        device_id = _get_device_id_from_entity(hass, entity_id)
        if not device_id:
            raise HomeAssistantError(f"Could not determine device_id for entity {entity_id}")
        
        client = _get_client_from_domain(hass)
        if not client:
            raise HomeAssistantError("Smart Envi integration not configured or API client unavailable")
        
        try:
            # Get device state to find schedule_id
            device_data = await client.get_device_state(device_id)
            schedule_info = device_data.get("schedule", {})
            
            schedule_id = None
            if isinstance(schedule_info, dict):
                schedule_id = schedule_info.get("schedule_id") or schedule_info.get("id")
            
            # If schedule_id exists, try to get full schedule details
            schedule_data = {
                "device_id": device_id,
                "schedule_id": schedule_id,
                "enabled": schedule_info.get("enabled", False) if isinstance(schedule_info, dict) else False,
                "name": schedule_info.get("name") or schedule_info.get("title") if isinstance(schedule_info, dict) else None,
                "temperature": event_temperature(schedule_info) if isinstance(schedule_info, dict) else None,
                "times": schedule_info.get("times", []) if isinstance(schedule_info, dict) else [],
            }
            
            # If we have a schedule_id, try to get more details from schedule list
            if schedule_id:
                try:
                    schedule_list = await client.get_schedule_list()
                    for schedule in schedule_list:
                        if isinstance(schedule, dict) and schedule.get("id") == schedule_id:
                            # Merge additional schedule details
                            schedule_data.update({
                                "enabled": schedule.get("enabled", schedule_data["enabled"]),
                                "name": schedule.get("name") or schedule_data["name"],
                                "temperature": schedule.get("temperature") or schedule_data["temperature"],
                                "times": schedule.get("times", schedule_data["times"]),
                                "trigger_time": schedule.get("trigger_time"),
                                "day": schedule.get("day"),
                            })
                            break
                except Exception as e:
                    _LOGGER.debug("Could not fetch full schedule details: %s", e)
                    # Continue with device state schedule info
            
            _LOGGER.debug("Retrieved schedule for %s", entity_id)
            return schedule_data
        except EnviApiError as e:
            _LOGGER.error("API error getting schedule for %s: %s", entity_id, e, exc_info=True)
            raise HomeAssistantError(f"Failed to get schedule: {e}") from e
        except Exception as e:
            _LOGGER.error("Failed to get schedule for %s: %s", entity_id, e, exc_info=True)
            raise HomeAssistantError(f"Failed to get schedule: {str(e)}") from e

    async def get_heater_status(call: ServiceCall) -> dict:
        """Get detailed status of a Smart Envi heater.
        
        Args:
            call: Service call with entity_id
            
        Returns:
            Dictionary containing device status information
            
        Raises:
            HomeAssistantError: If entity_id is missing, device_id cannot be determined,
                API client is unavailable, or status retrieval fails
        """
        entity_id = call.data.get(ATTR_ENTITY_ID)
        
        if not entity_id:
            raise HomeAssistantError("Entity ID is required")
        
        device_id = _get_device_id_from_entity(hass, entity_id)
        if not device_id:
            raise HomeAssistantError(f"Could not determine device_id for entity {entity_id}")
        
        client = _get_client_from_domain(hass)
        if not client:
            raise HomeAssistantError("Smart Envi integration not configured or API client unavailable")
        
        try:
            # Get full device info
            device_info = await client.get_device_full_info(device_id)
            
            # Log detailed status
            _LOGGER.info("Retrieved status for %s (device_id: %s)", entity_id, device_id)
            _LOGGER.debug("=== Status for %s ===", entity_id)
            _LOGGER.debug("Device ID: %s", device_id)
            _LOGGER.debug("Name: %s", device_info.get("name"))
            _LOGGER.debug("Serial: %s", device_info.get("serial_no"))
            _LOGGER.debug("Model: %s", device_info.get("model_no"))
            _LOGGER.debug("Firmware: %s", device_info.get("firmware_version"))
            _LOGGER.debug("Current Temp: %s°%s", device_info.get("ambient_temperature"), device_info.get("temperature_unit", "F"))
            _LOGGER.debug("Target Temp: %s°%s", device_info.get("current_temperature"), device_info.get("temperature_unit", "F"))
            _LOGGER.debug("State: %s", "ON" if device_info.get("state") == 1 else "OFF")
            _LOGGER.debug("Mode: %s", device_info.get("current_mode"))
            _LOGGER.debug("Schedule Active: %s", device_info.get("is_schedule_active"))
            _LOGGER.debug("Freeze Protect: %s", device_info.get("freeze_protect_setting"))
            _LOGGER.debug("Signal Strength: %s%%", device_info.get("signal_strength"))
            
            # Return status as service result (for use in automations)
            return {
                "device_id": device_id,
                "name": device_info.get("name"),
                "current_temperature": device_info.get("ambient_temperature"),
                "target_temperature": device_info.get("current_temperature"),
                "state": "on" if device_info.get("state") == 1 else "off",
                "mode": device_info.get("current_mode"),
                "firmware_version": device_info.get("firmware_version"),
                "signal_strength": device_info.get("signal_strength"),
            }
        except EnviApiError as e:
            _LOGGER.error("API error getting status for %s: %s", entity_id, e, exc_info=True)
            raise HomeAssistantError(f"Failed to get device status: {e}") from e
        except Exception as e:
            _LOGGER.error("Failed to get status for %s: %s", entity_id, e, exc_info=True)
            raise HomeAssistantError(f"Failed to get device status: {str(e)}") from e

    async def test_connection(call: ServiceCall) -> None:
        """Test connection to Smart Envi API.
        
        Args:
            call: Service call (no parameters required)
            
        Raises:
            HomeAssistantError: If no API clients are found or connection test fails
        """
        _LOGGER.info("Testing connection to Smart Envi API")
        found_client = False
        for entry_id, client in hass.data.get(DOMAIN, {}).items():
            if entry_id == "services_setup" or not isinstance(client, EnviApiClient):
                continue
            found_client = True
            try:
                is_connected = await client.test_connection()
                if is_connected:
                    _LOGGER.info("Connection test successful for entry %s", entry_id)
                else:
                    raise HomeAssistantError(f"Connection test failed for entry {entry_id}")
            except HomeAssistantError:
                raise
            except Exception as e:
                _LOGGER.exception("Connection test error for entry %s", entry_id)
                raise HomeAssistantError(f"Connection test failed for entry {entry_id}: {e!s}") from e
        
        if not found_client:
            raise HomeAssistantError("No Smart Envi API clients found. Please configure the integration first.")

    # Register all services
    hass.services.async_register(
        DOMAIN,
        "refresh_all",
        refresh_all_heaters,
        schema=vol.Schema({}),
    )
    
    hass.services.async_register(
        DOMAIN,
        "get_schedule",
        get_heater_schedule,
        schema=vol.Schema({
            vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        }),
        supports_response=SupportsResponse.ONLY,
    )
    
    hass.services.async_register(
        DOMAIN,
        "get_status",
        get_heater_status,
        schema=vol.Schema({
            vol.Required(ATTR_ENTITY_ID): cv.entity_id,
        }),
        supports_response=SupportsResponse.ONLY,
    )
    
    hass.services.async_register(
        DOMAIN,
        "test_connection",
        test_connection,
        schema=vol.Schema({}),
    )

async def async_unload_services(hass: HomeAssistant) -> None:
    """Unload custom services."""
    hass.services.async_remove(DOMAIN, "refresh_all")
    hass.services.async_remove(DOMAIN, "get_schedule")
    hass.services.async_remove(DOMAIN, "get_status")
    hass.services.async_remove(DOMAIN, "test_connection")
