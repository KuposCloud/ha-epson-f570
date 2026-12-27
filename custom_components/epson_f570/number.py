"""Days between maintenance prints."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import F570ConfigEntry
from .entity import F570Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: F570ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the number."""
    async_add_entities([F570Interval(entry.runtime_data, "interval")])


class F570Interval(F570Entity, NumberEntity):
    """How many days may pass."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_min_value = 1
    _attr_native_max_value = 30
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.DAYS

    @property
    def available(self) -> bool:
        """Also usable while the printer is off."""
        return True

    @property
    def native_value(self) -> int:
        """The number of days."""
        return self.coordinator.interval_days

    async def async_set_native_value(self, value: float) -> None:
        """Change it."""
        await self.coordinator.async_set_interval(int(value))
