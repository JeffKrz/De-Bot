"""De-Bot: Deebot T9 AIVI with the connectivity server, without the Ecovacs cloud."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import DebotClient
from .coordinator import DebotCoordinator

PLATFORMS = [
    Platform.CAMERA,
    Platform.IMAGE,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.VACUUM,
]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Connect to the robot."""
    client = DebotClient(async_get_clientsession(hass), entry.data[CONF_HOST])
    coordinator = DebotCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(hass, coordinator.listen(), "connectivity events")
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload; Home Assistant cancels the background tasks itself."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
