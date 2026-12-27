"""Epson SureColor F570: paper sensors and ink maintenance prints."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import DOMAIN
from .coordinator import F570ConfigEntry, F570Coordinator

PLATFORMS = [Platform.BUTTON, Platform.DATETIME, Platform.NUMBER, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: F570ConfigEntry) -> bool:
    """Set up one printer."""
    coordinator = F570Coordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: F570ConfigEntry) -> bool:
    """Unload one printer."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: F570ConfigEntry) -> None:
    """Forget the saved dates."""
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
