"""`read_json_body`: 411 / 413 / 415 / 422 order, caps and no echo (MAIL-004a)."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated, Any, cast

import pytest
from fastapi import APIRouter, Depends, Request
from fastapi.exceptions import RequestValidationError
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, ConfigDict
from starlette.types import Message, Scope

from app.api.body import MAX_BODY_BYTES, READ_TIMEOUT_S, inline_schema, read_json_body
from app.core.errors import _validation_error_handler
from app.main import create_app
from app.registry import Registry
from tests.conftest import make_settings
from tests.test_caller import UNAUTHORIZED, settings_for

SENTINEL = "SENTINEL-do-not-leak-9f3a"
CAP = 1024


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    name: str


class Nested(BaseModel):
    item: Item
    items: list[Item]


def _deny() -> None:
    from app.core.errors import UnauthorizedError

    raise UnauthorizedError("Unauthorized")


def _app(timeout_s: float = 5.0) -> Any:
    app = create_app(make_settings())
    router = APIRouter()

    @router.post("/item")
    async def item(request: Request) -> dict[str, str]:
        body = await read_json_body(request, Item, cap=CAP, timeout_s=timeout_s)
        return {"name": body.name}

    @router.post("/denied")
    async def denied(request: Request, _: Annotated[None, Depends(_deny)]) -> None:
        await read_json_body(request, Item, cap=CAP, timeout_s=timeout_s)  # pragma: no cover

    app.include_router(router)
    return app


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=_app()), base_url="http://test")


JSON = {"Content-Type": "application/json"}


def _assert_envelope(resp: Any, status: int, code: str) -> dict[str, Any]:
    assert resp.status_code == status
    error = resp.json()["error"]
    assert set(error) == {"code", "message", "details"}
    assert error["code"] == code
    return error  # type: ignore[no-any-return]


async def _raw(
    app: Any, headers: list[tuple[bytes, bytes]], events: list[Message], path: str = "/item"
) -> tuple[int, dict[str, Any], int]:
    """Call the app with a scripted `receive`; returns (status, json body, receive calls)."""
    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": headers,
        "server": ("test", 80),
        "client": ("c", 1),
    }
    calls = 0
    queue = list(events)

    async def receive() -> Message:
        nonlocal calls
        calls += 1
        if queue:
            return queue.pop(0)
        await asyncio.sleep(3600)
        raise AssertionError  # pragma: no cover

    out: list[Message] = []

    async def send(message: Message) -> None:
        out.append(message)

    # A regression that reads the body before auth, or drops the read timeout, must fail fast
    # instead of hanging on the stalled receive below.
    await asyncio.wait_for(app(scope, receive, send), timeout=5)
    status = next(m["status"] for m in out if m["type"] == "http.response.start")
    raw = b"".join(m.get("body", b"") for m in out if m["type"] == "http.response.body")
    return status, json.loads(raw), calls


def _hdr(length: int | str | None, ctype: str | None = "application/json") -> list[Any]:
    headers = []
    if length is not None:
        headers.append((b"content-length", str(length).encode()))
    if ctype is not None:
        headers.append((b"content-type", ctype.encode()))
    return headers


def _body(chunk: bytes, more: bool = False) -> Message:
    return {"type": "http.request", "body": chunk, "more_body": more}


@pytest.mark.parametrize("ctype", ["application/json", "application/json; charset=utf-8"])
async def test_ok_reads_and_validates(ctype: str) -> None:
    async with _client() as c:
        r = await c.post("/item", content=b'{"name":"An"}', headers={"Content-Type": ctype})
    assert r.status_code == 200
    assert r.json() == {"name": "An"}


async def test_missing_length_411() -> None:
    async def gen() -> AsyncIterator[bytes]:
        yield b'{"name":"An"}'

    async with _client() as c:
        r = await c.post("/item", content=gen(), headers=JSON)
    _assert_envelope(r, 411, "length_required")


@pytest.mark.parametrize("value", ["-1", "1e3", " 12", "١٢", "", "1.0"])
async def test_non_digit_length_411(value: str) -> None:
    status, body, calls = await _raw(
        _app(), [(b"content-length", value.encode()), (b"content-type", b"application/json")], []
    )
    assert status == 411
    assert body["error"]["code"] == "length_required"
    assert calls == 0


async def test_latin1_digit_like_length_411() -> None:
    # b"\xb2" decodes (latin-1) to "²": isdigit() is True but int() refuses it.
    status, body, calls = await _raw(
        _app(), [(b"content-length", b"\xb2"), (b"content-type", b"application/json")], []
    )
    assert status == 411
    assert body["error"]["code"] == "length_required"
    assert calls == 0


async def test_leading_zeros_length_accepted() -> None:
    payload = b'{"name":"An"}'
    length = "0" * 5000 + str(len(payload))
    status, body, _ = await _raw(_app(), _hdr(length), [_body(payload)])
    assert status == 200
    assert body == {"name": "An"}


async def test_huge_digit_length_413() -> None:
    status, body, calls = await _raw(_app(), _hdr("9" * 5000), [])
    assert status == 413
    assert body == {
        "error": {"code": "payload_too_large", "message": body["error"]["message"], "details": None}
    }
    assert calls == 0


async def test_declared_over_cap_413_not_read() -> None:
    status, body, calls = await _raw(_app(), _hdr(CAP + 1), [_body(b"x" * (CAP + 1))])
    assert status == 413
    assert body["error"]["code"] == "payload_too_large"
    assert calls == 0


async def test_cap_boundary() -> None:
    pad = CAP - len('{"name":""}')
    exact = ('{"name":"' + "a" * pad + '"}').encode()
    assert len(exact) == CAP
    status, body, _ = await _raw(_app(), _hdr(CAP), [_body(exact)])
    assert status == 200
    assert body == {"name": "a" * pad}
    status, body, _ = await _raw(_app(), _hdr(CAP + 1), [_body(exact + b" ")])
    assert status == 413


async def test_streamed_over_declared_413() -> None:
    status, body, _ = await _raw(_app(), _hdr(5), [_body(b'{"na', more=True), _body(b'me":"An"}')])
    assert status == 413
    assert body["error"]["code"] == "payload_too_large"


@pytest.mark.parametrize("ctype", ["text/plain", None, "application/jsonx"])
async def test_wrong_media_type_415(ctype: str | None) -> None:
    status, body, calls = await _raw(_app(), _hdr(13, ctype), [_body(b'{"name":"An"}')])
    assert status == 415
    assert body["error"]["code"] == "unsupported_media_type"
    assert calls == 0


async def test_order_411_before_415() -> None:
    status, body, _ = await _raw(_app(), _hdr(None, "text/plain"), [])
    assert status == 411
    assert body["error"]["code"] == "length_required"


async def test_413_before_415() -> None:
    status, _, _ = await _raw(_app(), _hdr(CAP + 1, "text/plain"), [])
    assert status == 413


async def test_short_body_422_incomplete() -> None:
    status, body, _ = await _raw(_app(), _hdr(50), [_body(b'{"name":"An"}')])
    assert status == 422
    assert body["error"]["code"] == "unprocessable"
    assert body["error"]["details"] == [{"field": "body", "reason": "incomplete"}]


async def test_read_timeout_422_incomplete() -> None:
    status, body, _ = await _raw(_app(timeout_s=0.05), _hdr(50), [_body(b'{"name"', more=True)])
    assert status == 422
    assert body["error"]["details"] == [{"field": "body", "reason": "incomplete"}]


async def test_client_disconnect_422_incomplete() -> None:
    status, body, _ = await _raw(
        _app(), _hdr(50), [_body(b'{"name"', more=True), {"type": "http.disconnect"}]
    )
    assert status == 422
    assert body["error"]["details"] == [{"field": "body", "reason": "incomplete"}]


async def test_malformed_json_422_validation_error_loc_body() -> None:
    async with _client() as c:
        bad = await c.post("/item", content=b'{"name": 1}', headers=JSON)
        junk = await c.post("/item", content=b"not json", headers=JSON)
        extra = await c.post("/item", content=b'{"name":"a","x":1}', headers=JSON)
    assert extra.json()["error"]["details"] == [
        {"type": "extra_forbidden", "loc": ["body"], "msg": "Extra inputs are not permitted"}
    ]
    for r in (bad, junk, extra):
        error = _assert_envelope(r, 422, "validation_error")
        assert all(d["loc"][0] == "body" for d in error["details"])
        assert all(set(d) == {"type", "loc", "msg"} for d in error["details"])


async def test_extra_keys_deduped() -> None:
    async with _client() as c:
        r = await c.post("/item", content=b'{"name":"a","x":1,"y":2}', headers=JSON)
    assert r.json()["error"]["details"] == [
        {"type": "extra_forbidden", "loc": ["body"], "msg": "Extra inputs are not permitted"}
    ]


async def test_mixed_errors_exact_order_and_dedupe() -> None:
    async with _client() as c:
        r = await c.post("/item", content=b'{"name":1,"x":1,"y":2,"z":3}', headers=JSON)
    assert r.json()["error"]["details"] == [
        {"type": "string_type", "loc": ["body", "name"], "msg": "Input should be a valid string"},
        {"type": "extra_forbidden", "loc": ["body"], "msg": "Extra inputs are not permitted"},
    ]


async def test_handler_dedupes_on_full_key_not_loc() -> None:
    """Distinct errors that share a `loc` stay distinct; only exact repeats collapse."""
    exc = RequestValidationError(
        [
            {"type": "extra_forbidden", "loc": ("body", "x"), "msg": "Extra", "input": 1},
            {"type": "value_error", "loc": ("body",), "msg": "Bad", "input": 2},
            {"type": "extra_forbidden", "loc": ("body", "y"), "msg": "Extra", "input": 3},
        ]
    )
    resp = await _validation_error_handler(cast(Request, None), exc)
    assert json.loads(bytes(resp.body))["error"]["details"] == [
        {"type": "extra_forbidden", "loc": ["body"], "msg": "Extra"},
        {"type": "value_error", "loc": ["body"], "msg": "Bad"},
    ]


async def test_errors_echo_nothing(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    payload = json.dumps({"name": 1, "extra": SENTINEL}).encode()

    async def chunked() -> AsyncIterator[bytes]:
        yield payload

    async with _client() as c:
        no_length = await c.post("/item", content=chunked(), headers={"Content-Type": SENTINEL})
        wrong_type = await c.post("/item", content=payload, headers={"Content-Type": SENTINEL})
        bad_body = await c.post("/item", content=payload, headers=JSON)
        too_big = await c.post("/item", content=b"x" * (CAP + 1) + SENTINEL.encode(), headers=JSON)
    assert [r.status_code for r in (no_length, wrong_type, bad_body, too_big)] == [
        411,
        415,
        422,
        413,
    ]
    for r in (no_length, wrong_type, bad_body, too_big):
        assert SENTINEL not in r.text
    status, body, _ = await _raw(_app(), _hdr(SENTINEL), [])
    assert status == 411
    assert SENTINEL not in json.dumps(body)
    status, body, _ = await _raw(_app(), _hdr(50), [_body(SENTINEL.encode())])
    assert status == 422
    assert SENTINEL not in json.dumps(body)
    assert SENTINEL not in caplog.text


async def test_auth_dependency_before_body() -> None:
    status, _, calls = await _raw(_app(), _hdr(CAP + 1, "text/plain"), [], path="/denied")
    assert status == 401
    assert calls == 0


def test_module_constants() -> None:
    assert MAX_BODY_BYTES == 64 * 1024
    assert READ_TIMEOUT_S == 10.0


def test_inline_schema_has_no_defs() -> None:
    assert "$defs" in Nested.model_json_schema()
    schema = inline_schema(Nested)
    assert "$defs" not in schema
    assert "$ref" not in json.dumps(schema)
    assert schema["properties"]["item"]["properties"]["name"]["type"] == "string"
    assert schema["properties"]["items"]["items"]["properties"]["name"]["type"] == "string"


@pytest.mark.parametrize(
    ("env", "headers", "expected"),
    [
        ("test", [], 401),
        ("test", [(b"x-mail-app", b"nobody")], 401),
        ("staging", [(b"x-mail-app", b"simap")], 401),
        # Production does not mount /v1/preview (D4): 404, and the body is still not read.
        ("production", [(b"x-mail-app", b"simap")], 404),
    ],
)
@pytest.mark.parametrize("framing", ["oversized", "chunked"])
async def test_unauthenticated_body_never_read(
    example_registry: Registry,
    env: str,
    headers: list[tuple[bytes, bytes]],
    expected: int,
    framing: str,
) -> None:
    app = create_app(settings_for(env), registry=example_registry)
    length = [(b"content-length", str(1024 * 1024).encode())] if framing == "oversized" else []
    status, body, calls = await _raw(
        app,
        [*length, (b"content-type", b"application/json"), *headers],
        [_body(b"x" * 1024, more=True)],
        path="/v1/preview",
    )
    assert status == expected
    assert calls == 0
    if expected == 401:
        assert body == UNAUTHORIZED
