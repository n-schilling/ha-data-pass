"""The SMS login: the link, its token, the fetches with it, reauthentication and reconfiguring."""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta
import json

import aiohttp
from freezegun.api import FrozenDateTimeFactory
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er, issue_registry as ir

from custom_components.data_pass.api import (
    HEADERS,
    DataPassClient,
    DataPassConnectionError,
    DataPassLoginError,
    async_login,
    login_link,
    token_expiry,
)
from custom_components.data_pass.const import (
    CONF_EXPIRES,
    CONF_HEADERS,
    CONF_METHOD,
    CONF_TOKEN,
    ISSUE_LOGIN_EXPIRING,
    METHOD_ROUTE,
    METHOD_SMS,
)
from custom_components.data_pass.diagnostics import async_get_config_entry_diagnostics

from .conftest import DOMAIN, page, serve

LINK = "http://datapass.de/login/?token=AbCdEfGhIjKlMnOpQrStUv"
SECURE_LINK = "https://datapass.de/login/?token=AbCdEfGhIjKlMnOpQrStUv"
HOME_LOGIN = "https://datapass.de/home-login"
SMS_HOME = "https://datapass.de/home"
SMS_USAGE = "https://datapass.de/datennutzung"
EXPIRES = datetime(2027, 12, 20, 11, 48, 3, tzinfo=UTC)
MOBILE = "binary_sensor.data_pass_reached_over_mobile_network"
ACCESS = "sensor.data_pass_access"
LOGIN_EXPIRES = "sensor.data_pass_login_valid_until"
REMAINING = "sensor.data_pass_remaining"


def _part(data: dict[str, object]) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")


def jwt(exp: datetime = EXPIRES) -> str:
    """A token shaped like the page's: a JWT with an expiry, signature made up."""
    return ".".join(
        (_part({"typ": "JWT", "alg": "HS256"}), _part({"exp": int(exp.timestamp())}), "sig")
    )


TOKEN = jwt()


def serve_login(aioclient_mock: AiohttpClientMocker, token: str | None = TOKEN) -> None:
    """The link as the page answers it: to https, then the cookie with a redirect."""
    aioclient_mock.get(
        SECURE_LINK,
        status=302,
        cookies={"Apollo-Jat": token} if token else None,
        headers={"Location": "/home-login"},
    )
    aioclient_mock.get(HOME_LOGIN, text=page("home.html"))


def serve_sms(
    aioclient_mock: AiohttpClientMocker, home: str = "home.html", usage: str = "usage.html"
) -> None:
    """Both pages on the login's host."""
    aioclient_mock.get(SMS_HOME, text=page(home))
    aioclient_mock.get(SMS_USAGE, text=page(usage))


def sms_data(exp: datetime = EXPIRES) -> dict[str, object]:
    return {
        CONF_METHOD: METHOD_SMS,
        CONF_TOKEN: jwt(exp),
        CONF_HEADERS: dict(HEADERS),
        CONF_EXPIRES: exp.isoformat(),
    }


@pytest.mark.parametrize(
    ("text", "link"),
    [
        (LINK, SECURE_LINK),
        (f"Dein Link: {LINK} Viel Spass", SECURE_LINK),
        ("datapass.de/login?token=abc", "https://datapass.de/login?token=abc"),
        ("https://pass.telekom.de/login/?token=abc", "https://pass.telekom.de/login/?token=abc"),
        ("https://pass.telekom.de/home", None),
        ("http://datapass.de/login/?other=1", None),
        ("https://example.com/login/?token=abc", None),
        ("", None),
    ],
)
def test_login_link(text: str, link: str | None) -> None:
    """The link is found in the whole SMS, over https; other links are none."""
    assert login_link(text) == link


def test_token_expiry() -> None:
    """The expiry the token names; a token without one has none."""
    assert token_expiry(TOKEN) == EXPIRES
    assert token_expiry("not-a-jwt") is None
    assert token_expiry(f"x.{_part({'sub': 'x'})}.y") is None
    assert token_expiry("x.%%%.y") is None


async def test_login(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """The link answers with redirects; the cookie of one of them is the token."""
    aioclient_mock.get(LINK, status=307, headers={"Location": SECURE_LINK})
    serve_login(aioclient_mock)
    session = aioclient_mock.create_session(hass.loop)
    assert await async_login(session, LINK, HEADERS) == TOKEN
    # The headers the token is bound to went with every request
    assert all(call[3] == HEADERS for call in aioclient_mock.mock_calls)
    await session.close()


async def test_login_without_cookie(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A link used already sets no cookie: no login."""
    serve_login(aioclient_mock, token=None)
    session = aioclient_mock.create_session(hass.loop)
    with pytest.raises(DataPassLoginError):
        await async_login(session, SECURE_LINK, HEADERS)
    await session.close()


async def test_login_unreachable(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """An error opening the link does not name the link: it holds the one-time code."""
    aioclient_mock.get(SECURE_LINK, exc=aiohttp.ClientError(SECURE_LINK))
    session = aioclient_mock.create_session(hass.loop)
    with pytest.raises(DataPassConnectionError) as err:
        await async_login(session, SECURE_LINK, HEADERS)
    assert "token" not in str(err.value)
    await session.close()


async def test_fetch_with_token(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """The login's host, with the token as cookie and its headers; no address is resolved."""
    serve_sms(aioclient_mock)
    session = aioclient_mock.create_session(hass.loop)
    client = DataPassClient(session, token=TOKEN, headers=HEADERS)
    data = await client.async_fetch()
    assert data.remaining == 31.42
    assert data.used_month == 18.58
    assert client.address is None
    for call in aioclient_mock.mock_calls:
        assert call[3] == {**HEADERS, "Cookie": f"Apollo-Jat={TOKEN}"}
    await session.close()


@pytest.mark.parametrize(
    "answer",
    [
        {"status": 302, "headers": {"Location": "/error/403"}},
        {"text": page("notice.html")},
    ],
)
async def test_fetch_login_gone(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, answer: dict[str, object]
) -> None:
    """A redirect, or the notice instead of figures: the page no longer takes the login."""
    aioclient_mock.get(SMS_HOME, **answer)  # type: ignore[arg-type]
    session = aioclient_mock.create_session(hass.loop)
    with pytest.raises(DataPassLoginError):
        await DataPassClient(session, token=TOKEN).async_fetch()
    await session.close()


async def test_user_flow_route(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """Over the mobile network: the menu, then a test fetch, as before."""
    serve(aioclient_mock)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    assert result["menu_options"] == [METHOD_ROUTE, METHOD_SMS]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": METHOD_ROUTE}
    )
    assert result["step_id"] == "route"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_METHOD: METHOD_ROUTE}


async def test_user_flow_sms(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """With an SMS login: a wrong text, then the link; the entry keeps token, headers, expiry."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": METHOD_SMS}
    )
    assert result["step_id"] == "sms"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"link": "https://pass.telekom.de/home"}
    )
    assert result["errors"] == {"base": "invalid_link"}
    serve_login(aioclient_mock)
    serve_sms(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"link": f"Dein Link: {LINK}"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == sms_data()
    await hass.async_block_till_done()
    # No sensor of the mobile network with a login; the way in and when the login ends
    assert hass.states.get(MOBILE) is None
    assert hass.states.get(REMAINING).state == "31.42"  # type: ignore[union-attr]
    assert hass.states.get(ACCESS).state == METHOD_SMS  # type: ignore[union-attr]
    expires = hass.states.get(LOGIN_EXPIRES)
    assert expires is not None
    assert expires.state == EXPIRES.isoformat()
    assert expires.attributes["device_class"] == "timestamp"
    registry = er.async_get(hass)
    for entity_id in (ACCESS, LOGIN_EXPIRES):
        item = registry.async_get(entity_id)
        assert item is not None
        assert item.entity_category is er.EntityCategory.DIAGNOSTIC


@pytest.mark.parametrize(
    ("setup", "error"),
    [
        (lambda mock: serve_login(mock, token=None), "login_failed"),
        (lambda mock: mock.get(SECURE_LINK, exc=TimeoutError()), "cannot_connect"),
        (
            lambda mock: (serve_login(mock), mock.get(SMS_HOME, text=page("notice.html"))),
            "login_failed",
        ),
        (
            lambda mock: (
                serve_login(mock),
                mock.get(SMS_HOME, text=page("home.html").replace("data-pass-instance", "x")),
            ),
            "page_changed",
        ),
        (
            lambda mock: (serve_login(mock), mock.get(SMS_HOME, exc=TimeoutError())),
            "cannot_connect",
        ),
    ],
)
async def test_user_flow_sms_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, setup: object, error: str
) -> None:
    """A link that gives no login, or a page that does not take it, is named."""
    setup(aioclient_mock)  # type: ignore[operator]
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": METHOD_SMS}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"link": LINK})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}


async def test_user_flow_sms_unexpected(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An unexpected error opening the link is logged and shown as such."""
    aioclient_mock.get(SECURE_LINK, exc=ValueError())
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": METHOD_SMS}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"link": LINK})
    assert result["errors"] == {"base": "unknown"}


async def _sms_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, exp: datetime = EXPIRES
) -> MockConfigEntry:
    serve_sms(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, title="Data Pass", data=sms_data(exp))
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_reauth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    """A login the page no longer takes starts the reauthentication; a new link ends it."""
    entry = await _sms_entry(hass, aioclient_mock)
    aioclient_mock.clear_requests()
    aioclient_mock.get(SMS_HOME, status=302, headers={"Location": "/error/403"})
    freezer.tick(timedelta(hours=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert hass.states.get(REMAINING).state == "unavailable"  # type: ignore[union-attr]
    # The way in and when the login ends stay readable: they come from the entry
    assert hass.states.get(ACCESS).state == METHOD_SMS  # type: ignore[union-attr]
    assert hass.states.get(LOGIN_EXPIRES).state == EXPIRES.isoformat()  # type: ignore[union-attr]
    flows = hass.config_entries.flow.async_progress_by_handler(DOMAIN)
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]
    flow_id = flows[0]["flow_id"]
    result = await hass.config_entries.flow.async_configure(flow_id)
    assert result["step_id"] == "reauth_confirm"
    # The link of an SMS used already
    aioclient_mock.clear_requests()
    serve_login(aioclient_mock, token=None)
    result = await hass.config_entries.flow.async_configure(flow_id, {"link": LINK})
    assert result["errors"] == {"base": "login_failed"}
    new = jwt(EXPIRES + timedelta(days=1))
    aioclient_mock.clear_requests()
    serve_login(aioclient_mock, token=new)
    serve_sms(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(flow_id, {"link": LINK})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done()
    assert entry.data[CONF_TOKEN] == new
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(LOGIN_EXPIRES).state == (EXPIRES + timedelta(days=1)).isoformat()  # type: ignore[union-attr]
    assert hass.states.get(REMAINING).state == "31.42"  # type: ignore[union-attr]


async def test_reconfigure_to_sms_and_back(
    hass: HomeAssistant, entry: MockConfigEntry, aioclient_mock: AiohttpClientMocker
) -> None:
    """The way in changes; the entities stay, only the mobile network goes and comes back."""
    registry = er.async_get(hass)
    assert hass.states.get(MOBILE) is not None
    assert hass.states.get(ACCESS).state == METHOD_ROUTE  # type: ignore[union-attr]
    assert hass.states.get(LOGIN_EXPIRES) is None
    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": METHOD_SMS}
    )
    serve_login(aioclient_mock)
    serve_sms(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"link": LINK})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data == sms_data()
    assert registry.async_get(MOBILE) is None
    assert hass.states.get(REMAINING).state == "31.42"  # type: ignore[union-attr]
    assert hass.states.get(ACCESS).state == METHOD_SMS  # type: ignore[union-attr]
    assert registry.async_get(LOGIN_EXPIRES) is not None

    serve(aioclient_mock)
    result = await entry.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"next_step_id": METHOD_ROUTE}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data == {CONF_METHOD: METHOD_ROUTE}
    assert hass.states.get(MOBILE).state == "on"  # type: ignore[union-attr]
    assert hass.states.get(ACCESS).state == METHOD_ROUTE  # type: ignore[union-attr]
    assert registry.async_get(LOGIN_EXPIRES) is None


async def test_login_expiring_repair(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    """From 30 days before the login ends a repair names the date; a new login takes it away."""
    freezer.move_to(EXPIRES - timedelta(days=31))
    entry = await _sms_entry(hass, aioclient_mock)
    issues = ir.async_get(hass)
    assert issues.async_get_issue(DOMAIN, ISSUE_LOGIN_EXPIRING) is None
    freezer.tick(timedelta(days=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    issue = issues.async_get_issue(DOMAIN, ISSUE_LOGIN_EXPIRING)
    assert issue is not None
    assert issue.translation_placeholders == {"date": "2027-12-20"}
    hass.config_entries.async_update_entry(entry, data=sms_data(EXPIRES + timedelta(days=365)))
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, ISSUE_LOGIN_EXPIRING) is None
    # Removing the entry takes a repair with it
    hass.config_entries.async_update_entry(entry, data=sms_data(EXPIRES))
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert issues.async_get_issue(DOMAIN, ISSUE_LOGIN_EXPIRING) is not None
    await hass.config_entries.async_remove(entry.entry_id)
    assert issues.async_get_issue(DOMAIN, ISSUE_LOGIN_EXPIRING) is None


async def test_diagnostics_without_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The way in and when the login ends, never the token."""
    entry = await _sms_entry(hass, aioclient_mock)
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["method"] == METHOD_SMS
    assert result["login_expires"] == EXPIRES.isoformat()
    assert TOKEN not in json.dumps(result, default=str)
    # Nothing of the way over the mobile network
    assert not {"reached_mobile_network", "address", "address_with_figures"} & set(result)


async def test_login_without_expiry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A token that names no expiry: the sensor is unknown, no repair."""
    serve_sms(aioclient_mock)
    entry = MockConfigEntry(domain=DOMAIN, data={**sms_data(), CONF_EXPIRES: None})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(LOGIN_EXPIRES).state == "unknown"  # type: ignore[union-attr]
    assert ir.async_get(hass).async_get_issue(DOMAIN, ISSUE_LOGIN_EXPIRING) is None


async def test_one_session_without_cookies(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Login and fetches share one session of their own, made once."""
    from custom_components.data_pass.coordinator import async_login_session

    first = async_login_session(hass)
    assert async_login_session(hass) is first
    await first.close()
    assert async_login_session(hass) is not first
