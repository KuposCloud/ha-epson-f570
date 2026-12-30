"""The part that talks to the printer, against a fake one."""
from dataclasses import replace
import gzip
from pathlib import Path
import socket
import threading

import pytest

from custom_components.epson_f570 import printer
from custom_components.epson_f570.printer import PrinterError, parse_status, print_job, why_not

REAL = parse_status((Path(__file__).parent / "status_page.html").read_text(encoding="utf-8"))
SHEETS = replace(REAL, sheets="loaded", feeder_type="General Purpose/Textile", feeder_size="Letter 8 1/2 x 11 in")


def test_real_page():
    assert (REAL.state, REAL.sheets) == ("Available", "empty")
    assert (REAL.roll_type, REAL.roll_width_in) == ("General Purpose/Rigid", 24.0)
    assert REAL.roll_feet > 50
    assert (REAL.model, REAL.serial, REAL.mac) == ("SC-F500 Series", "X6XX000000", "AA:BB:CC:DD:EE:FF")
    assert REAL.firmware


def test_other_page():
    with pytest.raises(PrinterError):
        parse_status("<html>Something else</html>")


@pytest.mark.parametrize(
    ("kind", "status", "word"),
    [
        ("sheet", SHEETS, None),
        ("roll", REAL, None),
        ("sheet", REAL, "no sheets"),
        ("roll", SHEETS, "sheets are loaded"),
        ("roll", replace(REAL, sheets="unknown"), "sheets are loaded"),
        ("sheet", replace(SHEETS, sheets="unknown"), "no sheets"),
        ("sheet", replace(SHEETS, state="Busy"), "not ready"),
        ("roll", replace(REAL, state="Busy"), "not ready"),
        ("sheet", replace(SHEETS, feeder_size="A4"), "Letter"),
        ("sheet", replace(SHEETS, feeder_type="Photo"), "paper type"),
        ("roll", replace(REAL, roll_type=None), "paper type"),
        ("roll", replace(REAL, roll_width_in=13.0), "wide"),
        ("roll", replace(REAL, roll_width_in=None), "wide"),
        ("roll", replace(REAL, roll_feet=1.0), "almost empty"),
        ("roll", replace(REAL, roll_feet=None), "almost empty"),
    ],
)
def test_rules(kind, status, word):
    reason = why_not(kind, status)
    assert reason is None if word is None else word in reason


class FakePrinter:
    """Accepts jobs on a local port."""

    def __init__(self):
        self.jobs = []
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def close(self):
        """Finish reading what was sent, then stop."""
        if self.thread.is_alive():
            socket.create_connection(("127.0.0.1", self.port)).close()
            self.thread.join(10)
        self.server.close()

    def received(self):
        self.close()
        return self.jobs

    def _run(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            data = bytearray()
            while part := conn.recv(1 << 20):
                data += part
            conn.close()
            if not data:
                return
            self.jobs.append(bytes(data))


@pytest.fixture
def fake(socket_enabled):
    f = FakePrinter()
    yield f
    f.close()


@pytest.mark.parametrize(("kind", "status"), [("sheet", SHEETS), ("roll", REAL)])
def test_sends_whole_job_once(fake, kind, status):
    naps = []
    ok, message = print_job("127.0.0.1", kind, port=fake.port, status=lambda h: status, sleep=naps.append)
    assert ok and "printed" in message and len(naps) == 3
    assert fake.received() == [gzip.decompress((printer.JOBS / f"{kind}.prn.gz").read_bytes())]


@pytest.mark.parametrize(("kind", "status"), [("sheet", REAL), ("roll", SHEETS)])
def test_wrong_paper_sends_nothing(fake, kind, status):
    ok, message = print_job("127.0.0.1", kind, port=fake.port, status=lambda h: status, sleep=lambda s: None)
    assert not ok and message.startswith("Nothing printed") and fake.received() == []


def test_printer_off(fake):
    def off(host):
        raise PrinterError("off")

    assert print_job("127.0.0.1", "sheet", port=fake.port, status=off) == (
        False,
        "Nothing printed: the printer did not answer.",
    )
    assert fake.received() == []


def test_stuck_after_sending_is_reported_not_resent(fake):
    seen = iter([SHEETS])
    ok, message = print_job(
        "127.0.0.1", "sheet", port=fake.port, sleep=lambda s: None,
        status=lambda h: next(seen, replace(SHEETS, state="Paper jam")),
    )
    assert not ok and "Paper jam" in message and len(fake.received()) == 1


def test_only_one_at_a_time(fake):
    with printer._SENDING:
        ok, message = print_job("127.0.0.1", "sheet", port=fake.port, status=lambda h: SHEETS)
    assert not ok and "already" in message and fake.received() == []


def test_no_private_names_in_jobs():
    for kind in ("sheet", "roll"):
        head = gzip.decompress((printer.JOBS / f"{kind}.prn.gz").read_bytes())[:400]
        assert b"\x05Owner\r" in head and b"\\\\HOMEASSIST" in head


# "get" reply of the real printer, count 103
COUNT_REPLY = (printer._COUNT_REQUEST[:-2] + b"\x41\x01\x67").replace(b"\xa0", b"\xa2", 1)


def test_page_count_reply():
    assert printer.parse_page_count(COUNT_REPLY) == 103
    big = COUNT_REPLY[:-3] + b"\x41\x02\x01\x00"
    assert printer.parse_page_count(big) == 256
    for bad in (b"", b"junk", COUNT_REPLY[:-1], COUNT_REPLY[:-3] + b"\x05\x00"):
        assert printer.parse_page_count(bad) is None
