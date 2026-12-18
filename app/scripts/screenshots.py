"""Checks the web page of the built image and takes its screenshots.

The CI job Page and scripts/check.sh run it with --check; without it, it also
writes the pictures under docs/screenshots/.

    uv run --no-project --with playwright==1.65.0 python scripts/screenshots.py [--check] [--image NAME]

Without --image it builds the image for this machine first. Everything runs in
throwaway containers on a network of their own, laid out like the
Supervisor's (172.30.32.0/23):

- the app's image with made-up data (scripts/page/serve.py, filled in for
  the app): the page of the image, unchanged, with its own security headers;
  the host name gives it the slug 1a2b3c4d___SLUG__;
- a stand-in for the ingress at 172.30.32.2, the address of the Supervisor
  (scripts/page/ingress.py): the page under the path prefix
  /api/hassio_ingress/<token>/, and at / inside an iframe as in Home Assistant.

Headless Chromium opens it and checks what STANDARD.md §7 asks of every page:
the header as Home Assistant's own pages draw it (the menu button, shown only
when narrow, below 870 px; with tabs the tabs centred in the header's row,
or in the bar at the bottom when narrow, and no icon or visible name; else
the app's icon, loaded, and the h1; back arrow and h1 on a subpage; stamp,
refresh, settings link with target _top and the right slug), Home
Assistant's frame (the stand-in plays its part: no kiosk mode on a wide
screen; on a phone, with a notch and a home bar and without, kiosk mode and
the insets handled by the page, the header from the top and 56 px plus the
notch, the bottom bar at the bottom of the window clear of the home bar, the
menu button opening the sidebar, kiosk mode off and on again across the
width), the version line, the
security headers of every answer (STANDARD.md §3), no console errors
and no CSP violations, light, dark and phone width, English and German, that
refresh works in the frame, and that the page takes Home Assistant's language
(ha-lang.js; a stand-in for its frontend in German, English and French around
the frame) over the browser's, reloading once when it changes. Add the app's own pages to PAGES and SHOTS,
and its buttons to app_checks(). Nothing comes from a real host.

Uses the installed Google Chrome when there is one, else Playwright's
Chromium (`python -m playwright install chromium` once).
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Frame, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts/page"))

import ingress  # noqa: E402

CONFIG = (ROOT / "__SLUG__/config.yaml").read_text()


def config(key: str, default: str | None = None) -> str:
    found = re.search(rf'^{key}: *"?([^"\n]+?)"? *$', CONFIG, re.M)
    if found:
        return found[1]
    if default is None:
        raise SystemExit(f"no {key} in config.yaml")
    return default


OUT = ROOT / "docs/screenshots"
NAME = config("name")
VERSION = config("version")
APP_PORT = config("ingress_port", "8099")
# The Supervisor names the container's host after the slug, with - for _
HOST = "1a2b3c4d-" + config("slug").replace("_", "-")
SLUG = HOST.replace("-", "_")
SUBNET = "172.30.32.0/23"
PEER = "172.30.32.2"
APP_IP = "172.30.33.2"
TZ = "Europe/Berlin"
TEXT = {
    "en": {"as_of": "As of", "refresh": "Refresh", "settings": "Settings", "menu": "Menu"},
    "de": {"as_of": "Stand", "refresh": "Aktualisieren", "settings": "Einstellungen", "menu": "Menü"},
}
# The pages checked: name, query; a query makes it a subpage (back arrow)
PAGES = (
    ("start page", ""),
    # ("detail", "?item=demo"),
)
SHOTS = (  # query, file, colour scheme, width, from this element to the end (None: the whole page)
    ("", "overview.png", "light", 1040, None),
    ("", "overview-dark.png", "dark", 1040, None),
    ("", "overview-mobile.png", "light", 390, None),
)
# Collects what the Content Security Policy blocked; Playwright adds it beside the page's own CSP
CSP_WATCH = """document.addEventListener("securitypolicyviolation", (e) => {
  (window.__csp = window.__csp || []).push(e.violatedDirective + " " + e.blockedURI);
});"""

failures: list[str] = []


def check(ok: bool, what: str) -> None:
    print(f"    {'ok' if ok else 'FAILED'}: {what}")
    if not ok:
        failures.append(what)


def docker(*args: str) -> str:
    return subprocess.run(["docker", *args], check=True, text=True, stdout=subprocess.PIPE).stdout


class Containers:
    """The app and the ingress stand-in on a network like the Supervisor's."""

    def __init__(self, image: str) -> None:
        self.image = image
        self.name = f"{HOST}-page-{int(time.time())}"
        self.port = 0

    def __enter__(self) -> Containers:
        page_dir = f"{ROOT / 'scripts/page'}:/page:ro"
        # Another run (of this or another app) may hold the subnet for a moment
        for _ in range(60):
            made = subprocess.run(["docker", "network", "create", "--subnet", SUBNET, self.name],
                                  capture_output=True, text=True)
            if made.returncode == 0:
                break
            print(f"    waiting for {SUBNET}: {made.stderr.strip()}")
            time.sleep(5)
        else:
            raise SystemExit(f"no network {SUBNET}: {made.stderr.strip()}")
        try:
            # The ingress first: Docker would hand its address to the first container
            docker("run", "-d", "--rm", "--name", f"{self.name}-ingress", "--network", self.name,
                   "--ip", PEER, "-p", f"127.0.0.1::{ingress.PORT}", "-v", page_dir, "-e", f"APP_PORT={APP_PORT}",
                   "--entrypoint", "python3", self.image, "/page/ingress.py")
            docker("run", "-d", "--rm", "--name", f"{self.name}-app", "--network", self.name,
                   "--ip", APP_IP, "--network-alias", "app", "--hostname", HOST, "--tmpfs", "/data",
                   "-e", f"TZ={TZ}", "-v", page_dir, "--entrypoint", "python3", self.image, "/page/serve.py")
            self.port = int(docker("port", f"{self.name}-ingress", str(ingress.PORT)).split(":")[-1])
            self._wait()
        except BaseException:
            self.__exit__()
            raise
        return self

    def _wait(self) -> None:
        for _ in range(60):
            try:
                with urllib.request.urlopen(self.url(), timeout=2) as answer:
                    if answer.status == 200:
                        return
            except OSError:
                pass
            time.sleep(0.5)
        print(subprocess.run(["docker", "logs", f"{self.name}-app"], capture_output=True, text=True).stderr)
        raise SystemExit("the page did not come up")

    def url(self, query: str = "") -> str:
        return f"http://127.0.0.1:{self.port}{ingress.PREFIX}/{query}"

    def outer(self) -> str:
        return f"http://127.0.0.1:{self.port}/"

    def __exit__(self, *_) -> None:
        for suffix in ("app", "ingress"):
            subprocess.run(["docker", "rm", "-f", f"{self.name}-{suffix}"], capture_output=True)
        subprocess.run(["docker", "network", "rm", self.name], capture_output=True)


def watch(page: Page) -> list[str]:
    """Console errors, uncaught errors and dialogs of the page, as they come."""
    problems: list[str] = []
    page.add_init_script(CSP_WATCH)
    page.on("console", lambda m: problems.append(f"console: {m.text}") if m.type == "error" else None)
    page.on("pageerror", lambda e: problems.append(f"error: {e}"))

    def dialog(d) -> None:
        problems.append(f"dialog: {d.message}")
        d.dismiss()

    page.on("dialog", dialog)
    return problems


def security_headers(headers: dict[str, str], where: str) -> None:
    """The headers STANDARD.md §3 asks of every answer of the page."""
    policy = {
        part.split()[0]: part.split()[1:]
        for part in headers.get("content-security-policy", "").split(";") if part.strip()
    }
    scripts = policy.get("script-src", [])
    check(policy.get("default-src") == ["'none'"], f"{where}: CSP default-src 'none' ({policy.get('default-src')})")
    check("'unsafe-inline'" not in scripts and any(s.startswith(("'sha256-", "'nonce-")) for s in scripts),
          f"{where}: CSP script-src by hash or nonce ({scripts})")
    check(policy.get("frame-ancestors") == ["'self'"], f"{where}: CSP frame-ancestors 'self'")
    check(policy.get("base-uri") == ["'none'"], f"{where}: CSP base-uri 'none'")
    check(policy.get("form-action") in (["'none'"], ["'self'"]), f"{where}: CSP form-action")
    check(headers.get("x-content-type-options") == "nosniff", f"{where}: X-Content-Type-Options nosniff")
    check(headers.get("referrer-policy") in ("no-referrer", "same-origin"),
          f"{where}: Referrer-Policy ({headers.get('referrer-policy')})")
    check(headers.get("cache-control") == "no-store", f"{where}: Cache-Control no-store")


def csp(page: Page) -> list[str]:
    return [v for frame in page.frames for v in (frame.evaluate("window.__csp || []") or [])]


def header(page: Page | Frame, c: Containers, lang: str, sub: bool, phone: bool, where: str,
           safe: tuple[int, int] = (0, 0)) -> None:
    """The header as Home Assistant's own pages draw it (hass-tabs-subpage, STANDARD.md §7):
    phone is Home Assistant's narrow (below 870 px), safe the insets top and bottom."""
    t = TEXT[lang]
    h = page.evaluate("""() => {
      const header = document.querySelector("body > header");
      if (!header) return null;
      const kids = [...header.children];
      const actions = header.querySelector(":scope > .actions");
      const box = (el) => el && el.getBoundingClientRect(), hb = box(header);
      const shown = (el) => !!el && getComputedStyle(el).display !== "none";
      const inside = (el) => { const r = box(el);
        return r.left >= hb.left - 0.5 && r.right <= hb.right + 0.5 && r.top >= hb.top - 0.5 && r.bottom <= hb.bottom + 0.5; };
      const brand = header.querySelector(":scope > img.brand"), h1 = header.querySelector(":scope > h1");
      const menu = header.querySelector(":scope > .menu"), tabs = header.querySelector(":scope > nav.tabs");
      const list = tabs ? [...tabs.querySelectorAll(":scope > a.tab")] : [];
      const after = (el) => getComputedStyle(el, "::after").content;
      return {
        narrow: document.documentElement.classList.contains("narrow"),
        brand: brand ? {src: brand.getAttribute("src"), loaded: brand.complete && brand.naturalWidth > 0,
                        width: box(brand).width, shown: shown(brand)} : null,
        h1Hidden: !!h1 && box(h1).width <= 1 && box(h1).height <= 1,
        menu: menu ? {first: kids[0] === menu, ha: menu.hasAttribute("data-ha-menu"), role: menu.getAttribute("role"),
                      title: menu.getAttribute("title"), label: menu.getAttribute("aria-label"),
                      icon: !!menu.querySelector("svg path"), shown: shown(menu)} : null,
        tabs: list.map((a) => { const r = box(a);
          return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, active: a.classList.contains("active"),
                  href: a.getAttribute("href"), icon: shown(a.querySelector("svg")),
                  line: after(a) !== "none" && after(a) !== ""}; }),
        nav: tabs ? {fixed: getComputedStyle(tabs).position === "fixed", left: box(tabs).left, right: box(tabs).right,
                     bottom: box(tabs).bottom - innerHeight, pad: getComputedStyle(tabs).paddingBottom} : null,
        actionsLeft: actions ? box(actions).left : null,
        inside: [menu, brand, ...header.querySelectorAll(":scope > .actions > a")].filter(shown).every(inside),
        top: hb.top, height: hb.height, width: innerWidth, viewport: innerHeight,
        tags: kids.map((k) => k.tagName.toLowerCase() + (k.className ? "." + k.className.split(" ").join(".") : "")),
        h1: h1?.textContent,
        back: kids[0].matches("a.back") ? kids[0].href : null,
        actions: actions ? [...actions.children].map((a) => ({
          tag: a.tagName.toLowerCase(), cls: a.className, id: a.id, text: a.textContent.trim(),
          href: a.getAttribute("href"), target: a.getAttribute("target"), role: a.getAttribute("role"),
          title: a.getAttribute("title"), shown: getComputedStyle(a).display !== "none",
          icon: !!a.querySelector("svg path"),
        })) : [],
      };
    }""")
    if h is None:
        check(False, f"{where}: a header")
        return
    check(h["narrow"] == phone, f"{where}: html.narrow {phone} (Home Assistant's narrow)")
    check(abs(h["top"]) < 0.5 and abs(h["height"] - 56 - safe[0]) < 1,
          f"{where}: header from the top, 56 + {safe[0]} px high ({h['top']}, {h['height']})")
    if sub:
        check(h["tags"][:2] == ["a.icon-button.back", "h1"] and (h["back"] or "").rstrip("?") == c.url(),
              f"{where}: back arrow to the start page before the h1 ({h['tags']}, {h['back']})")
        check(bool((h["h1"] or "").strip()) and h["menu"] is None and not h["tabs"],
              f"{where}: h1 ({h['h1']!r}), no menu, no tabs")
    else:
        m = h["menu"] or {}
        check(m.get("first") and m.get("ha") and m.get("role") == "button" and m.get("title") == t["menu"]
              and m.get("label") == t["menu"] and m.get("icon"), f"{where}: the menu button first ({m})")
        check(m.get("shown") == phone, f"{where}: the menu button {'shown' if phone else 'hidden'}")
        check(h["h1"] == NAME, f"{where}: h1 is the app's name ({h['h1']!r})")
        if h["tabs"]:
            check(h["tags"][1:3] == ["h1.name", "nav.tabs"], f"{where}: h1.name, then the tabs ({h['tags']})")
            check(h["h1Hidden"] and not (h["brand"] or {}).get("shown"), f"{where}: with tabs no icon and no visible name")
        else:
            check(h["tags"][1:3] == ["img.brand", "h1.name"], f"{where}: icon and name after the menu ({h['tags']})")
            b = h["brand"]
            check(b is not None and b["src"] == "icon.png" and b["loaded"] and b["width"] == 24,
                  f"{where}: the app's icon, 24 px, relative to the ingress path ({b})")
    check(h["tags"][-1] == "div.actions", f"{where}: .actions last in the header")
    check(h["inside"], f"{where}: menu, icon and buttons inside the header")
    tabs, nav = h["tabs"], h["nav"]
    if tabs:
        check(len(tabs) > 1 and sum(x["active"] for x in tabs) == 1, f"{where}: more than one tab, one of them active")
        check(all((x["href"] or "").startswith("?") for x in tabs),
              f"{where}: the tab in the URL (?tab=…), so reload and back work")
        check(all(x["icon"] for x in tabs), f"{where}: every tab with its icon")
        if phone:
            check(nav["fixed"] and abs(nav["bottom"]) < 0.5 and nav["pad"] == f"{safe[1]}px"
                  and not any(x["line"] for x in tabs)
                  and all(x["left"] >= 0 and x["right"] <= h["width"] and x["bottom"] <= h["viewport"] - safe[1] + 0.5
                          for x in tabs),
                  f"{where}: tabs in a bar at the bottom, {safe[1]} px clear of the home bar, all on the screen ({nav})")
        else:
            middle = (tabs[0]["left"] + tabs[-1]["right"]) / 2
            check(not nav["fixed"] and all(h["top"] <= x["top"] and x["bottom"] <= h["top"] + h["height"] for x in tabs)
                  and abs(middle - (nav["left"] + nav["right"]) / 2) < 1 and nav["right"] <= h["actionsLeft"] + 0.5
                  and [x["line"] for x in tabs] == [x["active"] for x in tabs],
                  f"{where}: tabs centred in the header's row, a line under the active one ({tabs})")
    a = h["actions"]
    check(len(a) == 3, f"{where}: exactly stamp, refresh, settings in .actions ({[x['tag'] for x in a]})")
    if len(a) != 3:
        return
    stamp, refresh, settings = a
    check(stamp["tag"] == "span" and stamp["cls"] == "stamp opt"
          and re.fullmatch(rf"{t['as_of']} \d\d:\d\d:\d\d", stamp["text"]) is not None,
          f"{where}: stamp ({stamp['text']!r})")
    check(stamp["shown"] != phone, f"{where}: stamp {'hidden' if phone else 'shown'} at this width")
    check(refresh["tag"] == "a" and refresh["cls"] == "icon-button" and refresh["id"] == "refresh"
          and refresh["href"] == "" and refresh["role"] == "button" and refresh["title"] == t["refresh"]
          and refresh["icon"], f"{where}: refresh button")
    check(settings["tag"] == "a" and settings["cls"] == "icon-button" and settings["target"] == "_top"
          and settings["href"] == f"/config/app/{SLUG}/config" and settings["title"] == t["settings"]
          and settings["icon"], f"{where}: settings link ({settings['href']}, target {settings['target']})")


def in_frame(page: Page, c: Containers, phone: bool, safe: tuple[int, int]) -> Frame:
    """The app's frame in the stand-in for Home Assistant, once the page has subscribed."""
    page.frame_locator("iframe").locator("body > header").wait_for(state="attached")
    page.wait_for_function("window.__safe !== null")
    page.wait_for_timeout(500)  # room for the answer, and for any further message, which must not loop
    app = next(f for f in page.frames if f.url.startswith(c.url()))
    app.wait_for_selector("html.narrow" if phone else "html:not(.narrow)", state="attached")
    if safe != (0, 0):
        app.wait_for_function("getComputedStyle(document.documentElement)"
                              f".getPropertyValue('--safe-area-inset-top').trim() === '{safe[0]}px'")
    return app


def frame_checks(page: Page, c: Containers, lang: str, phone: bool, safe: tuple[int, int], where: str) -> None:
    """Home Assistant's frame (ha-frame.js; the stand-in plays Home Assistant and records
    what the page asked): kiosk mode only while narrow, the insets handled by the page."""
    app = in_frame(page, c, phone, safe)
    seen = page.evaluate("""() => ({kiosk: window.__kiosk, safe: window.__safe,
      messages: window.__messages.map((m) => m.type + (m.type.endsWith("/subscribe-properties") ? ":" + m.kioskMode : "")),
      bar: getComputedStyle(document.getElementById("ha-bar")).display !== "none",
      frame: (() => { const r = document.getElementById("ingress").getBoundingClientRect(); return [r.top, r.bottom - innerHeight]; })()})""")
    check(seen["kiosk"] is phone, f"{where}: kiosk mode {'' if phone else 'not '}requested ({seen['messages']})")
    check(seen["safe"] is True, f"{where}: the page keeps clear of the notch itself (handleSafeArea)")
    check(not seen["bar"], f"{where}: no bar of Home Assistant above the app")
    check(seen["frame"] == [0, 0], f"{where}: the frame fills the window ({seen['frame']})")
    check(len(seen["messages"]) == 1, f"{where}: one message, no loop ({seen['messages']})")
    header(app, c, lang, False, phone, where, safe)
    wide = app.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    check(wide <= 0, f"{where}: no sideways scrolling ({wide} px too wide)")
    if not phone:
        return
    app.locator("body > header .menu").click()
    check(page.evaluate("window.__menu") == 1, f"{where}: the menu button opens Home Assistant's sidebar")
    # Wider than narrow and back: kiosk mode off (Home Assistant's bar back), then on again
    size = page.viewport_size
    page.set_viewport_size({"width": 1200, "height": size["height"]})
    app.wait_for_selector("html:not(.narrow)", state="attached")
    page.wait_for_timeout(300)
    check(page.evaluate("window.__kiosk") is False, f"{where}: wide again, kiosk mode off")
    page.set_viewport_size(size)
    app.wait_for_selector("html.narrow", state="attached")
    page.wait_for_timeout(300)
    sent = page.evaluate("""window.__messages.filter((m) => m.type.endsWith("-properties"))
      .map((m) => m.type.split("/")[1] + (m.type.endsWith("/subscribe-properties") ? ":" + m.kioskMode : ""))""")
    check(page.evaluate("window.__kiosk") is True and sent == [
        "subscribe-properties:true", "unsubscribe-properties", "subscribe-properties:false", "subscribe-properties:true",
    ], f"{where}: narrow again, kiosk mode on, one message each way ({sent})")


def look(page: Page, where: str) -> None:
    footer = page.evaluate("""() => { const f = document.body.lastElementChild;
      return f && f.matches("footer.version") ? f.textContent : null; }""")
    check(footer == f"{NAME} {VERSION}", f"{where}: version line last in body ({footer!r})")
    wide = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    check(wide <= 0, f"{where}: no sideways scrolling ({wide} px too wide)")


def app_checks(page: Page, c: Containers) -> None:
    """The app's own buttons and links, in Home Assistant's frame through the
    ingress (reference: Crash Guard's check button and evidence files)."""


def run_checks(c: Containers, browser, shots: Path | None) -> None:
    backgrounds: dict[str, str] = {}
    for lang in ("en", "de"):
        for scheme, width in (("light", 1040), ("dark", 1040), ("light", 390)):
            phone = width <= 870  # Home Assistant's narrow
            context = browser.new_context(viewport={"width": width, "height": 800}, color_scheme=scheme,
                                          locale="de-DE" if lang == "de" else "en-US",
                                          extra_http_headers={"Accept-Language": lang},
                                          device_scale_factor=2 if phone else 1)
            page = context.new_page()
            problems = watch(page)
            for label, query in PAGES:
                where = f"{label}, {lang}, {scheme}, {width} px"
                print(f"==> {where}")
                answer = page.goto(c.url(query))
                check(answer is not None and answer.status == 200, f"{where}: status 200")
                if answer is not None:
                    security_headers(answer.headers, where)
                header(page, c, lang, bool(query), phone, where)
                look(page, where)
                if not query and not phone:
                    backgrounds[scheme] = page.evaluate("getComputedStyle(document.body).backgroundColor")
            check(not problems and not csp(page), f"{lang}, {scheme}, {width} px: no console errors, "
                  f"no CSP violations ({problems + csp(page)})")
            context.close()
    check(backgrounds.get("light") != backgrounds.get("dark"), f"dark mode changes the colours ({backgrounds})")

    # Pictures before app_checks() changes anything
    if shots:
        for query, file, scheme, width, selector in SHOTS:
            page = browser.new_page(viewport={"width": width, "height": 800}, color_scheme=scheme,
                                    extra_http_headers={"Accept-Language": "en"},
                                    device_scale_factor=2 if width < 600 else 1)
            page.goto(c.url(query))
            if selector:
                top = page.locator(selector).bounding_box()["y"] - 16
                height = page.evaluate("document.documentElement.scrollHeight") - top
                page.screenshot(path=str(shots / file), full_page=True,
                                clip={"x": 0, "y": top, "width": width, "height": height})
            else:
                page.screenshot(path=str(shots / file), full_page=True)
            page.close()
            print(f"    docs/screenshots/{file}")

    # Home Assistant's part of the frame (scripts/page/ingress.py plays it, ha-frame.js the page's)
    for lang, width, height, safe in (("en", 1200, 760, (0, 0)), ("de", 390, 844, (47, 34)), ("en", 390, 844, (0, 0))):
        phone = width <= 870
        where = f"frame, {width} px" + (f", notch {safe[0]} px, home bar {safe[1]} px" if safe != (0, 0) else "")
        print(f"==> {where}")
        page = browser.new_page(viewport={"width": width, "height": height}, color_scheme="dark",
                                extra_http_headers={"Accept-Language": lang}, device_scale_factor=2 if phone else 1)
        problems = watch(page)
        page.goto(c.outer() + ("?safe=" + ",".join(map(str, safe)) if safe != (0, 0) else ""))
        frame_checks(page, c, lang, phone, safe, where)
        check(not problems and not csp(page), f"{where}: no console errors, no CSP violations ({problems + csp(page)})")
        page.close()

    print("==> in Home Assistant's frame, through the ingress")
    page = browser.new_page(viewport={"width": 1040, "height": 800}, extra_http_headers={"Accept-Language": "en"})
    problems = watch(page)
    page.goto(c.outer())
    frame = page.frame_locator("iframe")
    frame.locator("body > header h1").wait_for()
    check(frame.locator("body > header h1").text_content() == NAME, "frame: the page shows in the iframe")
    app = next(f for f in page.frames if f.url.startswith(c.url()))
    with page.expect_event("framenavigated", predicate=lambda f: f is app):
        frame.locator("#refresh").click()
    frame.locator("body > header h1").wait_for()
    check(app.url == c.url(), f"frame: refresh reloads the same page ({app.url})")
    app_checks(page, c)
    check(not problems and not csp(page), f"frame: no console errors, no CSP violations ({problems + csp(page)})")
    page.close()

    # The browser asks for English; the page follows Home Assistant's language
    # (share/ha-app/ha-lang.js, STANDARD.md §7): one reload when it changes,
    # none when not, and none in a loop for a language the app does not have
    print("==> in Home Assistant's language, not the browser's")
    context = browser.new_context(viewport={"width": 1040, "height": 800}, locale="en-US",
                                  extra_http_headers={"Accept-Language": "en"})
    page = context.new_page()
    problems = watch(page)
    for ha_lang, lang, expected in (("de", "de", 2), ("de", "de", 1), ("en-GB", "en", 2), ("fr", "en", 2),
                                    ("fr", "en", 1)):
        where = f"Home Assistant in {ha_lang}"
        app, loads = in_home_assistant(page, c, ha_lang)
        shown = app.evaluate("[document.documentElement.lang, getComputedStyle(document.documentElement).visibility]")
        check(shown == [lang, "visible"], f"{where}: page in {lang} and shown ({shown})")
        check(loads == expected, f"{where}: loaded {expected} time(s) ({loads})")
        header(app, c, lang, False, False, where)
        held = [(k["value"], k["path"]) for k in context.cookies() if k["name"] == "ha_lang"]
        check(held == [(ha_lang.split("-")[0], f"{ingress.PREFIX}/")], f"{where}: cookie for the ingress path ({held})")
    check(not problems and not csp(page), f"language: no console errors, no CSP violations ({problems + csp(page)})")
    context.close()


def in_home_assistant(page: Page, c: Containers, lang: str) -> tuple[Frame, int]:
    """Opens the page in a stand-in for Home Assistant's frontend in that language;
    the app's frame and how often it loaded."""
    loads: list[str] = []

    def seen(frame: Frame) -> None:
        if frame.parent_frame is not None and frame.url.startswith(c.url()):
            loads.append(frame.url)

    page.on("framenavigated", seen)
    page.goto(f"{c.outer()}?lang={lang}")
    page.wait_for_timeout(1500)  # room for another reload, which must not come
    page.remove_listener("framenavigated", seen)
    app = next(f for f in page.frames if f.parent_frame is not None)
    app.locator("body > header h1").wait_for()
    return app, len(loads)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--check", action="store_true", help="check only, write no pictures")
    parser.add_argument("--image", help="the built image (else it is built here)")
    args = parser.parse_args()
    image = args.image
    if not image:
        image = "__SLUG__:page"
        docker("build", "-q", "--build-arg", f"BUILD_VERSION={VERSION}", "-t", image, str(ROOT / "__SLUG__"))
    shots = None if args.check else OUT
    if shots:
        shots.mkdir(parents=True, exist_ok=True)
    chrome = Path("/Applications/Google Chrome.app").exists() or shutil.which("google-chrome")
    with Containers(image) as c, sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome" if chrome else None)
        try:
            run_checks(c, browser, shots)
        finally:
            browser.close()
    if failures:
        print(f"FAILED: {len(failures)} check(s)")
        for what in failures:
            print(f"  - {what}")
        raise SystemExit(1)
    print("Page: all checks passed")


if __name__ == "__main__":
    main()
