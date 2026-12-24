"""Battery, errors, wear parts and totals."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfArea, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import DebotEntity


def _part(name: str) -> Callable[[dict[str, Any]], int | None]:
    def left(s: dict[str, Any]) -> int | None:
        part = s["parts"].get(name)
        return round(100 * part["left"] / part["total"]) if part and part["total"] else None

    return left


def _total(name: str) -> Callable[[dict[str, Any]], int | None]:
    return lambda s: (s["total"] or {}).get(name)


DIAGNOSTIC = {"_attr_entity_category": EntityCategory.DIAGNOSTIC}
PART = {
    **DIAGNOSTIC,
    "_attr_native_unit_of_measurement": PERCENTAGE,
    "_attr_state_class": SensorStateClass.MEASUREMENT,
}
TOTAL = {**DIAGNOSTIC, "_attr_state_class": SensorStateClass.TOTAL_INCREASING}

# key: (value from the state, entity attributes)
SENSORS: dict[str, tuple[Callable[[dict[str, Any]], Any], dict[str, Any]]] = {
    "battery": (
        lambda s: s["battery"],
        {**PART, "_attr_device_class": SensorDeviceClass.BATTERY},
    ),
    "charge": (
        lambda s: s["charge"],
        {
            **DIAGNOSTIC,
            "_attr_device_class": SensorDeviceClass.ENUM,
            "_attr_options": ["no", "charging", "full", "error"],
        },
    ),
    # A state holds at most 255 characters
    "message": (lambda s: ", ".join(s["errors"])[:255] or "Keine", {}),
    "brush": (_part("brush"), PART),
    "side": (_part("side"), PART),
    "filter": (_part("filter"), PART),
    "runs": (_total("count"), TOTAL),
    "hours": (
        _total("hours"),
        {
            **TOTAL,
            "_attr_device_class": SensorDeviceClass.DURATION,
            "_attr_native_unit_of_measurement": UnitOfTime.HOURS,
        },
    ),
    "area": (
        _total("area"),
        {
            **TOTAL,
            "_attr_device_class": SensorDeviceClass.AREA,
            "_attr_native_unit_of_measurement": UnitOfArea.SQUARE_METERS,
        },
    ),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensors."""
    async_add_entities(DebotSensor(entry.runtime_data, key) for key in SENSORS)


class DebotSensor(DebotEntity, SensorEntity):
    """One value of the state."""

    def __init__(self, coordinator, key: str) -> None:
        super().__init__(coordinator, key)
        self._value, attributes = SENSORS[key]
        for name, value in attributes.items():
            setattr(self, name, value)

    @property
    def native_value(self) -> Any:
        """Current value."""
        return self._value(self.coordinator.data)
