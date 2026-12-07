import asyncio
import logging

import pytest
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel
from starlette.types import Message, Receive, Scope, Send

from app.core.errors import (
    AppError,
    LengthRequiredError,
    PayloadTooLargeError,
    ServiceUnavailableError,
    UnhandledErrorMiddleware,
    UnsupportedMediaTypeError,
    safe_loc,
)
from app.main import create_app
from tests.conftest import PRODUCTION_ENV, make_settings

SENTINEL = "SENTINEL-do-not-leak-9f3a"


class Echo(BaseModel):
    count: int


def _test_app(**overrides: object) -> AsyncClient:
    app = create_app(make_settings(**overrides))
    router = APIRouter()

    @router.post("/echo")
    async def echo(body: Echo) -> Echo:  # pragma: no cover
        return body

    @router.get("/app-error")
    async def app_error() -> None:
        raise ServiceUnavailableError("x", headers={"Retry-After": "60"})

    @router.get("/boom")
    async def boom() -> None:
        raise RuntimeError(SENTINEL)

    app.include_router(router)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_unknown_route_envelope(client: AsyncClient) -> None:
    for path in ("/nope", "/v1/nope"):
        resp = await client.get(path)
        assert resp.status_code == 404
        assert resp.json() == {
            "error": {"code": "not_found", "message": "Not Found", "details": None}
        }


async def test_method_not_allowed_envelope(client: AsyncClient) -> None:
    resp = await client.post("/health/live")
    assert resp.status_code == 405
    assert resp.json()["error"]["code"] == "method_not_allowed"
    assert set(resp.json()["error"]) == {"code", "message", "details"}


async def test_validation_error_hides_input() -> None:
    async with _test_app() as c:
        resp = await c.post("/echo", json={"count": SENTINEL})
    assert resp.status_code == 422
    error = resp.json()["error"]
    assert error["code"] == "validation_error"
    assert all(set(d) == {"type", "loc", "msg"} for d in error["details"])
    assert SENTINEL not in resp.text


async def test_app_error_envelope() -> None:
    async with _test_app() as c:
        resp = await c.get("/app-error")
    assert resp.status_code == 503
    assert resp.headers["retry-after"] == "60"
    assert resp.json()["error"]["code"] == "service_unavailable"


@pytest.mark.parametrize(
    ("error", "status_code", "code"),
    [
        (LengthRequiredError, 411, "length_required"),
        (PayloadTooLargeError, 413, "payload_too_large"),
        (UnsupportedMediaTypeError, 415, "unsupported_media_type"),
    ],
)
async def test_body_limit_errors_envelope(
    error: type[AppError], status_code: int, code: str
) -> None:
    app = create_app(make_settings())
    router = APIRouter()

    @router.get("/limit")
    async def limit() -> None:
        raise error("Fixed text")

    app.include_router(router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.get("/limit")
    assert resp.status_code == status_code
    assert resp.json() == {"error": {"code": code, "message": "Fixed text", "details": None}}


async def test_unhandled_exception_envelope_no_leak() -> None:
    async with _test_app() as c:
        resp = await c.get("/boom")
    assert resp.status_code == 500
    assert resp.json() == {
        "error": {"code": "internal_error", "message": "Internal Server Error", "details": None}
    }
    assert SENTINEL not in resp.text
    assert "Traceback" not in resp.text
    assert ".py" not in resp.text
    assert "x-request-id" in resp.headers


async def test_unhandled_exception_log_no_message(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.ERROR, logger="app.core.errors"):
        async with _test_app() as c:
            await c.get("/boom")
    lines = [r.getMessage() for r in caplog.records if "unhandled_exception" in r.getMessage()]
    assert len(lines) == 1
    assert "exc_type=RuntimeError" in lines[0]
    assert SENTINEL not in lines[0]


def _scope(kind: str = "http") -> Scope:
    return {"type": kind, "method": "GET", "path": "/x", "state": {"request_id": "rid"}}


async def _noop_receive() -> Message:
    return {"type": "http.disconnect"}


async def test_cancelled_error_propagates() -> None:
    sent: list[Message] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        raise asyncio.CancelledError

    async def send(message: Message) -> None:
        sent.append(message)

    with pytest.raises(asyncio.CancelledError):
        await UnhandledErrorMiddleware(inner)(_scope(), _noop_receive, send)
    assert sent == []


async def test_started_response_reraises() -> None:
    sent: list[Message] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("late")

    async def send(message: Message) -> None:
        sent.append(message)

    with pytest.raises(RuntimeError):
        await UnhandledErrorMiddleware(inner)(_scope(), _noop_receive, send)
    assert [m["status"] for m in sent if m["type"] == "http.response.start"] == [200]


async def test_non_http_scope_passes_through() -> None:
    seen: list[str] = []

    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        seen.append(scope["type"])
        raise RuntimeError("lifespan")

    async def send(message: Message) -> None:
        raise AssertionError

    with pytest.raises(RuntimeError):
        await UnhandledErrorMiddleware(inner)(_scope("lifespan"), _noop_receive, send)
    assert seen == ["lifespan"]


async def test_docs_404_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in PRODUCTION_ENV.items():
        monkeypatch.setenv(key, value)
    async with _test_app() as c:
        for path in ("/docs", "/openapi.json"):
            resp = await c.get(path)
            assert resp.status_code == 404
            assert resp.json()["error"]["code"] == "not_found"
    async with _test_app(api_docs_enabled=True) as c:
        assert (await c.get("/docs")).status_code == 200
        assert (await c.get("/openapi.json")).status_code == 200


def test_safe_loc_extra_forbidden_drops_key() -> None:
    assert safe_loc("extra_forbidden", ("body", "k")) == ("body",)
    assert safe_loc("extra_forbidden", ("event", "k")) == ("event",)
    assert safe_loc("extra_forbidden", ("k",)) == ()


def test_safe_loc_other_types_unchanged() -> None:
    assert safe_loc("value_error", ("body", "to")) == ("body", "to")
    assert safe_loc("missing", ("header", "Idempotency-Key")) == ("header", "Idempotency-Key")
    assert safe_loc("missing", ("device", "name")) == ("device", "name")


def test_safe_loc_empty_and_int_segments() -> None:
    assert safe_loc("extra_forbidden", ()) == ()
    assert safe_loc("extra_forbidden", ("items", 0, "k")) == ("items", 0)
