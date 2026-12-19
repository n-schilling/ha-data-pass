"""How much a day uses and when the volume runs out, without a plain projection.

Every fetch notes what the tariff's period has used so far (Total - Remaining),
one value per day: the last of that day. The usage of a day is the difference
to the day before, within one period. Days far off the usual (one large download,
a day away from home) are capped around the median, so one of them moves the
estimate only a little; recent days weigh more than older ones. While there are
only few days, the estimate leans on the average of the period so far.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from itertools import pairwise
from statistics import median
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .api import DataPassData
from .const import DOMAIN

STORAGE_VERSION = 1
# Days noted at most, and how far back a day still counts
KEEP_DAYS = 35
WINDOW_DAYS = 28
# A day half as old as this weighs half as much as today
HALF_LIFE_DAYS = 7
# How many days of their own make the estimate leave the period's average
FULL_WEIGHT_DAYS = 7
# A day further off the median than this many spreads is capped there
CAP_SPREADS = 3
# A gap of more days between two values gives no usage per day
MAX_GAP_DAYS = 7
# The median absolute deviation as a standard deviation of normal days
MAD_SCALE = 1.4826


@dataclass(frozen=True)
class Forecast:
    """The usage of a usual day (GB), when the volume runs out at that rate and what
    the whole period will have used by its end (GB, also beyond the volume: what
    the period would need)."""

    rate: float
    runs_out: datetime | None
    days: int
    period_usage: float | None = None

    @property
    def lasts_until(self) -> date | None:
        """The last day the volume lasts all day, in Home Assistant's time zone.

        As coarse as the estimate: the exact time would move with every fetch.
        Running out at 17:47 on the 20th, it lasts until the 19th.
        """
        if self.runs_out is None:
            return None
        return dt_util.as_local(self.runs_out - timedelta(days=1)).date()


def daily_usage(days: dict[str, dict[str, Any]], today: date) -> list[tuple[date, float]]:
    """The usage of every finished day, from the values noted per day.

    A gap of a few days spreads its usage over them; a value lower than the one
    before (a pass that ended, a correction of the page) counts as nothing used.
    """
    noted = sorted(
        (date.fromisoformat(key), value)
        for key, value in days.items()
        if date.fromisoformat(key) < today
    )
    usage: list[tuple[date, float]] = []
    for (before, first), (day, second) in pairwise(noted):
        gap = (day - before).days
        if first.get("end") != second.get("end") or gap > MAX_GAP_DAYS:
            continue
        used = max(0.0, float(second["used"]) - float(first["used"])) / gap
        usage.extend((day - timedelta(days=back), used) for back in range(gap))
    return usage


def robust_rate(usage: list[tuple[date, float]], today: date) -> float | None:
    """The usage of a usual day: capped around the median, recent days weighing more."""
    recent = [(day, used) for day, used in usage if (today - day).days <= WINDOW_DAYS]
    if not recent:
        return None
    values = [used for _, used in recent]
    middle = median(values)
    spread = max(MAD_SCALE * median(abs(value - middle) for value in values), 0.25 * middle, 0.05)
    low, high = max(0.0, middle - CAP_SPREADS * spread), middle + CAP_SPREADS * spread
    weights = [float(0.5 ** ((today - day).days / HALF_LIFE_DAYS)) for day, _ in recent]
    capped = [min(max(value, low), high) for value in values]
    return sum(w * v for w, v in zip(weights, capped, strict=True)) / sum(weights)


def estimate(days: dict[str, dict[str, Any]], data: DataPassData, now: datetime) -> Forecast | None:
    """The forecast from the days noted and the figures of this fetch."""
    today = dt_util.as_local(now).date()
    usage = daily_usage(days, today)
    own = robust_rate(usage, today)
    average = None
    if data.period_start and data.total is not None and data.remaining is not None:
        elapsed = (now - data.period_start).total_seconds() / 86400
        if elapsed >= 1:
            average = max(0.0, data.total - data.remaining) / elapsed
    count = len({day for day, _ in usage if (today - day).days <= WINDOW_DAYS})
    if own is not None and average is not None:
        weight = min(count, FULL_WEIGHT_DAYS) / FULL_WEIGHT_DAYS
        rate = weight * own + (1 - weight) * average
    elif own is not None:
        rate = own
    elif average is not None:
        rate = average
    else:
        return None
    runs_out = None
    if data.remaining is not None and data.remaining > 0 and rate > 0.001:
        runs_out = now + timedelta(days=data.remaining / rate)
    period_usage = None
    if data.period_end and data.total is not None and data.remaining is not None:
        rest = max(0.0, (data.period_end - now).total_seconds() / 86400)
        period_usage = round(max(0.0, data.total - data.remaining) + rate * rest, 2)
    return Forecast(rate=round(rate, 3), runs_out=runs_out, days=count, period_usage=period_usage)


class UsageHistory:
    """The values noted per day, kept in Home Assistant's storage."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.usage"
        )
        self.days: dict[str, dict[str, Any]] = {}

    async def async_load(self) -> None:
        """The days noted before."""
        stored = await self._store.async_load()
        self.days = dict(stored.get("days", {})) if stored else {}

    def period(self, data: DataPassData) -> list[dict[str, Any]]:
        """What the current period had used at the end of each day noted, oldest first."""
        end = data.period_end.isoformat() if data.period_end else None
        return [
            {"date": key, "used": value["used"]}
            for key, value in sorted(self.days.items())
            if end and value.get("end") == end
        ]

    def note(self, data: DataPassData, now: datetime) -> Forecast | None:
        """Note what the period used today and estimate from all days."""
        if data.total is not None and data.remaining is not None:
            today = dt_util.as_local(now).date()
            end = data.period_end.isoformat() if data.period_end else None
            self.days[today.isoformat()] = {
                "used": round(max(0.0, data.total - data.remaining), 3),
                "end": end,
            }
            oldest = (today - timedelta(days=KEEP_DAYS)).isoformat()
            self.days = {key: value for key, value in self.days.items() if key >= oldest}
            self._store.async_delay_save(lambda: {"days": self.days}, 10)
        return estimate(self.days, data, now)

    async def async_remove(self) -> None:
        """Forget the days, with the entry."""
        await self._store.async_remove()
