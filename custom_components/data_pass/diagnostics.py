"""Diagnostics: the options and what the last fetch read; the token of an SMS login stays out."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .const import CONF_ADDRESS, CONF_METHOD, METHOD_ROUTE
from .coordinator import DataPassConfigEntry, login_expires


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: DataPassConfigEntry
) -> dict[str, Any]:
    """The options, the state of the last fetch and its figures."""
    coordinator = entry.runtime_data
    data = coordinator.data
    return {
        "options": dict(entry.options),
        "method": entry.data.get(CONF_METHOD, METHOD_ROUTE),
        "login_expires": expires.isoformat() if (expires := login_expires(entry.data)) else None,
        "last_update_success": coordinator.last_update_success,
        "last_exception": repr(coordinator.last_exception) if coordinator.last_exception else None,
        # The public address of pass.telekom.de, not one of the user
        "reached_mobile_network": coordinator.reached,
        "address": coordinator.address,
        "address_with_figures": entry.data.get(CONF_ADDRESS),
        "forecast": asdict(coordinator.forecast) if coordinator.forecast else None,
        "days_noted": len(coordinator.history.days),
        "data": {
            "passes": [item.as_dict() for item in data.passes],
            "download_speed": data.download_speed,
            "billing_month": data.billing_month,
            "used_month": data.used_month,
        }
        if data
        else None,
    }
