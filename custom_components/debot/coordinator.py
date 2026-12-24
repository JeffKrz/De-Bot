"""Keeps the state of the robot up to date."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import DebotClient, DebotError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

RECONNECT = 10
ROOMS_RETRY = 60
# The position changes twice a second while driving, nothing here shows it
KEYS = ("online", "state", "task", "battery", "docked", "charge", "errors",
        "settings", "parts", "total", "maprev")


class DebotCoordinator(DataUpdateCoordinator):
    """State pushed by connectivity, plus the rooms, which are read when they may have changed."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: DebotClient) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=DOMAIN, always_update=False
        )
        self.client = client
        self.live: dict[str, Any] = {}  # everything, also the position
        self.map_id: int | None = None
        self.rooms: list[dict[str, Any]] | None = None  # None: not read yet
        self._rooms_key: tuple | None = None
        self._rooms_next = 0.0
        self._rooms_busy = False

    @staticmethod
    def _pick(state: dict[str, Any]) -> dict[str, Any]:
        data = {k: state.get(k) for k in KEYS}
        data["manual"] = bool((state.get("manual") or {}).get("on"))
        return data

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            self.live = await self.client.state()
            return self._pick(self.live)
        except DebotError as err:
            raise UpdateFailed(str(err)) from err

    async def listen(self) -> None:
        """Follow the event stream for as long as the entry is loaded."""
        while True:
            try:
                async for state in self.client.events():
                    self.live = state
                    data = self._pick(state)
                    if data != self.data or not self.last_update_success:
                        self.async_set_updated_data(data)
                    self._check_rooms()
                raise DebotError("Verbindung beendet")
            except DebotError as err:
                self.async_set_update_error(err)
            await asyncio.sleep(RECONNECT)

    def _check_rooms(self) -> None:
        """Read the rooms again after an edit and when a run starts or ends."""
        key = (self.data["maprev"], self.data["state"] == "idle")
        if (
            not self.data["online"]
            or key == self._rooms_key
            or self._rooms_busy
            or time.monotonic() < self._rooms_next
        ):
            return
        self._rooms_busy = True
        self.config_entry.async_create_background_task(
            self.hass, self._load_rooms(key), "connectivity rooms"
        )

    async def _load_rooms(self, key: tuple) -> None:
        try:
            await self.read_rooms()
            self._rooms_key = key
        except DebotError as err:
            _LOGGER.debug("Rooms not readable: %s", err)
            self._rooms_next = time.monotonic() + ROOMS_RETRY
        finally:
            self._rooms_busy = False

    async def read_rooms(self) -> None:
        """Read the rooms now."""
        map_id, rooms = await self.client.rooms()
        if (map_id, rooms) != (self.map_id, self.rooms):
            self.map_id, self.rooms = map_id, rooms
            self.async_update_listeners()

    async def command(self, do: str, **values: Any) -> None:
        """Send a command; the result arrives through the event stream."""
        try:
            await self.client.command(do, **values)
        except DebotError as err:
            raise HomeAssistantError(str(err)) from err
