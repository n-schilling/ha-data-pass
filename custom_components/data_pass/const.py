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
# Option: the download speed the tariff should have, Mbit/s; none when not set
CONF_EXPECTED_SPEED: Final = "expected_speed"

# A problem of the same kind on this many fetches in a row raises its repair
ISSUE_AFTER: Final = 2
ISSUE_NO_DATA: Final = "no_data"
ISSUE_PAGE_CHANGED: Final = "page_changed"
# No figures from another address than the last fetch with figures reached
ISSUE_ADDRESS_CHANGED: Final = "address_changed"
ISSUES: Final = (ISSUE_NO_DATA, ISSUE_PAGE_CHANGED, ISSUE_ADDRESS_CHANGED)

# Entry data: the IPv4 address of pass.telekom.de the last fetch with figures reached
CONF_ADDRESS: Final = "address"


def signal_reach(entry_id: str) -> str:
    """The signal of a fetch: which address it reached and whether over the mobile network."""
    return f"{DOMAIN}_reach_{entry_id}"


def scan_interval(minutes: int) -> timedelta:
    """The interval of the coordinator."""
    return timedelta(minutes=minutes)
