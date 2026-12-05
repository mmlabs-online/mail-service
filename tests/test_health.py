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
