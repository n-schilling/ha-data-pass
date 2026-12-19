"""Reading the pages: figures, passes, the notice for other lines and a changed page."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import socket
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.data_pass.api import (
    DataPassData,
    DataPassNoDataError,
    DataPassPageChangedError,
    Pass,
    parse_home,
    parse_usage,
    resolve,
    to_gb,
    to_mbit,
)

from .conftest import page


def test_home() -> None:
    """The tariff's volume, its period, the speed and the billing month."""
    data = parse_home(page("home.html"))
    assert data.remaining == 31.42
    assert data.total == 50
    assert data.period_start == datetime(2026, 9, 1, tzinfo=UTC)
    assert data.period_end == datetime(2026, 9, 30, 23, 59, 59, tzinfo=UTC)
    assert data.download_speed == "bis zu 50 Mbit/s"
    assert data.billing_month == "September 2026"
    # The offers below the passes are no pass
    assert [item.name for item in data.passes] == ["Dein Datenvolumen"]
    assert data.passes[0].status == "Aktiv"


def test_home_with_passes() -> None:
    """Booked passes add to the volume; one without a volume is listed but not counted."""
    data = parse_home(page("home_passes.html"))
    assert [item.name for item in data.passes] == [
        "Dein Datenvolumen",
        "2 GB Pass",
        "Unlimited Daypass",
    ]
    assert data.remaining == round(31.42 + 0.512, 3)
    assert data.total == 52
    unlimited = data.passes[2]
    assert unlimited.unlimited
    assert unlimited.as_dict() == {
        "name": "Unlimited Daypass",
        "status": "Aktiv",
        "remaining": None,
        "total": None,
        "unlimited": True,
        "start": None,
        "end": None,
    }
    # The period is the tariff's, the first pass
    assert data.period_end == datetime(2026, 9, 30, 23, 59, 59, tzinfo=UTC)
    assert data.passes[1].as_dict()["end"] == "2026-09-13T00:26:40+00:00"


def test_usage() -> None:
    """The first month on the page is the current one."""
    assert parse_usage(page("usage.html")) == 18.58


def test_notice() -> None:
    """Over another line the page shows a notice instead of the figures."""
    with pytest.raises(DataPassNoDataError):
        parse_home(page("notice.html"))
    with pytest.raises(DataPassNoDataError):
        parse_usage(page("notice.html"))


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ('class="data-pass-instance"', 'class="data-pass"'),
        ('class="volume fit-text-to-container"', 'class="amount"'),
        ('<div class="volume-unit">GB</div>', ""),
        ("31,42", ""),
    ],
)
def test_home_changed(old: str, new: str) -> None:
    """The data page without its figures where they were is a changed page."""
    html = page("home.html")
    assert old in html
    with pytest.raises(DataPassPageChangedError):
        parse_home(html.replace(old, new))


@pytest.mark.parametrize(
    ("old", "new"),
    [("insgesamt", "gesamt"), ("18,58 GB", "-")],
)
def test_usage_changed(old: str, new: str) -> None:
    """The usage page without its monthly total is a changed page."""
    with pytest.raises(DataPassPageChangedError):
        parse_usage(page("usage.html").replace(old, new))


def test_home_without_optional_parts() -> None:
    """Without the countdown and the info rows the volume still counts."""
    html = page("home.html")
    for part in ("updateCountdown", "Download-Speed:", "Abrechnungsmonat:"):
        html = html.replace(part, "x")
    data = parse_home(html)
    assert (data.remaining, data.period_start, data.period_end) == (31.42, None, None)
    assert (data.download_speed, data.billing_month) == (None, None)


def test_units() -> None:
    """Figures as the page writes them, in decimal GB."""
    assert to_gb("1.234,5", "MB") == 1.234
    assert to_gb("512", "kB") == 0.001
    assert to_gb("1,5", "TB") == 1500
    assert to_gb("3", None) == 3


def test_empty_data() -> None:
    """No passes, no figures."""
    data = DataPassData()
    assert (data.remaining, data.total, data.period_start, data.period_end) == (
        None,
        None,
        None,
        None,
    )
    only_unlimited = DataPassData(passes=[Pass("Day", "Aktiv", None, None, None, None)])
    assert (only_unlimited.remaining, only_unlimited.total) == (None, None)


async def test_resolve() -> None:
    """The IPv4 addresses, sorted and each once; None when the name does not resolve."""
    found = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("109.237.176.34", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("109.237.176.33", 443)),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("109.237.176.33", 443)),
    ]
    loop = asyncio.get_running_loop()
    with patch.object(loop, "getaddrinfo", AsyncMock(return_value=found)) as getaddrinfo:
        assert await resolve() == "109.237.176.33, 109.237.176.34"
    getaddrinfo.assert_awaited_once_with(
        "pass.telekom.de", 443, family=socket.AF_INET, type=socket.SOCK_STREAM
    )
    with patch.object(loop, "getaddrinfo", AsyncMock(return_value=[])):
        assert await resolve() is None
    with patch.object(loop, "getaddrinfo", AsyncMock(side_effect=socket.gaierror("no name"))):
        assert await resolve() is None


@pytest.mark.parametrize(
    ("text", "mbit"),
    [
        ("bis zu 50 Mbit/s", 50),
        ("bis zu 7,2 Mbit/s", 7.2),
        ("64 kbit/s", 0.064),
        ("1 GBit/s", 1000),
        ("schnell", None),
        (None, None),
    ],
)
def test_to_mbit(text: str | None, mbit: float | None) -> None:
    """The speed as the page writes it, in Mbit/s."""
    assert to_mbit(text) == mbit
    assert DataPassData(download_speed=text).speed == mbit
