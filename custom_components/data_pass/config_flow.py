"""Set up Data Pass: no credentials, only a test fetch over the line the request takes."""

from __future__ import annotations

import logging
from typing import Any

import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.core import callback
from homeassistant.helpers import selector

from .api import DataPassConnectionError, DataPassNoDataError, DataPassPageChangedError
from .const import (
    CONF_EXPECTED_SPEED,
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .coordinator import DataPassConfigEntry, async_client

_LOGGER = logging.getLogger(__name__)

TITLE = "Data Pass"


class DataPassConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry: the page shows the SIM card the request goes over."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: DataPassConfigEntry) -> DataPassOptionsFlow:
        """The interval between two fetches."""
        return DataPassOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Fetch the page once; set up only when it shows figures."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if (error := await self._async_test()) is None:
                return self.async_create_entry(title=TITLE, data={})
            errors["base"] = error
        return self.async_show_form(step_id="user", data_schema=probatio.Schema({}), errors=errors)

    async def _async_test(self) -> str | None:
        """The error key of a test fetch, None when the figures were read."""
        try:
            await async_client(self.hass).async_fetch()
        except DataPassConnectionError:
            return "cannot_connect"
        except DataPassNoDataError:
            return "no_data"
        except DataPassPageChangedError:
            return "page_changed"
        except Exception:
            _LOGGER.exception("Unexpected error while testing the page")
            return "unknown"
        return None


class DataPassOptionsFlow(OptionsFlowWithReload):
    """The interval between two fetches and the speed expected; the entry reloads."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show and save the interval and the speed expected (left empty: none)."""
        if user_input is not None:
            options: dict[str, Any] = {CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL])}
            if expected := user_input.get(CONF_EXPECTED_SPEED):
                options[CONF_EXPECTED_SPEED] = float(expected)
            return self.async_create_entry(data=options)
        schema = probatio.Schema(
            {
                probatio.Required(CONF_SCAN_INTERVAL): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="min",
                    )
                ),
                probatio.Optional(CONF_EXPECTED_SPEED): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0.001,
                        max=10000,
                        step="any",
                        mode=selector.NumberSelectorMode.BOX,
                        unit_of_measurement="Mbit/s",
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema,
                {
                    CONF_SCAN_INTERVAL: self.config_entry.options.get(
                        CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                    ),
                    CONF_EXPECTED_SPEED: self.config_entry.options.get(CONF_EXPECTED_SPEED),
                },
            ),
        )
