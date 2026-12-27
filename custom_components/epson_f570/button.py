"""Buttons that print a maintenance page."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import F570ConfigEntry, F570Coordinator
from .entity import F570Entity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: F570ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the buttons."""
    async_add_entities(F570PrintButton(entry.runtime_data, k) for k in ("sheet", "roll"))


class F570PrintButton(F570Entity, ButtonEntity):
    """Prints one page. The printer's state is checked again just before sending."""

    def __init__(self, coordinator: F570Coordinator, kind: str) -> None:
        super().__init__(coordinator, f"print_{kind}")
        self._kind = kind

    async def async_press(self) -> None:
        """Start printing."""
        self.coordinator.async_start_print(self._kind)
