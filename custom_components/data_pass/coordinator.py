"""Fetches the figures on a schedule and keeps the repairs in step with the page."""

from __future__ import annotations

import logging
import socket

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.hass_dict import HassKey

from .api import (
    DataPassClient,
    DataPassConnectionError,
    DataPassData,
    DataPassError,
    DataPassNoDataError,
    DataPassPageChangedError,
)
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    ISSUE_AFTER,
    ISSUE_NO_DATA,
    ISSUE_PAGE_CHANGED,
    scan_interval,
)

_LOGGER = logging.getLogger(__name__)

# The problem of the last fetches and how often it came in a row, per entry. Kept
# outside the coordinator: a setup that fails is retried with a new one
DATA_PROBLEMS: HassKey[dict[str, tuple[str | None, int]]] = HassKey(f"{DOMAIN}_problems")


def async_client(hass: HomeAssistant) -> DataPassClient:
    """A client on Home Assistant's shared session for IPv4.

    IPv4 only: a route that sends the page's name over the mobile line matches
    IPv4 addresses, and a request over IPv6 would take the other line and get
    no figures.
    """
    return DataPassClient(async_get_clientsession(hass, family=socket.AF_INET))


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
            update_interval=scan_interval(
                entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
            always_update=True,
        )
        self.client = client

    async def _async_update_data(self) -> DataPassData:
        try:
            data = await self.client.async_fetch()
        except DataPassError as err:
            self._count_problem(err)
            key = {
                DataPassConnectionError: "cannot_connect",
                DataPassNoDataError: "no_data",
                DataPassPageChangedError: "page_changed",
            }.get(type(err), "cannot_connect")
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key=key,
                translation_placeholders={"error": str(err)},
            ) from err
        self.hass.data.setdefault(DATA_PROBLEMS, {}).pop(self.config_entry.entry_id, None)
        for issue in (ISSUE_NO_DATA, ISSUE_PAGE_CHANGED):
            ir.async_delete_issue(self.hass, DOMAIN, issue)
        return data

    def _count_problem(self, err: DataPassError) -> None:
        """Raise a repair once the same problem of the page came back ISSUE_AFTER times in a row.

        A page that cannot be reached at all is no repair: that is the line, and the
        entities being unavailable already say so.
        """
        issue = (
            ISSUE_NO_DATA
            if isinstance(err, DataPassNoDataError)
            else ISSUE_PAGE_CHANGED
            if isinstance(err, DataPassPageChangedError)
            else None
        )
        problems = self.hass.data.setdefault(DATA_PROBLEMS, {})
        last, count = problems.get(self.config_entry.entry_id, (None, 0))
        count = count + 1 if issue == last else 1
        problems[self.config_entry.entry_id] = (issue, count)
        if issue is not None and count >= ISSUE_AFTER:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                issue,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR
                if issue == ISSUE_PAGE_CHANGED
                else ir.IssueSeverity.WARNING,
                translation_key=issue,
                learn_more_url="https://github.com/n-schilling/ha-data-pass#troubleshooting",
            )
