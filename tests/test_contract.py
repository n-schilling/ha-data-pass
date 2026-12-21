"""The interface for automations and dashboards (README, Interface): pinned here."""

from __future__ import annotations

import json
from pathlib import Path

from pytest_homeassistant.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from .conftest import DOMAIN

COMPONENT = Path(__file__).parents[1] / "custom_components" / DOMAIN

# translation key -> (entity ID in English, device class, unit)
SENSORS = {
    "remaining": ("sensor.data_pass_remaining", "data_size", "GB"),
    "total": ("sensor.data_pass_total", "data_size", "GB"),
    "used_month": ("sensor.data_pass_used_this_month", "data_size", "GB"),
    "period_start": ("sensor.data_pass_period_start", "timestamp", None),
    "period_end": ("sensor.data_pass_period_end", "timestamp", None),
    "download_speed": ("sensor.data_pass_download_speed", None, None),
    "billing_month": ("sensor.data_pass_billing_month", None, None),
    "daily_usage": ("sensor.data_pass_usage_per_day", None, "GB/d"),
    "runs_out": ("sensor.data_pass_lasts_until", "date", None),
    "period_usage": ("sensor.data_pass_expected_by_period_end", "data_size", "GB"),
    "access": ("sensor.data_pass_access", "enum", None),
    "login_expires": ("sensor.data_pass_login_valid_until", "timestamp", None),
    "daily_budget": ("sensor.data_pass_budget_per_day", None, "GB/d"),
    "last_period_usage": ("sensor.data_pass_used_last_period", "data_size", "GB"),
    "page_updated": ("sensor.data_pass_page_updated", "timestamp", None),
}
BINARY_SENSORS = {
    "mobile_network": ("binary_sensor.data_pass_reached_over_mobile_network", "connectivity", None),
    "runs_short": ("binary_sensor.data_pass_volume_runs_short", "problem", None),
    "speed_below_expected": (
        "binary_sensor.data_pass_download_speed_below_expected",
        "problem",
        None,
    ),
    "throttled": ("binary_sensor.data_pass_throttled", "problem", None),
}
EVENTS = {"changes": ("event.data_pass_changes", None, None)}
EVENT_TYPES = {"new_period", "pass_added", "pass_ended", "used_up"}
ENTITIES = {**SENSORS, **BINARY_SENSORS, **EVENTS}
PASS_KEYS = {"name", "status", "remaining", "total", "unlimited", "start", "end"}


async def test_entities(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Entity IDs, unique IDs, translation keys, classes and units.

    Over the mobile network there is no SMS login, so no "Login valid until";
    tests/test_sms_login.py checks it with one.
    """
    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, entry.entry_id)
    assert {item.translation_key for item in entries} == set(ENTITIES) - {"login_expires"}
    for item in entries:
        entity_id, device_class, unit = ENTITIES[item.translation_key or ""]
        assert item.entity_id == entity_id
        assert item.unique_id == f"{entry.entry_id}_{item.translation_key}"
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.attributes.get("device_class") == device_class
        assert state.attributes.get("unit_of_measurement") == unit


async def test_passes_attribute(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The passes on the sensor of what is left, each with the same keys."""
    state = hass.states.get("sensor.data_pass_remaining")
    assert state is not None
    for item in state.attributes["passes"]:
        assert set(item) == PASS_KEYS


async def test_mobile_network(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The mobile network is a diagnostic entity with the address it reached."""
    item = er.async_get(hass).async_get("binary_sensor.data_pass_reached_over_mobile_network")
    assert item is not None
    assert item.entity_category is er.EntityCategory.DIAGNOSTIC
    state = hass.states.get(item.entity_id)
    assert state is not None
    assert set(state.attributes) >= {"address"}


def test_translations_complete() -> None:
    """Both languages name every sensor, error and repair."""
    english = json.loads((COMPONENT / "translations" / "en.json").read_text(encoding="utf-8"))
    german = json.loads((COMPONENT / "translations" / "de.json").read_text(encoding="utf-8"))

    def keys(tree: object, prefix: str = "") -> set[str]:
        if isinstance(tree, dict):
            return {k for key, value in tree.items() for k in keys(value, f"{prefix}{key}.")}
        return {prefix}

    assert keys(english) == keys(german)
    assert set(english["entity"]["sensor"]) == set(SENSORS)
    assert set(english["entity"]["binary_sensor"]) == set(BINARY_SENSORS)
    assert set(english["entity"]["event"]) == set(EVENTS)
    event_types = english["entity"]["event"]["changes"]["state_attributes"]["event_type"]["state"]
    assert set(event_types) == EVENT_TYPES
    assert set(english["issues"]) == {
        "no_data",
        "page_changed",
        "address_changed",
        "login_expiring",
    }
    icons = json.loads((COMPONENT / "icons.json").read_text(encoding="utf-8"))
    assert set(icons["entity"]["sensor"]) == set(SENSORS)
    assert set(icons["entity"]["binary_sensor"]) == set(BINARY_SENSORS)
    assert set(icons["entity"]["event"]) == set(EVENTS)


async def test_event_types(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The changes entity names every kind of change it fires."""
    state = hass.states.get("event.data_pass_changes")
    assert state is not None
    assert set(state.attributes["event_types"]) == EVENT_TYPES
