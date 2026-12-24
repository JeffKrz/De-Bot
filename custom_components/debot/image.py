"""The map with rooms, path and robot."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from homeassistant.components.image import ImageEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.util import dt as dt_util

from .api import DebotError
from .entity import DebotEntity
from .render import draw

# Every new picture is an entry in the history of Home Assistant
INTERVAL = timedelta(seconds=10)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the map."""
    async_add_entities([DebotMap(hass, entry.runtime_data)])


class DebotMap(DebotEntity, ImageEntity):
    """Only announces changes; the map is read when somebody looks at it."""

    _attr_content_type = "image/svg+xml"

    def __init__(self, hass: HomeAssistant, coordinator) -> None:
        DebotEntity.__init__(self, coordinator, "map")
        ImageEntity.__init__(self, hass)
        self._lock = asyncio.Lock()
        self._picture: bytes | None = None
        self._drawn: datetime | None = None
        self._seen = self._key()
        self._attr_image_last_updated = dt_util.utcnow()

    def _key(self) -> tuple:
        """What the picture depends on. At rest the measured position only jitters."""
        c = self.coordinator
        moving = c.data["state"] == "working" or c.data["manual"]
        pose = c.live.get("pose") if moving else None
        return c.data["state"], c.data["maprev"], c.data["docked"], c.map_id, pose and tuple(pose)

    async def async_added_to_hass(self) -> None:
        """Follow the position while driving."""
        await super().async_added_to_hass()
        self.async_on_remove(async_track_time_interval(self.hass, self._tick, INTERVAL))

    @callback
    def _tick(self, now: datetime) -> None:
        if self.available and (key := self._key()) != self._seen:
            self._seen = key
            self._attr_image_last_updated = dt_util.utcnow()
            self.async_write_ha_state()

    async def async_image(self) -> bytes | None:
        """Draw the current map, once per announced change."""
        async with self._lock:
            updated = self._attr_image_last_updated
            if self._picture is None or self._drawn != updated:
                client = self.coordinator.client
                try:
                    data, trace = await client.map(), await client.trace()
                    self._picture = await self.hass.async_add_executor_job(
                        draw, data, trace, self.coordinator.live
                    )
                    self._drawn = updated
                except (DebotError, KeyError, TypeError, ValueError) as err:
                    if self._picture is None:
                        raise HomeAssistantError(f"Karte nicht lesbar: {err}") from err
            return self._picture
