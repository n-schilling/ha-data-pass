"""Data Pass: the data volume of a mobile tariff from pass.telekom.de."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from .const import DOMAIN, ISSUE_NO_DATA, ISSUE_PAGE_CHANGED
from .coordinator import DATA_PROBLEMS, DataPassConfigEntry, DataPassCoordinator, async_client
from .frontend import async_register_card, async_remove_card_resource, async_unload_card

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: DataPassConfigEntry) -> bool:
    """Fetch once, add the sensors and the card."""
    coordinator = DataPassCoordinator(hass, entry, async_client(hass))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await async_register_card(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: DataPassConfigEntry) -> bool:
    """Unload the sensors; the card stays until the entry is removed."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: DataPassConfigEntry) -> None:
    """Take the card's script and dashboard resource and the repairs away with the entry."""
    async_unload_card(hass)
    await async_remove_card_resource(hass)
    hass.data.get(DATA_PROBLEMS, {}).pop(entry.entry_id, None)
    for issue in (ISSUE_NO_DATA, ISSUE_PAGE_CHANGED):
        ir.async_delete_issue(hass, DOMAIN, issue)
