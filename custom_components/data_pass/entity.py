"""What the entities of Data Pass share: one service device per entry."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo

from .const import DOMAIN


def device_info(entry_id: str) -> DeviceInfo:
    """The service device the entities of an entry belong to."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry_id)},
        name="Data Pass",
        entry_type=DeviceEntryType.SERVICE,
        configuration_url="https://pass.telekom.de",
    )
