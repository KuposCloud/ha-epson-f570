"""Talks to the printer. Standard library only, blocking: run it in an executor."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import gzip
import html
import http.client
from pathlib import Path
import re
import socket
import ssl
import threading
import time

STATUS_PATH = "/PRESENTATION/ADVANCED/INFO_PRTINFO/TOP"
RAW_PORT = 9100
SNMP_PORT = 161
JOBS = Path(__file__).parent / "jobs"
# The paper settings each finished job was made for.
MEDIA = {"sheet": "General Purpose/Textile", "roll": "General Purpose/Rigid"}
ROLL_WIDTH_IN = 24.0
MIN_ROLL_FT = 2.0

READY = "Available"
LOADED, EMPTY, UNKNOWN = "loaded", "empty", "unknown"

_SENDING = threading.Lock()  # one job at a time, also across a reload


class PrinterError(Exception):
    """The printer did not answer, or not with its status page."""


@dataclass(frozen=True)
class Status:
    """What the printer's status page says."""

    state: str
    sheets: str
    feeder_type: str | None
    feeder_size: str | None
    roll_type: str | None
    roll_width_in: float | None
    roll_feet: float | None
    model: str | None
    serial: str | None
    mac: str | None
    firmware: str | None


def parse_status(page: str) -> Status:
    """Read the status page (English)."""
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", page)
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)))

    def find(pattern: str) -> str | None:
        match = re.search(pattern, text)
        return match[1].strip() if match else None

    state = find(r"Printer Status (.*?) Other Status")
    if state is None:
        raise PrinterError("this is not an SC-F500 series status page")
    feeder = find(r"Auto Sheet Feeder Paper Type : (.*?) Paper Size")
    width = find(r"Paper Width : [^/]*?/ ([\d.]+) inch")
    feet = find(r"Paper Remaining : [^/]*?/ ([\d.]+) ft")
    return Status(
        state=state.rstrip("."),
        sheets=UNKNOWN if not feeder else EMPTY if feeder == "Paper out" else LOADED,
        feeder_type=feeder,
        feeder_size=find(r"Auto Sheet Feeder Paper Type : .*?Paper Size : (.*?) Firmware"),
        roll_type=find(r"Roll Paper Paper Type : (.*?) Paper Width"),
        roll_width_in=float(width) if width else None,
        roll_feet=float(feet) if feet else None,
        model=find(r"^\s*(SC-\S+ Series)"),
        serial=find(r"Serial Number : (\S+)"),
        mac=find(r"MAC Address : ((?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2})"),
        firmware=find(r"Firmware : (\S+)"),
    )


def fetch_status(host: str) -> Status:
    """Get the status page. The printer has a self-signed certificate."""
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.set_ciphers("DEFAULT:@SECLEVEL=0")
    connection = http.client.HTTPSConnection(host, timeout=10, context=context)
    try:
        connection.request("GET", STATUS_PATH)
        response = connection.getresponse()
        page = response.read().decode("utf-8", "replace")
        if response.status != 200:
            raise PrinterError(f"the status page returned {response.status}")
    except (OSError, http.client.HTTPException) as err:
        raise PrinterError(str(err) or type(err).__name__) from err
    finally:
        connection.close()
    return parse_status(page)


# SNMP v1 "get" of prtMarkerLifeCount (1.3.6.1.2.1.43.10.2.1.4.1.1), community "public"
_COUNT_OID = bytes.fromhex("060c2b060102012b0a0201040101")
_COUNT_REQUEST = bytes.fromhex(
    "302a02010004067075626c6963a01d02010102010002010030123010"
) + _COUNT_OID + b"\x05\x00"


def fetch_page_count(host: str, *, port: int = SNMP_PORT) -> int | None:
    """Get how many pages the printer ever printed, from any computer."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(3)
            sock.connect((host, port))
            for _ in range(3):
                sock.send(_COUNT_REQUEST)
                try:
                    return parse_page_count(sock.recv(2048))
                except TimeoutError:
                    continue
    except OSError:
        pass
    return None


def parse_page_count(reply: bytes) -> int | None:
    """Read the counter that follows its OID (types: INTEGER, Counter32, Gauge32)."""
    _, found, value = reply.partition(_COUNT_OID)
    if not found or len(value) < 3 or value[0] not in (0x02, 0x41, 0x42):
        return None
    size = value[1]
    if not 0 < size <= 5 or len(value) < 2 + size:
        return None
    return int.from_bytes(value[2 : 2 + size], "big")


def why_not(kind: str, status: Status) -> str | None:
    """Return why this job must not be sent now, or None if it may be."""
    if status.state != READY:
        return f"the printer is not ready ({status.state})"
    if kind == "sheet":
        if status.sheets != LOADED:
            return "there are no sheets in the feeder"
        if "Letter" not in (status.feeder_size or ""):
            return f"the feeder is not set to Letter ({status.feeder_size})"
        if status.feeder_type != MEDIA[kind]:
            return f"the feeder paper type is {status.feeder_type}, not {MEDIA[kind]}"
        return None
    if status.sheets != EMPTY:
        return "sheets are loaded (or unknown), so the roll is not used"
    if status.roll_type != MEDIA[kind]:
        return f"the roll paper type is {status.roll_type}, not {MEDIA[kind]}"
    if status.roll_width_in != ROLL_WIDTH_IN:
        return f"the roll is {status.roll_width_in} inches wide, not {ROLL_WIDTH_IN:g}"
    if status.roll_feet is None or status.roll_feet < MIN_ROLL_FT:
        return "the roll is almost empty"
    return None


def print_job(
    host: str,
    kind: str,
    *,
    port: int = RAW_PORT,
    status: Callable[[str], Status] = fetch_status,
    sleep: Callable[[float], None] = time.sleep,
    wait: float = 600,
) -> tuple[bool, str]:
    """Send one job and wait for the printer to finish. Never sends it twice."""
    if not _SENDING.acquire(blocking=False):
        return False, "Ignored: a page is already being sent."
    try:
        try:
            now = status(host)
        except PrinterError:
            return False, "Nothing printed: the printer did not answer."
        if reason := why_not(kind, now):
            return False, f"Nothing printed: {reason}."
        data = gzip.decompress((JOBS / f"{kind}.prn.gz").read_bytes())
        try:
            sock = socket.create_connection((host, port), 10)
        except OSError:
            return False, "Nothing printed: the printer did not accept the job."
        try:
            with sock:
                sock.settimeout(90)
                for start in range(0, len(data), 65536):
                    sock.sendall(data[start : start + 65536])
                sock.shutdown(socket.SHUT_WR)
        except OSError:
            return False, (
                "The transfer to the printer stopped partway. Check the printer and "
                "cancel the job there if it is stuck."
            )
        last = "no answer"
        calm = 0
        for _ in range(int(wait / 5)):
            sleep(5)
            try:
                last = status(host).state
            except PrinterError:
                last = "no answer"
            calm = calm + 1 if last == READY else 0
            if calm == 3:
                name = "roll strip" if kind == "roll" else "sheet"
                return True, f"Ink maintenance page printed ({name})."
        return False, (
            f'The page was sent, but the printer still says "{last}". Please check it.'
        )
    finally:
        _SENDING.release()
