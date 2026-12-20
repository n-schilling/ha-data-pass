"""Set up Data Pass: over the mobile network, or with the login of an SMS.

No credentials either way. Over the mobile network the flow only tests the page.
With an SMS login it opens the link of the SMS itself, so the token is bound to
the headers its fetches send later, and keeps the token in the entry.
"""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import probatio

from homeassistant.config_entries import (
    SOURCE_RECONFIGURE,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers import selector

from .api import (
    HEADERS,
    DataPassConnectionError,
    DataPassLoginError,
    DataPassNoDataError,
    DataPassPageChangedError,
    async_login,
    login_link,
    token_expiry,
)
from .const import (
    CONF_EXPECTED_SPEED,
    CONF_EXPIRES,
    CONF_FORECAST_INTERVAL,
    CONF_HEADERS,
    CONF_METHOD,
    CONF_SCAN_INTERVAL,
    CONF_TOKEN,
    DEFAULT_FORECAST_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    FORECAST_INTERVALS,
    MAX_SCAN_INTERVAL,
    METHOD_ROUTE,
    METHOD_SMS,
    MIN_SCAN_INTERVAL,
)
from .coordinator import DataPassConfigEntry, async_client, async_login_session

_LOGGER = logging.getLogger(__name__)

TITLE = "Data Pass"
CONF_LINK = "link"
# How the link of the SMS starts, for the texts of the form
_PLACEHOLDERS = {"example": "http://datapass.de/login/?token="}

_LINK_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_LINK): selector.TextSelector(
            selector.TextSelectorConfig(multiline=True)
        )
    }
)


class DataPassConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry: the page shows the SIM card the request goes over, or the one logged in."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: DataPassConfigEntry) -> DataPassOptionsFlow:
        """The interval between two fetches."""
        return DataPassOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose the way to the page."""
        return self.async_show_menu(step_id="user", menu_options=[METHOD_ROUTE, METHOD_SMS])

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Choose the way to the page anew; the entities stay."""
        return self.async_show_menu(step_id="reconfigure", menu_options=[METHOD_ROUTE, METHOD_SMS])

    async def async_step_route(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Over the mobile network: fetch the page once; go on only when it shows figures."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {CONF_METHOD: METHOD_ROUTE}
            if (error := await self._async_test(data)) is None:
                return self._async_finish(data)
            errors["base"] = error
        return self.async_show_form(step_id="route", data_schema=probatio.Schema({}), errors=errors)

    async def async_step_sms(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """With an SMS login: take the link, open it, test the page with its token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data, error = await self._async_sms_login(user_input[CONF_LINK])
            if data is not None:
                return self._async_finish(data)
            errors["base"] = error
        return self.async_show_form(
            step_id="sms",
            data_schema=_LINK_SCHEMA,
            errors=errors,
            description_placeholders=_PLACEHOLDERS,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The page no longer takes the SMS login: revoked, expired or lost."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Take the link of a new SMS and keep its token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data, error = await self._async_sms_login(user_input[CONF_LINK])
            if data is not None:
                return self.async_update_reload_and_abort(self._get_reauth_entry(), data=data)
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=_LINK_SCHEMA,
            errors=errors,
            description_placeholders=_PLACEHOLDERS,
        )

    def _async_finish(self, data: dict[str, Any]) -> ConfigFlowResult:
        """Create the entry, or give the one reconfigured its new way in."""
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_reload_and_abort(self._get_reconfigure_entry(), data=data)
        return self.async_create_entry(title=TITLE, data=data)

    async def _async_sms_login(self, text: str) -> tuple[dict[str, Any] | None, str]:
        """The entry data of a login with the link in text, or None and the error key."""
        if (link := login_link(text)) is None:
            return None, "invalid_link"
        try:
            token = await async_login(async_login_session(self.hass), link, HEADERS)
        except DataPassConnectionError:
            return None, "cannot_connect"
        except DataPassLoginError:
            return None, "login_failed"
        except Exception:
            _LOGGER.exception("Unexpected error while opening the login link")
            return None, "unknown"
        expires = token_expiry(token)
        data = {
            CONF_METHOD: METHOD_SMS,
            CONF_TOKEN: token,
            CONF_HEADERS: dict(HEADERS),
            CONF_EXPIRES: expires.isoformat() if expires else None,
        }
        if (error := await self._async_test(data)) is not None:
            return None, error
        return data, ""

    async def _async_test(self, data: dict[str, Any]) -> str | None:
        """The error key of a test fetch, None when the figures were read."""
        try:
            await async_client(self.hass, data).async_fetch()
        except DataPassConnectionError:
            return "cannot_connect"
        except DataPassLoginError:
            return "login_failed"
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
            options: dict[str, Any] = {
                CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                CONF_FORECAST_INTERVAL: user_input[CONF_FORECAST_INTERVAL],
            }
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
                probatio.Required(
                    CONF_FORECAST_INTERVAL, default=DEFAULT_FORECAST_INTERVAL
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=list(FORECAST_INTERVALS),
                        translation_key=CONF_FORECAST_INTERVAL,
                        mode=selector.SelectSelectorMode.DROPDOWN,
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
                    CONF_FORECAST_INTERVAL: self.config_entry.options.get(
                        CONF_FORECAST_INTERVAL, DEFAULT_FORECAST_INTERVAL
                    ),
                    CONF_EXPECTED_SPEED: self.config_entry.options.get(CONF_EXPECTED_SPEED),
                },
            ),
        )
