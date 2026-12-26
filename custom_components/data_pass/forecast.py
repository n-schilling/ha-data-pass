"""How much a day uses and when the volume runs out, without a plain projection.

Every fetch notes what the tariff's period has used so far (Total - Remaining),
one value per day: the last of that day. The usage of a day is the difference
to the day before, within one period. Days far off the usual (one large download,
a day away from home) are capped around the median, so one of them moves the
estimate only a little; recent days weigh more than older ones. While there are
only few days, the estimate leans on the average of the period so far.

The forecast is worked out anew once per hour, half day or day (an option), and
when the period changes or volume is added. The moment the volume runs out moves
only when the new estimate is more than HYSTERESIS off the one shown: between the
page's late, lumpy updates the time goes on while the volume left stays, and
without that the day would jump back and forth at a day's boundary.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from itertools import pairwise
from statistics import median
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .api import DataPassData
from .const import DOMAIN, FORECAST_DAILY, FORECAST_HALF_DAILY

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
# The moment the volume runs out moves only when a new estimate is further off
HYSTERESIS = timedelta(hours=12)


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
    if data.period_start and data.used is not None:
        elapsed = (now - data.period_start).total_seconds() / 86400
        if elapsed >= 1:
            average = data.used / elapsed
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
    if data.period_end and data.used is not None:
        rest = max(0.0, (data.period_end - now).total_seconds() / 86400)
        period_usage = round(data.used + rate * rest, 2)
    return Forecast(rate=round(rate, 3), runs_out=runs_out, days=count, period_usage=period_usage)


def daily_budget(data: DataPassData, now: datetime) -> float | None:
    """What each day may use from now on so the volume lasts the period, GB.

    The rest of today counts as a day: on the last day of the period, all that is
    left. None without the volume left or once the period is over.
    """
    if data.remaining is None or data.period_end is None or data.period_end <= now:
        return None
    days = max(1.0, (data.period_end - now).total_seconds() / 86400)
    return round(max(0.0, data.remaining) / days, 3)


# What a fetch can find changed since the one before
CHANGE_NEW_PERIOD = "new_period"
CHANGE_PASS_ADDED = "pass_added"
CHANGE_PASS_ENDED = "pass_ended"
CHANGE_USED_UP = "used_up"
CHANGES = (CHANGE_NEW_PERIOD, CHANGE_PASS_ADDED, CHANGE_PASS_ENDED, CHANGE_USED_UP)


def _snapshot(data: DataPassData) -> dict[str, Any]:
    """What the next fetch compares with: the period, the booked passes and the volume."""
    return {
        "start": data.period_start.isoformat() if data.period_start else None,
        "end": data.period_key,
        "remaining": data.remaining,
        "used": data.used,
        # The first pass is the tariff's own volume, which a new period replaces
        "passes": [
            {"key": item.key, "name": item.name, "total": item.total} for item in data.passes[1:]
        ],
    }


def changes(seen: dict[str, Any] | None, now: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """What changed between two snapshots, each with what an automation needs to know.

    A new period is one change: the passes of the old one end with it. A period that
    was not known before is none.
    """
    if seen is None:
        return []
    if seen.get("end") not in (None, now["end"]):
        return [(CHANGE_NEW_PERIOD, {"start": now["start"], "end": now["end"]})]
    found: list[tuple[str, dict[str, Any]]] = []
    before = {item["key"]: item for item in seen.get("passes", [])}
    after = {item["key"]: item for item in now["passes"]}
    for key in after.keys() - before.keys():
        found.append(
            (CHANGE_PASS_ADDED, {"name": after[key]["name"], "total": after[key]["total"]})
        )
    for key in before.keys() - after.keys():
        found.append(
            (CHANGE_PASS_ENDED, {"name": before[key]["name"], "total": before[key]["total"]})
        )
    left, was = now["remaining"], seen.get("remaining")
    if left is not None and was is not None and was > 0 >= left:
        found.append((CHANGE_USED_UP, {}))
    return found


def forecast_slot(interval: str, now: datetime) -> str:
    """The hour, half day or day of Home Assistant's time zone a forecast belongs to."""
    local = dt_util.as_local(now)
    if interval == FORECAST_DAILY:
        return local.date().isoformat()
    if interval == FORECAST_HALF_DAILY:
        return f"{local.date().isoformat()} {'pm' if local.hour >= 12 else 'am'}"
    return local.strftime("%Y-%m-%d %H")


def _dump(forecast: Forecast) -> dict[str, Any]:
    stored = asdict(forecast)
    stored["runs_out"] = forecast.runs_out.isoformat() if forecast.runs_out else None
    return stored


def _load(stored: dict[str, Any]) -> Forecast:
    runs_out = stored.get("runs_out")
    return Forecast(
        **{**stored, "runs_out": datetime.fromisoformat(runs_out) if runs_out else None}
    )


class UsageHistory:
    """The values noted per day, kept in Home Assistant's storage."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.usage"
        )
        self.days: dict[str, dict[str, Any]] = {}
        # The forecast shown, which slot it was worked out in, and the period and
        # volume left it was worked out from
        self.kept: dict[str, Any] | None = None
        # What the last fetch with figures read, and what the period before used
        self.seen: dict[str, Any] | None = None
        self.last_period: dict[str, Any] | None = None

    async def async_load(self) -> None:
        """The days noted before, and the forecast shown before."""
        stored = await self._store.async_load()
        self.days = dict(stored.get("days", {})) if stored else {}
        self.kept = stored.get("forecast") if stored else None
        self.seen = stored.get("seen") if stored else None
        self.last_period = stored.get("last_period") if stored else None

    def observe(self, data: DataPassData) -> list[tuple[str, dict[str, Any]]]:
        """What changed since the last fetch with figures; a new period keeps what the old used.

        Kept in storage, so a change while Home Assistant was off shows with the
        first fetch after it. A fetch that names no period, after one that did, is
        left out: the next one that names it is compared with the one before.
        """
        now = _snapshot(data)
        if now["end"] is None and self.seen is not None and self.seen.get("end"):
            return []
        found = changes(self.seen, now)
        if found and found[0][0] == CHANGE_NEW_PERIOD and self.seen is not None:
            self.last_period = {
                "used": self.seen.get("used"),
                "start": self.seen.get("start"),
                "end": self.seen.get("end"),
            }
        if now != self.seen:
            self.seen = now
            self._save()
        return found

    def previous(self, data: DataPassData) -> dict[str, Any] | None:
        """What the period before used, as the last fetch in it read it.

        Until a new period has been seen, from the days noted of an earlier period.
        """
        if self.last_period is not None:
            return self.last_period
        earlier = [
            value for value in self.days.values() if value.get("end") not in (None, data.period_key)
        ]
        if not earlier:
            return None
        end = max(value["end"] for value in earlier)
        used = max(float(value["used"]) for value in earlier if value["end"] == end)
        return {"used": used, "start": None, "end": end}

    @property
    def shown(self) -> Forecast | None:
        """The forecast shown, as last worked out."""
        if self.kept is None or self.kept.get("forecast") is None:
            return None
        return _load(self.kept["forecast"])

    def _continues(self, data: DataPassData) -> bool:
        """Whether the figures go on from those the forecast shown was worked out from:
        the same period, no volume added, not newly used up."""
        if self.kept is None:
            return False
        before = self.kept.get("remaining")
        if self.kept.get("end") != data.period_key or data.remaining is None or before is None:
            return False
        return before >= data.remaining and not data.remaining <= 0 < before

    def period(self, data: DataPassData) -> list[dict[str, Any]]:
        """What the current period had used at the end of each day noted, oldest first."""
        end = data.period_key
        return [
            {"date": key, "used": value["used"]}
            for key, value in sorted(self.days.items())
            if end and value.get("end") == end
        ]

    def note(self, data: DataPassData, now: datetime, interval: str) -> Forecast | None:
        """Note what the period used today and give the forecast to show.

        Worked out anew in a new slot or when the figures do not go on (see
        _continues), else the one shown before; a new
        moment of running out within HYSTERESIS of the one shown keeps that one.
        """
        if data.used is not None:
            today = dt_util.as_local(now).date()
            # A page that names no period leaves the one noted today as it was
            known = self.days.get(today.isoformat(), {}).get("end")
            noted = {"used": round(data.used, 3), "end": data.period_key or known}
            oldest = (today - timedelta(days=KEEP_DAYS)).isoformat()
            days = {key: value for key, value in self.days.items() if key >= oldest}
            days[today.isoformat()] = noted
            if days != self.days:
                self.days = days
                self._save()
        slot = forecast_slot(interval, now)
        shown = self.shown
        continues = self._continues(data)
        if continues and self.kept is not None and self.kept["slot"] == slot:
            return shown
        forecast = estimate(self.days, data, now)
        if (
            continues
            and forecast is not None
            and forecast.runs_out is not None
            and shown is not None
            and shown.runs_out is not None
            and abs(forecast.runs_out - shown.runs_out) <= HYSTERESIS
        ):
            forecast = replace(forecast, runs_out=shown.runs_out)
        kept = {
            "slot": slot,
            "end": data.period_key,
            "remaining": data.remaining,
            "forecast": _dump(forecast) if forecast else None,
        }
        if kept != self.kept:
            self.kept = kept
            self._save()
        return forecast

    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {
                "days": self.days,
                "forecast": self.kept,
                "seen": self.seen,
                "last_period": self.last_period,
            },
            10,
        )

    async def async_remove(self) -> None:
        """Forget the days, with the entry."""
        await self._store.async_remove()
