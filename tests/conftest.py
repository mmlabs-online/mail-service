import smtplib
import socket
from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app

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
    "ALERT_ZALO_BOT_TOKEN": "zalo-fake",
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


MakeClient = Callable[..., AsyncClient]


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    app = create_app(make_settings())
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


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
