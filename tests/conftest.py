"""Fixtures shared by the tests: made-up pages and a loaded entry.

Every test runs against a throwaway Home Assistant from pytest-homeassistant
with generated data; no test talks to a real installation or to the page.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.core import HomeAssistant

DOMAIN = "data_pass"
HOME = "https://pass.telekom.de/home"
USAGE = "https://pass.telekom.de/datennutzung"
FIXTURES = Path(__file__).parent / "fixtures"


def page(name: str) -> str:
    """A made-up page from the fixtures."""
    return (FIXTURES / name).read_text(encoding="utf-8")


def serve(
    aioclient_mock: AiohttpClientMocker, home: str = "home.html", usage: str = "usage.html"
) -> None:
    """Answer both pages with the given fixtures."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(HOME, text=page(home))
    aioclient_mock.get(USAGE, text=page(usage))


@pytest.fixture(autouse=True)
def no_dns() -> Iterator[AsyncMock]:
    """No test asks a real name server: pass.telekom.de resolves to nothing by default."""
    with patch("custom_components.data_pass.api.resolve", return_value=None) as resolve:
        yield resolve


@pytest.fixture
async def entry(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> MockConfigEntry:
    """The loaded entry, with figures on both pages."""
    serve(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, title="Data Pass")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
