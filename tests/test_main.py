import asyncio
import logging
import time
from typing import Any

import pytest

import app.main as main_module
from app.core.config import Settings
from app.delivery.dispatcher import Dispatcher, DispatcherClosed
from app.delivery.mail import OutboundMail
from app.main import create_app
from tests.conftest import make_settings, running_app
from tests.test_delivery_dispatcher import SENTINEL, FakeTransport, _mail, _spin


@pytest.fixture(autouse=True)
def _caplog_info(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="app.delivery.dispatcher")


def _mail_to(mail_id: str, to: str) -> OutboundMail:
    base = _mail(mail_id)
    return OutboundMail(
        id=mail_id, type=base.type, app=base.app, priority="normal", to=to, message=base.message
    )


def _staging(**overrides: Any) -> Settings:
    options: dict[str, Any] = {
        "app_env": "staging",
        "mail_transport": "mailpit",
        "mail_recipient_allowlist": ["ok@example.com"],
    }
    return make_settings(**(options | overrides))


async def test_lifespan_starts_and_stops_worker() -> None:
    async with running_app(transport=FakeTransport()) as app:
        dispatcher: Dispatcher = app.state.dispatcher
        await _spin()
        assert dispatcher._worker is not None
        assert not dispatcher._worker.done()
    assert dispatcher._closing is True
    with pytest.raises(DispatcherClosed):
        dispatcher.submit(_mail())


async def test_lifespan_shutdown_drops_and_logs(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(main_module, "SHUTDOWN_DRAIN_SECONDS", 0.05)
    async with running_app(transport=FakeTransport(["block"])) as app:
        dispatcher: Dispatcher = app.state.dispatcher
        for n in (1, 2, 3):
            dispatcher.submit(_mail(f"m{n}"))
        await _spin()
        started = time.monotonic()
    assert time.monotonic() - started < 1
    for n in (1, 2, 3):
        record = app.state.status_store.get(f"m{n}")
        assert record is not None
        assert record.status == "dropped"
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("mail_dropped")]
    assert lines == ["mail_dropped reason=shutdown count=3"]


async def test_lifespan_uses_default_drain(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[float] = []
    original = Dispatcher.aclose

    async def spy(self: Dispatcher, drain: float) -> None:
        seen.append(drain)
        await original(self, drain)

    monkeypatch.setattr(Dispatcher, "aclose", spy)
    async with running_app(transport=FakeTransport()):
        pass
    assert seen == [5.0]


async def test_create_app_wires_allowlist_in_staging() -> None:
    fake = FakeTransport()
    async with running_app(_staging(), transport=fake) as app:
        dispatcher: Dispatcher = app.state.dispatcher
        assert dispatcher.submit(_mail_to("m1", "stranger@example.com")) == "suppressed"
        assert dispatcher.submit(_mail_to("m2", "OK@example.com")) == "queued"
        await asyncio.wait_for(dispatcher._queue.join(), 2)
    assert [call[0] for call in fake.calls] == ["m2"]


async def test_allowlist_fail_closed_when_settings_mutated() -> None:
    settings = _staging()
    settings.mail_recipient_allowlist = []
    fake = FakeTransport()
    async with running_app(settings, transport=fake) as app:
        assert app.state.dispatcher.submit(_mail_to("m1", "ok@example.com")) == "suppressed"
    assert fake.calls == []


async def test_create_app_msgid_domain_from_mail_from() -> None:
    fake = FakeTransport()
    settings = make_settings(mail_from="mmlabs <noreply@mmlabs.online>")
    async with running_app(settings, transport=fake) as app:
        app.state.dispatcher.submit(_mail())
        await asyncio.wait_for(app.state.dispatcher._queue.join(), 2)
    (call,) = fake.calls
    assert call[1] is not None
    assert call[1].endswith("@mmlabs.online>")


async def test_app_state_exposes_dispatcher_and_status_store() -> None:
    async with running_app(transport=FakeTransport(["block"])) as app:
        assert isinstance(app.state.dispatcher, Dispatcher)
        app.state.dispatcher.submit(_mail())
        record = app.state.status_store.get("m1")
        assert record is not None
        assert record.status == "queued"


def test_create_app_fails_fast_on_transport_error() -> None:
    settings = make_settings(
        app_env="staging", mail_transport="gmail", mail_recipient_allowlist=["a@example.com"]
    )
    with pytest.raises(ValueError, match="SMTP_USERNAME") as info:
        create_app(settings)
    assert SENTINEL not in str(info.value)
