"""Night light for Smart Envi heaters."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import NIGHT_LIGHT_MAX_BRIGHTNESS, night_light_mode
from .const import DOMAIN
from .coordinator import EnviDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)


def envi_to_ha_brightness(value: int) -> int:
    """Envi's 1-100 brightness to Home Assistant's 1-255."""
    return max(1, round(value * 255 / NIGHT_LIGHT_MAX_BRIGHTNESS))


def ha_to_envi_brightness(value: int) -> int:
    """Home Assistant's 0-255 brightness to Envi's 1-100."""
    return max(1, round(value * NIGHT_LIGHT_MAX_BRIGHTNESS / 255))


class EnviNightLight(CoordinatorEntity[EnviDataUpdateCoordinator], LightEntity):
    """A heater's night light.

    On and Off map to the Envi app's On and Off. In the app's Auto mode the
    light is shown as off here; the mode itself is on the Night Light Mode
    select. Turning the light on sets it to On.
    """

    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_icon = "mdi:lightbulb-night"

    def __init__(
        self, coordinator: EnviDataUpdateCoordinator, device_id: str, device_name: str
    ) -> None:
        super().__init__(coordinator)
        self.device_id = str(device_id)
        self.device_key = coordinator.device_key(self.device_id)
        self._device_name = device_name
        self._attr_unique_id = f"{DOMAIN}_{self.device_key}_night_light"
        self._attr_name = f"{device_name} Night Light"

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
    def is_on(self) -> bool | None:
        mode = night_light_mode(self._setting)
        return None if mode is None else mode == "on"

    @property
    def brightness(self) -> int | None:
        value = (self._setting or {}).get("brightness")
        return envi_to_ha_brightness(value) if isinstance(value, int) else None

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        color = (self._setting or {}).get("color")
        if not isinstance(color, dict):
            return None
        return (color.get("r", 0), color.get("g", 0), color.get("b", 0))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"mode": night_light_mode(self._setting)}

    async def async_turn_on(self, **kwargs: Any) -> None:
        brightness = kwargs.get(ATTR_BRIGHTNESS)
        await self.coordinator.async_set_night_light(
            self.device_id,
            mode="on",
            brightness=ha_to_envi_brightness(brightness)
            if brightness is not None
            else None,
            color=kwargs.get(ATTR_RGB_COLOR),
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_set_night_light(self.device_id, mode="off")

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add a night light for each heater that reports one."""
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
                EnviNightLight(
                    coordinator, device_id, data.get("name", f"Heater {device_id}")
                )
            )
    async_add_entities(entities)
