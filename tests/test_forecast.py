"""The forecast: usage per day with outliers capped, and when the volume runs out."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.data_pass.api import DataPassData, Pass
from custom_components.data_pass.forecast import (
    HYSTERESIS,
    Forecast,
    UsageHistory,
    daily_usage,
    estimate,
    forecast_slot,
    robust_rate,
)

from .conftest import DOMAIN, serve

END = "2026-12-31T22:59:59+00:00"
TODAY = date(2026, 12, 20)
NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)


def noted(*used: float, end: str = END, first: date = date(2026, 12, 10)) -> dict[str, Any]:
    """One value per day, the last one yesterday when there are ten."""
    return {
        (first + timedelta(days=index)).isoformat(): {"used": value, "end": end}
        for index, value in enumerate(used)
    }


def figures(remaining: float, total: float = 70, start: datetime | None = None) -> DataPassData:
    """A fetch with the tariff's volume alone."""
    item = Pass(
        name="Dein Datenvolumen",
        status="Aktiv",
        remaining=remaining,
        total=total,
        start=start or datetime(2026, 12, 10, tzinfo=UTC),
        end=datetime.fromisoformat(END),
    )
    return DataPassData(passes=[item], download_speed=None, billing_month=None, used_month=None)


def test_daily_usage() -> None:
    """Differences of finished days; gaps spread, drops count as nothing, periods apart."""
    days = {
        **noted(1.0, 2.0, first=date(2026, 12, 10)),
        # Two days later: two days of 1.5
        "2026-12-13": {"used": 5.0, "end": END},
        # Lower than before: nothing used
        "2026-12-14": {"used": 4.0, "end": END},
        # A new period: no difference to the old one
        "2026-12-15": {"used": 0.5, "end": "2027-01-31T22:59:59+00:00"},
        # Too long a gap
        "2026-12-25": {"used": 9.0, "end": "2027-01-31T22:59:59+00:00"},
        # Today is not finished
        "2026-12-20": {"used": 99.0, "end": END},
    }
    assert daily_usage(days, TODAY) == [
        (date(2026, 12, 11), 1.0),
        (date(2026, 12, 13), 1.5),
        (date(2026, 12, 12), 1.5),
        (date(2026, 12, 14), 0.0),
    ]


def test_outlier_is_capped() -> None:
    """One day with a large download moves the rate only a little."""
    usage = [(TODAY - timedelta(days=back), 1.0) for back in range(1, 11)]
    plain = robust_rate(usage, TODAY)
    assert plain == pytest.approx(1.0)
    usage[0] = (usage[0][0], 20.0)
    rate = robust_rate(usage, TODAY)
    assert rate is not None
    # The plain mean of the same days would be far above 2.9
    assert 1.0 < rate < 1.4
    assert robust_rate([], TODAY) is None
    # Older than the window: not counted
    assert robust_rate([(TODAY - timedelta(days=40), 3.0)], TODAY) is None


def test_recent_days_weigh_more() -> None:
    """After a change of habit the rate follows the recent days."""
    usage = [(TODAY - timedelta(days=back), 1.0) for back in range(8, 22)]
    usage += [(TODAY - timedelta(days=back), 1.6) for back in range(1, 8)]
    rate = robust_rate(usage, TODAY)
    assert rate is not None
    assert rate > 1.0 + 0.6 * 7 / 21


def test_estimate_leans_on_the_period_first() -> None:
    """Without days of its own the period's average; with a week of them, those alone."""
    data = figures(remaining=60, start=datetime(2026, 12, 10, 12, tzinfo=UTC))
    # Ten days, 10 GB: 1 GB a day, 60 GB last 60 days
    forecast = estimate({}, data, NOW)
    assert forecast is not None
    assert forecast.rate == pytest.approx(1.0)
    assert forecast.days == 0
    assert forecast.runs_out == NOW + timedelta(days=60)
    # 60 days from noon: the last whole day is the day before, in the local time zone
    assert forecast.lasts_until == dt_util.as_local(NOW + timedelta(days=59)).date()
    # 10 GB so far and 1 GB a day for the 11.46 days to the end
    assert forecast.period_usage == pytest.approx(10 + 11.458, abs=0.01)
    days = noted(*(2.0 * index for index in range(10)))
    forecast = estimate(days, data, NOW)
    assert forecast is not None
    assert forecast.days == 9
    assert forecast.rate == pytest.approx(2.0)
    # Three days of their own: between the two
    forecast = estimate(noted(0.0, 2.0, 4.0, 6.0, first=date(2026, 12, 16)), data, NOW)
    assert forecast is not None
    assert forecast.rate == pytest.approx(3 / 7 * 2.0 + 4 / 7 * 1.0, abs=1e-3)


def test_estimate_edges() -> None:
    """Too early for an average, nothing used, nothing left."""
    young = figures(remaining=70, start=NOW - timedelta(hours=5))
    assert estimate({}, young, NOW) is None
    forecast = estimate(noted(1.0, 1.0, first=date(2026, 12, 18)), young, NOW)
    assert forecast is not None
    assert forecast.rate == 0
    assert forecast.runs_out is None
    assert forecast.lasts_until is None
    empty = figures(remaining=0)
    forecast = estimate({}, empty, NOW)
    assert forecast is not None
    assert forecast.runs_out is None
    unknown = DataPassData(passes=[], download_speed=None, billing_month=None, used_month=None)
    assert estimate({}, unknown, NOW) is None
    # After the period's end nothing more comes to it
    late = estimate({}, figures(remaining=60), datetime(2027, 1, 2, tzinfo=UTC))
    assert late is not None
    assert late.period_usage == 10


async def test_days_noted_and_kept(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
    hass_storage: dict[str, Any],
) -> None:
    """Every fetch notes today's value; the days survive a restart and go with the entry."""
    old = (dt_util.now().date() - timedelta(days=60)).isoformat()
    serve(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    key = f"{DOMAIN}.{entry.entry_id}.usage"
    yesterday = (dt_util.now().date() - timedelta(days=1)).isoformat()
    hass_storage[key] = {
        "version": 1,
        "key": key,
        "data": {"days": {old: {"used": 1.0, "end": None}, yesterday: {"used": 10.0, "end": None}}},
    }
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    days = entry.runtime_data.history.days
    # The fixture's period has no end that matches: no day of its own, the old day gone
    assert old not in days
    assert days[dt_util.now().date().isoformat()]["used"] == 18.58
    state = hass.states.get("sensor.data_pass_usage_per_day")
    assert state is not None
    assert float(state.state) > 0
    assert state.attributes["days"] == 0
    assert hass.states.get("sensor.data_pass_lasts_until").state not in ("unknown", "unavailable")  # type: ignore[union-attr]
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert dt_util.now().date().isoformat() in hass_storage[key]["data"]["days"]
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage


async def test_no_forecast_yet(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Without a forecast the two sensors are unknown and no day is counted."""
    entry.runtime_data.forecast = None
    entry.runtime_data.async_update_listeners()
    assert hass.states.get("sensor.data_pass_usage_per_day").state == "unknown"  # type: ignore[union-attr]
    assert hass.states.get("sensor.data_pass_usage_per_day").attributes["days"] == 0  # type: ignore[union-attr]
    assert hass.states.get("sensor.data_pass_lasts_until").state == "unknown"  # type: ignore[union-attr]


async def test_runs_short_and_usage_by_day(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Whether the volume lasts, by how much it falls short, and the days for the chart."""
    short = "binary_sensor.data_pass_volume_runs_short"
    coordinator = entry.runtime_data
    end = coordinator.data.period_end
    assert end is not None
    # The fixture's period ended long ago: nothing more comes to it, it lasted
    state = hass.states.get(short)
    assert state is not None
    assert state.state == "off"
    assert state.attributes["shortfall"] == 0
    expected = hass.states.get("sensor.data_pass_expected_by_period_end")
    assert expected is not None
    today = dt_util.now().date().isoformat()
    assert expected.attributes["usage_by_day"] == [{"date": today, "used": 18.58}]
    # A day of another period is not part of the chart
    coordinator.history.days["2026-01-01"] = {"used": 3.0, "end": "2026-01-31T00:00:00+00:00"}
    assert coordinator.history.period(coordinator.data) == [{"date": today, "used": 18.58}]
    coordinator.forecast = Forecast(
        rate=5.0, runs_out=end - timedelta(days=3), days=7, period_usage=65.5
    )
    coordinator.async_update_listeners()
    state = hass.states.get(short)
    assert state is not None
    assert state.state == "on"
    assert state.attributes["shortfall"] == 15.5
    assert state.attributes["lasts_until"] == dt_util.as_local(end - timedelta(days=4)).date()
    coordinator.forecast = None
    coordinator.async_update_listeners()
    assert hass.states.get(short).state == "unknown"  # type: ignore[union-attr]
    # Used up counts as running short, forecast or not
    coordinator.data = replace(
        coordinator.data, passes=[replace(coordinator.data.passes[0], remaining=0)]
    )
    coordinator.async_update_listeners()
    assert hass.states.get(short).state == "on"  # type: ignore[union-attr]


async def test_usage_by_day_not_recorded(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The days are for the card; the recorder keeps the figures themselves."""
    registry = er.async_get(hass)
    item = registry.async_get("sensor.data_pass_expected_by_period_end")
    assert item is not None
    entity = hass.data["sensor"].get_entity(item.entity_id)
    assert entity._unrecorded_attributes == frozenset({"usage_by_day"})


async def test_lasts_until_whole_days(hass: HomeAssistant) -> None:
    """The last day the volume lasts all day: running out at midnight, the day before."""
    midnight = dt_util.start_of_local_day(datetime(2027, 1, 20))
    for runs_out, day in (
        (midnight + timedelta(hours=17, minutes=47), date(2027, 1, 19)),
        (midnight, date(2027, 1, 19)),
        (midnight + timedelta(seconds=1), date(2027, 1, 19)),
        (midnight - timedelta(seconds=1), date(2027, 1, 18)),
    ):
        assert Forecast(rate=1, runs_out=runs_out, days=7).lasts_until == day


def test_forecast_slot() -> None:
    """An hour, a half day or a day of Home Assistant's time zone."""
    morning = dt_util.start_of_local_day(datetime(2026, 12, 20)) + timedelta(hours=9, minutes=21)
    evening = morning + timedelta(hours=10)
    assert forecast_slot("hourly", morning) == "2026-12-20 09"
    assert forecast_slot("hourly", evening) == "2026-12-20 19"
    assert forecast_slot("half_daily", morning) == "2026-12-20 am"
    assert forecast_slot("half_daily", evening) == "2026-12-20 pm"
    assert forecast_slot("daily", morning) == forecast_slot("daily", evening) == "2026-12-20"


async def test_kept_within_slot_and_hysteresis(hass: HomeAssistant) -> None:
    """Within a slot the forecast stays; a new one moves the day only when far enough off."""
    history = UsageHistory(hass, "hysteresis")
    first = history.note(figures(50), NOW, "hourly")
    assert first is not None
    assert first.runs_out is not None
    # The same hour: the forecast stays, though a little was used
    assert history.note(figures(49.9), NOW + timedelta(minutes=15), "hourly") == first
    # The next hour: worked out anew, but the moment moved by less than HYSTERESIS
    later = NOW + timedelta(hours=1)
    second = history.note(figures(49.9), later, "hourly")
    assert second is not None
    fresh = estimate(history.days, figures(49.9), later)
    assert fresh is not None
    assert fresh.runs_out is not None
    assert fresh.runs_out != first.runs_out
    assert abs(fresh.runs_out - first.runs_out) <= HYSTERESIS
    assert second.runs_out == first.runs_out
    assert second.rate == fresh.rate
    # Far off: the moment follows
    third = history.note(figures(40), later + timedelta(hours=1), "hourly")
    assert third is not None
    assert third.runs_out is not None
    assert first.runs_out - third.runs_out > HYSTERESIS
    # Once a day: the rest of the day keeps it
    history = UsageHistory(hass, "daily")
    daily = history.note(figures(50), NOW, "daily")
    assert history.note(figures(45), NOW + timedelta(hours=5), "daily") == daily


@pytest.mark.parametrize(
    ("before", "after"),
    [
        # A pass booked: more volume left
        (figures(10), figures(30)),
        # Used up
        (figures(1), figures(0)),
        # A new period
        (figures(10), replace(figures(10), passes=[replace(figures(10).passes[0], end=None)])),
        # No volume left named before, one now
        (
            replace(figures(10), passes=[replace(figures(10).passes[0], remaining=None)]),
            figures(10),
        ),
    ],
)
async def test_worked_out_at_once(
    hass: HomeAssistant, before: DataPassData, after: DataPassData
) -> None:
    """Figures that do not go on from the last ones count at once, without hysteresis."""
    history = UsageHistory(hass, "at_once")
    history.note(before, NOW, "daily")
    later = NOW + timedelta(minutes=30)
    assert history.note(after, later, "daily") == estimate(history.days, after, later)


async def test_no_forecast_kept(hass: HomeAssistant) -> None:
    """No forecast yet: none until the next slot."""
    history = UsageHistory(hass, "none")
    young = figures(70, start=NOW - timedelta(hours=1))
    assert history.note(young, NOW, "daily") is None
    assert history.shown is None
    assert history.note(young, NOW + timedelta(minutes=1), "daily") is None


async def test_kept_over_a_restart(
    hass: HomeAssistant, hass_storage: dict[str, Any], freezer: FrozenDateTimeFactory
) -> None:
    """The forecast shown and its slot are stored with the days and loaded again."""
    history = UsageHistory(hass, "restart")
    shown = history.note(figures(50), NOW, "daily")
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    stored = hass_storage[f"{DOMAIN}.restart.usage"]["data"]
    assert stored["forecast"]["slot"] == forecast_slot("daily", NOW)
    again = UsageHistory(hass, "restart")
    await again.async_load()
    assert again.shown == shown
    assert again.note(figures(45), NOW + timedelta(hours=2), "daily") == shown
