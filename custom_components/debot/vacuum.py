"""The robot as a vacuum."""

from __future__ import annotations

from typing import Any

from homeassistant.components.vacuum import (
    Segment,
    StateVacuumEntity,
    VacuumActivity,
    VacuumEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import DebotError
from .const import FAN_SPEEDS
from .entity import DebotEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the vacuum."""
    async_add_entities([DebotVacuum(entry.runtime_data, "vacuum")])


class DebotVacuum(DebotEntity, StateVacuumEntity):
    """Deebot controlled through connectivity."""

    _attr_name = None
    _attr_fan_speed_list = FAN_SPEEDS
    _attr_supported_features = (
        VacuumEntityFeature.STATE
        | VacuumEntityFeature.START
        | VacuumEntityFeature.PAUSE
        | VacuumEntityFeature.STOP
        | VacuumEntityFeature.RETURN_HOME
        | VacuumEntityFeature.FAN_SPEED
        | VacuumEntityFeature.LOCATE
        | VacuumEntityFeature.CLEAN_AREA
    )

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._update()

    def _update(self) -> None:
        s = self.coordinator.data
        fan = s["settings"].get("fan")
        self._attr_fan_speed = None if fan is None else FAN_SPEEDS[fan]
        if s["state"] == "working":
            returning = s["task"] == "dock"
            activity = VacuumActivity.RETURNING if returning else VacuumActivity.CLEANING
        elif s["errors"]:
            activity = VacuumActivity.ERROR
        elif s["state"] == "paused":
            activity = VacuumActivity.PAUSED
        elif s["state"] == "idle":
            activity = VacuumActivity.DOCKED if s["docked"] else VacuumActivity.IDLE
        else:
            activity = None
        self._attr_activity = activity

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update()
        if self._segments_changed():
            self.async_create_segments_issue()
        super()._handle_coordinator_update()

    # --- Rooms --------------------------------------------------------------

    def _segments(self) -> list[Segment]:
        c = self.coordinator
        return [Segment(id=f"{c.map_id}_{r['id']}", name=r["name"]) for r in c.rooms or []]

    def _segments_changed(self) -> bool:
        """Whether the rooms differ from those the user assigned to areas.

        Splitting and merging renumber the rooms, so the names count too: the same
        number can be another room.
        """
        if self.coordinator.map_id is None or (seen := self.last_seen_segments) is None:
            return False
        return {(s.id, s.name) for s in seen} != {(s.id, s.name) for s in self._segments()}

    async def _read_rooms(self) -> None:
        try:
            await self.coordinator.read_rooms()
        except DebotError as err:
            raise HomeAssistantError(str(err)) from err

    async def async_get_segments(self) -> list[Segment]:
        """Rooms the user can assign to areas."""
        await self._read_rooms()
        return self._segments()

    async def async_clean_segments(self, segment_ids: list[str], **kwargs: Any) -> None:
        """Clean single rooms."""
        self._check_free()
        await self._read_rooms()
        if self._segments_changed() or not set(segment_ids) <= {s.id for s in self._segments()}:
            raise ServiceValidationError(
                "Die Räume haben sich geändert. Bitte die Zuordnung zu den Bereichen prüfen."
            )
        await self.coordinator.command(
            "clean", rooms=[int(s.rpartition("_")[2]) for s in segment_ids]
        )

    # --- Commands -------------------------------------------------------------

    def _check_free(self) -> None:
        """Never interrupt a run or somebody who is steering by hand."""
        s = self.coordinator.data
        if s["manual"]:
            raise ServiceValidationError("Der Roboter wird gerade von Hand gesteuert.")
        if s["state"] != "idle" and s["task"] != "dock":
            raise ServiceValidationError("Der Roboter arbeitet gerade. Bitte zuerst stoppen.")

    async def async_start(self) -> None:
        """Resume a paused run, otherwise clean everything."""
        s = self.coordinator.data
        if s["state"] == "paused":
            await self.coordinator.command("resume")
        elif s["state"] != "working" or s["task"] == "dock":
            self._check_free()
            await self.coordinator.command("clean")

    async def async_pause(self) -> None:
        """Pause a cleaning run."""
        if self._attr_activity == VacuumActivity.CLEANING:
            await self.coordinator.command("pause")

    async def async_stop(self, **kwargs: Any) -> None:
        """Stop, always sent, whatever the state looks like."""
        await self.coordinator.command("stop")

    async def async_return_to_base(self, **kwargs: Any) -> None:
        """Drive to the station."""
        if self._attr_activity not in (VacuumActivity.DOCKED, VacuumActivity.RETURNING):
            await self.coordinator.command("dock")

    async def async_locate(self, **kwargs: Any) -> None:
        """Let the robot speak."""
        await self.coordinator.command("find")

    async def async_set_fan_speed(self, fan_speed: str, **kwargs: Any) -> None:
        """Set the suction."""
        if fan_speed not in FAN_SPEEDS:
            raise ServiceValidationError(f"Saugstufe {fan_speed} gibt es nicht")
        await self.coordinator.command("set", key="fan", value=FAN_SPEEDS.index(fan_speed))
