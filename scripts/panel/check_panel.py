"""Check the dashboard card in a real browser against a throwaway Home Assistant.

Starts a stand-in of pass.telekom.de with made-up figures and Home Assistant in a
temporary directory, reachable from this machine only (see run_hass.py, which
sends every request for the page to the stand-in), sets up the integration,
drives a dashboard with the card with Playwright and checks what it shows. The
stand-in changes for real (almost used up, no figures) and the integration notices
it by itself, so the cards are read in every size with the integration's own data.
Home Assistant is stopped through its own stop action at the end, also after a
failure. Never point it at a real Home Assistant.

Usage (from the repository root, with the packages of requirements_panel.txt):

    python -I scripts/panel/check_panel.py [--screenshots DIR] [--keep]
        [--browser chrome|chromium] [--headed] [--only TEXT]

--screenshots writes the pictures of the README into DIR (docs/screenshots).
--keep leaves the temporary directory for a look at the log.
--only runs just the checks whose name contains TEXT, while working on one.
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp
from aiohttp import web
from playwright.async_api import Browser, Page, async_playwright

ROOT = Path(__file__).resolve().parents[2]
DOMAIN = "data_pass"
INTEGRATION = ROOT / "custom_components" / DOMAIN
FIXTURES = ROOT / "tests" / "fixtures"
CARD = "data-pass-card"
DASHBOARD = "card-check"
TITLE = "Data Pass"
TIME_ZONE = ZoneInfo("Europe/Berlin")
# The entity the checks refresh to make the integration fetch again
REMAINING = "sensor.data_pass_remaining"

ADMIN = ("admin", "panel-check-admin")
USER = ("user", "panel-check-user")


class StandIn:
    """pass.telekom.de with made-up figures; `state` says what it answers.

    "figures": 31,42 of 50 GB and a booked pass; "low": 2,1 of 50 GB; "notice": the
    notice the page shows to a request that does not come over the SIM card. The
    period ends nine days from now, so the card has days to count.
    """

    def __init__(self) -> None:
        self.state = "figures"
        self.port = _free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self._runner: web.AppRunner | None = None

    def _home(self) -> str:
        if self.state == "notice":
            return (FIXTURES / "notice.html").read_text(encoding="utf-8")
        html = (FIXTURES / "home_passes.html").read_text(encoding="utf-8")
        now = datetime.now(UTC)
        start = int((now - timedelta(days=21)).timestamp() * 1000)
        end = int((now + timedelta(days=9)).timestamp() * 1000)
        html = html.replace("1788220800000", str(start)).replace("1790812799000", str(end))
        if self.state == "low":
            html = html.replace("31,42", "1,6")
        return html

    async def _page(self, request: web.Request) -> web.Response:
        if request.path == "/home":
            return web.Response(text=self._home(), content_type="text/html")
        name = "notice.html" if self.state == "notice" else "usage.html"
        return web.Response(
            text=(FIXTURES / name).read_text(encoding="utf-8"), content_type="text/html"
        )

    async def start(self) -> None:
        app = web.Application()
        app.router.add_get("/home", self._page)
        app.router.add_get("/datennutzung", self._page)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        await web.TCPSite(self._runner, "127.0.0.1", self.port).start()

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _configuration(port: int) -> str:
    """configuration.yaml of the throwaway instance."""
    return f"""homeassistant:
  name: Home
  time_zone: {TIME_ZONE.key}
  unit_system: metric
  country: DE
  language: en
http:
  server_host: 127.0.0.1
  server_port: {port}
frontend:
config:
logger:
  default: warning
"""


class Api:
    """REST and WebSocket access to the throwaway instance."""

    def __init__(self, session: aiohttp.ClientSession, base: str) -> None:
        self.session = session
        self.base = base
        self.client_id = f"{base}/"

    async def login(self, username: str, password: str) -> str:
        """An access token for a user, through the login flow the page uses."""
        flow = await self._json(
            "post",
            "/auth/login_flow",
            json={
                "client_id": self.client_id,
                "handler": ["homeassistant", None],
                "redirect_uri": self.client_id,
            },
        )
        step = await self._json(
            "post",
            f"/auth/login_flow/{flow['flow_id']}",
            json={"client_id": self.client_id, "username": username, "password": password},
        )
        token = await self._json(
            "post",
            "/auth/token",
            data={
                "grant_type": "authorization_code",
                "code": step["result"],
                "client_id": self.client_id,
            },
        )
        return str(token["access_token"])

    async def _json(self, method: str, path: str, **kwargs: Any) -> Any:
        async with self.session.request(method, self.base + path, **kwargs) as response:
            response.raise_for_status()
            return await response.json()

    async def post(self, token: str, path: str, body: dict[str, Any] | None = None) -> Any:
        """A REST call as the user of the token."""
        headers = {"Authorization": f"Bearer {token}"}
        return await self._json("post", path, headers=headers, json=body or {})

    async def ws(self, token: str, message: dict[str, Any]) -> dict[str, Any]:
        """One WebSocket command; the whole result message, success or not."""
        async with self.session.ws_connect(self.base + "/api/websocket") as ws:
            await ws.receive_json()
            await ws.send_json({"type": "auth", "access_token": token})
            if (await ws.receive_json())["type"] != "auth_ok":
                raise RuntimeError("WebSocket login failed")
            await ws.send_json({"id": 1, **message})
            while True:
                reply = await ws.receive_json()
                if reply.get("id") == 1 and reply.get("type") == "result":
                    return dict(reply)


class Instance:
    """A throwaway Home Assistant with made-up data."""

    def __init__(self, directory: Path, stand_in: StandIn) -> None:
        self.directory = directory
        self.stand_in = stand_in
        self.config = directory / "config"
        self.port = _free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.process: subprocess.Popen[bytes] | None = None
        self.token = ""
        self.entry_id = ""

    def _launch(self) -> None:
        """Copy the integration and start Home Assistant in the background."""
        (self.config / "custom_components").mkdir(parents=True)
        shutil.copytree(
            INTEGRATION,
            self.config / "custom_components" / DOMAIN,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        (self.config / "configuration.yaml").write_text(_configuration(self.port))
        log = (self.directory / "hass.log").open("wb")
        self.process = subprocess.Popen(
            [
                sys.executable,
                "-I",
                str(Path(__file__).with_name("run_hass.py")),
                "-c",
                str(self.config),
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
            env={**os.environ, "DATA_PASS_STAND_IN": self.stand_in.base},
        )

    async def start(self, session: aiohttp.ClientSession) -> Api:
        """Start, onboard and set up the integration with made-up data."""
        await asyncio.to_thread(self._launch)
        api = Api(session, self.base)
        await self._wait_ready(session)
        self.token = await self._onboard(api)
        await self._seed(api)
        return api

    async def _wait_ready(self, session: aiohttp.ClientSession) -> None:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            if self.process is not None and self.process.poll() is not None:
                raise RuntimeError(f"Home Assistant ended, see {self.directory / 'hass.log'}")
            try:
                async with session.get(self.base + "/api/onboarding") as response:
                    if response.status == 200:
                        return
            except aiohttp.ClientError:
                pass
            await asyncio.sleep(1)
        raise RuntimeError("Home Assistant did not start within 3 minutes")

    async def _onboard(self, api: Api) -> str:
        user = await api._json(
            "post",
            "/api/onboarding/users",
            json={
                "client_id": api.client_id,
                "name": "Admin",
                "username": ADMIN[0],
                "password": ADMIN[1],
                "language": "en",
            },
        )
        token = await api._json(
            "post",
            "/auth/token",
            data={
                "grant_type": "authorization_code",
                "code": user["auth_code"],
                "client_id": api.client_id,
            },
        )
        access = str(token["access_token"])
        await api.post(access, "/api/onboarding/core_config")
        await api.post(access, "/api/onboarding/analytics")
        await api.post(
            access,
            "/api/onboarding/integration",
            {"client_id": api.client_id, "redirect_uri": api.client_id},
        )
        # The HTTP settings of configuration.yaml start as a trial that the page
        # asks to confirm and that reverts after five minutes; keep them
        promoted = await api.ws(access, {"type": "http/config/promote"})
        if not promoted["success"]:
            raise RuntimeError(f"HTTP settings not kept: {promoted}")
        return access

    async def _seed(self, api: Api) -> None:
        """The config entry (its test fetch reaches the stand-in), a dashboard, a user."""
        flow = await api.post(self.token, "/api/config/config_entries/flow", {"handler": DOMAIN})
        # The way over the mobile network, then its test fetch
        path = f"/api/config/config_entries/flow/{flow['flow_id']}"
        await api.post(self.token, path, {"next_step_id": "route"})
        result = await api.post(self.token, path)
        if result.get("type") != "create_entry" or result["result"]["state"] != "loaded":
            raise RuntimeError(f"{TITLE} did not load: {result}")
        self.entry_id = result["result"]["entry_id"]
        # A dashboard with the card: as it comes, and in a sections view with one,
        # three and six rows, where it has to show what fits
        card = {"type": f"custom:{CARD}"}
        created = await api.ws(
            self.token,
            {
                "type": "lovelace/dashboards/create",
                "url_path": DASHBOARD,
                "title": "Cards",
                "mode": "storage",
            },
        )
        if not created["success"]:
            raise RuntimeError(f"Dashboard not created: {created}")
        saved = await api.ws(
            self.token,
            {
                "type": "lovelace/config/save",
                "url_path": DASHBOARD,
                "config": {
                    "views": [
                        {"path": "plain", "title": "Plain", "cards": [card]},
                        {
                            "path": "options",
                            "title": "Options",
                            "cards": [{**card, "show_month": True, "show_speed": True}],
                        },
                        {
                            "path": "sizes",
                            "title": "Sizes",
                            "type": "sections",
                            "sections": [
                                {
                                    "type": "grid",
                                    "cards": [
                                        {**card, "grid_options": {"columns": 12, "rows": rows}}
                                        for rows in (1, 3, 6)
                                    ]
                                    + [card, {**card, "grid_options": {"columns": 6, "rows": 1}}],
                                }
                            ],
                        },
                    ]
                },
            },
        )
        if not saved["success"]:
            raise RuntimeError(f"Dashboard not saved: {saved}")
        # A user without administrator rights: the card is for every user
        created = await api.ws(
            self.token,
            {"type": "config/auth/create", "name": "Visitor", "group_ids": ["system-users"]},
        )
        await api.ws(
            self.token,
            {
                "type": "config/auth_provider/homeassistant/create",
                "user_id": created["result"]["user"]["id"],
                "username": USER[0],
                "password": USER[1],
            },
        )

    async def refresh(self, api: Api) -> None:
        """Let the integration fetch now, as its schedule would."""
        await api.post(
            self.token, "/api/services/homeassistant/update_entity", {"entity_id": REMAINING}
        )

    async def stop(self, session: aiohttp.ClientSession) -> None:
        """Stop through Home Assistant's own stop action; force only if that fails."""
        if self.process is None or self.process.poll() is not None:
            return
        try:
            if self.token:
                async with session.post(
                    self.base + "/api/services/homeassistant/stop",
                    headers={"Authorization": f"Bearer {self.token}"},
                ):
                    pass
        except aiohttp.ClientError:
            pass
        try:
            self.process.wait(timeout=60)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=30)


@dataclass
class Checks:
    """The checks that ran and the ones that failed."""

    passed: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    before: Callable[[], Awaitable[None]] | None = None
    # With --only: run just the checks whose name contains this
    only: str | None = None

    async def run(self, name: str, check: Callable[[], Awaitable[None]]) -> None:
        if self.only is not None and self.only not in name:
            return
        try:
            if self.before is not None:
                await self.before()
            await check()
        except Exception as err:
            self.failed.append(f"{name}: {err!r}")
            print(f"FAIL {name}: {err!r}")
        else:
            self.passed.append(name)
            print(f"ok   {name}")


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


async def _open(
    browser: Browser, instance: Instance, user: tuple[str, str], **options: Any
) -> Page:
    """A new page, logged in, on the dashboard with the card."""
    context = await browser.new_context(
        viewport=options.pop("viewport", {"width": 1000, "height": 1000}),
        device_scale_factor=2,
        locale="en-US",
        timezone_id=TIME_ZONE.key,
        color_scheme=options.pop("color_scheme", "light"),
    )
    page = await context.new_page()
    await page.goto(f"{instance.base}/{DASHBOARD}/plain")
    await page.get_by_label("Username").fill(user[0])
    await page.get_by_label("Password", exact=True).fill(user[1])
    await page.keyboard.press("Enter")
    await page.wait_for_load_state("networkidle")
    # Keep the sidebar out of the pictures
    await page.evaluate("localStorage.setItem('dockedSidebar', JSON.stringify('always_hidden'))")
    await page.reload()
    await page.wait_for_load_state("networkidle")
    return page


async def _until(check: Callable[[], Awaitable[bool]], what: str, seconds: float = 10) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if await check():
            return
        await asyncio.sleep(0.2)
    raise AssertionError(f"timed out waiting for {what}")


async def _fits(line: Any) -> bool:
    """Whether a line's text is no wider than the line, to the fraction of a pixel.

    scrollWidth and clientWidth are whole numbers: a text 0.2 px too wide passes them
    and is cut off all the same.
    """
    return bool(
        await line.evaluate(
            """(el) => {
              const probe = document.createElement('span');
              probe.className = el.className;
              probe.style.cssText = 'position:absolute;visibility:hidden;overflow:visible;width:auto;display:inline-block';
              probe.textContent = el.textContent;
              el.parentElement.appendChild(probe);
              const width = probe.getBoundingClientRect().width;
              probe.remove();
              return width <= el.getBoundingClientRect().width;
            }"""
        )
    )


async def _texts(card: Any) -> list[str]:
    """The lines a card shows, read inside its shadow root."""
    return [
        " ".join(text.split())
        for text in await card.locator(
            ".figure, .info, .small .name, .small .sub, .pill"
        ).all_inner_texts()
    ]


async def _shot(page: Page, path: Path) -> None:
    """The first section of the view as it stands, without scrolling it under the header."""
    box = await page.locator("hui-grid-section").first.bounding_box()
    expect(box is not None, "no section to take a picture of")
    assert box is not None
    await page.screenshot(path=str(path), clip=box)


async def _sizes(page: Page, where: str) -> None:
    """One row, three rows, six rows; no rows; half as wide: what does not fit is left out."""
    cards = page.locator(CARD)
    await cards.nth(2).locator(".head").wait_for()
    expect(
        await cards.nth(0).locator(".small").count() == 1, f"{where}: one row is not the small card"
    )
    expect(
        await cards.nth(1).locator(".head").count() == 1, f"{where}: three rows show no headline"
    )
    for index in range(3):
        fits = (
            await cards.nth(index)
            .locator("ha-card")
            .evaluate(
                "el => el.querySelector('.content').getBoundingClientRect().bottom"
                " <= el.getBoundingClientRect().bottom + 1"
            )
        )
        expect(fits, f"{where}: card {index} cuts off what it shows")
    spare = await cards.nth(3).evaluate(
        "el => { const card = el.shadowRoot.querySelector('ha-card');"
        " const style = getComputedStyle(card);"
        " return card.clientHeight - parseFloat(style.paddingTop)"
        " - parseFloat(style.paddingBottom)"
        " - card.querySelector('.content').scrollHeight; }"
    )
    expect(abs(spare) <= 2, f"{where}: a card without rows is {spare} px off its content")
    expect(
        await _fits(cards.nth(4).locator(".small .sub")), f"{where}: a second line that is cut off"
    )


async def check_card(
    browser: Browser, instance: Instance, api: Api, shots: Path | None, only: str | None = None
) -> Checks:
    """The card for a user without administrator rights, in every size and state."""
    checks = Checks(only=only)
    visitor = await _open(browser, instance, USER)
    cards = visitor.locator(CARD)

    async def show(view: str) -> None:
        await visitor.goto(f"{instance.base}/{DASHBOARD}/{view}")
        await cards.first.locator(".content > *").first.wait_for(timeout=90000)
        await visitor.locator("#ha-launch-screen").wait_for(state="detached")

    async def basics() -> None:
        # Texts inside the card are read through locators: inner_text() of an element
        # outside does not reach into a shadow root
        await show("plain")
        texts = await _texts(cards.first)
        expect(
            texts[:2] == ["31.93 GB of 52 GB left", "New data in 9 days, on " + texts[1][-5:]],
            f"the card reads {texts}",
        )
        # 20.07 GB in 21 days and 0.96 GB a day for 9 more: 29 of 52 GB by the end
        expect(
            texts[2] == "Enough at ≈ 0.96 GB a day; about 29 GB of 52 GB by the end",
            f"the forecast reads {texts[2]}",
        )
        # The volume lasts at the usual rate: no budget per day beside the forecast
        expect(
            texts[3:] == ["2 GB Pass: 0.51 GB left", "Unlimited Daypass: unlimited"],
            f"the passes read {texts[3:]}",
        )
        # The chart: the volume, what was used and what is expected, in plain words
        chart = cards.first.locator(".chart")
        legend = [
            " ".join(text.split()) for text in await chart.locator(".legend span").all_inner_texts()
        ]
        expect(
            legend == ["Volume 52 GB", "Used 20.1 GB", "Expected by the end 29 GB"],
            f"the chart's legend reads {legend}",
        )
        drawn = await chart.evaluate(
            "el => ['.volume', '.used', '.expected', '.now'].map("
            "(s) => el.querySelectorAll('svg ' + s).length)"
        )
        expect(drawn == [1, 1, 1, 1], f"the chart draws {drawn}")
        expect(
            await chart.locator(".expected.short, .out").count() == 0, "a normal forecast marked"
        )
        expect(
            await cards.first.locator("button, ha-button, input, select").count() == 0,
            "the card has something to change",
        )
        # A tap on the figure opens Home Assistant's own dialog of the entity
        await cards.first.locator(".main").click()
        await visitor.get_by_role("dialog").first.wait_for()
        await visitor.keyboard.press("Escape")
        await show("options")
        texts = await _texts(cards.first)
        expect(
            "Used this month: 18.58 GB" in texts and "Speed: bis zu 50 Mbit/s" in texts,
            f"the options read {texts}",
        )

    await checks.run("the card tells every user what is left and when new data comes", basics)

    async def editor() -> None:
        await show("plain")
        offered = await visitor.evaluate(
            f"""() => {{
              const form = customElements.get('{CARD}').getConfigForm();
              const names = (schema) => schema.flatMap((f) => f.schema ? names(f.schema) : [f.name]);
              return {{
                picker: (window.customCards || []).filter((c) => c.type === '{CARD}').length,
                fields: names(form.schema),
                labels: names(form.schema).map((name) => form.computeLabel({{ name }})),
              }};
            }}"""
        )
        expect(offered["picker"] == 1, "the card is not in the card picker once")
        expect(
            not set(offered["fields"]) & set(offered["labels"]),
            f"an editor field without its text: {offered['labels']}",
        )
        # The editor shows what the card does and writes only what differs from it
        edited = await visitor.evaluate(
            f"""() => {{
              const editor = customElements.get('{CARD}').getConfigElement();
              editor.hass = document.querySelector('home-assistant').hass;
              editor.setConfig({{ type: 'custom:{CARD}' }});
              const form = editor.querySelector('ha-form');
              const shown = {{ ...form.data }};
              let config = null;
              editor.addEventListener('config-changed', (e) => {{ config = e.detail.config; }});
              form.dispatchEvent(new CustomEvent('value-changed', {{
                detail: {{ value: {{ ...shown, show_bar: false }} }},
              }}));
              return {{ shown, config }};
            }}"""
        )
        expect(
            edited["shown"]["show_bar"] is True and edited["shown"]["show_month"] is False,
            f"the editor does not show the defaults: {edited['shown']}",
        )
        expect(
            edited["config"] == {"type": f"custom:{CARD}", "show_bar": False},
            f"the editor wrote {edited['config']}",
        )

    await checks.run("the card picker lists it once, the editor shows the defaults", editor)

    async def sizes() -> None:
        await show("sizes")
        await _sizes(visitor, "figures")
        if shots is not None:
            await _shot(visitor, shots / "card.png")

    await checks.run("the card shows what fits in one, three and six rows", sizes)

    async def low_for_real() -> None:
        # The stand-in has little left; the integration fetches and the cards follow
        await show("sizes")
        instance.stand_in.state = "low"
        await instance.refresh(api)
        pill = cards.nth(2).locator(".pill")
        await pill.wait_for(timeout=20000)
        expect(await pill.inner_text() == "Almost used up", "no word that it is almost used up")
        expect(await cards.nth(0).locator(".sub.low").count() == 1, "the small card marks nothing")

        # The chart marks where the forecast reaches the volume
        async def marked() -> bool:
            chart = cards.nth(3).locator(".chart")
            return (
                await chart.locator("svg .expected.short").count() == 1
                and await chart.locator(".out").count() == 1
            )

        try:
            await _until(marked, "the chart marking the volume running out", 20)
        except AssertionError as err:
            html = await cards.nth(3).locator(".chart").inner_html()
            raise AssertionError(f"{err}: {html[:600]}") from None
        # 49.89 GB in 21 days: what is left lasts not even a day
        forecast = cards.nth(2).locator(".info.low")
        expect(
            await forecast.count() == 1
            # Less than a day: until today, or used up today, by the time of day
            and (await forecast.inner_text()).startswith(
                ("At ≈ 2.38 GB a day it runs out today", "At ≈ 2.38 GB a day it lasts until")
            ),
            f"no warning forecast: {await _texts(cards.nth(2))}",
        )
        # It does not last: what a day may use so it does, unless it runs out today
        text = await forecast.inner_text()
        expect(
            "runs out today" in text or text.endswith(" GB a day would last"),
            f"no budget per day: {text}",
        )
        await _sizes(visitor, "low")
        if shots is not None:
            await _shot(visitor, shots / "card-low.png")
        # No figures: the page answers with its notice, the sensors are unavailable
        instance.stand_in.state = "notice"
        await instance.refresh(api)
        figure = cards.nth(2).locator(".figure")

        async def unknown() -> bool:
            return await figure.inner_text() == "No current figures right now"

        await _until(unknown, "the card saying it has no current figures", 20)
        await _sizes(visitor, "notice")
        # And back
        instance.stand_in.state = "figures"
        await instance.refresh(api)

        async def back() -> bool:
            # Home Assistant writes a no-break space between number and unit
            return " ".join((await figure.inner_text()).split()) == "31.93 GB of 52 GB left"

        try:
            await _until(back, "the figures back on the card", 30)
        except AssertionError as err:
            raise AssertionError(f"{err}: {await _texts(cards.nth(2))}") from None
        expect(
            await cards.nth(2).locator(".pill").count() == 0,
            "a warning left after the figures came back",
        )
        expect(
            await cards.nth(3).locator(".chart svg .expected.short").count() == 0,
            "the chart still marks the volume running out",
        )

    await checks.run("almost used up and no figures, brought about at the stand-in", low_for_real)

    async def dark_and_phone() -> None:
        for name, options in (
            ("card-dark.png", {"color_scheme": "dark"}),
            ("card-mobile.png", {"viewport": {"width": 390, "height": 760}}),
        ):
            other = await _open(browser, instance, USER, **options)
            await other.locator(CARD).first.locator(".figure").wait_for(timeout=90000)
            wide = await other.evaluate(
                "document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
            expect(wide <= 0, f"{name}: the page scrolls sideways by {wide} px")
            if shots is not None:
                await other.locator(CARD).first.screenshot(path=str(shots / name))
            await other.context.close()

    await checks.run("dark mode and phone width", dark_and_phone)
    await visitor.context.close()
    return checks


async def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--screenshots", type=Path, help="write the README pictures into this directory"
    )
    parser.add_argument("--keep", action="store_true", help="keep the temporary directory")
    parser.add_argument("--browser", choices=["chrome", "chromium"], default="chromium")
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--only", help="run only the checks whose name contains this text")
    args = parser.parse_args()
    if args.screenshots is not None:
        args.screenshots.mkdir(parents=True, exist_ok=True)

    directory = Path(tempfile.mkdtemp(prefix=f"{DOMAIN}-panel-"))
    stand_in = StandIn()
    instance = Instance(directory, stand_in)
    checks = Checks()
    async with aiohttp.ClientSession() as session:
        try:
            await stand_in.start()
            api = await instance.start(session)
            print(f"Home Assistant on {instance.base}, files in {directory}")
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    channel="chrome" if args.browser == "chrome" else None,
                    headless=not args.headed,
                )
                try:
                    checks = await check_card(browser, instance, api, args.screenshots, args.only)
                finally:
                    await browser.close()
        except Exception as err:
            checks.failed.append(f"setup: {err!r}")
            print(f"FAIL setup: {err!r}")
            log = directory / "hass.log"
            if log.exists():
                print("".join(log.read_text(errors="replace").splitlines(keepends=True)[-60:]))
        finally:
            await instance.stop(session)
            await stand_in.stop()
    errors = (
        [
            line
            for line in (directory / "config" / "home-assistant.log")
            .read_text(errors="replace")
            .splitlines()
            if " ERROR " in line
            and DOMAIN in line
            # The check brings this about itself: the stand-in answers with its notice
            and "answered without figures" not in line
        ]
        if (directory / "config" / "home-assistant.log").exists()
        else []
    )
    for line in errors:
        checks.failed.append(f"log: {line}")
        print(f"FAIL log: {line}")
    print(f"\n{len(checks.passed)} passed, {len(checks.failed)} failed")
    if args.keep or checks.failed:
        print(f"Files kept in {directory}")
    else:
        shutil.rmtree(directory, ignore_errors=True)
    return 1 if checks.failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
