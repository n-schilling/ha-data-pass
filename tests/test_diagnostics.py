"""Diagnostics: options, the state of the last fetch and its figures."""

from __future__ import annotations

from pytest_homeassistant.common import MockConfigEntry

from homeassistant.core import HomeAssistant

from custom_components.data_pass.diagnostics import async_get_config_entry_diagnostics


async def test_diagnostics(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """What the last fetch read, without anything else."""
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["options"] == {}
    assert result["last_update_success"] is True
    assert result["last_exception"] is None
    assert result["reached_mobile_network"] is True
    assert result["address"] is None
    assert result["address_with_figures"] is None
    assert result["data"]["used_month"] == 18.58
    assert result["data"]["passes"][0]["remaining"] == 31.42
    assert result["data"]["billing_month"] == "September 2026"


async def test_diagnostics_after_failure(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """A failed fetch is named; without figures there is no data."""
    coordinator = entry.runtime_data
    coordinator.last_exception = TimeoutError("slow")
    coordinator.data = None  # type: ignore[assignment]
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["last_exception"] == "TimeoutError('slow')"
    assert result["data"] is None
