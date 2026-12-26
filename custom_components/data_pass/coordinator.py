"""Fetches the figures on a schedule and keeps the repairs in step with the page."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
import logging
import socket
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_create_clientsession, async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .api import (
    DataPassClient,
    DataPassConnectionError,
    DataPassData,
    DataPassError,
    DataPassLoginError,
    DataPassNoDataError,
)
from .const import (
    CONF_ADDRESS,
    CONF_EXPIRES,
    CONF_FORECAST_INTERVAL,
    CONF_HEADERS,
    CONF_METHOD,
    CONF_SCAN_INTERVAL,
    CONF_TOKEN,
    DEFAULT_FORECAST_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    ISSUE_ADDRESS_CHANGED,
    ISSUE_AFTER,
    ISSUE_LOGIN_EXPIRING,
    ISSUE_NO_DATA,
    ISSUE_PAGE_CHANGED,
    ISSUES,
    LOGIN_RENEW_DAYS,
    METHOD_SMS,
    RETRIES,
    RETRY_SECONDS,
    signal_reach,
)
from .forecast import Forecast, UsageHistory

_LOGGER = logging.getLogger(__name__)

# The problem of the last fetches and how often it came in a row, per entry. Kept
# outside the coordinator: a setup that fails is retried with a new one
DATA_PROBLEMS: HassKey[dict[str, tuple[str | None, int]]] = HassKey(f"{DOMAIN}_problems")

# The errors that count as a problem of the page, by their key; a page that cannot be
# reached counts as none
_PROBLEMS = (ISSUE_NO_DATA, ISSUE_PAGE_CHANGED)


def is_sms(data: Mapping[str, Any]) -> bool:
    """The entry reaches the page with an SMS login rather than over the mobile network."""
    return data.get(CONF_METHOD) == METHOD_SMS


# One session for the SMS login and its fetches, made once and closed with Home Assistant
DATA_SESSION: HassKey[aiohttp.ClientSession] = HassKey(f"{DOMAIN}_session")


def async_login_session(hass: HomeAssistant) -> aiohttp.ClientSession:
    """A session of its own that keeps no cookies, for the SMS login and its fetches.

    The shared session keeps cookies for every integration; the token goes only
    where the entry sends it.
    """
    if (session := hass.data.get(DATA_SESSION)) is None or session.closed:
        session = hass.data[DATA_SESSION] = async_create_clientsession(
            hass, family=socket.AF_INET, cookie_jar=aiohttp.DummyCookieJar()
        )
    return session


def async_client(hass: HomeAssistant, data: Mapping[str, Any] | None = None) -> DataPassClient:
    """The client for an entry's data: with its SMS login, or over the mobile network.

    IPv4 only, either way: a route that sends the page's name over the mobile line
    matches IPv4 addresses, and a request over IPv6 would take the other line and
    get no figures.
    """
    if data is not None and is_sms(data):
        return DataPassClient(
            async_login_session(hass), token=data[CONF_TOKEN], headers=data[CONF_HEADERS]
        )
    return DataPassClient(async_get_clientsession(hass, family=socket.AF_INET))


def login_expires(data: Mapping[str, Any]) -> datetime | None:
    """When the SMS login of an entry ends, None for an entry without one."""
    expires = data.get(CONF_EXPIRES) if is_sms(data) else None
    return dt_util.parse_datetime(expires) if expires else None


type DataPassConfigEntry = ConfigEntry[DataPassCoordinator]


class DataPassCoordinator(DataUpdateCoordinator[DataPassData]):
    """One fetch of both pages per interval.

    Every successful fetch hands the figures to the entities, also when they did
    not change, so each entity writes its state again and its last_reported shows
    how fresh the figures are.
    """

    config_entry: DataPassConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: DataPassConfigEntry, client: DataPassClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                minutes=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
            always_update=True,
        )
        self.client = client
        # Whether the last fetch reached the page over the mobile network (None: no
        # page answered) and the address of pass.telekom.de it reached
        self.reached: bool | None = None
        self.address: str | None = None
        # How often in a row an unreachable page was tried again before the interval
        self._retries = 0
        # The days noted for the forecast, and the forecast of the last fetch with figures
        self.history = UsageHistory(hass, entry.entry_id)
        self.forecast: Forecast | None = None
        # What the last fetch found changed, until the event entity has fired it
        self.changes: list[tuple[str, dict[str, Any]]] = []

    async def _async_update_data(self) -> DataPassData:
        self._check_login_expiry()
        try:
            data = await self.client.async_fetch()
        except DataPassLoginError as err:
            # Home Assistant starts the reauthentication and shows it as a repair
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="login_gone"
            ) from err
        except DataPassError as err:
            # The data page, even one that cannot be read, comes only over the mobile network
            self._reach(
                None
                if isinstance(err, DataPassConnectionError)
                else not isinstance(err, DataPassNoDataError)
            )
            self._count_problem(err)
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key=err.key,
                translation_placeholders={"error": str(err)},
                retry_after=self._retry_seconds(err),
            ) from err
        self._retries = 0
        self._reach(True)
        self.changes = self.history.observe(data)
        self.forecast = self.history.note(
            data,
            dt_util.utcnow(),
            self.config_entry.options.get(CONF_FORECAST_INTERVAL, DEFAULT_FORECAST_INTERVAL),
        )
        if self.address and self.address != self.config_entry.data.get(CONF_ADDRESS):
            self.hass.config_entries.async_update_entry(
                self.config_entry, data={**self.config_entry.data, CONF_ADDRESS: self.address}
            )
        self.hass.data.setdefault(DATA_PROBLEMS, {}).pop(self.config_entry.entry_id, None)
        for issue in ISSUES:
            ir.async_delete_issue(self.hass, DOMAIN, issue)
        return data

    def _retry_seconds(self, err: DataPassError) -> float | None:
        """The seconds to the next try after a page that could not be reached, else None.

        A line that was down for a moment then costs minutes, not an interval. Not
        before the first figures: Home Assistant retries a setup on its own, sooner.
        """
        if not isinstance(err, DataPassConnectionError):
            self._retries = 0
            return None
        if self.data is None or self._retries >= RETRIES:
            return None
        self._retries += 1
        return RETRY_SECONDS

    def _check_login_expiry(self) -> None:
        """A repair from LOGIN_RENEW_DAYS before the SMS login ends; a new login takes it away."""
        expires = login_expires(self.config_entry.data)
        if expires is None or expires - dt_util.utcnow() > timedelta(days=LOGIN_RENEW_DAYS):
            ir.async_delete_issue(self.hass, DOMAIN, ISSUE_LOGIN_EXPIRING)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            ISSUE_LOGIN_EXPIRING,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_LOGIN_EXPIRING,
            translation_placeholders={"date": dt_util.as_local(expires).date().isoformat()},
            learn_more_url="https://github.com/n-schilling/ha-data-pass#sms-login",
        )

    def _reach(self, reached: bool | None) -> None:
        """Keep what this fetch reached and tell the entity that shows it.

        Its own signal, not the coordinator's listeners: those run only after a
        fetch with figures, and they would write the figures again as fresh.
        """
        self.reached = reached
        self.address = self.client.address
        async_dispatcher_send(self.hass, signal_reach(self.config_entry.entry_id))

    def _count_problem(self, err: DataPassError) -> None:
        """Raise a repair once the same problem of the page came back ISSUE_AFTER times in a row.

        A page that cannot be reached at all is no repair: that is the line, and the
        entities being unavailable already say so. A page without figures from
        another address than the last fetch with figures reached gets its own
        repair: a route by address then has to follow the new one.
        """
        problem = err.key if err.key in _PROBLEMS else None
        problems = self.hass.data.setdefault(DATA_PROBLEMS, {})
        last, count = problems.get(self.config_entry.entry_id, (None, 0))
        count = count + 1 if problem == last else 1
        problems[self.config_entry.entry_id] = (problem, count)
        if problem is None or count < ISSUE_AFTER:
            return
        issue, placeholders = problem, None
        if problem == ISSUE_NO_DATA:
            known = self.config_entry.data.get(CONF_ADDRESS)
            if known and self.address and self.address != known:
                issue, placeholders = ISSUE_ADDRESS_CHANGED, {"old": known, "new": self.address}
            else:
                placeholders = {"address": self.address or "pass.telekom.de"}
        for other in (ISSUE_NO_DATA, ISSUE_ADDRESS_CHANGED):
            if other != issue:
                ir.async_delete_issue(self.hass, DOMAIN, other)
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue,
            is_fixable=False,
            severity=ir.IssueSeverity.ERROR
            if issue == ISSUE_PAGE_CHANGED
            else ir.IssueSeverity.WARNING,
            translation_key=issue,
            translation_placeholders=placeholders,
            learn_more_url="https://github.com/n-schilling/ha-data-pass#troubleshooting",
        )
