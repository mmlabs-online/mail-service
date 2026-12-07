import asyncio
import contextlib
import io
import logging
import sys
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


def _handler() -> logging.Handler:
    create_app(make_settings(), transport=FakeTransport())
    (handler,) = [h for h in logging.getLogger("app").handlers if h.get_name() == "mail-service"]
    return handler


def test_logging_handler_idempotent() -> None:
    create_app(make_settings(), transport=FakeTransport())
    create_app(make_settings(), transport=FakeTransport())
    log = logging.getLogger("app")
    assert [h.get_name() for h in log.handlers].count("mail-service") == 1
    handler = _handler()
    assert handler.level == logging.INFO
    assert log.level == logging.INFO
    assert log.propagate is True


def test_logging_handler_uses_current_stdout(monkeypatch: pytest.MonkeyPatch) -> None:
    _handler()
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    logging.getLogger("app.x").info("probe_line")
    assert "probe_line" in stream.getvalue()


def test_log_formatter_strips_exc_info() -> None:
    formatter = _handler().formatter
    assert formatter is not None
    try:
        raise RuntimeError(SENTINEL)
    except RuntimeError:
        exc_info = sys.exc_info()
    record = logging.LogRecord("app.x", logging.ERROR, __file__, 1, "boom", None, exc_info)
    record.stack_info = "S-" + SENTINEL
    text = formatter.format(record)
    assert SENTINEL not in text
    assert "Traceback" not in text
    assert text.endswith("boom exc_type=RuntimeError")
    assert record.exc_info is exc_info
    assert record.stack_info == "S-" + SENTINEL


async def test_asyncio_handler_logs_type_only(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="app.main")
    loop = asyncio.get_running_loop()
    original = loop.get_exception_handler()  # the session loop may carry a leftover handler

    def marker(lp: asyncio.AbstractEventLoop, ctx: dict[str, Any]) -> None:
        pass

    loop.set_exception_handler(marker)
    try:
        async with running_app(transport=FakeTransport()):
            loop.call_exception_handler(
                {"message": SENTINEL, "exception": RuntimeError(SENTINEL)},
            )
        assert loop.get_exception_handler() is marker
    finally:
        loop.set_exception_handler(original)
    assert [r.getMessage() for r in caplog.records if r.name == "app.main"] == [
        "asyncio_error exc_type=RuntimeError"
    ]
    assert SENTINEL not in caplog.text


TOKEN = "SENTINEL-TOKEN-" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5"
CHAT = "SENTINEL-CHAT"


def test_httpx_loggers_quiet_and_redacted(caplog: pytest.LogCaptureFixture) -> None:
    create_app(make_settings(), transport=FakeTransport())
    create_app(make_settings(), transport=FakeTransport())  # idempotent: one filter each
    for name in ("httpx", "httpcore", "httpcore.connection"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING
    for name in ("httpx", "httpcore"):
        filters = logging.getLogger(name).filters
        assert sum(isinstance(f, main_module._TokenRedactFilter) for f in filters) == 1
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(main_module._TokenRedactFilter())
    log = logging.getLogger("httpx")
    log.addHandler(handler)
    try:
        log.warning("call %s", f"https://h/bot{TOKEN}/sendMessage")
    finally:
        log.removeHandler(handler)
    assert "/bot***/sendMessage" in stream.getvalue()
    assert TOKEN not in stream.getvalue()
    # the logger's own filter runs before any handler and also sees the raw record
    record = logging.LogRecord("httpx", logging.WARNING, "f", 1, "u %s", (f"/bot{TOKEN}/x",), None)
    assert logging.getLogger("httpx").filter(record)
    assert TOKEN not in record.getMessage() and "/bot***/x" in record.getMessage()


def test_app_handler_redacts_bot_path(capsys: pytest.CaptureFixture[str]) -> None:
    create_app(make_settings(), transport=FakeTransport())
    logging.getLogger("app.x").warning("url=%s", f"/bot{TOKEN}/sendMessage")
    out = capsys.readouterr().out
    assert "/bot***/sendMessage" in out and TOKEN not in out


async def test_httpx_log_path_never_leaks(
    caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    """A real `ZaloAlertClient` (mock transport) under the app's logging config: no INFO URL."""
    import httpx
    from pydantic import SecretStr

    from app.delivery.alerts import Alert, ZaloAlertClient

    create_app(make_settings(), transport=FakeTransport())
    caplog.set_level(logging.DEBUG)  # root, so every propagating logger is captured
    for ok in (True, False):
        client = ZaloAlertClient(
            SecretStr(TOKEN),
            SecretStr(CHAT),
            "production",
            transport=httpx.MockTransport(
                lambda r, ok=ok: httpx.Response(200 if ok else 500, json={"ok": ok})
            ),
        )
        with contextlib.suppress(Exception):  # only the logging is under test
            await client.notify(Alert("resumed"))
        await client.aclose()
    out = capsys.readouterr()
    assert "SENTINEL" not in caplog.text + out.out + out.err
    assert not [r for r in caplog.records if r.name.startswith(("httpx", "httpcore"))]


class _ClosingClient:
    def __init__(self) -> None:
        self.closed = False

    async def notify(self, alert: Any) -> None:
        return None

    async def aclose(self) -> None:
        self.closed = True


async def test_lifespan_closes_alert_client() -> None:
    client = _ClosingClient()
    app = create_app(make_settings(), transport=FakeTransport(), alert_client=client)
    async with app.router.lifespan_context(app):
        assert not client.closed
    assert client.closed


async def test_lifespan_closes_alert_client_after_dispatcher() -> None:
    order: list[str] = []

    class Recording(_ClosingClient):
        async def aclose(self) -> None:
            order.append("client")

    app = create_app(make_settings(), transport=FakeTransport(), alert_client=Recording())
    real_aclose = app.state.dispatcher.aclose

    async def dispatcher_aclose(drain: float) -> None:
        order.append("dispatcher")
        await real_aclose(drain)

    app.state.dispatcher.aclose = dispatcher_aclose
    async with app.router.lifespan_context(app):
        pass
    assert order == ["dispatcher", "client"]


def test_redact_filter_survives_malformed_log_call() -> None:
    record = logging.LogRecord("httpx", logging.WARNING, "f", 1, "%s %s", ("only-one",), None)
    assert main_module._TokenRedactFilter().filter(record) is True
    assert record.getMessage() == "log_format_error"  # fixed text: nothing of the call is kept
    assert record.args == ()
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(main_module._TokenRedactFilter())
    log = logging.getLogger("httpx")
    log.addHandler(handler)
    try:
        log.warning("%s %s", f"/bot{TOKEN}/x")  # must not raise into the caller
    finally:
        log.removeHandler(handler)
    assert stream.getvalue() == "log_format_error\n"


def test_create_app_builds_zalo_client_only_with_both_keys() -> None:
    from app.delivery.alerts import ZaloAlertClient

    both = make_settings(alert_zalo_bot_token=TOKEN, alert_zalo_chat_id=CHAT)
    built = create_app(both, transport=FakeTransport()).state.alert_client
    assert isinstance(built, ZaloAlertClient)
    one = make_settings(alert_zalo_bot_token=TOKEN)
    assert create_app(one, transport=FakeTransport()).state.alert_client is None
    assert create_app(make_settings(), transport=FakeTransport()).state.alert_client is None
