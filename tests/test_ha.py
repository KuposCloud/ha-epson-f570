"""The plugin and the example automations inside Home Assistant."""
from datetime import timedelta
from pathlib import Path
import time
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry, async_capture_events, async_fire_time_changed, async_mock_service)

from homeassistant.config_entries import SOURCE_USER
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import load_yaml

from custom_components.epson_f570.printer import PrinterError
from test_printer import REAL, SHEETS

COORD = "custom_components.epson_f570.coordinator"
FLOW = "custom_components.epson_f570.config_flow.fetch_status"
MAC = "aa:bb:cc:dd:ee:ff"
NOTE = "script", "notify_phones"


@pytest.fixture
def paper():
    """What the printer reports; tests change it."""
    now = {"status": SHEETS, "result": (True, "Ink maintenance page printed (sheet)."), "count": 103}
    with (
        patch(f"{COORD}.fetch_status", side_effect=lambda h: now["status"]),
        patch(f"{COORD}.fetch_page_count", side_effect=lambda h: now["count"]),
        patch(f"{COORD}.print_job", side_effect=lambda h, k: now["result"]) as job,
    ):
        now["job"] = job
        yield now


@pytest.fixture
async def entry(hass, paper):
    await hass.config.async_set_time_zone("America/New_York")
    e = MockConfigEntry(domain="epson_f570", data={"host": "printer"}, unique_id=MAC, title="Epson F570")
    e.add_to_hass(hass)
    assert await hass.config_entries.async_setup(e.entry_id)
    await hass.async_block_till_done()
    return e


async def settle(hass):
    """Let everything run. async_block_till_done would wait for an automation that waits for an answer."""
    for _ in range(200):  # the clock is frozen, so no sleeping
        await hass.async_add_executor_job(time.sleep, 0.002)


async def test_flow(hass, paper):
    form = await hass.config_entries.flow.async_init("epson_f570", context={"source": SOURCE_USER})
    with patch(FLOW, side_effect=PrinterError("x")):
        bad = await hass.config_entries.flow.async_configure(form["flow_id"], {"host": "nope"})
    assert bad["errors"] == {"base": "cannot_connect"}
    with patch(FLOW, return_value=REAL):
        done = await hass.config_entries.flow.async_configure(form["flow_id"], {"host": "printer"})
        assert done["type"] == "create_entry" and done["result"].unique_id == MAC
        await hass.async_block_till_done()
        again = await hass.config_entries.flow.async_init("epson_f570", context={"source": SOURCE_USER})
        again = await hass.config_entries.flow.async_configure(again["flow_id"], {"host": "printer"})
    assert again["reason"] == "already_configured"


async def test_entities_and_device(hass, entry):
    s = lambda i: hass.states.get(i).state
    assert s("sensor.epson_f570_printer_state") == "Available"
    assert s("sensor.epson_f570_sheet_feeder") == "loaded"
    assert float(s("sensor.epson_f570_roll_left")) > 50
    assert hass.states.get("sensor.epson_f570_roll_left").attributes["unit_of_measurement"] == "ft"
    assert s("sensor.epson_f570_next_maintenance_print") == "unknown"
    device, = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
    assert device.connections == {(dr.CONNECTION_NETWORK_MAC, MAC)}


async def test_dates_survive_reload(hass, entry):
    await hass.services.async_call("datetime", "set_value", {
        "entity_id": "datetime.epson_f570_last_maintenance_print", "datetime": "2026-12-24T12:23:45-05:00"}, blocking=True)
    assert hass.states.get("sensor.epson_f570_next_maintenance_print").state == "2026-12-29"
    await hass.services.async_call("number", "set_value", {
        "entity_id": "number.epson_f570_days_between_prints", "value": 7}, blocking=True)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get("sensor.epson_f570_next_maintenance_print").state == "2026-12-31"


@pytest.mark.parametrize("ok", [True, False])
async def test_button_reports_and_only_success_counts(hass, entry, paper, ok):
    paper["result"] = (ok, "message")
    events = async_capture_events(hass, "epson_f570_print_result")
    await hass.services.async_call("button", "press", {"entity_id": "button.epson_f570_print_sheet"}, blocking=True)
    await settle(hass)
    paper["job"].assert_called_once_with("printer", "sheet")
    assert [(e.data["ok"], e.data["message"], e.data["kind"]) for e in events] == [(ok, "message", "sheet")]
    assert (hass.states.get("datetime.epson_f570_last_maintenance_print").state != "unknown") is ok


@pytest.fixture
async def auto(hass, entry):
    """The example automations, with the page due."""
    notes = async_mock_service(hass, *NOTE)
    config = load_yaml(str(Path(__file__).parents[1] / "examples/automations.yaml"))
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "automation", {"automation": config})
    await entry.runtime_data.async_set_last_print(dt_util.utcnow() - timedelta(days=5))
    await hass.async_block_till_done()
    yield notes
    await hass.services.async_call("automation", "turn_off", {"entity_id": "all"}, blocking=True)


async def noon(hass, freezer):
    t = dt_util.now().replace(hour=12, minute=0, second=1, microsecond=0)
    if t <= dt_util.now():
        t += timedelta(days=1)
    freezer.move_to(t); async_fire_time_changed(hass, t)
    await settle(hass)


async def test_due_with_sheets(hass, auto, paper, freezer):
    await noon(hass, freezer)
    paper["job"].assert_called_once_with("printer", "sheet")
    assert [n.data["message"] for n in auto] == ["Ink maintenance page printed (sheet)."]


async def test_not_due(hass, auto, entry, paper, freezer):
    await entry.runtime_data.async_set_last_print(dt_util.utcnow())
    await noon(hass, freezer)
    paper["job"].assert_not_called()
    assert auto == []


@pytest.mark.parametrize("answer", ["Use roll", "Wait a day", "old alert", None])
async def test_no_sheets_asks(hass, auto, paper, freezer, answer):
    paper["status"] = REAL
    paper["result"] = (True, "Ink maintenance page printed (roll strip).")
    await noon(hass, freezer)
    paper["job"].assert_not_called()
    assert "PRESS AND HOLD" in auto[0].data["message"]
    ids = {a["title"]: a["action"] for a in auto[0].data["actions"]}
    if answer is None:
        later = dt_util.now() + timedelta(hours=10, minutes=1)
        freezer.move_to(later); async_fire_time_changed(hass, later)
    else:
        for _ in range(2):  # two people answering must not print twice
            hass.bus.async_fire("mobile_app_notification_action", {"action": ids.get(answer, "F570_ROLL_old")})
    await settle(hass)
    if answer == "Use roll":
        paper["job"].assert_called_once_with("printer", "roll")
    else:
        paper["job"].assert_not_called()
    text = " ".join(n.data["message"] for n in auto[1:])
    assert {"Use roll": "Sending the roll", "Wait a day": "OK, waiting a day", "old alert": "", None: "No answer"}[answer] in text
    assert answer != "old alert" or len(auto) == 1


async def test_unknown_paper(hass, auto, paper, freezer):
    from dataclasses import replace
    paper["status"] = replace(REAL, sheets="unknown")
    await noon(hass, freezer)
    paper["job"].assert_not_called()
    assert "did not say" in auto[0].data["message"]


LAST = "datetime.epson_f570_last_maintenance_print"


async def poll(entry, paper, count):
    paper["count"] = count
    await entry.runtime_data.async_refresh()


async def test_a_print_from_a_computer_moves_the_date(hass, auto, entry, paper, freezer):
    """The page is due, but somebody printed: nothing to do at noon."""
    await poll(entry, paper, 103)
    seen = dt_util.utcnow()
    freezer.tick(300)
    await poll(entry, paper, 104)
    assert entry.runtime_data.last_print == seen
    assert hass.states.get("sensor.epson_f570_pages_printed").state == "104"
    await noon(hass, freezer)
    paper["job"].assert_not_called()
    assert auto == []


@pytest.mark.parametrize("count", [103, None, 5])
async def test_no_new_page_keeps_the_date(hass, auto, entry, paper, freezer, count):
    """Same count, no answer, or a counter that was reset."""
    before = entry.runtime_data.last_print
    freezer.tick(300)
    await poll(entry, paper, count)
    assert entry.runtime_data.last_print == before


async def test_first_reading_is_not_a_print(hass, entry):
    assert entry.runtime_data.page_count == 103
    assert hass.states.get(LAST).state == "unknown"


async def test_missed_reading_does_not_hide_a_print(hass, auto, entry, paper, freezer):
    seen = dt_util.utcnow()
    await poll(entry, paper, 103)
    for count in (None, 104):
        freezer.tick(300)
        await poll(entry, paper, count)
    assert entry.runtime_data.last_print == seen


async def test_newer_date_is_kept(hass, entry, paper, freezer):
    """HA's own print sets the date first; the counter must not move it back."""
    freezer.tick(200)
    mine = dt_util.utcnow()
    await entry.runtime_data.async_set_last_print(mine)
    freezer.tick(100)
    await poll(entry, paper, 104)
    assert entry.runtime_data.last_print == mine


async def test_print_during_reload_is_noticed(hass, entry, paper, freezer):
    await poll(entry, paper, 103)  # a reading at the frozen time
    seen = dt_util.utcnow()
    await entry.runtime_data.async_set_interval(5)  # writes the store
    assert await hass.config_entries.async_unload(entry.entry_id)
    paper["count"] = 105
    freezer.tick(60)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.last_print == seen
