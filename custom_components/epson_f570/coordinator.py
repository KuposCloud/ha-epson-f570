"""Polls the printer and remembers the maintenance dates."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import DEFAULT_INTERVAL_DAYS, DOMAIN, EVENT_PRINT_RESULT, SAVE_DELAY, SCAN_INTERVAL
from .printer import PrinterError, Status, fetch_page_count, fetch_status, print_job

_LOGGER = logging.getLogger(__name__)

type F570ConfigEntry = ConfigEntry[F570Coordinator]


class F570Coordinator(DataUpdateCoordinator[Status]):
    """One printer."""

    config_entry: F570ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: F570ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.host: str = entry.data[CONF_HOST]
        self.last_print: datetime | None = None
        self.interval_days: int = DEFAULT_INTERVAL_DAYS
        self.page_count: int | None = None
        self._count_seen: datetime | None = None
        self._store: Store[dict] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")

    async def _async_setup(self) -> None:
        saved = await self._store.async_load() or {}
        if last := saved.get("last_print"):
            self.last_print = dt_util.parse_datetime(last)
        self.interval_days = saved.get("interval_days", DEFAULT_INTERVAL_DAYS)
        self.page_count = saved.get("page_count")
        if seen := saved.get("count_seen"):
            self._count_seen = dt_util.parse_datetime(seen)

    async def _async_update_data(self) -> Status:
        try:
            status = await self.hass.async_add_executor_job(fetch_status, self.host)
        except PrinterError as err:
            raise UpdateFailed(f"The printer did not answer: {err}") from err
        self._note_page_count(
            await self.hass.async_add_executor_job(fetch_page_count, self.host)
        )
        return status

    def _note_page_count(self, count: int | None) -> None:
        """Any print moves the last print date, also one sent from a computer."""
        if count is None:
            return
        if (
            self.page_count is not None
            and self._count_seen is not None
            and count > self.page_count
            # Printed some time after the previous reading. Use that time: a bit early
            # is safe, too late could let the ink dry.
            and (self.last_print is None or self._count_seen > self.last_print)
        ):
            self.last_print = self._count_seen
        self.page_count = count
        self._count_seen = dt_util.utcnow()
        # Written later, and when Home Assistant stops
        self._store.async_delay_save(self._saved, SAVE_DELAY)

    @property
    def next_due(self) -> date | None:
        """The day the next maintenance print is due."""
        if self.last_print is None:
            return None
        return dt_util.as_local(self.last_print).date() + timedelta(
            days=self.interval_days
        )

    async def async_set_last_print(self, value: datetime) -> None:
        """Remember when something was last printed."""
        self.last_print = dt_util.as_utc(value)
        await self._async_save()

    async def async_set_interval(self, days: int) -> None:
        """Remember how many days may pass between pages."""
        self.interval_days = days
        await self._async_save()

    async def _async_save(self) -> None:
        await self._store.async_save(self._saved())
        self.async_update_listeners()

    def _saved(self) -> dict:
        return {
            "last_print": self.last_print.isoformat() if self.last_print else None,
            "interval_days": self.interval_days,
            "page_count": self.page_count,
            "count_seen": self._count_seen.isoformat() if self._count_seen else None,
        }

    def async_start_print(self, kind: str) -> None:
        """Start one print. The result comes later, as an event."""
        # Not tied to the config entry: a reload must not lose the result.
        self.hass.async_create_background_task(
            self._async_print(kind), f"{DOMAIN} print {kind}"
        )

    async def _async_print(self, kind: str) -> None:
        try:
            ok, message = await self.hass.async_add_executor_job(
                print_job, self.host, kind
            )
        except Exception:
            _LOGGER.exception("Printing failed")
            ok, message = False, "Something went wrong. Check the printer and HA's log."
        if ok:
            await self.async_set_last_print(dt_util.utcnow())
        self.hass.bus.async_fire(
            EVENT_PRINT_RESULT,
            {
                "entry_id": self.config_entry.entry_id,
                "kind": kind,
                "ok": ok,
                "message": message,
            },
        )
        await self.async_request_refresh()
