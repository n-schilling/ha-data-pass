"""Data Pass: the data volume of a mobile tariff from pass.telekom.de."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN, ISSUE_LOGIN_EXPIRING, ISSUES
from .coordinator import DATA_PROBLEMS, DataPassConfigEntry, DataPassCoordinator, async_client
from .forecast import UsageHistory
from .frontend import async_register_card, async_remove_card_resource, async_unload_card

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.EVENT, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: DataPassConfigEntry) -> bool:
    """Fetch once, add the entities and the card."""
    coordinator = DataPassCoordinator(hass, entry, async_client(hass, entry.data))
    await coordinator.history.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await async_register_card(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DataPassConfigEntry) -> bool:
    """Unload the entities; the card stays until the entry is removed."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: DataPassConfigEntry) -> None:
    """Take the card's script and dashboard resource, the days noted and the repairs away."""
    await UsageHistory(hass, entry.entry_id).async_remove()
    async_unload_card(hass)
    await async_remove_card_resource(hass)
    hass.data.get(DATA_PROBLEMS, {}).pop(entry.entry_id, None)
    for issue in (*ISSUES, ISSUE_LOGIN_EXPIRING):
        ir.async_delete_issue(hass, DOMAIN, issue)
