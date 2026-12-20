"""Whether the last fetch reached pass.telekom.de over the mobile network."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_EXPECTED_SPEED, DOMAIN, signal_reach
from .coordinator import DataPassConfigEntry, DataPassCoordinator, is_sms
from .entity import device_info

# The coordinator fetches; the entity only reads
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DataPassConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of the speed and whether the volume lasts, and of the mobile network.

    With an SMS login any line reaches the page, so there is no mobile network to
    show: its sensor is not added, and one left from the other way in is removed.
    """
    coordinator = entry.runtime_data
    entities: list[BinarySensorEntity] = [
        DataPassSlowSpeed(coordinator),
        DataPassRunsShort(coordinator),
    ]
    if not is_sms(entry.data):
        entities.insert(0, DataPassMobileNetwork(coordinator))
    else:
        registry = er.async_get(hass)
        if entity_id := registry.async_get_entity_id(
            "binary_sensor", DOMAIN, f"{entry.entry_id}_mobile_network"
        ):
            registry.async_remove(entity_id)
    async_add_entities(entities)


class DataPassMobileNetwork(BinarySensorEntity):
    """On when the page answered as the data page, off when it showed its notice.

    Unlike the figures it stays available when the page answers without figures:
    then it is the one that says why. Unavailable only while no page answered.
    Written after every fetch, from the coordinator's signal.
    """

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "mobile_network"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: DataPassCoordinator) -> None:
        self.coordinator = coordinator
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_mobile_network"
        self._attr_device_info = device_info(entry_id)

    async def async_added_to_hass(self) -> None:
        """Follow every fetch."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                signal_reach(self.coordinator.config_entry.entry_id),
                self.async_write_ha_state,
            )
        )

    @property
    def available(self) -> bool:
        """Known once a page answered."""
        return self.coordinator.reached is not None

    @property
    def is_on(self) -> bool | None:
        """The page answered over the mobile network."""
        return self.coordinator.reached

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """The IPv4 address of pass.telekom.de the fetch went to."""
        return {"address": self.coordinator.address}


class DataPassSlowSpeed(CoordinatorEntity[DataPassCoordinator], BinarySensorEntity):
    """A problem when the page names a lower download speed than the one expected.

    Unknown without a speed expected (option) or one the page names; unavailable
    while the last fetch failed, like the figures.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "speed_below_expected"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: DataPassCoordinator) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_speed_below_expected"
        self._attr_device_info = device_info(entry_id)

    @property
    def _expected(self) -> float | None:
        expected = self.coordinator.config_entry.options.get(CONF_EXPECTED_SPEED)
        return float(expected) if expected else None

    @property
    def is_on(self) -> bool | None:
        """The speed the page names is below the one expected."""
        speed, expected = self.coordinator.data.speed, self._expected
        if speed is None or expected is None:
            return None
        return speed < expected

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Both speeds, in Mbit/s."""
        return {"speed": self.coordinator.data.speed, "expected": self._expected}


class DataPassRunsShort(CoordinatorEntity[DataPassCoordinator], BinarySensorEntity):
    """A problem when the volume runs out before the period ends, at the forecast's rate.

    Already used up counts as running short. Unknown until there is a forecast.
    """

    _attr_has_entity_name = True
    _attr_translation_key = "runs_short"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, coordinator: DataPassCoordinator) -> None:
        super().__init__(coordinator)
        entry_id = coordinator.config_entry.entry_id
        self._attr_unique_id = f"{entry_id}_runs_short"
        self._attr_device_info = device_info(entry_id)

    @property
    def is_on(self) -> bool | None:
        """The volume does not last until the period ends."""
        data, forecast = self.coordinator.data, self.coordinator.forecast
        if data.remaining is not None and data.remaining <= 0:
            return True
        if forecast is None or data.period_end is None:
            return None
        return forecast.runs_out is not None and forecast.runs_out < data.period_end

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """By how much the period would need more than the volume, GB, and the last day it lasts."""
        data, forecast = self.coordinator.data, self.coordinator.forecast
        shortfall = None
        if forecast and forecast.period_usage is not None and data.total is not None:
            shortfall = round(max(0.0, forecast.period_usage - data.total), 2)
        return {"shortfall": shortfall, "lasts_until": forecast.lasts_until if forecast else None}
