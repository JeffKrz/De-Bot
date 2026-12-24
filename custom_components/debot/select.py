"""Water level and number of passes."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import DebotEntity

OPTIONS = {"water": ["1", "2", "3", "4"], "count": ["1", "2"]}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the selects."""
    async_add_entities(DebotSelect(entry.runtime_data, key) for key in OPTIONS)


class DebotSelect(DebotEntity, SelectEntity):
    """A setting with a few steps."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator, key: str) -> None:
        super().__init__(coordinator, key)
        self._key = key
        self._attr_options = OPTIONS[key]

    @property
    def current_option(self) -> str | None:
        """Current step."""
        value = self.coordinator.data["settings"].get(self._key)
        return None if value is None else str(value)

    async def async_select_option(self, option: str) -> None:
        """Change the setting."""
        await self.coordinator.command("set", key=self._key, value=int(option))
