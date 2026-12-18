"""The config flow: a test fetch instead of credentials, one entry; the interval in the options."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from custom_components.data_pass.const import CONF_SCAN_INTERVAL

from .conftest import DOMAIN, HOME, page, serve


async def test_user_flow(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """The form asks for nothing; submitting fetches once and creates the entry."""
    serve(aioclient_mock)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Data Pass"
    assert result["data"] == {}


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
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}
    # Figures again: the same flow finishes
    serve(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_unexpected(hass: HomeAssistant) -> None:
    """An unexpected error is logged and shown as such."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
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
    (key,) = schema.schema
    assert key.description == {"suggested_value": 60}
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SCAN_INTERVAL: 120.0}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options == {CONF_SCAN_INTERVAL: 120}
    assert entry.runtime_data.update_interval.total_seconds() == 7200
