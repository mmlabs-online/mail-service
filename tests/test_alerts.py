import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
from pydantic import SecretStr

from app.delivery.alerts import (
    ZALO_API_HOST,
    Alert,
    AlertDeliveryError,
    ZaloAlertClient,
    alert_text,
    build_alert_client,
)

# 2026-12-04 10:05 UTC = 17:05 ICT
RESUME = datetime(2026, 12, 4, 10, 5, tzinfo=UTC)


@pytest.mark.parametrize(
    ("alert", "env", "text"),
    [
        (
            Alert("paused", "quota", RESUME),
            "production",
            "[mail-service production] Sending paused: Gmail daily quota reached. "
            "Queued mail is kept. Next try about 17:05 ICT.",
        ),
        (
            Alert("paused", "auth", RESUME),
            "staging",
            "[mail-service staging] Sending paused: Gmail login refused (check SMTP_PASSWORD). "
            "Queued mail is kept. Next try about 17:05 ICT.",
        ),
        (Alert("resumed", "quota"), "production", "[mail-service production] Sending resumed."),
        (Alert("resumed"), "staging", "[mail-service staging] Sending resumed."),
    ],
)
def test_alert_text_exact(alert: Alert, env: str, text: str) -> None:
    assert alert_text(alert, env) == text


def test_alert_text_converts_any_offset_to_ict() -> None:
    other = RESUME.astimezone(timezone(timedelta(hours=-5)))
    assert alert_text(Alert("paused", "quota", other), "production").endswith("about 17:05 ICT.")


def test_alert_dataclass_fields_are_enums_only() -> None:
    assert set(Alert.__dataclass_fields__) == {"event", "reason", "resume_at"}


# ---- ZaloAlertClient (MockTransport only: no real network, R5) ----

TOKEN = "SENTINEL-TOKEN-" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5"  # 30 safe characters
CHAT = "SENTINEL-CHAT"
PAUSED = Alert("paused", "quota", RESUME)


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> ZaloAlertClient:
    return ZaloAlertClient(
        SecretStr(TOKEN),
        SecretStr(CHAT),
        "production",
        transport=httpx.MockTransport(handler),
    )


async def test_zalo_request_shape() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    client = _client(handler)
    await client.notify(PAUSED)
    await client.aclose()
    (request,) = seen
    assert request.method == "POST"
    assert request.url.scheme == "https"
    assert request.url.host == ZALO_API_HOST
    assert request.url.path == f"/bot{TOKEN}/sendMessage"
    assert request.url.query == b""
    body = json.loads(request.content)
    assert body == {"chat_id": CHAT, "text": alert_text(PAUSED, "production")}
    assert CHAT not in str(request.url)


async def test_zalo_no_redirect_follow() -> None:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(302, headers={"location": "https://evil.example/x"})

    client = _client(handler)
    with pytest.raises(AlertDeliveryError) as info:
        await client.notify(PAUSED)
    assert info.value.http_status == 302
    assert hosts == [ZALO_API_HOST]


@pytest.mark.parametrize(
    ("handler", "status", "exc_type"),
    [
        (lambda r: httpx.Response(500, text=f"echo {CHAT}"), 500, None),
        (lambda r: httpx.Response(200, json={"ok": False, "description": CHAT}), None, "ZaloNotOk"),
        (lambda r: httpx.Response(200, text="not json"), None, None),
    ],
)
async def test_zalo_http_errors(
    handler: Callable[[httpx.Request], httpx.Response], status: int | None, exc_type: str | None
) -> None:
    client = _client(handler)
    if status is None and exc_type is None:  # a 200 with a non-JSON body counts as delivered
        await client.notify(PAUSED)
        return
    with pytest.raises(AlertDeliveryError) as info:
        await client.notify(PAUSED)
    assert info.value.http_status == status
    assert info.value.exc_type == exc_type


@pytest.mark.parametrize("exc_class", [httpx.ReadTimeout, httpx.ConnectError])
async def test_zalo_transport_errors_become_delivery_errors(exc_class: type[Exception]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise exc_class(f"boom {request.url}")

    client = _client(handler)
    with pytest.raises(AlertDeliveryError) as info:
        await client.notify(PAUSED)
    assert info.value.http_status is None
    assert info.value.exc_type == exc_class.__qualname__


def _assert_no_secret_in_frames(err: BaseException) -> None:
    """A traceback-with-locals renderer (Sentry, rich) would print every frame's locals."""
    frames = 0
    seen_client = False
    tb = err.__traceback__
    while tb is not None:
        frames += 1
        for name, value in tb.tb_frame.f_locals.items():
            assert TOKEN not in repr(value) and CHAT not in repr(value), name
            if isinstance(value, ZaloAlertClient):  # `self`: its attributes must be masked too
                seen_client = True
                for attr in vars(value).values():
                    assert attr != TOKEN and attr != CHAT
                    assert TOKEN not in repr(attr) and CHAT not in repr(attr)
        tb = tb.tb_next
    assert frames >= 1 and seen_client  # the walk reached `notify`'s frame, which holds `self`


async def test_token_sentinel_never_leaks(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    # The httpx INFO line holds the URL: it is silenced by `_configure_logging`
    # (test_main.py::test_httpx_log_path_never_leaks). Here the error path is checked.
    caplog.set_level(logging.DEBUG, logger="app")

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"boom {request.url} {CHAT}")

    def server_error(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text=f"description: {CHAT} {TOKEN}")

    errors: list[AlertDeliveryError] = []
    for handler in (boom, server_error):
        client = _client(handler)
        with pytest.raises(AlertDeliveryError) as info:
            await client.notify(PAUSED)
        errors.append(info.value)
        await client.aclose()
    for err in errors:
        assert err.__cause__ is None
        assert err.__context__ is None
        for text in (str(err), repr(err), repr(err.args)):
            assert TOKEN not in text and CHAT not in text
        assert err.__traceback__ is not None  # the leak check must see the real exception
        _assert_no_secret_in_frames(err)
    out = capsys.readouterr()
    haystack = caplog.text + out.out + out.err
    assert "SENTINEL" not in haystack


def test_token_not_stored_on_client() -> None:
    client = _client(lambda r: httpx.Response(200, json={"ok": True}))
    assert TOKEN not in repr(client) and CHAT not in repr(client)
    for value in vars(client).values():
        if isinstance(value, SecretStr):
            assert TOKEN not in repr(value) and CHAT not in repr(value)
        else:
            assert value != TOKEN and value != CHAT
            assert TOKEN not in repr(value) and CHAT not in repr(value)


def test_client_settings() -> None:
    http = _client(lambda r: httpx.Response(200))._http
    assert http.follow_redirects is False
    assert http.trust_env is False
    assert http.timeout == httpx.Timeout(5.0, connect=3.0)


@pytest.mark.parametrize("token", ["a/b?c#d", "abc?x=1"])
async def test_url_with_query_is_refused(token: str) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    client = ZaloAlertClient(
        SecretStr(token), SecretStr(CHAT), "production", transport=httpx.MockTransport(handler)
    )
    with pytest.raises(AlertDeliveryError):
        await client.notify(PAUSED)
    assert seen == []


def test_build_alert_client_none_without_settings() -> None:
    from app.core.config import Settings

    assert build_alert_client(Settings()) is None
    assert build_alert_client(Settings(alert_zalo_bot_token=TOKEN)) is None
    assert build_alert_client(Settings(alert_zalo_chat_id=CHAT)) is None
    assert isinstance(
        build_alert_client(Settings(alert_zalo_bot_token=TOKEN, alert_zalo_chat_id=CHAT)),
        ZaloAlertClient,
    )
