"""Diagnostics: the options and what the last fetch read; the page holds no secrets."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import DataPassConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: DataPassConfigEntry
) -> dict[str, Any]:
    """The options, the state of the last fetch and its figures."""
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "options": dict(entry.options),
        "last_update_success": coordinator.last_update_success,
        "last_exception": repr(coordinator.last_exception) if coordinator.last_exception else None,
        "data": {
            "passes": [item.as_dict() for item in data.passes],
            "download_speed": data.download_speed,
            "billing_month": data.billing_month,
            "used_month": data.used_month,
        }
        if data
        else None,
    }
