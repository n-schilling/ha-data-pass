"""What changed on the page: a new period, a pass booked or ended, the volume used up."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import DataPassConfigEntry, DataPassCoordinator
from .entity import DataPassEntity
from .forecast import CHANGES

# The coordinator fetches; the entity only reads
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DataPassConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the entity of the changes."""
    async_add_entities([DataPassChanges(entry.runtime_data)])


class DataPassChanges(DataPassEntity, CoordinatorEntity[DataPassCoordinator], EventEntity):
    """Fires once for each change a fetch finds, with what an automation needs.

    Compared with the last fetch with figures, also across a restart: a change
    while Home Assistant was off fires with the first fetch after it.
    """

    _attr_event_types = list(CHANGES)

    def __init__(self, coordinator: DataPassCoordinator) -> None:
        super().__init__(coordinator)
        self._identify(coordinator.config_entry.entry_id, "changes")

    async def async_added_to_hass(self) -> None:
        """Fire what the first fetch found, before this entity was there."""
        await super().async_added_to_hass()
        self._fire()

    @callback
    def _handle_coordinator_update(self) -> None:
        if not self._fire():
            self.async_write_ha_state()

    def _fire(self) -> bool:
        """Fire the changes not fired yet, each with its own state; whether there were any."""
        found, self.coordinator.changes = self.coordinator.changes, []
        for event_type, attributes in found:
            self._trigger_event(event_type, attributes)
            self.async_write_ha_state()
        return bool(found)
