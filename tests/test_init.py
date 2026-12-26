"""Setup, the sensors, failures, the repairs and removing the entry."""

from __future__ import annotations

from datetime import timedelta
import socket
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, issue_registry as ir

from custom_components.data_pass.const import CONF_SCAN_INTERVAL, RETRIES, RETRY_SECONDS

from .conftest import DOMAIN, HOME, USAGE, page, serve

REMAINING = "sensor.data_pass_remaining"


async def test_sensors(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Every figure is a sensor of one service device."""
    assert entry.state is ConfigEntryState.LOADED
    states = {
        "sensor.data_pass_remaining": "31.42",
        "sensor.data_pass_total": "50.0",
        "sensor.data_pass_used_this_month": "18.58",
        "sensor.data_pass_period_start": "2026-09-01T00:00:00+00:00",
        "sensor.data_pass_period_end": "2026-09-30T23:59:59+00:00",
        "sensor.data_pass_download_speed": "bis zu 50 Mbit/s",
        "sensor.data_pass_billing_month": "September 2026",
    }
    for entity_id, value in states.items():
        state = hass.states.get(entity_id)
        assert state is not None, entity_id
        assert state.state == value, entity_id
    remaining = hass.states.get(REMAINING)
    assert remaining is not None
    assert remaining.attributes["unit_of_measurement"] == "GB"
    assert remaining.attributes["device_class"] == "data_size"
    assert remaining.attributes["passes"][0]["name"] == "Dein Datenvolumen"
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), entry.entry_id
    )
    assert device is not None
    assert device.name == "Data Pass"
    assert device.entry_type is dr.DeviceEntryType.SERVICE


async def test_ipv4_session(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """The page is fetched over IPv4 only, so a route for its name over the mobile line applies."""
    serve(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    with patch(
        "custom_components.data_pass.coordinator.async_get_clientsession",
        wraps=__import__(
            "homeassistant.helpers.aiohttp_client", fromlist=["x"]
        ).async_get_clientsession,
    ) as session:
        assert await hass.config_entries.async_setup(entry.entry_id)
    session.assert_called_once_with(hass, family=socket.AF_INET)


async def test_every_fetch_reports(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """A fetch with the same figures writes the states again: last_reported shows their age."""
    before = hass.states.get(REMAINING)
    assert before is not None
    # Home Assistant moves last_reported on the state object it keeps
    reported, changed = before.last_reported, before.last_changed
    freezer.tick(timedelta(minutes=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    after = hass.states.get(REMAINING)
    assert after is not None
    assert after.state == before.state
    assert after.last_changed == changed
    assert after.last_reported > reported


async def test_interval_option(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The interval comes from the options, by default an hour."""
    assert entry.runtime_data.update_interval == timedelta(hours=1)
    hass.config_entries.async_update_entry(entry, options={CONF_SCAN_INTERVAL: 30})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval == timedelta(minutes=30)


async def _tick(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    freezer.tick(timedelta(minutes=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_no_data_repair(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A page without figures makes the sensors unavailable; twice in a row raises the repair."""
    issues = ir.async_get(hass)
    serve(aioclient_mock, home="notice.html")
    await _tick(hass, freezer)
    assert hass.states.get(REMAINING).state == STATE_UNAVAILABLE  # type: ignore[union-attr]
    assert issues.async_get_issue(DOMAIN, "no_data") is None
    await _tick(hass, freezer)
    issue = issues.async_get_issue(DOMAIN, "no_data")
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    # Figures again: the sensors come back and the repair goes
    serve(aioclient_mock)
    await _tick(hass, freezer)
    assert hass.states.get(REMAINING).state == "31.42"  # type: ignore[union-attr]
    assert issues.async_get_issue(DOMAIN, "no_data") is None


async def test_page_changed_repair(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A changed page raises its own repair; another problem in between starts counting again."""
    issues = ir.async_get(hass)
    changed = page("home.html").replace("data-pass-instance", "data-pass")
    aioclient_mock.clear_requests()
    aioclient_mock.get(HOME, text=changed)
    await _tick(hass, freezer)
    # A line without figures in between: no repair for either yet
    serve(aioclient_mock, home="notice.html")
    await _tick(hass, freezer)
    aioclient_mock.clear_requests()
    aioclient_mock.get(HOME, text=changed)
    await _tick(hass, freezer)
    assert issues.async_get_issue(DOMAIN, "page_changed") is None
    assert issues.async_get_issue(DOMAIN, "no_data") is None
    await _tick(hass, freezer)
    issue = issues.async_get_issue(DOMAIN, "page_changed")
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.ERROR


async def test_unreachable_is_no_repair(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A page that cannot be reached makes the sensors unavailable without a repair."""
    for _ in range(3):
        aioclient_mock.clear_requests()
        aioclient_mock.get(HOME, exc=TimeoutError())
        await _tick(hass, freezer)
    assert hass.states.get(REMAINING).state == STATE_UNAVAILABLE  # type: ignore[union-attr]
    assert not [
        issue for (domain, _), issue in ir.async_get(hass).issues.items() if domain == DOMAIN
    ]
    aioclient_mock.clear_requests()
    aioclient_mock.get(HOME, status=500)
    await _tick(hass, freezer)
    assert hass.states.get(REMAINING).state == STATE_UNAVAILABLE  # type: ignore[union-attr]


async def test_unreachable_is_tried_again_soon(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A page out of reach is tried again after minutes, three times, then at the interval."""

    async def wait(seconds: int) -> int:
        """Let the time pass and tell how many requests it brought."""
        before = aioclient_mock.call_count
        freezer.tick(timedelta(seconds=seconds))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
        return aioclient_mock.call_count - before

    aioclient_mock.clear_requests()
    aioclient_mock.get(HOME, exc=TimeoutError())
    await _tick(hass, freezer)
    assert await wait(60) == 0
    assert [await wait(RETRY_SECONDS) for _ in range(RETRIES)] == [1] * RETRIES
    # Still out of reach: no more tries before the interval
    assert await wait(RETRY_SECONDS) == 0
    assert await wait(3600) == 1
    # Back in reach, the next failure is tried again soon
    serve(aioclient_mock)
    await _tick(hass, freezer)
    assert hass.states.get(REMAINING).state == "31.42"  # type: ignore[union-attr]
    aioclient_mock.clear_requests()
    aioclient_mock.get(HOME, exc=TimeoutError())
    await _tick(hass, freezer)
    serve(aioclient_mock)
    assert await wait(RETRY_SECONDS + 2) == 2
    assert hass.states.get(REMAINING).state == "31.42"  # type: ignore[union-attr]


async def test_setup_retries_and_counts(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Without figures the setup is retried; the count of the problem carries across retries."""
    serve(aioclient_mock, home="notice.html")
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    await hass.config_entries.async_reload(entry.entry_id)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "no_data") is not None


async def test_usage_page_without_figures(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The usage page counts like the start page."""
    serve(aioclient_mock, usage="notice.html")
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert [str(call[1]) for call in aioclient_mock.mock_calls] == [HOME, USAGE]


async def test_unload_and_remove(
    hass: HomeAssistant, entry: MockConfigEntry, freezer: FrozenDateTimeFactory
) -> None:
    """Unloading keeps the card; removing takes it, the repairs and the count away."""
    ir.async_create_issue(
        hass,
        DOMAIN,
        "no_data",
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key="no_data",
    )
    with patch("custom_components.data_pass.async_unload_card") as unload_card:
        assert await hass.config_entries.async_unload(entry.entry_id)
        unload_card.assert_not_called()
        assert entry.state is ConfigEntryState.NOT_LOADED
        await hass.config_entries.async_remove(entry.entry_id)
        unload_card.assert_called_once_with(hass)
    assert ir.async_get(hass).async_get_issue(DOMAIN, "no_data") is None


MOBILE = "binary_sensor.data_pass_reached_over_mobile_network"
PEER = "custom_components.data_pass.api.resolve"


async def test_mobile_network_follows_every_fetch(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """On with figures, off with the notice, unavailable while no page answers.

    It stays available without figures, when the figures are not.
    """
    with patch(PEER, return_value="109.237.176.33"):
        await _tick(hass, freezer)
    state = hass.states.get(MOBILE)
    assert state is not None
    assert state.state == "on"
    assert state.attributes["address"] == "109.237.176.33"
    serve(aioclient_mock, home="notice.html")
    with patch(PEER, return_value="109.237.176.33"):
        await _tick(hass, freezer)
        reported = hass.states.get(MOBILE).last_reported  # type: ignore[union-attr]
        # Written again on a second fetch without figures, too
        await _tick(hass, freezer)
    state = hass.states.get(MOBILE)
    assert state is not None
    assert state.state == "off"
    assert state.last_reported > reported
    assert hass.states.get(REMAINING).state == STATE_UNAVAILABLE  # type: ignore[union-attr]
    # A changed page is still the data page: reached over the mobile network
    aioclient_mock.clear_requests()
    aioclient_mock.get(HOME, text=page("home.html").replace("data-pass-instance", "x"))
    await _tick(hass, freezer)
    assert hass.states.get(MOBILE).state == "on"  # type: ignore[union-attr]
    aioclient_mock.clear_requests()
    aioclient_mock.get(HOME, exc=TimeoutError())
    await _tick(hass, freezer)
    state = hass.states.get(MOBILE)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE


async def test_address_kept_and_named(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The address of a fetch with figures is kept; without figures the repair names it."""
    assert "address" not in entry.data
    with patch(PEER, return_value="109.237.176.33"):
        await _tick(hass, freezer)
        assert entry.data["address"] == "109.237.176.33"
        assert entry.state is ConfigEntryState.LOADED
        serve(aioclient_mock, home="notice.html")
        await _tick(hass, freezer)
        await _tick(hass, freezer)
    issues = ir.async_get(hass)
    issue = issues.async_get_issue(DOMAIN, "no_data")
    assert issue is not None
    assert issue.translation_placeholders == {"address": "109.237.176.33"}
    assert issues.async_get_issue(DOMAIN, "address_changed") is None


async def test_address_changed_repair(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Without figures from a new address the repair names both; figures take it away."""
    issues = ir.async_get(hass)
    with patch(PEER, return_value="109.237.176.33"):
        await _tick(hass, freezer)
    serve(aioclient_mock, home="notice.html")
    with patch(PEER, return_value="109.237.176.99"):
        # Unknown first: the no_data repair, then the address of the next fetch is new
        await _tick(hass, freezer)
        await _tick(hass, freezer)
    issue = issues.async_get_issue(DOMAIN, "address_changed")
    assert issue is not None
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.translation_placeholders == {"old": "109.237.176.33", "new": "109.237.176.99"}
    assert issues.async_get_issue(DOMAIN, "no_data") is None
    # The old address answers without figures again: back to the plain repair
    with patch(PEER, return_value="109.237.176.33"):
        await _tick(hass, freezer)
    assert issues.async_get_issue(DOMAIN, "address_changed") is None
    assert issues.async_get_issue(DOMAIN, "no_data") is not None
    # Figures from the new address: it is kept, every repair goes
    serve(aioclient_mock)
    with patch(PEER, return_value="109.237.176.99"):
        await _tick(hass, freezer)
    assert entry.data["address"] == "109.237.176.99"
    assert not [item for (domain, _), item in issues.issues.items() if domain == DOMAIN]


async def test_no_data_without_address(
    hass: HomeAssistant,
    entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Without a known address the repair names the page."""
    serve(aioclient_mock, home="notice.html")
    await _tick(hass, freezer)
    await _tick(hass, freezer)
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "no_data")
    assert issue is not None
    assert issue.translation_placeholders == {"address": "pass.telekom.de"}
