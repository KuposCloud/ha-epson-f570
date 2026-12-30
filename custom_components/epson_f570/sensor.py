"""Paper and status sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import F570ConfigEntry, F570Coordinator
from .entity import F570Entity
from .printer import EMPTY, LOADED, UNKNOWN


@dataclass(frozen=True, kw_only=True)
class F570Sensor(SensorEntityDescription):
    """A sensor and where its value comes from."""

    value: Callable[[F570Coordinator], str | float | date | None]


SENSORS = (
    F570Sensor(key="status", value=lambda c: c.data.state),
    F570Sensor(
        key="sheets",
        device_class=SensorDeviceClass.ENUM,
        options=[LOADED, EMPTY, UNKNOWN],
        value=lambda c: c.data.sheets,
    ),
    F570Sensor(
        key="roll_left",
        device_class=SensorDeviceClass.DISTANCE,
        native_unit_of_measurement=UnitOfLength.FEET,
        suggested_unit_of_measurement=UnitOfLength.FEET,
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda c: c.data.roll_feet,
    ),
    F570Sensor(
        key="next_due",
        device_class=SensorDeviceClass.DATE,
        value=lambda c: c.next_due,
    ),
    F570Sensor(
        key="page_count",
        entity_category=EntityCategory.DIAGNOSTIC,
        state_class=SensorStateClass.TOTAL_INCREASING,
        value=lambda c: c.page_count,
    ),
    F570Sensor(
        key="roll_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda c: c.data.roll_type,
    ),
    F570Sensor(
        key="feeder_type",
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda c: c.data.feeder_type,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: F570ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    async_add_entities(F570SensorEntity(entry.runtime_data, d) for d in SENSORS)


class F570SensorEntity(F570Entity, SensorEntity):
    """One value."""

    entity_description: F570Sensor

    def __init__(self, coordinator: F570Coordinator, description: F570Sensor) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> str | float | date | None:
        """The value."""
        return self.entity_description.value(self.coordinator)
