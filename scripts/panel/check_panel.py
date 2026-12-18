"""Check the page and the card in a real browser against a throwaway Home Assistant.

Starts Home Assistant with made-up data in a temporary directory, reachable
from this machine only (see run_hass.py), drives the page and a dashboard with
the card with Playwright and checks what they show and what reaches the integration. Home Assistant is
stopped through its own stop action at the end, also after a failure. Never
point it at a real Home Assistant.

Usage (from the repository root, with the packages of requirements_panel.txt):

    python -I scripts/panel/check_panel.py [--screenshots DIR] [--keep]
        [--browser chrome|chromium] [--headed] [--only TEXT]

--screenshots writes the pictures of the README into DIR (docs/screenshots).
--keep leaves the temporary directory for a look at the log.
--only runs just the checks whose name contains TEXT, while working on one.

Skeleton from the repository template: fill in _configuration, Instance._seed
and check_page for this integration; the rest stays as it is.
"""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp
from playwright.async_api import Browser, Page, async_playwright

ROOT = Path(__file__).resolve().parents[2]
DOMAIN = "data_pass"
INTEGRATION = ROOT / "custom_components" / DOMAIN
# The sidebar path of the page and its custom element
PANEL_PATH = "data-pass"
PANEL = "data-pass-panel"
# The dashboard card and the dashboard the checks put it on
CARD = "data-pass-card"
DASHBOARD = "card-check"
TITLE = "Data Pass"
TIME_ZONE = ZoneInfo("Europe/Berlin")
# Accounts of the throwaway instance; it listens on 127.0.0.1 only and is deleted afterwards
ADMIN = ("admin", "panel-check-admin")
USER = ("user", "panel-check-user")
# An iPhone's notch (47 px) and home bar (34 px), set the way Home Assistant's own
# debug setting sets them
SAFE_AREA = """() => {
  const style = document.createElement("style");
  style.textContent = ":root { --app-safe-area-inset-top: 47px !important; --app-safe-area-inset-bottom: 34px !important; }";
  document.head.append(style);
}"""
# Where Home Assistant's frame of the page lies: top and bottom of the frame, the
# height of its header, the bottom of its bar at the bottom (or of the frame without one)
FRAME_BOXES = f"""() => {{
  const find = (root, name) => {{
    for (const el of root.querySelectorAll("*")) {{
      if (el.localName === name) return el;
      const inner = el.shadowRoot && find(el.shadowRoot, name);
      if (inner) return inner;
    }}
    return null;
  }};
  const frame = find(find(document, "{PANEL}").shadowRoot, "hass-tabs-subpage");
  const box = (el) => el.getBoundingClientRect();
  const bar = frame.shadowRoot.querySelector("#tabbar.bottom-bar");
  return {{
    frame: [Math.round(box(frame).top), Math.round(box(frame).bottom)],
    toolbar: Math.round(box(frame.shadowRoot.querySelector(".toolbar")).height),
    bottom: Math.round(box(bar || frame).bottom),
  }};
}}"""


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _configuration(port: int) -> str:
    """configuration.yaml of the throwaway instance: made-up entities the integration uses."""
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
template:
  - binary_sensor:
      - name: Front door
        device_class: door
        state: "off"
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

    def __init__(self, directory: Path) -> None:
        self.directory = directory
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
            ignore=shutil.ignore_patterns("__pycache__", "BUILD"),
        )
        commit = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        (self.config / "custom_components" / DOMAIN / "BUILD").write_text(commit or "panel-check")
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
                "name": "Alex",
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
        """Made-up data, then the config entry, then a user without administrator rights."""
        # Areas, trackers, persons ... through the same commands the frontend uses, e.g.
        # await api.ws(self.token, {"type": "config/area_registry/create", "name": "Office"})
        # A store the integration reads at setup can be written before the entry is created:
        # (self.config / ".storage" / DOMAIN).write_text(json.dumps({...}))
        flow = await api.post(self.token, "/api/config/config_entries/flow", {"handler": DOMAIN})
        result = await api.post(self.token, f"/api/config/config_entries/flow/{flow['flow_id']}")
        if result.get("type") != "create_entry" or result["result"]["state"] != "loaded":
            raise RuntimeError(f"{TITLE} did not load: {result}")
        self.entry_id = result["result"]["entry_id"]
        # A dashboard with the card: as it comes, and in a sections view with one,
        # three and six rows, where it has to show what fits (STANDARD §7)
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
        # A user without administrator rights, for the access check and the card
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
    """A new page, logged in, on the page."""
    context = await browser.new_context(
        viewport=options.pop("viewport", {"width": 1000, "height": 760}),
        device_scale_factor=2,
        locale="en-US",
        timezone_id=TIME_ZONE.key,
        color_scheme=options.pop("color_scheme", "light"),
    )
    page = await context.new_page()
    await page.goto(f"{instance.base}/{PANEL_PATH}")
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


async def _ready(page: Page) -> None:
    """The page is there and Home Assistant's loading screen has faded out."""
    # The first load of the frontend takes a while on a slow CI machine
    await page.locator(f"{PANEL} hass-tabs-subpage").wait_for(timeout=90000)
    await page.locator("#ha-launch-screen").wait_for(state="detached")


STAMP = re.compile(r"As of \d{2}:\d{2}:\d{2}")
# mdi:refresh and mdi:cog-outline, as Home Assistant and the other pages draw them
REFRESH_ICON = "M17.65,6.35"
INTEGRATION_ICON = "M12,8A4,4 0 0,1 16,12"


async def _header(page: Page, where: str, *, phone: bool = False) -> None:
    """The header of STANDARD.md §7: Home Assistant's frame (hass-tabs-subpage) with
    the areas as tabs in the header (wide screen) or at the bottom (narrow); with a
    single area no tabs but the icon (loaded from the integration's brand folder)
    and the name; at the end stamp, refresh and the integration button, in this
    order and nothing else."""
    h: dict[str, Any] = await page.locator(PANEL).evaluate(
        """el => {
            const root = el.shadowRoot, frame = root.getElementById("frame");
            const bar = frame.shadowRoot.getElementById("tabbar");
            const tabs = bar ? [...bar.querySelectorAll("ha-tab")] : [];
            const img = root.querySelector("#brand"), name = root.querySelector(".head .name");
            const box = (e) => e.getBoundingClientRect();
            return {
                tabs: tabs.length, active: tabs.filter((t) => t.active).length,
                bottom: !!bar && bar.classList.contains("bottom-bar"),
                menu: !!frame.shadowRoot.querySelector("ha-menu-button"),
                img: !!img, name: name ? name.textContent.trim() : null,
                before: !!(img && name && (img.compareDocumentPosition(name) & Node.DOCUMENT_POSITION_FOLLOWING)),
                shown: img ? box(img).width : 0,
                parts: [...root.querySelector("[slot=toolbar-icon]").children].map((c) => ({
                    tag: c.localName, id: c.id, label: c.getAttribute("label"),
                    path: c.getAttribute("path") || "", text: c.textContent.trim(),
                    visible: getComputedStyle(c).display !== "none"})),
            };
        }"""
    )
    expect(h["menu"], f"{where}: no menu button in the frame ({h})")
    if h["tabs"]:
        # Several areas: one active, in the header on a wide screen, at the bottom on a narrow one
        expect(h["tabs"] > 1 and h["active"] == 1, f"{where}: tabs {h}")
        expect(h["bottom"] == phone, f"{where}: tabs {'not ' if phone else ''}at the bottom ({h})")
    else:
        # A single area: icon and name in the header
        brand = page.locator(f"{PANEL} #brand")

        async def loaded() -> bool:
            return bool(await brand.evaluate("img => img.complete && img.naturalWidth > 0"))

        await _until(loaded, f"{where}: the icon loads")
        src = await brand.evaluate("img => img.currentSrc || img.src")
        expect(
            f"/api/brands/integration/{DOMAIN}/" in src and "token=" in src,
            f"{where}: icon from {src!r}",
        )
        expect(h["shown"] == 24 and h["before"], f"{where}: 24 px icon left of the name ({h})")
        expect(h["name"] == TITLE, f"{where}: name {h['name']!r}")
    shape = [(p["tag"], p["id"]) for p in h["parts"]]
    expect(
        shape
        == [("span", "stamp"), ("ha-icon-button", "refresh"), ("ha-icon-button", "integration")],
        f"{where}: header ends with {shape}",
    )
    stamp, refresh, integration = h["parts"]
    expect(bool(STAMP.fullmatch(stamp["text"])), f"{where}: stamp {stamp['text']!r}")
    expect(stamp["visible"] != phone, f"{where}: stamp {'shown' if phone else 'hidden'}")
    expect(
        refresh["label"] == "Refresh" and refresh["path"].startswith(REFRESH_ICON),
        f"{where}: refresh {refresh}",
    )
    expect(
        integration["label"] == "Integration in Home Assistant"
        and integration["path"].startswith(INTEGRATION_ICON),
        f"{where}: integration button {integration}",
    )


async def check_page(
    browser: Browser, instance: Instance, api: Api, shots: Path | None, only: str | None = None
) -> Checks:
    """The checks of the page and the card; add the ones of this integration."""
    checks = Checks(only=only)
    page = await _open(browser, instance, ADMIN)
    await _ready(page)
    version = json.loads((INTEGRATION / "manifest.json").read_text())["version"]

    async def version_line() -> None:
        text = await page.locator(f"{PANEL} .about").inner_text()
        expect(text.startswith(f"{TITLE} {version}"), f"version line {text!r}")

    await checks.run("the last line shows name and version from manifest.json", version_line)

    async def header() -> None:
        await _header(page, "wide")
        # Refresh asks again over the WebSocket and moves the stamp
        before = await page.locator(f"{PANEL} #stamp").inner_text()
        await page.wait_for_timeout(1100)
        await page.locator(f"{PANEL} #refresh").click()
        stamp = page.locator(f"{PANEL} #stamp")

        async def moved() -> bool:
            return await stamp.inner_text() != before

        await _until(moved, "a new stamp after refresh")
        # The integration button opens Home Assistant's page of the integration inside the app
        await page.evaluate("window.__noReload = true")
        await page.locator(f"{PANEL} #integration").click()
        await page.wait_for_url(f"**/config/integrations/integration/{DOMAIN}")
        expect(await page.evaluate("window.__noReload === true"), "the button reloaded the page")
        await page.go_back()
        await _ready(page)

    await checks.run(
        "header: Home Assistant's frame, icon and name or the areas; stamp, refresh, integration",
        header,
    )
    if shots is not None:
        await page.screenshot(path=shots / "overview.png")

    async def dark_and_phone() -> None:
        for name, options in (
            ("overview-dark.png", {"color_scheme": "dark"}),
            ("overview-mobile.png", {"viewport": {"width": 390, "height": 760}}),
        ):
            other = await _open(browser, instance, ADMIN, **options)
            await _ready(other)
            phone = "viewport" in options
            await _header(other, name, phone=phone)
            if phone:
                wide = await other.evaluate(
                    "document.documentElement.scrollWidth - document.documentElement.clientWidth"
                )
                expect(wide <= 0, f"{name}: the page scrolls sideways by {wide} px")
            if shots is not None:
                await other.screenshot(path=shots / name)
            await other.context.close()

    await checks.run("dark mode and phone width", dark_and_phone)

    async def phone_with_safe_area() -> None:
        # An iPhone's notch and rounded corners, set as Home Assistant's own debug
        # setting sets them: the frame keeps clear of them once, as on Home
        # Assistant's own pages, and its bar at the bottom stays on the screen
        other = await _open(browser, instance, ADMIN, viewport={"width": 390, "height": 844})
        await _ready(other)
        await other.evaluate(SAFE_AREA)
        await other.wait_for_timeout(500)
        got = await other.evaluate(FRAME_BOXES)
        expect(got["frame"] == [0, 844], f"the frame is moved: {got}")
        expect(
            got["toolbar"] == 56 + 47, f"the header does not keep clear of the notch once: {got}"
        )
        expect(got["bottom"] == 844, f"the bar at the bottom is off the screen: {got}")
        await other.context.close()

    await checks.run(
        "phone with a notch: header and bottom bar as on Home Assistant's pages",
        phone_with_safe_area,
    )

    async def no_page_for_users() -> None:
        visitor = await _open(browser, instance, USER)
        await visitor.wait_for_timeout(3000)
        expect(await visitor.locator(PANEL).count() == 0, "page shown to a non-administrator")
        await visitor.context.close()

    await checks.run("users without administrator rights get no page", no_page_for_users)

    async def card_for_every_user() -> None:
        # A user without administrator rights: the card reads entities only. A card
        # with controls (STANDARD §7) checks instead that exactly those are there,
        # presses each one and expects no error on the card; what only changes the
        # view (zoom, a level) is no control. A view with live data is opened as this
        # user too and must show nothing that is for administrators.
        # Texts inside the card are read through locators: inner_text() of an
        # element outside does not reach into a shadow root.
        # A second check brings the state the card is there for about for real
        # (the stand-in of the outside world changes, the integration notices it)
        # and reads the cards in every size, then the same back again: a changed
        # copy of hass alone does not show what the card draws in the room it has.
        visitor = await _open(browser, instance, USER)
        try:
            await visitor.goto(f"{instance.base}/{DASHBOARD}/plain")
            cards = visitor.locator(CARD)
            await cards.first.locator(".head").wait_for(timeout=90000)
            await visitor.locator("#ha-launch-screen").wait_for(state="detached")
            expect(
                await cards.first.locator("button, ha-button, input, select").count() == 0,
                "the card has something to change",
            )
            # The card picker knows the card, and its editor has a text for every field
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
            # The editor shows what the card does (the defaults, where the configuration
            # says nothing) and writes only what differs from them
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
                    detail: {{ value: {{ ...shown, show_summary: false }} }},
                  }}));
                  return {{ shown, config }};
                }}"""
            )
            expect(
                edited["shown"]["show_summary"] is True
                and edited["shown"]["show_problem"] is False,
                f"the editor does not show the defaults: {edited['shown']}",
            )
            expect(
                edited["config"] == {"type": f"custom:{CARD}", "show_summary": False},
                f"the editor wrote {edited['config']}",
            )
            # What does not fit is left out: one row, three rows, six rows; no rows; half as wide
            await visitor.goto(f"{instance.base}/{DASHBOARD}/sizes")
            cards = visitor.locator(CARD)
            await cards.nth(2).locator(".head").wait_for()
            expect(
                await cards.nth(0).locator(".small").count() == 1, "one row is not the small card"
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
                expect(fits, "a card that cuts off what it shows")
            spare = await cards.nth(3).evaluate(
                "el => { const card = el.shadowRoot.querySelector('ha-card');"
                " const style = getComputedStyle(card);"
                " return card.clientHeight - parseFloat(style.paddingTop)"
                " - parseFloat(style.paddingBottom)"
                " - card.querySelector('.content').scrollHeight; }"
            )
            expect(abs(spare) <= 2, f"a card without rows is {spare} px off its content")
            expect(
                await _fits(cards.nth(4).locator(".small .sub")), "a second line that is cut off"
            )
            # A state that cannot be waited for (a time that ran out, a problem) is given
            # to a card made in the page: copy the user's hass, change the state, set it:
            #   const real = document.querySelector('home-assistant').hass;
            #   const card = document.createElement(CARD); card.setConfig({size: 'small'});
            #   document.body.appendChild(card); card.hass = {...real, states: {...}};
            if shots is not None:
                await visitor.locator("hui-grid-section").first.screenshot(
                    path=str(shots / "card.png")
                )
        finally:
            await visitor.context.close()

    await checks.run(
        "the card shows every user the basics, in the size its space allows, nothing to change",
        card_for_every_user,
    )
    await page.context.close()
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
    instance = Instance(directory)
    checks = Checks()
    async with aiohttp.ClientSession() as session:
        try:
            api = await instance.start(session)
            print(f"Home Assistant on {instance.base}, files in {directory}")
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(
                    channel="chrome" if args.browser == "chrome" else None,
                    headless=not args.headed,
                )
                try:
                    checks = await check_page(browser, instance, api, args.screenshots, args.only)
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
    errors = (
        [
            line
            for line in (directory / "config" / "home-assistant.log")
            .read_text(errors="replace")
            .splitlines()
            if " ERROR " in line and DOMAIN in line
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
