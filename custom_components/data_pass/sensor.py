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
from homeassistant.util import dt as dt_util

from .api import DataPassData
from .const import CONF_METHOD, METHOD_ROUTE, METHOD_SMS
from .coordinator import DataPassConfigEntry, DataPassCoordinator, is_sms, login_expires
from .entity import DataPassEntity, remove_entity
from .forecast import Forecast, daily_budget

# The coordinator fetches; the entities only read
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class DataPassSensorDescription(SensorEntityDescription):
    """A sensor and how it reads its value from a fetch, or from the forecast, and its
    attributes from the coordinator; those in unrecorded are for the card alone."""

    value: Callable[[DataPassData], float | str | datetime | None] | None = None
    derived: Callable[[DataPassCoordinator], float | None] | None = None
    forecast: Callable[[Forecast], float | date | None] | None = None
    attributes: Callable[[DataPassCoordinator], dict[str, Any]] | None = None
    unrecorded: frozenset[str] = frozenset()


def _last_period(coordinator: DataPassCoordinator) -> dict[str, Any]:
    """What the period before used and when it ran; empty while unknown."""
    return coordinator.history.previous(coordinator.data) or {}


def _volume(
    key: str,
    value: Callable[[DataPassData], float | None],
    attributes: Callable[[DataPassCoordinator], dict[str, Any]] | None = None,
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
        lambda coordinator: {"passes": [item.as_dict() for item in coordinator.data.passes]},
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
        # The days counted
        attributes=lambda coordinator: {
            "days": coordinator.forecast.days if coordinator.forecast else 0
        },
    ),
    DataPassSensorDescription(
        key="period_usage",
        translation_key="period_usage",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfInformation.GIGABYTES,
        suggested_display_precision=1,
        forecast=lambda forecast: forecast.period_usage,
        # What the period used by each day, for the card's chart: the recorder keeps
        # the figures themselves
        attributes=lambda coordinator: {
            "usage_by_day": coordinator.history.period(coordinator.data)
        },
        unrecorded=frozenset({"usage_by_day"}),
    ),
    DataPassSensorDescription(
        key="runs_out",
        translation_key="runs_out",
        device_class=SensorDeviceClass.DATE,
        forecast=lambda forecast: forecast.lasts_until,
    ),
    # What each day may use from now on so the volume lasts the period
    DataPassSensorDescription(
        key="daily_budget",
        translation_key="daily_budget",
        native_unit_of_measurement="GB/d",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        derived=lambda coordinator: daily_budget(coordinator.data, dt_util.utcnow()),
    ),
    # What the period before used, as the last fetch in it read it
    DataPassSensorDescription(
        key="last_period_usage",
        translation_key="last_period_usage",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfInformation.GIGABYTES,
        suggested_display_precision=2,
        derived=lambda coordinator: _last_period(coordinator).get("used"),
        attributes=lambda coordinator: {
            "start": _last_period(coordinator).get("start"),
            "end": _last_period(coordinator).get("end"),
        },
    ),
    # When the page last counted: how old the figures are
    DataPassSensorDescription(
        key="page_updated",
        translation_key="page_updated",
        device_class=SensorDeviceClass.TIMESTAMP,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda data: data.updated,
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


class _EntryEntity(DataPassEntity, SensorEntity):
    """A diagnostic sensor that reads the entry, not a fetch: available also while
    the page does not answer or no longer takes the login. The entry reloads when it
    changes, so the state is written once."""

    _attr_should_poll = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: DataPassCoordinator, key: str) -> None:
        self.coordinator = coordinator
        self._identify(coordinator.config_entry.entry_id, key)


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


class DataPassSensor(DataPassEntity, CoordinatorEntity[DataPassCoordinator], SensorEntity):
    """One figure of the page. Unavailable while the last fetch failed."""

    entity_description: DataPassSensorDescription

    def __init__(
        self, coordinator: DataPassCoordinator, description: DataPassSensorDescription
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._unrecorded_attributes = description.unrecorded
        self._identify(coordinator.config_entry.entry_id, description.key)

    @property
    def native_value(self) -> float | str | date | datetime | None:
        """The figure of the last fetch, or what the forecast makes of it."""
        description = self.entity_description
        if description.value is not None:
            return description.value(self.coordinator.data)
        if description.derived is not None:
            return description.derived(self.coordinator)
        forecast = self.coordinator.forecast
        if description.forecast is None or forecast is None:
            return None
        return description.forecast(forecast)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """What the description adds beside the value."""
        if self.entity_description.attributes is None:
            return None
        return self.entity_description.attributes(self.coordinator)
