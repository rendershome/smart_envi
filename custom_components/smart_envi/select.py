"""Night light mode (Auto / On / Off) for Smart Envi heaters."""

from __future__ import annotations

import logging

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import NIGHT_LIGHT_MODES, night_light_mode
from .const import DOMAIN
from .coordinator import EnviDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)


class EnviNightLightModeSelect(
    CoordinatorEntity[EnviDataUpdateCoordinator], SelectEntity
):
    """The night light's mode, as the Envi app offers it: Auto, On or Off."""

    _attr_options = list(NIGHT_LIGHT_MODES)
    _attr_translation_key = "night_light_mode"
    _attr_icon = "mdi:lightbulb-auto"

    def __init__(
        self, coordinator: EnviDataUpdateCoordinator, device_id: str, device_name: str
    ) -> None:
        super().__init__(coordinator)
        self.device_id = str(device_id)
        self.device_key = coordinator.device_key(self.device_id)
        self._device_name = device_name
        self._attr_unique_id = f"{DOMAIN}_{self.device_key}_night_light_mode"
        self._attr_name = f"{device_name} Night Light Mode"

    @property
    def device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self.device_key)},
            name=self._device_name,
            manufacturer="EHEAT",
        )

    @property
    def _setting(self) -> dict | None:
        data = self.coordinator.get_device_data(self.device_id) or {}
        setting = data.get("night_light_setting")
        return setting if isinstance(setting, dict) else None

    @property
    def available(self) -> bool:
        return super().available and self._setting is not None

    @property
    def current_option(self) -> str | None:
        return night_light_mode(self._setting)

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_night_light(self.device_id, mode=option)

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add a night light mode select for each heater that reports a night light."""
    coordinator: EnviDataUpdateCoordinator | None = hass.data.get(DOMAIN, {}).get(
        f"{DOMAIN}_coordinator_{entry.entry_id}"
    )
    if not coordinator:
        _LOGGER.error("Coordinator not found for entry %s", entry.entry_id)
        return
    entities = []
    for device_id in coordinator.device_ids:
        data = coordinator.get_device_data(device_id) or {}
        if isinstance(data.get("night_light_setting"), dict):
            entities.append(
                EnviNightLightModeSelect(
                    coordinator, device_id, data.get("name", f"Heater {device_id}")
                )
            )
    async_add_entities(entities)
