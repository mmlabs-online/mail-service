from httpx import ASGITransport, AsyncClient

from app.main import create_app
from tests.conftest import make_settings
from tests.test_delivery_dispatcher import FakeTransport


def _client(**overrides: object) -> AsyncClient:
    app = create_app(make_settings(**overrides), transport=FakeTransport())
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_live(client: AsyncClient) -> None:
    resp = await client.get("/health/live")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "version": "dev"}
    async with _client(app_version="v1.2.3") as c:
        assert (await c.get("/health/live")).json()["version"] == "v1.2.3"


async def test_ready_console_ok(client: AsyncClient) -> None:
    resp = await client.get("/health/ready")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "transport": "ok"}


async def test_ready_gmail_missing_keys_503() -> None:
    async with _client(
        app_env="staging", mail_transport="gmail", mail_recipient_allowlist=["a@example.com"]
    ) as c:
        resp = await c.get("/health/ready")
    assert resp.status_code == 503
    assert resp.json() == {
        "error": {"code": "service_unavailable", "message": "Service Unavailable", "details": None}
    }


async def test_ready_503_body_has_no_key_names() -> None:
    async with _client(
        app_env="staging", mail_transport="gmail", mail_recipient_allowlist=["a@example.com"]
    ) as c:
        body = (await c.get("/health/ready")).text
    assert "SMTP_" not in body
    assert "smtp_" not in body
    assert "MAIL_" not in body


async def test_ready_degraded_when_paused() -> None:
    from datetime import UTC, datetime, timedelta

    from app.delivery.dispatcher import _Pause

    app = create_app(make_settings(), transport=FakeTransport())
    d = app.state.dispatcher
    d._pause = _Pause("quota", d._clock() + 60, datetime.now(UTC) + timedelta(seconds=60))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.get("/health/ready")
    assert (resp.status_code, resp.json()) == (200, {"status": "degraded"})


async def test_ready_503_when_stopped() -> None:  # a stray worker cancel
    import asyncio

    app = create_app(make_settings(), transport=FakeTransport())
    d = app.state.dispatcher
    d.start()
    await asyncio.sleep(0)
    assert d._worker is not None
    d._worker.cancel()
    await asyncio.sleep(0.01)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.get("/health/ready")
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "service_unavailable"


async def test_ready_503_when_closing() -> None:
    app = create_app(make_settings(), transport=FakeTransport())
    await app.state.dispatcher.aclose(0)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/health/ready")).status_code == 503
