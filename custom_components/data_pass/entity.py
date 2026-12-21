"""What the entities of Data Pass share: one service device per entry, and their IDs."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN


def device_info(entry_id: str) -> DeviceInfo:
    """The service device the entities of an entry belong to."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry_id)},
        name="Data Pass",
        entry_type=DeviceEntryType.SERVICE,
        configuration_url="https://pass.telekom.de",
    )


def unique_id(entry_id: str, key: str) -> str:
    """The unique ID of an entity of the entry."""
    return f"{entry_id}_{key}"


class DataPassEntity(Entity):
    """An entity of the entry's device, named by its translation key."""

    _attr_has_entity_name = True

    def _identify(self, entry_id: str, key: str) -> None:
        self._attr_translation_key = key
        self._attr_unique_id = unique_id(entry_id, key)
        self._attr_device_info = device_info(entry_id)


def remove_entity(hass: HomeAssistant, platform: str, entry_id: str, key: str) -> None:
    """Remove an entity of the entry the current way to the page does not have."""
    registry = er.async_get(hass)
    if entity_id := registry.async_get_entity_id(platform, DOMAIN, unique_id(entry_id, key)):
        registry.async_remove(entity_id)
