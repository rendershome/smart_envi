"""Base entity for Smart Envi integration."""
from __future__ import annotations

from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import EnviDataUpdateCoordinator


class EnviEntity(CoordinatorEntity[EnviDataUpdateCoordinator]):
    """An entity that belongs to one heater."""

    device_id: str

    @property
    def available(self) -> bool:
        """Unavailable while this heater can't be read, so old values don't look current."""
        return super().available and self.coordinator.is_device_current(self.device_id)
