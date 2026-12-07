import smtplib
import socket
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.delivery.transports import Transport
from app.main import create_app
from app.registry import Registry, build_registry
from app.render.env import TEMPLATES_DIR, Renderer

CONFIG_KEYS = [
    "APP_ENV",
    "APP_VERSION",
    "API_DOCS_ENABLED",
    "MAIL_TRANSPORT",
    "SMTP_HOST",
    "SMTP_PORT",
    "SMTP_USERNAME",
    "SMTP_PASSWORD",
    "MAIL_FROM",
    "MAIL_RECIPIENT_ALLOWLIST",
    "MAIL_APP_ORIGINS",
    "MAILPIT_HOST",
    "MAILPIT_PORT",
    "ORG_ADMIN_API_URL",
    "ORG_ADMIN_CREDENTIAL",
    "ALERT_ZALO_BOT_TOKEN",
    "ALERT_ZALO_CHAT_ID",
]

PRODUCTION_ENV = {
    "APP_ENV": "production",
    "MAIL_TRANSPORT": "gmail",
    "SMTP_USERNAME": "user-fake",
    "SMTP_PASSWORD": "pw-fake",
    "MAIL_FROM": "from-fake@example.com",
    "ORG_ADMIN_API_URL": "https://org-admin.example.com",
    "ORG_ADMIN_CREDENTIAL": "cred-fake",
    "ALERT_ZALO_BOT_TOKEN": "zalo-fake-token-0123456789",
    "ALERT_ZALO_CHAT_ID": "chat-fake",
}


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """A developer's shell must not change results."""
    for key in CONFIG_KEYS:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("APP_ENV", "test")


def make_settings(**overrides: Any) -> Settings:
    return Settings(**overrides)


@asynccontextmanager
async def running_app(
    settings: Settings | None = None,
    *,
    transport: Transport | None = None,
    registry: Registry | None = None,
) -> AsyncIterator[FastAPI]:
    """The app with its lifespan running. Not `TestClient`: it runs the lifespan on its own loop."""
    app = create_app(settings or make_settings(), registry, transport=transport)
    async with app.router.lifespan_context(app):
        yield app


MakeClient = Callable[..., AsyncClient]


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app(make_settings())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


FIXTURE_TEMPLATES = Path(__file__).resolve().parent / "fixtures" / "templates"

ORIGINS = {
    "admin": ["https://admin.example.test"],
    "simap": ["https://simap.example.test"],
    "calechip": ["https://calechip.example.test"],
}


@pytest.fixture
def test_renderer() -> Renderer:
    return Renderer([TEMPLATES_DIR, FIXTURE_TEMPLATES])


@pytest.fixture
def example_registry(test_renderer: Renderer) -> Registry:
    from tests.fixtures.example_type import CALECHIP_EXAMPLE_NOTICE, SIMAP_EXAMPLE_NOTICE

    return build_registry([SIMAP_EXAMPLE_NOTICE, CALECHIP_EXAMPLE_NOTICE], test_renderer)


@pytest.fixture(autouse=True)
def real_network_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """No test opens a real SMTP connection or socket (R5). Calls are recorded, then refused."""
    calls: list[str] = []

    def _blocked(name: str) -> Callable[..., Any]:
        def stub(*args: object, **kwargs: object) -> Any:
            calls.append(name)
            raise RuntimeError("real network in tests")

        return stub

    monkeypatch.setattr(smtplib, "SMTP", _blocked("smtplib.SMTP"))
    monkeypatch.setattr(smtplib, "SMTP_SSL", _blocked("smtplib.SMTP_SSL"))
    monkeypatch.setattr(socket, "create_connection", _blocked("socket.create_connection"))
    return calls
