"""Diagnostics: the options and what the last fetch read; the token of an SMS login stays out."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .const import CONF_ADDRESS, CONF_METHOD, METHOD_ROUTE
from .coordinator import DataPassConfigEntry, is_sms, login_expires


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
        # Over the mobile network: whether the fetch went over it and the public
        # address of pass.telekom.de (not one of the user); an SMS login has neither
        **(
            {}
            if is_sms(entry.data)
            else {
                "reached_mobile_network": coordinator.reached,
                "address": coordinator.address,
                "address_with_figures": entry.data.get(CONF_ADDRESS),
            }
        ),
        "forecast": asdict(coordinator.forecast) if coordinator.forecast else None,
        "forecast_worked_out": coordinator.history.kept["slot"]
        if coordinator.history.kept
        else None,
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
