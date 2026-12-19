"""Start Home Assistant for the page tests, reachable from this machine only.

Home Assistant resolves names with an mDNS resolver that listens on every
network interface (UDP 5353). The page tests need no name resolution, so this
starter swaps it for the plain resolver of aiohttp; together with
`server_host: 127.0.0.1` nothing listens beyond the loopback interface, and the
desktop firewall has nothing to ask about.

The integration reads pass.telekom.de. With DATA_PASS_STAND_IN set to the
address of check_panel.py's stand-in (http://127.0.0.1:<port>), every request
to that page goes to the stand-in instead, so no check ever reaches the real
page.

Usage: python -I run_hass.py -c <config dir>
"""

import os
import sys

import aiohttp
from yarl import URL

import homeassistant.helpers.aiohttp_client as aiohttp_client


class _LocalResolver(aiohttp.ThreadedResolver):
    """The resolver of aiohttp, closed the way Home Assistant closes its own."""

    async def real_close(self) -> None:
        await self.close()


aiohttp_client._async_make_resolver = lambda hass: _LocalResolver()

if stand_in := os.environ.get("DATA_PASS_STAND_IN"):
    _request = aiohttp.ClientSession._request

    async def _to_stand_in(self, method, str_or_url, **kwargs):  # type: ignore[no-untyped-def]
        url = URL(str(str_or_url))
        if url.host == "pass.telekom.de":
            str_or_url = URL(stand_in).with_path(url.path).with_query(url.query)
        return await _request(self, method, str_or_url, **kwargs)

    aiohttp.ClientSession._request = _to_stand_in  # type: ignore[method-assign]

from homeassistant.__main__ import main

sys.exit(main())
