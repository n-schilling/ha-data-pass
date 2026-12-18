"""Constants of Data Pass."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "data_pass"

CONF_SCAN_INTERVAL: Final = "scan_interval"
# Minutes between two fetches: the page counts with a delay of its own
DEFAULT_SCAN_INTERVAL: Final = 60
MIN_SCAN_INTERVAL: Final = 15
MAX_SCAN_INTERVAL: Final = 1440

# A problem of the same kind on this many fetches in a row raises its repair
ISSUE_AFTER: Final = 2
ISSUE_NO_DATA: Final = "no_data"
ISSUE_PAGE_CHANGED: Final = "page_changed"


def scan_interval(minutes: int) -> timedelta:
    """The interval of the coordinator."""
    return timedelta(minutes=minutes)
