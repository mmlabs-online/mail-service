"""POST /v1/messages: queueing, idempotency, errors, limits and leaks (MAIL-004)."""

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient, Response

import app.modules.messages.router as messages_router
from app.api.body import MAX_BODY_BYTES
from app.delivery.dispatcher import Dispatcher, _Pause
from app.delivery.mail import OutboundMail
from app.registry import Registry, build_registry
from tests.conftest import ORIGINS, make_settings, running_app
from tests.test_body import _body, _hdr, _raw
from tests.test_caller import UNAUTHORIZED, settings_for
from tests.test_compose import GOOD

SIMAP = {"X-Mail-App": "simap"}
CALECHIP = {"X-Mail-App": "calechip"}
TO_LOCAL = "SentinelTo9"
TO = f"{TO_LOCAL}@example.com"
DATA_SENTINEL = "SentinelData5"
KEY_SENTINEL = "SentinelKey8"
RETRY_AFTER = "30"


class Recorder:
    """A transport that records (recipient, subject) and never touches the network (R5)."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def send(self, mail: OutboundMail) -> None:
        self.calls.append((mail.to, str(mail.message["Subject"])))


@pytest.fixture(autouse=True)
def _no_pacing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.delivery.dispatcher.PACING_SECONDS", 0.0)


def _payload(
    type_name: str = "SIMAP_EXAMPLE_NOTICE", to: str = TO, **data: object
) -> dict[str, Any]:
    return {"type": type_name, "to": to, "data": {**GOOD, **data}}


def _headers(key: str | None, app_key: dict[str, str] = SIMAP) -> dict[str, str]:
    return {**app_key, **({} if key is None else {"Idempotency-Key": key})}


async def _post(
    c: AsyncClient,
    payload: Any,
    key: str | None = "k-1",
    app_key: dict[str, str] = SIMAP,
) -> Response:
    return await c.post("/v1/messages", json=payload, headers=_headers(key, app_key))


async def _until(predicate: Callable[[], bool]) -> None:
    async def poll() -> None:
        while not predicate():  # noqa: ASYNC110  # polling a plain list in a test
            await asyncio.sleep(0.01)

    await asyncio.wait_for(poll(), timeout=5)


@pytest.fixture
async def env(example_registry: Registry) -> AsyncIterator[tuple[Any, AsyncClient, Recorder]]:
    transport = Recorder()
    settings = make_settings(mail_app_origins=ORIGINS)
    async with (
        running_app(settings, transport=transport, registry=example_registry) as app,
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c,
    ):
        yield app, c, transport


def _new_dispatcher(app: Any, **kwargs: Any) -> Dispatcher:
    return Dispatcher(
        Recorder(), status=app.state.status_store, msgid_domain="example.test", **kwargs
    )


async def test_post_202_reaches_transport_once(env: Any) -> None:
    _, c, transport = env
    r = await _post(c, _payload())
    assert r.status_code == 202
    body = r.json()
    assert set(body) == {"id", "status"}
    assert body["status"] == "queued"
    assert body["id"].startswith("msg_")
    assert r.headers["Cache-Control"] == "no-store"
    await _until(lambda: len(transport.calls) == 1)
    await asyncio.sleep(0.05)
    assert len(transport.calls) == 1
    to, subject = transport.calls[0]
    assert to == TO
    assert "Thông báo" in subject


async def test_replay_200_same_id_no_second_submit(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, c, transport = env
    submits: list[str] = []
    real = Dispatcher.submit

    def spy(self: Dispatcher, mail: OutboundMail) -> Any:
        submits.append(mail.id)
        return real(self, mail)

    monkeypatch.setattr(Dispatcher, "submit", spy)
    first = await _post(c, _payload())
    second = await _post(c, _payload())
    assert (first.status_code, second.status_code) == (202, 200)
    assert second.json() == first.json()
    assert second.headers["Cache-Control"] == "no-store"
    assert "Location" not in second.headers
    assert "Idempotent-Replayed" not in second.headers
    assert len(submits) == 1
    await _until(lambda: len(transport.calls) == 1)
    await asyncio.sleep(0.05)
    assert len(transport.calls) == 1


async def test_replay_ignores_key_order_and_whitespace(env: Any) -> None:
    _, c, _ = env
    h = {**_headers("k-order"), "Content-Type": "application/json"}
    first = await c.post("/v1/messages", content=json.dumps(_payload()).encode(), headers=h)
    assert first.status_code == 202
    reordered = json.dumps(dict(reversed(list(_payload().items()))), indent=3).encode()
    second = await c.post("/v1/messages", content=reordered, headers=h)
    assert second.status_code == 200
    assert second.json() == first.json()


@pytest.mark.parametrize("field", ["to", "data", "type", "locale"])
async def test_conflict_409(env: Any, field: str) -> None:
    _, c, _ = env
    original = _payload()
    original["locale"] = "en"
    first = await _post(c, original)
    assert first.status_code == 202
    changed = json.loads(json.dumps(original))
    changed[field] = {
        "to": "other@example.com",
        "data": {**GOOD, "note": "different"},
        "type": "SIMAP_OTHER_TYPE",  # the lookup runs before compose, so it need not exist
        "locale": "vi",
    }[field]
    r = await _post(c, changed)
    assert r.status_code == 409
    assert r.headers["cache-control"] == "no-store"
    assert r.json() == {
        "error": {
            "code": "idempotency_conflict",
            "message": "Idempotency-Key reused with a different body",
            "details": {"id": first.json()["id"]},
        }
    }
    owned = await c.get(f"/v1/messages/{first.json()['id']}", headers=SIMAP)
    assert (owned.status_code, owned.json()["id"]) == (200, first.json()["id"])
    replay = await _post(c, original)  # the original body still replays, with the same id
    assert (replay.status_code, replay.json()["id"]) == (200, first.json()["id"])


async def test_missing_key_422(env: Any) -> None:
    _, c, transport = env
    r = await _post(c, _payload(), key=None)
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["loc"] == ["header", "Idempotency-Key"]
    assert transport.calls == []


@pytest.mark.parametrize(
    "value",
    [b"", b"k" * 129, b"two words", b"tab\there", b"caf\xc3\xa9"],
    ids=["empty", "129", "space", "tab", "non_ascii"],
)
async def test_bad_key_422(env: Any, value: bytes) -> None:
    _, c, _ = env
    r = await c.post(
        "/v1/messages",
        json=_payload(),
        headers=[(b"x-mail-app", b"simap"), (b"idempotency-key", value)],
    )
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["code"] == "validation_error"
    assert error["details"][0]["loc"] == ["header", "Idempotency-Key"]
    assert value.decode("latin-1") not in r.text or value == b""


@pytest.mark.parametrize("length", [1, 128])
async def test_key_length_boundaries_accepted(env: Any, length: int) -> None:
    _, c, _ = env
    assert (await _post(c, _payload(), key="k" * length)).status_code == 202


async def test_to_list_422(env: Any) -> None:
    _, c, transport = env
    r = await _post(c, {**_payload(), "to": [TO]})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    assert transport.calls == []


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: {**p, "cc": f"{TO_LOCAL}2@example.com"},
        lambda p: {**p, "bcc": [f"{TO_LOCAL}2@example.com"]},
        lambda p: {**p, "reply_to": f"{TO_LOCAL}2@example.com"},
        lambda p: {**p, "to": {"addr": f"{TO_LOCAL}@example.com"}},
        lambda p: {**p, "to": 12345},
        lambda p: {**p, "to": f"{TO_LOCAL}@bücher.ch"},
        lambda p: {**p, "to": f"{TO_LOCAL}@example.com,{TO_LOCAL}2@example.com"},
        lambda p: {**p, "to": f"Bob <{TO_LOCAL}@example.com>"},
        lambda p: {**p, "to": f"{TO_LOCAL}@example.com\r\nBcc: x@example.com"},
    ],
    ids=["cc", "bcc", "reply_to", "object", "int", "non_ascii", "two_addrs", "display", "crlf"],
)
async def test_to_variants_422_no_echo(
    env: Any, mutate: Callable[[dict[str, Any]], dict[str, Any]], caplog: pytest.LogCaptureFixture
) -> None:
    _, c, transport = env
    caplog.set_level(logging.DEBUG)
    r = await _post(c, mutate(_payload()), key=f"k-{KEY_SENTINEL}")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    for secret in (TO_LOCAL, KEY_SENTINEL):
        assert secret not in r.text
        assert secret not in caplog.text
    assert transport.calls == []


async def test_foreign_type_403(env: Any) -> None:
    _, c, transport = env
    r = await _post(c, _payload("CALECHIP_EXAMPLE_NOTICE"))
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "type_not_allowed"
    assert transport.calls == []


async def test_unknown_type_422(env: Any) -> None:
    _, c, _ = env
    r = await _post(c, _payload("SIMAP_NOPE"))
    assert (r.status_code, r.json()["error"]["code"]) == (422, "unknown_type")


async def test_invalid_data_422(env: Any) -> None:
    _, c, _ = env
    r = await _post(c, _payload(recipient_name="x" * 101 + DATA_SENTINEL))
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["code"] == "invalid_data"
    assert error["details"] == [{"field": "data.recipient_name", "reason": "string_too_long"}]
    assert DATA_SENTINEL not in r.text


async def test_link_not_allowed_422(env: Any) -> None:
    _, c, _ = env
    r = await _post(c, _payload(link="https://evil.example/" + DATA_SENTINEL))
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "link_not_allowed"
    assert DATA_SENTINEL not in r.text
    assert "evil.example" not in r.text


async def test_nan_in_data_422(env: Any) -> None:
    _, c, _ = env
    r = await c.post(
        "/v1/messages",
        content=b'{"type":"SIMAP_EXAMPLE_NOTICE","to":"' + TO.encode() + b'","data":{"x":NaN}}',
        headers={**_headers("k-nan"), "Content-Type": "application/json"},
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_data"


async def _full(app: Any, c: AsyncClient) -> None:
    app.state.dispatcher = _new_dispatcher(app, max_size=1)  # never started: the queue only fills
    assert (await _post(c, _payload(), key="k-filler")).status_code == 202


async def _closed(app: Any, c: AsyncClient) -> None:
    closed = _new_dispatcher(app)
    await closed.aclose(0)
    app.state.dispatcher = closed


async def _recover(app: Any) -> Dispatcher:
    fresh = _new_dispatcher(app)
    fresh.start()
    app.state.dispatcher = fresh
    return fresh


@pytest.mark.parametrize("case", ["422_data", "403", "queue_full", "closed"])
async def test_failed_request_does_not_consume_key(env: Any, case: str) -> None:
    app, c, _ = env
    good = _payload()
    bad: dict[str, Any]
    if case == "422_data":
        bad = _payload(recipient_name="x" * 101)
    elif case == "403":
        bad = _payload("CALECHIP_EXAMPLE_NOTICE")
    else:
        bad = good
        await (_full if case == "queue_full" else _closed)(app, c)
    first = await _post(c, bad, key="k-retry")
    assert first.status_code in {403, 422, 503}
    fresh = await _recover(app) if case in {"queue_full", "closed"} else None
    try:
        second = await _post(c, good, key="k-retry")
        assert second.status_code == 202
        if case == "422_data":  # a different body under the same key is not a conflict either
            assert (await _post(c, good, key="k-retry")).status_code == 200
    finally:
        if fresh is not None:
            await fresh.aclose(0)


async def test_same_key_two_apps_independent(env: Any) -> None:
    _, c, transport = env
    a = await _post(c, _payload("SIMAP_EXAMPLE_NOTICE"), key="shared", app_key=SIMAP)
    other = _payload("CALECHIP_EXAMPLE_NOTICE", link="https://calechip.example.test/x")
    b = await _post(c, other, key="shared", app_key=CALECHIP)
    assert (a.status_code, b.status_code) == (202, 202)
    assert a.json()["id"] != b.json()["id"]
    await _until(lambda: len(transport.calls) == 2)


async def test_conflict_409_id_scoped_to_app(env: Any) -> None:
    _, c, _ = env
    simap_payload = _payload("SIMAP_EXAMPLE_NOTICE")
    calechip_payload = _payload("CALECHIP_EXAMPLE_NOTICE", link="https://calechip.example.test/x")
    a = await _post(c, simap_payload, key="shared", app_key=SIMAP)
    b = await _post(c, calechip_payload, key="shared", app_key=CALECHIP)
    assert (a.status_code, b.status_code) == (202, 202)
    id_a, id_b = a.json()["id"], b.json()["id"]
    assert id_a != id_b
    calechip_texts = [b.text]
    changed = {**calechip_payload, "to": "other@example.com"}
    conflict_b = await _post(c, changed, key="shared", app_key=CALECHIP)
    calechip_texts.append(conflict_b.text)
    assert conflict_b.status_code == 409
    assert conflict_b.json()["error"]["details"] == {"id": id_b}
    conflict_a = await _post(
        c, {**simap_payload, "to": "other@example.com"}, key="shared", app_key=SIMAP
    )
    assert conflict_a.status_code == 409
    assert conflict_a.json()["error"]["details"] == {"id": id_a}
    foreign = await c.get(f"/v1/messages/{id_a}", headers=CALECHIP)
    calechip_texts.append(foreign.text)
    assert foreign.status_code == 404
    assert foreign.json()["error"]["code"] == "not_found"
    assert id_a not in "".join(calechip_texts)


async def test_queue_full_503_retry_after(env: Any) -> None:
    app, c, _ = env
    await _full(app, c)
    r = await _post(c, _payload(), key="k-2")
    assert r.status_code == 503
    assert r.headers["Retry-After"] == RETRY_AFTER
    assert r.json() == {
        "error": {"code": "queue_full", "message": "Mail queue is full", "details": None}
    }


async def test_dispatcher_closed_503(env: Any) -> None:
    app, c, _ = env
    await app.state.dispatcher.aclose(0)
    r = await asyncio.wait_for(_post(c, _payload()), timeout=5)
    assert r.status_code == 503
    assert r.headers["Retry-After"] == RETRY_AFTER
    assert r.json()["error"] == {
        "code": "service_unavailable",
        "message": "Service Unavailable",
        "details": None,
    }


def _pause(app: Any, reason: str = "quota", left: float = 3600.0) -> None:
    app.state.dispatcher._pause = _Pause(
        reason, time.monotonic() + left, datetime.now(UTC) + timedelta(seconds=left)
    )


def _unpause(app: Any) -> None:
    app.state.dispatcher._pause = None


async def test_sending_paused_503(env: Any) -> None:
    app, c, transport = env
    _pause(app, "quota", 120.5)
    r = await _post(c, _payload())
    assert r.status_code == 503
    assert r.json() == {
        "error": {
            "code": "sending_paused",
            "message": "Sending is paused",
            "details": {"reason": "quota"},
        }
    }
    assert r.headers["Retry-After"] in {"120", "121"}
    _pause(app, "auth", 3600)
    r = await _post(c, _payload(), key="k-auth")
    assert r.json()["error"]["details"] == {"reason": "auth"}
    assert 1 <= int(r.headers["Retry-After"]) <= 3600
    assert transport.calls == []


async def test_replay_200_while_paused(env: Any) -> None:
    app, c, _ = env
    first = await _post(c, _payload())
    assert first.status_code == 202
    _pause(app)
    replay = await _post(c, _payload())
    assert (replay.status_code, replay.json()) == (200, first.json())


async def test_conflict_409_while_paused(env: Any) -> None:
    app, c, _ = env
    first = await _post(c, _payload())
    assert first.status_code == 202
    _pause(app)
    r = await _post(c, _payload(recipient_name="other"))
    assert (r.status_code, r.json()["error"]["code"]) == (409, "idempotency_conflict")
    assert r.json()["error"]["details"] == {"id": first.json()["id"]}


async def test_invalid_data_422_while_paused(env: Any) -> None:
    app, c, _ = env
    _pause(app)
    r = await _post(c, _payload(recipient_name="x" * 101))
    assert (r.status_code, r.json()["error"]["code"]) == (422, "invalid_data")


async def test_too_large_422_while_paused(env: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    app, c, _ = env
    monkeypatch.setattr("app.delivery.dispatcher.MAX_MESSAGE_BYTES", 100)
    _pause(app)
    r = await _post(c, _payload())
    assert r.status_code == 422
    assert r.json()["error"]["details"] == [{"field": "data", "reason": "message_too_large"}]


async def test_paused_503_does_not_consume_key(env: Any) -> None:
    app, c, transport = env
    _pause(app)
    assert (await _post(c, _payload(), key="k-pause")).status_code == 503
    assert app.state.idempotency.get("simap", "k-pause", "x") is None  # nothing was stored
    _unpause(app)
    assert (await _post(c, _payload(), key="k-pause")).status_code == 202
    await _until(lambda: len(transport.calls) == 1)


async def test_openapi_lists_sending_paused(env: Any) -> None:
    _, c, _ = env
    spec = (await c.get("/openapi.json")).json()
    code = spec["components"]["schemas"]["ErrorBody"]["properties"]["code"]
    assert "sending_paused" in code["description"]


async def test_message_too_large_422(env: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    _, c, transport = env
    monkeypatch.setattr("app.delivery.dispatcher.MAX_MESSAGE_BYTES", 100)
    r = await _post(c, _payload())
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["code"] == "invalid_data"
    assert error["details"] == [{"field": "data", "reason": "message_too_large"}]
    assert transport.calls == []


@pytest.mark.parametrize("case", ["411", "413", "415"])
async def test_post_body_limits(env: Any, case: str) -> None:
    _, c, transport = env
    h = _headers("k-limits")
    if case == "411":

        async def chunks() -> AsyncIterator[bytes]:
            yield json.dumps(_payload()).encode()

        r = await c.post(
            "/v1/messages", content=chunks(), headers={**h, "Content-Type": "application/json"}
        )
        assert (r.status_code, r.json()["error"]["code"]) == (411, "length_required")
    elif case == "413":
        r = await c.post(
            "/v1/messages",
            content=b"x" * (MAX_BODY_BYTES + 1),
            headers={**h, "Content-Type": "application/json"},
        )
        assert (r.status_code, r.json()["error"]["code"]) == (413, "payload_too_large")
    else:
        r = await c.post(
            "/v1/messages",
            content=json.dumps(_payload()).encode(),
            headers={**h, "Content-Type": "text/plain"},
        )
        assert (r.status_code, r.json()["error"]["code"]) == (415, "unsupported_media_type")
    assert transport.calls == []


async def test_post_body_incomplete_422(env: Any) -> None:
    app, _, _ = env
    status, body, _ = await _raw(
        app,
        [*_hdr(500), (b"x-mail-app", b"simap"), (b"idempotency-key", b"k-inc")],
        [_body(b'{"type"', more=True), {"type": "http.disconnect"}],
        path="/v1/messages",
    )
    assert status == 422
    assert body["error"]["details"] == [{"field": "body", "reason": "incomplete"}]


async def test_401_before_header_and_body(env: Any) -> None:
    app, _, transport = env
    status, body, calls = await _raw(
        app,
        [(b"content-length", b"1048576"), (b"content-type", b"text/plain")],
        [_body(b"x", more=True)],
        path="/v1/messages",
    )
    assert status == 401
    assert body == UNAUTHORIZED
    assert calls == 0
    assert transport.calls == []


async def test_422_header_before_body_read(env: Any) -> None:
    app, _, _ = env
    status, body, calls = await _raw(
        app,
        [(b"x-mail-app", b"simap"), (b"transfer-encoding", b"chunked")],
        [_body(b"x", more=True)],
        path="/v1/messages",
    )
    assert status == 422  # the missing key, not 411 and not a body read
    assert body["error"]["details"][0]["loc"] == ["header", "Idempotency-Key"]
    assert calls == 0


async def test_concurrent_same_key_one_send(env: Any) -> None:
    _, c, transport = env
    results = await asyncio.gather(*[_post(c, _payload(), key="k-race") for _ in range(2)])
    assert sorted(r.status_code for r in results) == [200, 202]
    assert results[0].json() == results[1].json()
    await _until(lambda: len(transport.calls) >= 1)
    await asyncio.sleep(0.05)
    assert len(transport.calls) == 1


async def test_replay_before_compose(env: Any, test_renderer: Any) -> None:
    from app.registry import build_registry

    app, c, _ = env
    assert (await _post(c, _payload())).status_code == 202
    app.state.registry = build_registry([], test_renderer)
    again = await _post(c, _payload())
    assert again.status_code == 200
    assert (await _post(c, _payload(), key="other")).status_code == 422  # unknown now


async def test_log_injection_type_422(env: Any, caplog: pytest.LogCaptureFixture) -> None:
    _, c, transport = env
    caplog.set_level(logging.DEBUG)
    r = await _post(c, _payload("SIMAP_X\nmail_sent id=msg_forged"))
    assert (r.status_code, r.json()["error"]["code"]) == (422, "unknown_type")
    assert "forged" not in r.text
    assert "forged" not in caplog.text
    assert transport.calls == []


async def test_outbound_mail_type_and_app_from_registry(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, c, _ = env
    seen: list[tuple[str, str]] = []
    real = Dispatcher.submit

    def spy(self: Dispatcher, mail: OutboundMail) -> Any:
        seen.append((mail.type, mail.app))
        return real(self, mail)

    monkeypatch.setattr(Dispatcher, "submit", spy)
    assert (await _post(c, _payload())).status_code == 202
    assert seen == [("SIMAP_EXAMPLE_NOTICE", "simap")]


@pytest.mark.parametrize("env_name", ["staging", "production"])
async def test_d4_staging_production_401(example_registry: Registry, env_name: str) -> None:
    transport = Recorder()
    async with running_app(
        settings_for(env_name), transport=transport, registry=example_registry
    ) as app:
        status, body, calls = await _raw(
            app,
            [
                (b"content-length", b"1048576"),
                (b"content-type", b"application/json"),
                (b"x-mail-app", b"simap"),
                (b"idempotency-key", b"k-d4"),
            ],
            [_body(b"x", more=True)],
            path="/v1/messages",
        )
        assert status == 401
        assert body == UNAUTHORIZED
        assert calls == 0
        assert len(app.state.idempotency) == 0
    assert transport.calls == []


async def test_leak_sentinels_everywhere(
    env: Any, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    app, c, _ = env
    caplog.set_level(logging.DEBUG)
    key = f"k-{KEY_SENTINEL}"
    responses: list[Response] = []

    async def post(payload: Any, suffix: str, **kw: Any) -> Response:
        r = await _post(c, payload, key=f"{key}-{suffix}", **kw)
        responses.append(r)
        return r

    good = _payload(note=DATA_SENTINEL)
    assert (await post(good, "a")).status_code == 202
    assert (await post(good, "a")).status_code == 200
    assert (await post(_payload(note="other" + DATA_SENTINEL), "a")).status_code == 409
    assert (await post(_payload(recipient_name="x" * 101 + DATA_SENTINEL), "b")).status_code == 422
    assert (
        await post(_payload("CALECHIP_EXAMPLE_NOTICE", note=DATA_SENTINEL), "c")
    ).status_code == 403
    assert (await post({**good, "to": [TO]}, "d")).status_code == 422
    real = app.state.dispatcher
    await _full(app, c)
    assert (await post(good, "e")).status_code == 503
    await _closed(app, c)
    assert (await post(good, "f")).status_code == 503
    app.state.dispatcher = real

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError(TO_LOCAL + DATA_SENTINEL + KEY_SENTINEL)

    monkeypatch.setattr(messages_router, "build_email", boom)
    assert (await post(good, "g")).status_code == 500

    assert "mail_queued" in caplog.text  # capture works, and the dispatcher lines are the only ones
    for r in responses:
        dump = r.text + str(dict(r.headers))
        for secret in (TO_LOCAL, DATA_SENTINEL, KEY_SENTINEL):
            assert secret not in dump
    for secret in (TO_LOCAL, DATA_SENTINEL, KEY_SENTINEL):
        assert secret not in caplog.text
    assert not any(r.name.startswith("app.modules.messages") for r in caplog.records), (
        "the router adds no log line"
    )


async def test_messages_openapi(env: Any) -> None:
    _, c, _ = env
    spec = (await c.get("/openapi.json")).json()
    post = spec["paths"]["/v1/messages"]["post"]
    assert set(post["responses"]) == {
        "200", "202", "401", "403", "409", "411", "413", "415", "422", "503"
    }  # fmt: skip
    keys = [p for p in post["parameters"] if p["name"] == "Idempotency-Key"]
    assert len(keys) == 1
    assert keys[0]["in"] == "header"
    assert keys[0]["required"] is True
    assert "x-mail-app" not in json.dumps(spec).lower()


async def test_guest_token_counts_in_fingerprint() -> None:
    """Q46: the guest token is `exclude=True` in its model, yet a new token is a new body."""
    from tests.test_calechip_invitations import GUEST_DATA, GUEST_TYPE

    registry = build_registry()
    settings = make_settings(mail_app_origins=ORIGINS)
    async with (
        running_app(settings, transport=Recorder(), registry=registry) as app,
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c,
    ):
        first = await _post(c, _guest(GUEST_TYPE, GUEST_DATA), key="g-1", app_key=CALECHIP)
        assert first.status_code == 202
        other = {**GUEST_DATA, "guest_token": "0123abcd" * 8}
        conflict = await _post(c, _guest(GUEST_TYPE, other), key="g-1", app_key=CALECHIP)
        assert conflict.status_code == 409
        assert "0123abcd" not in conflict.text
        assert conflict.json()["error"]["details"] == {"id": first.json()["id"]}
        replay = await _post(c, _guest(GUEST_TYPE, GUEST_DATA), key="g-1", app_key=CALECHIP)
        assert replay.status_code == 200
        assert replay.json() == first.json()


def _guest(type_name: str, data: dict[str, Any]) -> dict[str, Any]:
    return {"type": type_name, "to": TO, "data": data}
