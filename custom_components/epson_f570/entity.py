"""Base entity."""

from __future__ import annotations

from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import F570Coordinator


class F570Entity(CoordinatorEntity[F570Coordinator]):
    """An entity of the printer."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: F570Coordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        status = coordinator.data
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            connections=(
                {(CONNECTION_NETWORK_MAC, format_mac(status.mac))}
                if status.mac
                else set()
            ),
            manufacturer="Epson",
            model=status.model,
            name="Epson F570",
            serial_number=status.serial,
            sw_version=status.firmware,
        )
