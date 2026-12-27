"""Set up the printer by its address."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_HOST
from homeassistant.helpers.device_registry import format_mac

from .const import DOMAIN
from .printer import PrinterError, fetch_status

SCHEMA = vol.Schema({vol.Required(CONF_HOST): str})


class F570ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Ask for the address and check that the printer answers there."""

    VERSION = 1

    async def _async_check(self, host: str, errors: dict[str, str]) -> bool:
        try:
            status = await self.hass.async_add_executor_job(fetch_status, host)
        except PrinterError:
            errors["base"] = "cannot_connect"
            return False
        if not status.mac:
            errors["base"] = "cannot_connect"
            return False
        await self.async_set_unique_id(format_mac(status.mac))
        return True

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """First setup."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            if await self._async_check(host, errors):
                self._abort_if_unique_id_configured(updates={CONF_HOST: host})
                return self.async_create_entry(
                    title="Epson F570", data={CONF_HOST: host}
                )
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """The printer got a new address."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            if await self._async_check(host, errors):
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_HOST: host}
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(SCHEMA, entry.data),
            errors=errors,
        )
