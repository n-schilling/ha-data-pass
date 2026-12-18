"""Fixtures shared by the tests: made-up data and a loaded entry.

Every test runs against a throwaway Home Assistant from pytest-homeassistant
with generated data; no test talks to a real installation.
"""

from __future__ import annotations

import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.core import HomeAssistant

DOMAIN = "__DOMAIN__"


@pytest.fixture
async def entry(hass: HomeAssistant) -> MockConfigEntry:
    """The loaded entry."""
    entry = MockConfigEntry(domain=DOMAIN, title="__NAME__")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
