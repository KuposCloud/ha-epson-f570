"""Constants for the Epson F570 integration."""

from datetime import timedelta

DOMAIN = "epson_f570"
SCAN_INTERVAL = timedelta(minutes=5)
DEFAULT_INTERVAL_DAYS = 5
SAVE_DELAY = 60  # seconds

# Fired once for every print request: {entry_id, kind, ok, message}
EVENT_PRINT_RESULT = "epson_f570_print_result"
