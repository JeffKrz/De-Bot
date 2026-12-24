"""Common base of all entities."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import DebotCoordinator


class DebotEntity(CoordinatorEntity):
    """Entity of the robot."""

    coordinator: DebotCoordinator
    _attr_has_entity_name = True

    def __init__(self, coordinator: DebotCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="Deebot",
            manufacturer="Ecovacs",
            model="Deebot T9 AIVI",
            configuration_url=coordinator.client.url,
        )

    @property
    def available(self) -> bool:
        """Only while connectivity and the robot software behind it answer."""
        return super().available and bool(self.coordinator.data["online"])
