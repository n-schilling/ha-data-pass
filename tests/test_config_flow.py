"""The config flow: a test fetch instead of credentials, one entry; the interval in the options."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.config_entries import SOURCE_USER, ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.data_pass.const import (
    CONF_EXPECTED_SPEED,
    CONF_FORECAST_INTERVAL,
    CONF_SCAN_INTERVAL,
)

from .conftest import DOMAIN, HOME, page, serve


async def _route(hass: HomeAssistant) -> ConfigFlowResult:
    """The flow at the step over the mobile network."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": "route"}
    )


async def test_user_flow(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """Over the mobile network the form asks for nothing; submitting fetches once."""
    serve(aioclient_mock)
    result = await _route(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "route"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Data Pass"
    assert result["data"] == {"method": "route"}


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        ({"text": page("notice.html")}, "no_data"),
        ({"text": page("home.html").replace("data-pass-instance", "x")}, "page_changed"),
        ({"exc": TimeoutError()}, "cannot_connect"),
    ],
)
async def test_user_flow_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, answer: dict[str, object], error: str
) -> None:
    """A failed test fetch names why and can be tried again."""
    aioclient_mock.get(HOME, **answer)  # type: ignore[arg-type]
    result = await _route(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    # Figures again: the same flow finishes
    serve(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_unexpected(hass: HomeAssistant) -> None:
    """An unexpected error is logged and shown as such."""
    result = await _route(hass)
    with patch(
        "custom_components.data_pass.api.DataPassClient.async_fetch", side_effect=ValueError
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["errors"] == {"base": "unknown"}


async def test_single_entry(hass: HomeAssistant) -> None:
    """The page shows the SIM card the request goes over: one entry only."""
    MockConfigEntry(domain=DOMAIN).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "single_instance_allowed"


async def test_options(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The interval is shown with its default and saved in minutes; the entry reloads."""
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    schema = result["data_schema"]
    assert schema is not None
    interval, forecast, speed = schema.schema
    assert interval.description == {"suggested_value": 60}
    assert forecast.description == {"suggested_value": "hourly"}
    assert speed.description == {"suggested_value": None}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 120.0, CONF_FORECAST_INTERVAL: "daily"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options == {CONF_SCAN_INTERVAL: 120, CONF_FORECAST_INTERVAL: "daily"}
    assert entry.runtime_data.update_interval.total_seconds() == 7200


async def test_expected_speed(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """A speed expected is saved and shown; left empty, it goes."""
    slow = "binary_sensor.data_pass_download_speed_below_expected"
    assert hass.states.get(slow).state == "unknown"  # type: ignore[union-attr]
    for expected, state in ((100.0, "on"), (50.0, "off")):
        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_SCAN_INTERVAL: 60, CONF_EXPECTED_SPEED: expected}
        )
        await hass.async_block_till_done()
        assert entry.options == {
            CONF_SCAN_INTERVAL: 60,
            CONF_FORECAST_INTERVAL: "hourly",
            CONF_EXPECTED_SPEED: expected,
        }
        current = hass.states.get(slow)
        assert current is not None
        assert current.state == state
        assert current.attributes["speed"] == 50
        assert current.attributes["expected"] == expected
    result = await hass.config_entries.options.async_init(entry.entry_id)
    schema = result["data_schema"]
    assert schema is not None
    assert list(schema.schema)[2].description == {"suggested_value": 50.0}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 60}
    )
    await hass.async_block_till_done()
    assert entry.options == {CONF_SCAN_INTERVAL: 60, CONF_FORECAST_INTERVAL: "hourly"}
    assert hass.states.get(slow).state == "unknown"  # type: ignore[union-attr]
