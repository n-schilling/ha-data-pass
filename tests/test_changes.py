"""What the page says beyond the figures, and what changes from one fetch to the next.

The budget per day, when the page counted, throttling, what the period before
used and the changes entity.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_capture_events
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import HomeAssistant

from custom_components.data_pass.api import DataPassData, Pass, parse_home
from custom_components.data_pass.forecast import (
    CHANGE_NEW_PERIOD,
    CHANGE_PASS_ADDED,
    CHANGE_PASS_ENDED,
    CHANGE_USED_UP,
    UsageHistory,
    _snapshot,
    changes,
    daily_budget,
)

from .conftest import page, serve

START = datetime(2026, 12, 1, tzinfo=UTC)
END = datetime(2026, 12, 31, 22, 59, 59, tzinfo=UTC)


def item(name: str, remaining: float | None, total: float | None, **times: datetime) -> Pass:
    return Pass(
        name=name,
        status="Aktiv",
        remaining=remaining,
        total=total,
        start=times.get("start", START),
        end=times.get("end", END),
    )


def figures(*passes: Pass, speed: str | None = None) -> DataPassData:
    return DataPassData(passes=list(passes), download_speed=speed)


TARIFF = item("Dein Datenvolumen", 30.0, 70.0)
BOOKED = item("2 GB Pass", 2.0, 2.0, start=datetime(2026, 12, 20, tzinfo=UTC))


def test_page_updated() -> None:
    """The time the page names, in its own time zone; none when it names none."""
    data = parse_home(page("home.html"))
    assert data.updated == datetime(2026, 9, 21, 8, tzinfo=UTC)
    without = page("home.html").replace("21.09.2026 um 10:00 Uhr", "")
    assert parse_home(without).updated is None
    # Without the tooltip between label and date
    assert parse_home(page("home_passes.html")).updated == datetime(2026, 9, 21, 8, tzinfo=UTC)
    wrong = page("home.html").replace("21.09.2026", "31.02.2026")
    assert parse_home(wrong).updated is None
    day_only = page("home.html").replace(" um 10:00 Uhr", "")
    assert parse_home(day_only).updated == datetime(2026, 9, 20, 22, tzinfo=UTC)


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (figures(TARIFF, speed="bis zu 50 Mbit/s"), False),
        (figures(TARIFF, speed="64 kbit/s"), True),
        (figures(item("Dein Datenvolumen", 0.0, 70.0), speed="bis zu 50 Mbit/s"), True),
        (figures(TARIFF), False),
        (figures(item("Unlimited", None, None)), None),
    ],
)
def test_throttled(data: DataPassData, expected: bool | None) -> None:
    """Used up or a speed below 1 Mbit/s is slow; nothing known is unknown."""
    assert data.throttled is expected


def test_daily_budget() -> None:
    """What is left over the days left, today counted whole; nothing once the period is over."""
    assert daily_budget(figures(TARIFF), END - timedelta(days=10)) == 3.0
    assert daily_budget(figures(TARIFF), END - timedelta(hours=5)) == 30.0
    assert daily_budget(figures(item("Dein Datenvolumen", -1.0, 70.0)), START) == 0.0
    assert daily_budget(figures(TARIFF), END) is None
    assert daily_budget(figures(item("Unlimited", None, None)), START) is None


def test_changes() -> None:
    """Passes booked and ended, the volume used up, and a new period as one change."""
    before = _snapshot(figures(TARIFF))
    assert changes(None, before) == []
    assert changes(before, before) == []
    booked = _snapshot(figures(TARIFF, BOOKED))
    assert changes(before, booked) == [(CHANGE_PASS_ADDED, {"name": "2 GB Pass", "total": 2.0})]
    assert changes(booked, before) == [(CHANGE_PASS_ENDED, {"name": "2 GB Pass", "total": 2.0})]
    used_up = _snapshot(figures(item("Dein Datenvolumen", 0.0, 70.0)))
    assert changes(before, used_up) == [(CHANGE_USED_UP, {})]
    assert changes(used_up, used_up) == []
    later = END + timedelta(days=31)
    new = _snapshot(figures(item("Dein Datenvolumen", 70.0, 70.0, start=END, end=later), BOOKED))
    assert changes(booked, new) == [
        (CHANGE_NEW_PERIOD, {"start": END.isoformat(), "end": later.isoformat()})
    ]


async def test_last_period(hass: HomeAssistant) -> None:
    """A new period keeps what the old one used; before that, the days noted tell it."""
    history = UsageHistory(hass, "entry")
    assert history.observe(figures(TARIFF)) == []
    assert history.previous(figures(TARIFF)) is None
    history.days = {
        "2026-11-29": {"used": 60.0, "end": "2026-11-30T22:59:59+00:00"},
        "2026-11-30": {"used": 64.5, "end": "2026-11-30T22:59:59+00:00"},
        "2026-12-01": {"used": 1.0, "end": END.isoformat()},
    }
    assert history.previous(figures(TARIFF)) == {
        "used": 64.5,
        "start": None,
        "end": "2026-11-30T22:59:59+00:00",
    }
    later = END + timedelta(days=31)
    new = figures(item("Dein Datenvolumen", 70.0, 70.0, start=END, end=later))
    assert [kind for kind, _ in history.observe(new)] == [CHANGE_NEW_PERIOD]
    assert history.previous(new) == {
        "used": 40.0,
        "start": START.isoformat(),
        "end": END.isoformat(),
    }


async def test_period_missing_once(hass: HomeAssistant) -> None:
    """A fetch without the period is no new period; the next one with it goes on as before."""
    history = UsageHistory(hass, "entry")
    unnamed = figures(replace(TARIFF, remaining=29.0, start=None, end=None))
    # Not known before: no change either once the page names it
    assert history.observe(unnamed) == []
    assert history.observe(figures(TARIFF)) == []
    now = END - timedelta(days=10)
    history.note(figures(TARIFF), now, "hourly")
    assert history.observe(unnamed) == []
    history.note(unnamed, now, "hourly")
    assert list(history.days.values()) == [{"used": 41.0, "end": END.isoformat()}]
    assert history.observe(figures(TARIFF, BOOKED)) == [
        (CHANGE_PASS_ADDED, {"name": "2 GB Pass", "total": 2.0})
    ]
    assert history.last_period is None


async def test_entities(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """The budget, the page's time and throttling as the fixture page has them."""
    freezer.move_to(datetime(2026, 9, 21, tzinfo=UTC))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    states = {
        entity_id: hass.states.get(entity_id)
        for entity_id in (
            "sensor.data_pass_budget_per_day",
            "sensor.data_pass_page_updated",
            "binary_sensor.data_pass_throttled",
            "sensor.data_pass_used_last_period",
        )
    }
    assert {key: state.state for key, state in states.items() if state} == {
        "sensor.data_pass_budget_per_day": "3.142",
        "sensor.data_pass_page_updated": "2026-09-21T08:00:00+00:00",
        "binary_sensor.data_pass_throttled": "off",
        "sensor.data_pass_used_last_period": "unknown",
    }
    throttled = states["binary_sensor.data_pass_throttled"]
    assert throttled is not None
    assert throttled.attributes["speed"] == 50.0


async def test_changes_fire(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """Each change a fetch finds fires once, also two from one fetch; none without a change."""
    events = async_capture_events(hass, EVENT_STATE_CHANGED)
    serve(aioclient_mock, home="home_passes.html")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    fired: list[dict[str, Any]] = [
        dict(event.data["new_state"].attributes)
        for event in events
        if event.data["entity_id"] == "event.data_pass_changes"
    ]
    assert sorted((item["event_type"], item.get("name")) for item in fired) == [
        (CHANGE_PASS_ADDED, "2 GB Pass"),
        (CHANGE_PASS_ADDED, "Unlimited Daypass"),
    ]
    events.clear()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert not [
        event
        for event in events
        if event.data["entity_id"] == "event.data_pass_changes"
        and event.data["new_state"].state != event.data["old_state"].state
    ]


async def test_change_before_the_entity(
    hass: HomeAssistant, hass_storage: dict[str, Any], aioclient_mock: AiohttpClientMocker
) -> None:
    """A change the first fetch finds, before the entity was added, still fires."""
    seen = _snapshot(parse_home(page("home.html")))
    seen["passes"] = [{"key": "gone", "name": "Old pass", "total": 1.0}]
    entry = MockConfigEntry(domain="data_pass", title="Data Pass")
    entry.add_to_hass(hass)
    hass_storage[f"data_pass.{entry.entry_id}.usage"] = {
        "version": 1,
        "key": f"data_pass.{entry.entry_id}.usage",
        "data": {"days": {}, "forecast": None, "seen": seen, "last_period": None},
    }
    serve(aioclient_mock)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get("event.data_pass_changes")
    assert state is not None
    assert state.attributes["event_type"] == CHANGE_PASS_ENDED
    assert state.attributes["name"] == "Old pass"
    assert entry.runtime_data.changes == []
