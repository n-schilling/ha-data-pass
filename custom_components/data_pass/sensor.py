"""The figures of the page as sensors on one service device."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api import DataPassData
from .const import CONF_METHOD, METHOD_ROUTE, METHOD_SMS
from .coordinator import DataPassConfigEntry, DataPassCoordinator, is_sms, login_expires
from .entity import device_info, remove_entity
from .forecast import Forecast

# The coordinator fetches; the entities only read
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class DataPassSensorDescription(SensorEntityDescription):
    """A sensor and how it reads its value from a fetch, or from the forecast."""

    value: Callable[[DataPassData], float | str | datetime | None] | None = None
    forecast: Callable[[Forecast], float | date | None] | None = None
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
    # The forecast: unknown until the period has run a day or a day was noted
    DataPassSensorDescription(
        key="daily_usage",
        translation_key="daily_usage",
        native_unit_of_measurement="GB/d",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        forecast=lambda forecast: forecast.rate,
    ),
    DataPassSensorDescription(
        key="period_usage",
        translation_key="period_usage",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfInformation.GIGABYTES,
        suggested_display_precision=1,
        forecast=lambda forecast: forecast.period_usage,
    ),
    DataPassSensorDescription(
        key="runs_out",
        translation_key="runs_out",
        device_class=SensorDeviceClass.DATE,
        forecast=lambda forecast: forecast.lasts_until,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DataPassConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors, the way to the page and, with an SMS login, when it ends.

    "Login valid until" exists with an SMS login only; one left from it is removed.
    """
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        DataPassSensor(coordinator, description) for description in SENSORS
    ]
    entities.append(DataPassAccess(coordinator))
    if is_sms(entry.data):
        entities.append(DataPassLoginExpires(coordinator))
    else:
        remove_entity(hass, "sensor", entry.entry_id, "login_expires")
    async_add_entities(entities)


class _EntryEntity(SensorEntity):
    """A diagnostic sensor that reads the entry, not a fetch: available also while
    the page does not answer or no longer takes the login. The entry reloads when it
    changes, so the state is written once."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: DataPassCoordinator, key: str) -> None:
        self.coordinator = coordinator
        entry_id = coordinator.config_entry.entry_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_device_info = device_info(entry_id)


class DataPassAccess(_EntryEntity):
    """The way to the page: over the mobile network or with an SMS login."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [METHOD_ROUTE, METHOD_SMS]

    def __init__(self, coordinator: DataPassCoordinator) -> None:
        super().__init__(coordinator, "access")

    @property
    def native_value(self) -> str:
        """route or sms."""
        return str(self.coordinator.config_entry.data.get(CONF_METHOD, METHOD_ROUTE))


class DataPassLoginExpires(_EntryEntity):
    """When the SMS login ends; unknown when its token names no expiry."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: DataPassCoordinator) -> None:
        super().__init__(coordinator, "login_expires")

    @property
    def native_value(self) -> datetime | None:
        """The expiry the token named when the login was made."""
        return login_expires(self.coordinator.config_entry.data)


class DataPassSensor(CoordinatorEntity[DataPassCoordinator], SensorEntity):
    """One figure of the page. Unavailable while the last fetch failed."""

    _attr_has_entity_name = True
    entity_description: DataPassSensorDescription

    def __init__(
        self, coordinator: DataPassCoordinator, description: DataPassSensorDescription
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        # The days are for the card: the recorder keeps the figures themselves
        if description.key == "period_usage":
            self._unrecorded_attributes = frozenset({"usage_by_day"})
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = device_info(entry_id)

    @property
    def native_value(self) -> float | str | date | datetime | None:
        """The figure of the last fetch, or what the forecast makes of it."""
        description = self.entity_description
        if description.value is not None:
            return description.value(self.coordinator.data)
        forecast = self.coordinator.forecast
        if description.forecast is None or forecast is None:
            return None
        return description.forecast(forecast)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """The passes on the sensor of what is left; the days counted on the usage per day;
        what the period used by each day on its forecast, for the card's chart."""
        if self.entity_description.key == "daily_usage":
            forecast = self.coordinator.forecast
            return {"days": forecast.days if forecast else 0}
        if self.entity_description.key == "period_usage":
            return {"usage_by_day": self.coordinator.history.period(self.coordinator.data)}
        if self.entity_description.attributes is None:
            return None
        return self.entity_description.attributes(self.coordinator.data)
