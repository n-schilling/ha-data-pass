"""Reads the data volume of the mobile tariff from pass.telekom.de.

The page answers with figures when the request reaches it over the mobile network
of the SIM card; over any other line it shows a notice instead, unless the
request carries the login of an SMS: "login" to 7277 answers with a link that
works once and sets a cookie with a token for a year. The token is bound to the
User-Agent and Accept-Language of the request that opened the link; with other
headers the page sends it to an error page and deletes the cookie. It is a page
rendered on the server without an API, so the figures are read from its HTML,
the same with either way in.
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
import json
import re
import socket
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp
from bs4 import BeautifulSoup, Tag
from yarl import URL

HOST = "pass.telekom.de"
BASE_URL = f"https://{HOST}"
HOME_PATH = "/home"
USAGE_PATH = "/datennutzung"
TIMEOUT = aiohttp.ClientTimeout(total=30)
# The page serves browsers; a client without a browser's name gets no page. An SMS
# login is bound to the headers that opened its link, so an entry keeps those
HEADERS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "de-DE,de;q=0.9"}

# The host of the SMS login: its cookie is set for this name
LOGIN_URL = "https://datapass.de"
TOKEN_COOKIE = "Apollo-Jat"
_LINK = re.compile(
    r"(?:https?://)?(?:www\.)?(?:datapass\.de|pass\.telekom\.de)/login/?\?[^\s\"'<>]+",
    re.IGNORECASE,
)
_REDIRECTS = (301, 302, 303, 307, 308)
MAX_REDIRECTS = 5

# Decimal units, as the page counts them
UNITS = {"kb": 1e-6, "mb": 1e-3, "gb": 1.0, "tb": 1e3}
_AMOUNT = r"(\d+(?:[.,]\d+)*)\s*(kB|MB|GB|TB)?"
_VOLUME = re.compile(_AMOUNT + r"\s*/\s*" + _AMOUNT, re.IGNORECASE)
_SINGLE = re.compile(_AMOUNT, re.IGNORECASE)
# "Letzte Aktualisierung: 21.09.2026 um 10:00 Uhr", in the page's own time zone
# The page puts a tooltip without figures between the label and the date
_UPDATED = re.compile(
    r"Letzte Aktualisierung:?\D{0,300}?(\d{1,2})\.(\d{1,2})\.(\d{4})(?:\D{0,8}?(\d{1,2}):(\d{2}))?",
    re.IGNORECASE,
)
# Loaded with the module, which Home Assistant imports outside its event loop
PAGE_TIME_ZONE = ZoneInfo("Europe/Berlin")
# Below this the page names a throttled speed (kbit/s)
THROTTLED_BELOW_MBIT = 1.0
_COUNTDOWN = re.compile(r"updateCountdown\(([^)]*)\)")
_MILLIS = re.compile(r"\b(\d{12,})\b")


class DataPassError(Exception):
    """The figures could not be read.

    key names the error in the texts of the flow and of a failed fetch.
    """

    key = "cannot_connect"


class DataPassConnectionError(DataPassError):
    """The page could not be reached."""


class DataPassNoDataError(DataPassError):
    """The page answered without figures: the request did not go over the SIM card."""

    key = "no_data"


class DataPassLoginError(DataPassError):
    """The SMS login is missing, used already, revoked or expired."""

    key = "login_failed"


class DataPassPageChangedError(DataPassError):
    """The page answered as the data page, but its figures are not where they were."""

    key = "page_changed"


@dataclass(frozen=True, slots=True)
class Pass:
    """One data pass of the tariff as the page lists it."""

    name: str
    status: str
    remaining: float | None
    total: float | None
    start: datetime | None
    end: datetime | None

    @property
    def unlimited(self) -> bool:
        """A pass without a volume (such as a day of unlimited data)."""
        return self.total is None

    @property
    def key(self) -> str:
        """What tells this pass from another: its name and its time."""
        return "|".join(
            (
                self.name,
                self.start.isoformat() if self.start else "",
                self.end.isoformat() if self.end else "",
            )
        )

    def as_dict(self) -> dict[str, Any]:
        """The pass for an attribute."""
        return {
            "name": self.name,
            "status": self.status,
            "remaining": self.remaining,
            "total": self.total,
            "unlimited": self.unlimited,
            "start": self.start.isoformat() if self.start else None,
            "end": self.end.isoformat() if self.end else None,
        }


@dataclass(frozen=True, slots=True)
class DataPassData:
    """What one fetch read from both pages. Volumes in GB."""

    passes: list[Pass] = field(default_factory=list)
    download_speed: str | None = None
    billing_month: str | None = None
    used_month: float | None = None
    updated: datetime | None = None

    @property
    def remaining(self) -> float | None:
        """What is left of all passes with a volume: what decides when it gets slow."""
        counted = [item.remaining for item in self.passes if item.remaining is not None]
        return round(sum(counted), 3) if counted else None

    @property
    def total(self) -> float | None:
        """The volume of all passes with a volume."""
        counted = [item.total for item in self.passes if item.total is not None]
        return round(sum(counted), 3) if counted else None

    @property
    def used(self) -> float | None:
        """What the passes with a volume have used so far: Total - Remaining."""
        if self.total is None or self.remaining is None:
            return None
        return max(0.0, self.total - self.remaining)

    @property
    def period_start(self) -> datetime | None:
        """Start of the tariff's period: the first pass is the tariff's own volume."""
        return self.passes[0].start if self.passes else None

    @property
    def period_end(self) -> datetime | None:
        """End of the tariff's period."""
        return self.passes[0].end if self.passes else None

    @property
    def period_key(self) -> str | None:
        """The period as the forecast keeps it: its end, as text."""
        return self.period_end.isoformat() if self.period_end else None

    @property
    def speed(self) -> float | None:
        """The download speed the page names, in Mbit/s."""
        return to_mbit(self.download_speed)

    @property
    def throttled(self) -> bool | None:
        """Mobile internet is slow: the volume is used up or the page names a throttled speed.

        None when neither the volume left nor a speed is known.
        """
        if self.remaining is not None and self.remaining <= 0:
            return True
        if self.speed is not None:
            return self.speed < THROTTLED_BELOW_MBIT
        return None if self.remaining is None else False


_SPEED = re.compile(r"(\d+(?:[.,]\d+)?)\s*([kMG])bit/s", re.IGNORECASE)
_MBIT = {"k": 0.001, "m": 1.0, "g": 1000.0}


def to_mbit(text: str | None) -> float | None:
    """A speed as the page writes it ("bis zu 50 Mbit/s", "64 kbit/s") in Mbit/s."""
    match = _SPEED.search(text or "")
    if match is None:
        return None
    return round(float(match[1].replace(",", ".")) * _MBIT[match[2].lower()], 3)


def to_gb(number: str, unit: str | None) -> float:
    """A figure as the page writes it ("1.234,5", "MB") in GB."""
    value = float(number.replace(".", "").replace(",", "."))
    return round(value * UNITS[(unit or "GB").lower()], 3)


def _text(tag: Tag | None) -> str:
    return " ".join(tag.get_text(" ").split()) if tag else ""


async def resolve() -> str | None:
    """The IPv4 addresses pass.telekom.de resolves to, sorted, or None when it does not.

    What a route by address has to cover. Read from the name rather than from the
    connection: the page is read so fast that aiohttp has let go of the connection
    by the time the response is there.
    """
    try:
        found = await asyncio.get_running_loop().getaddrinfo(
            HOST, 443, family=socket.AF_INET, type=socket.SOCK_STREAM
        )
    except OSError:
        return None
    addresses = sorted({str(item[4][0]) for item in found})
    return ", ".join(addresses) or None


def login_link(text: str | None) -> str | None:
    """The login link in what was pasted (the link or the whole SMS), over https; None without one."""
    match = _LINK.search(text or "")
    if match is None:
        return None
    found = match[0] if "://" in match[0] else f"https://{match[0]}"
    url = URL(found)
    if not url.query.get("token"):
        return None
    return str(url.with_scheme("https"))


def token_expiry(token: str) -> datetime | None:
    """When the login ends: the expiry the token names (a JWT), None when it names none."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return datetime.fromtimestamp(int(claims["exp"]), UTC)
    except IndexError, KeyError, TypeError, ValueError, OverflowError:
        return None


async def async_login(session: aiohttp.ClientSession, link: str, headers: dict[str, str]) -> str:
    """Open the link of the SMS and return the token its cookie holds.

    The redirects are followed one by one, as the cookie comes with one of them.
    Errors never name the link: it holds the one-time code.
    """
    url = URL(link)
    for _ in range(MAX_REDIRECTS):
        try:
            async with session.get(
                url, headers=headers, timeout=TIMEOUT, allow_redirects=False
            ) as response:
                cookie = response.cookies.get(TOKEN_COOKIE)
                if cookie is not None and cookie.value:
                    return cookie.value
                location = response.headers.get("Location")
                if response.status not in _REDIRECTS or not location:
                    break
                url = response.url.join(URL(location))
        except (aiohttp.ClientError, TimeoutError) as err:
            raise DataPassConnectionError(type(err).__name__) from err
    raise DataPassLoginError("the link set no login: it was used already or has expired")


def _updated(soup: BeautifulSoup) -> datetime | None:
    """When the page last counted, as it names it; None when it names no time."""
    block = soup.select_one(".last-update")
    match = _UPDATED.search(_text(block) if block else soup.get_text(" "))
    if match is None:
        return None
    day, month, year, hour, minute = match.groups()
    try:
        return datetime(
            int(year), int(month), int(day), int(hour or 0), int(minute or 0), tzinfo=PAGE_TIME_ZONE
        )
    except ValueError:
        return None


def _is_data_page(soup: BeautifulSoup) -> bool:
    """The page of the data app, as opposed to the notice for other lines."""
    return soup.find("meta", attrs={"name": "apollo-page-id"}) is not None


def _info(section: Tag, label: str) -> str | None:
    """The value of an info row ("Download-Speed: up to 100 Mbit/s")."""
    for row in section.select(".info-row"):
        text = _text(row)
        name, sep, value = text.partition(":")
        if sep and name.strip().lower() == label.lower():
            return value.strip() or None
    return None


def _period(section: Tag) -> tuple[datetime | None, datetime | None]:
    """Start and end from the countdown script: updateCountdown(id, kind, start_ms, end_ms)."""
    for script in section.find_all("script"):
        if match := _COUNTDOWN.search(script.get_text()):
            millis = _MILLIS.findall(match.group(1))
            if len(millis) >= 2:
                start, end = (datetime.fromtimestamp(int(ms) / 1000, UTC) for ms in millis[-2:])
                return start, end
    return None, None


def _parse_pass(section: Tag) -> Pass:
    volume = section.select_one(".volume")
    if volume is None:
        raise DataPassPageChangedError("pass without volume")
    text = _text(volume)
    remaining: float | None
    total: float | None
    if match := _VOLUME.search(text):
        left, left_unit, whole, whole_unit = match.groups()
        unit = whole_unit or left_unit
        if unit is None:
            raise DataPassPageChangedError("volume without unit")
        remaining = to_gb(left, left_unit or unit)
        total = to_gb(whole, unit)
    elif _SINGLE.search(text) is None and text:
        # A pass without a volume, such as a day of unlimited data
        remaining = total = None
    else:
        raise DataPassPageChangedError("volume not readable")
    start, end = _period(section)
    return Pass(
        name=_text(section.select_one(".data-pass-instance__headline"))
        or _text(section.find("h2")),
        status=_text(section.select_one(".ribbon")),
        remaining=remaining,
        total=total,
        start=start,
        end=end,
    )


def parse_home(html: str) -> DataPassData:
    """The passes, the speed and the billing month of the start page."""
    soup = BeautifulSoup(html, "html.parser")
    if not _is_data_page(soup):
        raise DataPassNoDataError("the page shows no figures for this line")
    sections = soup.select("section.data-pass-instance")
    if not sections:
        raise DataPassPageChangedError("no data pass on the page")
    passes = [_parse_pass(section) for section in sections]
    return DataPassData(
        passes=passes,
        download_speed=next((v for s in sections if (v := _info(s, "Download-Speed"))), None),
        billing_month=next((v for s in sections if (v := _info(s, "Abrechnungsmonat"))), None),
        updated=_updated(soup),
    )


def parse_usage(html: str) -> float:
    """What the current calendar month used in all, in GB (the first month on the page)."""
    soup = BeautifulSoup(html, "html.parser")
    if not _is_data_page(soup):
        raise DataPassNoDataError("the page shows no figures for this line")
    for block in soup.select(".ttInox__speedUsage"):
        if "insgesamt" in _text(block.select_one(".ttInox__speedUsage-Label")).lower():
            if match := _SINGLE.search(_text(block.select_one(".ttInox__speedUsage-Value"))):
                return to_gb(*match.groups())
            break
    raise DataPassPageChangedError("no monthly usage on the page")


class DataPassClient:
    """Fetches and reads both pages.

    Without a token the request has to go over the mobile network. The session
    decides the address family: it must use IPv4 only, so the request takes a
    route that is set for the page's name (such a route matches IPv4). After
    such a fetch, address is what pass.telekom.de resolved to for it (IPv4, as
    the session connects), also when the page answered without figures.

    With the token of an SMS login any line will do. The pages then answer
    directly; a redirect (to the notice or to the error page) or a page without
    figures means the login is gone.
    """

    def __init__(
        self,
        session: aiohttp.ClientSession,
        token: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._session = session
        self._token = token
        self._headers = dict(headers or HEADERS)
        if token:
            self._headers["Cookie"] = f"{TOKEN_COOKIE}={token}"
        self.address: str | None = None

    async def _get(self, path: str) -> str:
        base = LOGIN_URL if self._token else BASE_URL
        try:
            async with self._session.get(
                base + path,
                headers=self._headers,
                timeout=TIMEOUT,
                allow_redirects=not self._token,
            ) as response:
                if self._token and response.status in _REDIRECTS:
                    raise DataPassLoginError("the page did not take the login")
                response.raise_for_status()
                return await response.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise DataPassConnectionError(str(err) or type(err).__name__) from err

    async def async_fetch(self) -> DataPassData:
        """Both pages: the start page first, so a line without figures stops there."""
        if not self._token:
            self.address = await resolve()
        try:
            home = parse_home(await self._get(HOME_PATH))
            used = parse_usage(await self._get(USAGE_PATH))
        except DataPassNoDataError as err:
            if self._token:
                raise DataPassLoginError("the page showed no figures for the login") from err
            raise
        return replace(home, used_month=used)
