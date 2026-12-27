"""When the last maintenance page was printed. Can be corrected by hand."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import F570ConfigEntry
from .entity import F570Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: F570ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the date."""
    async_add_entities([F570LastPrint(entry.runtime_data, "last_print")])


class F570LastPrint(F570Entity, DateTimeEntity):
    """The last print."""

    @property
    def available(self) -> bool:
        """Also usable while the printer is off."""
        return True

    @property
    def native_value(self) -> datetime | None:
        """The time."""
        return self.coordinator.last_print

    async def async_set_value(self, value: datetime) -> None:
        """Correct it."""
        await self.coordinator.async_set_last_print(value)
