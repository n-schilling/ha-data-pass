"""Constants of Data Pass."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "data_pass"

CONF_SCAN_INTERVAL: Final = "scan_interval"
# Minutes between two fetches: the page counts with a delay of its own
DEFAULT_SCAN_INTERVAL: Final = 60
MIN_SCAN_INTERVAL: Final = 15
MAX_SCAN_INTERVAL: Final = 1440
# Option: the download speed the tariff should have, Mbit/s; none when not set
CONF_EXPECTED_SPEED: Final = "expected_speed"

# Option: how often the forecast is worked out anew from the figures; in between it
# stays as it was, so "Lasts until" does not move with every fetch
CONF_FORECAST_INTERVAL: Final = "forecast_interval"
FORECAST_HOURLY: Final = "hourly"
FORECAST_HALF_DAILY: Final = "half_daily"
FORECAST_DAILY: Final = "daily"
FORECAST_INTERVALS: Final = (FORECAST_HOURLY, FORECAST_HALF_DAILY, FORECAST_DAILY)
DEFAULT_FORECAST_INTERVAL: Final = FORECAST_HOURLY

# A page that cannot be reached is tried again after this many seconds, this many times
# in a row; then the next fetch waits for the interval
RETRY_SECONDS: Final = 120
RETRIES: Final = 3

# A problem of the same kind on this many fetches in a row raises its repair
ISSUE_AFTER: Final = 2
ISSUE_NO_DATA: Final = "no_data"
ISSUE_PAGE_CHANGED: Final = "page_changed"
# No figures from another address than the last fetch with figures reached
ISSUE_ADDRESS_CHANGED: Final = "address_changed"
ISSUES: Final = (ISSUE_NO_DATA, ISSUE_PAGE_CHANGED, ISSUE_ADDRESS_CHANGED)

# Entry data: the IPv4 address of pass.telekom.de the last fetch with figures reached
CONF_ADDRESS: Final = "address"

# Entry data: how the page is reached. Over the mobile network (a mobile router or a
# route over it), or from any line with the login of the SMS "login" to 7277
CONF_METHOD: Final = "method"
METHOD_ROUTE: Final = "route"
METHOD_SMS: Final = "sms"
# Entry data of the SMS login: its token, the headers it is bound to and when it ends
CONF_TOKEN: Final = "token"
CONF_HEADERS: Final = "headers"
CONF_EXPIRES: Final = "expires"
# The login ends after a year; this many days before, a repair says to renew it
LOGIN_RENEW_DAYS: Final = 30
ISSUE_LOGIN_EXPIRING: Final = "login_expiring"


def signal_reach(entry_id: str) -> str:
    """The signal of a fetch: which address it reached and whether over the mobile network."""
    return f"{DOMAIN}_reach_{entry_id}"
