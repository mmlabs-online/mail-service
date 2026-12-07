"""GET /v1/status (spec §6.2) and the sending state it reports."""

import asyncio
from datetime import UTC, datetime
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.delivery.dispatcher import _Pause
from app.main import create_app
from app.registry import Registry
from tests.conftest import ORIGINS, make_settings
from tests.test_delivery_dispatcher import FakeTransport, _fail
from tests.test_delivery_pause import GatedTiming
from tests.test_messages_api import SIMAP, _payload, _post


@pytest.fixture
async def app_client() -> Any:
    app = create_app(make_settings(mail_app_origins=ORIGINS), transport=FakeTransport())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield app, c


async def test_status_ok_exact_body(app_client: Any) -> None:
    _, c = app_client
    r = await c.get("/v1/status", headers=SIMAP)
    assert (r.status_code, r.json()) == (200, {"sending": "ok"})


async def test_status_no_store(app_client: Any) -> None:
    _, c = app_client
    assert (await c.get("/v1/status", headers=SIMAP)).headers["Cache-Control"] == "no-store"


async def test_status_401_without_caller(app_client: Any) -> None:
    _, c = app_client
    r = await c.get("/v1/status")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


async def test_status_paused_body(app_client: Any) -> None:
    app, c = app_client
    until = datetime(2026, 12, 8, 3, 4, 5, 678901, tzinfo=UTC)
    app.state.dispatcher._pause = _Pause("auth", app.state.dispatcher._clock() + 60, until)
    r = await c.get("/v1/status", headers=SIMAP)
    assert r.status_code == 200
    assert r.json() == {
        "sending": "paused",
        "reason": "auth",
        "paused_until": "2026-12-08T03:04:05Z",
    }


async def test_status_503_when_stopped(app_client: Any) -> None:
    app, c = app_client
    await app.state.dispatcher.aclose(0)
    r = await c.get("/v1/status", headers=SIMAP)
    assert r.status_code == 503
    assert r.headers["Retry-After"] == "30"
    assert r.json()["error"]["code"] == "service_unavailable"


async def test_status_paused_then_ok_after_probe(
    monkeypatch: pytest.MonkeyPatch, example_registry: Registry
) -> None:
    monkeypatch.setattr("app.delivery.dispatcher.PACING_SECONDS", 0.0)
    timing = GatedTiming()
    app = create_app(
        make_settings(mail_app_origins=ORIGINS),
        example_registry,
        transport=FakeTransport([_fail("quota", 550), None]),
    )
    dispatcher = app.state.dispatcher
    dispatcher._clock, dispatcher._sleep = timing.clock, timing.sleep
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c,
    ):
        sent = await _post(c, _payload("SIMAP_EXAMPLE_NOTICE"), key="k-1")
        assert sent.status_code == 202
        for _ in range(100):
            if timing.waiters:
                break
            await asyncio.sleep(0.01)
        r = await c.get("/v1/status", headers=SIMAP)
        body = r.json()
        assert body["sending"] == "paused" and body["reason"] == "quota"
        assert body["paused_until"].endswith("Z")
        await timing.release()
        for _ in range(100):
            if (await c.get("/v1/status", headers=SIMAP)).json() == {"sending": "ok"}:
                break
            await asyncio.sleep(0.01)
        assert (await c.get("/v1/status", headers=SIMAP)).json() == {"sending": "ok"}
