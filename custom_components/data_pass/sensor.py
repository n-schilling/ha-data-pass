"""The figures of the page as sensors on one service device."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import DataPassData
from .const import DOMAIN
from .coordinator import DataPassConfigEntry, DataPassCoordinator

# The coordinator fetches; the entities only read
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class DataPassSensorDescription(SensorEntityDescription):
    """A sensor and how it reads its value from a fetch."""

    value: Callable[[DataPassData], float | str | datetime | None]
    attributes: Callable[[DataPassData], dict[str, Any]] | None = None


def _volume(
    key: str,
    value: Callable[[DataPassData], float | None],
    attributes: Callable[[DataPassData], dict[str, Any]] | None = None,
    precision: int | None = 2,
) -> DataPassSensorDescription:
    return DataPassSensorDescription(
        key=key,
        translation_key=key,
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfInformation.GIGABYTES,
        suggested_display_precision=precision,
        value=value,
        attributes=attributes,
    )


SENSORS: tuple[DataPassSensorDescription, ...] = (
    _volume(
        "remaining",
        lambda data: data.remaining,
        lambda data: {"passes": [item.as_dict() for item in data.passes]},
    ),
    # A tariff's volume is a round figure: shown as the page writes it
    _volume("total", lambda data: data.total, precision=None),
    _volume("used_month", lambda data: data.used_month),
    DataPassSensorDescription(
        key="period_start",
        translation_key="period_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda data: data.period_start,
    ),
    DataPassSensorDescription(
        key="period_end",
        translation_key="period_end",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda data: data.period_end,
    ),
    DataPassSensorDescription(
        key="download_speed",
        translation_key="download_speed",
        value=lambda data: data.download_speed,
    ),
    DataPassSensorDescription(
        key="billing_month",
        translation_key="billing_month",
        value=lambda data: data.billing_month,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DataPassConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors."""
    coordinator = entry.runtime_data
    async_add_entities(DataPassSensor(coordinator, description) for description in SENSORS)


class DataPassSensor(CoordinatorEntity[DataPassCoordinator], SensorEntity):
    """One figure of the page. Unavailable while the last fetch failed."""

    _attr_has_entity_name = True
    entity_description: DataPassSensorDescription

    def __init__(
        self, coordinator: DataPassCoordinator, description: DataPassSensorDescription
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name="Data Pass",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://pass.telekom.de",
        )

    @property
    def native_value(self) -> float | str | datetime | None:
        """The figure of the last fetch."""
        return self.entity_description.value(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """The passes, on the sensor of what is left."""
        if self.entity_description.attributes is None:
            return None
        return self.entity_description.attributes(self.coordinator.data)
