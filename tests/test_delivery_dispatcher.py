import asyncio
import gc
import inspect
import logging
import re
import smtplib
import socket
import weakref
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime
from typing import Any

import pytest

from app.delivery.dispatcher import (
    BACKOFF_SECONDS,
    SHUTDOWN_DRAIN_SECONDS,
    Dispatcher,
    DispatcherClosed,
    QueueFull,
)
from app.delivery.errors import MailDeliveryError
from app.delivery.mail import OutboundMail, Priority
from app.delivery.status import StatusStore
from tests.test_delivery_transports import FakeSMTP, _mailpit

SENTINEL = "SentinelZq81"
ADDRESS = f"{SENTINEL}@example.com"
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)

Outcome = Callable[[], None] | str | None  # None ok, "block", or a callable that raises


def _fail(kind: str, code: int | None = None) -> Callable[[], None]:
    def boom() -> None:
        try:
            raise ValueError(SENTINEL)  # becomes __context__ of the error below
        except ValueError:
            raise MailDeliveryError(kind, code)  # type: ignore[arg-type]  # noqa: B904

    return boom


def _internal() -> None:
    raise RuntimeError(SENTINEL)


class FakeTransport:
    def __init__(self, script: list[Outcome] | None = None) -> None:
        self.script = list(script or [])
        self.calls: list[tuple[str, str | None]] = []

    async def send(self, mail: OutboundMail) -> None:
        self.calls.append((mail.id, mail.message["Message-ID"]))
        outcome = self.script.pop(0) if self.script else None
        if outcome == "block":
            await asyncio.Event().wait()
        elif callable(outcome):
            outcome()


class Timing:
    """Fake monotonic clock; `sleep` records the delay, optionally advances the clock."""

    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []
        self.advance = True

    def clock(self) -> float:
        return self.t

    async def sleep(self, delay: float) -> None:
        self.sleeps.append(delay)
        if self.advance:
            self.t += delay
        await asyncio.sleep(0)


def _mail(
    mail_id: str = "m1", priority: Priority = "normal", body: str | None = None
) -> OutboundMail:
    msg = EmailMessage()
    msg["Subject"] = f"Subject {SENTINEL}"
    msg.set_content(body if body is not None else f"Open {SENTINEL}")
    return OutboundMail(
        id=mail_id, type="T_TYPE", app="app", priority=priority, to=ADDRESS, message=msg
    )


class Harness:
    def __init__(self) -> None:
        self.timing = Timing()
        self.store = StatusStore(now=lambda: NOW)
        self.created: list[Dispatcher] = []

    def make(self, transport: Any = None, **kwargs: Any) -> Dispatcher:
        options: dict[str, Any] = {
            "status": self.store,
            "msgid_domain": "mmlabs.test",
            "clock": self.timing.clock,
            "sleep": self.timing.sleep,
            "rand": lambda: 0.5,
            "now": lambda: NOW,
        }
        d = Dispatcher(transport or FakeTransport(), **(options | kwargs))
        self.created.append(d)
        return d

    def status(self, mail_id: str) -> str | None:
        record = self.store.get(mail_id)
        return record.status if record else None


@pytest.fixture
async def h() -> AsyncIterator[Harness]:
    harness = Harness()
    yield harness
    for d in harness.created:  # the test loop is session-scoped: never leak a worker
        await d.aclose(timeout=0)


async def _settle(d: Dispatcher) -> None:
    await asyncio.wait_for(d._queue.join(), 2)


async def _spin(n: int = 5) -> None:
    for _ in range(n):
        await asyncio.sleep(0)


@pytest.fixture(autouse=True)
def _caplog_info(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="app.delivery.dispatcher")


def _lines(caplog: pytest.LogCaptureFixture, event: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith(event)]


async def test_submit_returns_queued_and_records(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    d = h.make()
    assert d.submit(_mail()) == "queued"
    record = h.store.get("m1")
    assert record is not None
    assert (record.status, record.attempts) == ("queued", 0)
    assert _lines(caplog, "mail_queued") == ["mail_queued id=m1 type=T_TYPE app=app"]


async def test_submit_sets_message_id_and_date_once(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_fqdn(*a: object) -> str:
        raise AssertionError("socket.getfqdn must not be called")

    monkeypatch.setattr(socket, "getfqdn", no_fqdn)
    t = FakeTransport()
    d = h.make(t)
    mail = _mail()
    d.submit(mail)
    assert mail.message["Message-ID"].endswith("@mmlabs.test>")
    assert mail.message["Date"] == format_datetime(NOW)
    kept = _mail("m2")
    kept.message["Message-ID"] = "<kept@x.test>"
    kept.message["Date"] = "Mon, 01 Jan 2024 00:00:00 +0000"
    d.submit(kept)
    assert kept.message["Message-ID"] == "<kept@x.test>"
    assert kept.message["Date"] == "Mon, 01 Jan 2024 00:00:00 +0000"
    d.start()
    await _settle(d)
    assert [c[1] for c in t.calls][1] == "<kept@x.test>"


async def test_retry_keeps_message_id(h: Harness) -> None:
    t = FakeTransport([_fail("transient"), _fail("transient"), None])
    d = h.make(t)
    d.submit(_mail())
    d.start()
    await _settle(d)
    assert len(t.calls) == 3
    assert len({c[1] for c in t.calls}) == 1
    assert t.calls[0][1] is not None


async def test_submit_duplicate_id_raises(h: Harness) -> None:
    d = h.make()
    d.submit(_mail())
    with pytest.raises(ValueError, match="duplicate message id"):
        d.submit(_mail())
    assert d._queue.qsize() == 1


async def test_submit_too_large_raises(h: Harness) -> None:
    d = h.make()
    with pytest.raises(ValueError, match="message too large"):
        d.submit(_mail(body="x" * (600 * 1024)))
    assert h.store.get("m1") is None
    assert d._queue.qsize() == 0


async def test_queue_full(h: Harness, caplog: pytest.LogCaptureFixture) -> None:
    d = h.make()
    for i in range(1000):
        d.submit(_mail(f"m{i}"))
    with pytest.raises(QueueFull):
        d.submit(_mail("extra"))
    assert h.store.get("extra") is None
    assert _lines(caplog, "mail_dropped") == [
        "mail_dropped id=extra type=T_TYPE app=app reason=queue_full"
    ]


async def test_submit_after_aclose_raises_closed(h: Harness) -> None:
    d = h.make()
    await d.aclose()
    with pytest.raises(DispatcherClosed, match="dispatcher closed") as info:
        d.submit(_mail())
    assert isinstance(info.value, QueueFull)


async def test_high_priority_first(h: Harness) -> None:
    t = FakeTransport()
    d = h.make(t)
    d.submit(_mail("N1"))
    d.submit(_mail("N2"))
    d.submit(_mail("H1", "high"))
    d.start()
    await _settle(d)
    assert [c[0] for c in t.calls] == ["H1", "N1", "N2"]


async def test_pacing_one_per_second(h: Harness) -> None:
    d = h.make()
    for i in range(3):
        d.submit(_mail(f"m{i}"))
    d.start()
    await _settle(d)
    assert h.timing.sleeps == [1.0, 1.0]


async def test_pacing_counts_retries(h: Harness) -> None:
    h.timing.advance = False  # backoff sleeps take no clock time, so pacing must kick in
    d = h.make(FakeTransport([_fail("transient"), None]))
    d.submit(_mail())
    d.start()
    await _settle(d)
    assert h.timing.sleeps == [2.0, 1.0]


async def test_transient_retried_then_sent(h: Harness) -> None:
    d = h.make(FakeTransport([_fail("transient", 451), _fail("transient", 451), None]))
    d.submit(_mail())
    d.start()
    await _settle(d)
    record = h.store.get("m1")
    assert record is not None
    assert (record.status, record.attempts, record.sent_at) == ("sent", 3, NOW)
    assert h.timing.sleeps == [2.0, 8.0]


async def test_transient_three_times_fails(h: Harness) -> None:
    t = FakeTransport([_fail("transient")] * 5)
    d = h.make(t)
    d.submit(_mail())
    d.start()
    await _settle(d)
    record = h.store.get("m1")
    assert record is not None
    assert (record.status, record.attempts, record.last_error_kind) == ("failed", 3, "transient")
    assert len(t.calls) == 3


@pytest.mark.parametrize(("rand", "expected"), [(0.0, [1.6, 6.4]), (1.0, [2.4, 9.6])])
async def test_backoff_jitter_bounds(h: Harness, rand: float, expected: list[float]) -> None:
    d = h.make(FakeTransport([_fail("transient")] * 3), rand=lambda: rand)
    d.submit(_mail())
    d.start()
    await _settle(d)
    assert h.timing.sleeps == pytest.approx(expected)
    assert BACKOFF_SECONDS == (2.0, 8.0)


@pytest.mark.parametrize("kind", ["permanent"])
async def test_not_retried(h: Harness, kind: str) -> None:
    t = FakeTransport([_fail(kind, 550)])
    d = h.make(t)
    d.submit(_mail())
    d.start()
    await _settle(d)
    record = h.store.get("m1")
    assert record is not None
    assert (record.status, record.attempts, record.last_error_kind) == ("failed", 1, kind)
    assert len(t.calls) == 1


async def test_transient_after_data_is_retried(h: Harness) -> None:
    t = FakeTransport([_fail("transient"), None])
    d = h.make(t)
    d.submit(_mail())
    d.start()
    await _settle(d)
    assert len(t.calls) == 2
    assert h.status("m1") == "sent"


async def test_worker_survives_unexpected_error(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    d = h.make(FakeTransport([_internal, None]))
    d.submit(_mail("bad"))
    d.submit(_mail("good"))
    d.start()
    await _settle(d)
    record = h.store.get("bad")
    assert record is not None
    assert (record.status, record.last_error_kind) == ("failed", "internal")
    assert h.status("good") == "sent"
    assert _lines(caplog, "mail_failed") == [
        "mail_failed id=bad type=T_TYPE app=app kind=internal exc_type=RuntimeError"
    ]
    assert SENTINEL not in caplog.text


async def test_cancelled_error_propagates(h: Harness) -> None:
    t = FakeTransport(["block", None])
    d = h.make(t)
    d.submit(_mail())
    d.start()
    await _spin()
    worker = d._worker
    assert worker is not None
    worker.cancel()
    with pytest.raises(asyncio.CancelledError):
        await worker
    assert len(t.calls) == 1
    assert h.status("m1") == "dropped"  # not retried; a stray cancel drops the in-flight mail


async def test_worker_skips_non_queued_record(h: Harness) -> None:
    t = FakeTransport()
    d = h.make(t)
    d.submit(_mail())
    h.store.update("m1", status="failed")
    d.start()
    await _settle(d)
    assert t.calls == []
    assert h.status("m1") == "failed"


@pytest.mark.parametrize("outcome", ["sent", "failed", "internal", "dropped", "suppressed"])
async def test_outbound_mail_released_after_final_state(h: Harness, outcome: str) -> None:
    script: list[Outcome] = {
        "sent": [None],
        "failed": [_fail("permanent")],
        "internal": [_internal],
        "dropped": ["block"],
        "suppressed": [None],
    }[outcome]
    d = h.make(FakeTransport(script))
    if outcome == "suppressed":
        d = h.make(FakeTransport(script), allowlist=frozenset({"other@example.com"}))
        d._allowlist = None  # worker path: only the wrapper refuses
    mail = _mail()
    ref = weakref.ref(mail)
    d.submit(mail)
    d.start()
    del mail
    if outcome == "dropped":
        await _spin()
        await d.aclose(timeout=0)
    else:
        await _settle(d)  # the worker keeps running
    await asyncio.sleep(0)
    gc.collect()
    assert ref() is None
    assert h.status("m1") == ("failed" if outcome == "internal" else outcome)


async def test_aclose_drops_after_timeout(h: Harness, caplog: pytest.LogCaptureFixture) -> None:
    t = FakeTransport(["block"])
    d = h.make(t)
    for i in range(4):
        d.submit(_mail(f"m{i}"))
    d.start()
    await _spin()
    loop = asyncio.get_running_loop()
    began = loop.time()
    await d.aclose(timeout=0.2)
    assert loop.time() - began < 0.7
    assert [h.status(f"m{i}") for i in range(4)] == ["dropped"] * 4
    assert _lines(caplog, "mail_dropped") == ["mail_dropped reason=shutdown count=4"]
    assert len(t.calls) == 1


def test_aclose_default_timeout_is_5s() -> None:
    default = inspect.signature(Dispatcher.aclose).parameters["timeout"].default
    assert default == SHUTDOWN_DRAIN_SECONDS == 5.0


async def test_aclose_drains_when_fast(h: Harness, caplog: pytest.LogCaptureFixture) -> None:
    d = h.make()
    d.submit(_mail("a"))
    d.submit(_mail("b"))
    d.start()
    await d.aclose(timeout=2)
    assert (h.status("a"), h.status("b")) == ("sent", "sent")
    assert _lines(caplog, "mail_dropped") == []


async def test_aclose_interrupts_backoff(h: Harness) -> None:
    h2 = Harness()
    d = Dispatcher(
        FakeTransport([_fail("transient")]),
        status=h2.store,
        msgid_domain="mmlabs.test",
        rand=lambda: 0.5,
        now=lambda: NOW,
    )  # real sleep: the first backoff is 2 s
    h.created.append(d)
    d.submit(_mail())
    d.start()
    await _spin()
    loop = asyncio.get_running_loop()
    began = loop.time()
    await d.aclose(timeout=0.2)
    assert loop.time() - began < 1.0
    assert h2.status("m1") == "dropped"


async def test_aclose_without_start(h: Harness) -> None:
    t = FakeTransport()
    d = h.make(t)
    d.submit(_mail("a"))
    d.submit(_mail("b"))
    await d.aclose()
    assert (h.status("a"), h.status("b")) == ("dropped", "dropped")
    assert t.calls == []


async def test_aclose_idempotent(h: Harness, caplog: pytest.LogCaptureFixture) -> None:
    d = h.make()
    d.submit(_mail())
    await d.aclose()
    await d.aclose()
    assert len(_lines(caplog, "mail_dropped")) == 1


async def test_start_idempotent(h: Harness) -> None:
    d = h.make()
    d.start()
    first = d._worker
    d.start()
    assert d._worker is first


async def test_quit_failure_after_delivery_is_sent(h: Harness) -> None:
    FakeSMTP.instances = []
    FakeSMTP.fail = {"quit": smtplib.SMTPResponseException(421, b"closing")}
    try:
        d = h.make(_mailpit())
        d.submit(_mail())
        d.start()
        await _settle(d)
    finally:
        FakeSMTP.fail = {}
    record = h.store.get("m1")
    assert record is not None
    assert (record.status, record.attempts) == ("sent", 1)
    (smtp,) = FakeSMTP.instances
    assert smtp.calls.count("send_message") == 1


KEY_RE = re.compile(r"(?<![\w=])(\w+)=")
ALLOWED_KEYS = {
    "id",
    "type",
    "app",
    "attempt",
    "smtp_code",
    "reason",
    "count",
    "kind",
    "exc_type",
    "until",
    "repeat",
    "event",
    "http_status",
}


async def _scenario(h: Harness, name: str) -> list[Dispatcher]:
    scripts: dict[str, list[Outcome]] = {
        "sent": [None],
        "retry": [_fail("transient", 451), None],
        "permanent": [_fail("permanent", 550)],
        "quota": [_fail("quota", 550), None],
        "auth": [_fail("auth", 535), None],
        "internal": [_internal],
        "shutdown": ["block"],
    }
    if name in ("suppressed_submit", "suppressed_worker"):
        t = FakeTransport()
        d = h.make(t, allowlist=frozenset({"other@example.com"}))
        if name == "suppressed_submit":
            assert d.submit(_mail()) == "suppressed"
        else:
            d._allowlist = None  # only the wrapper is left
            d.submit(_mail())
            d.start()
            await _settle(d)
        assert t.calls == []
        return [d]
    if name == "stray_cancel":
        d = h.make(FakeTransport(["block"]))
        d.submit(_mail())
        d.submit(_mail("m2"))
        d.start()
        await _spin()
        assert d._worker is not None
        d._worker.cancel()
        await _spin()
        await d.aclose(timeout=0)
        return [d]
    if name in scripts:
        d = h.make(FakeTransport(scripts[name]))
        d.submit(_mail())
        d.submit(_mail("m2"))
        d.start()
        if name == "shutdown":
            await _spin()
            await d.aclose(timeout=0)
        else:
            await _settle(d)
        return [d]
    d = h.make(max_size=1)
    d.submit(_mail())
    errors: list[BaseException] = []
    attempts: dict[str, Callable[[], OutboundMail]] = {
        "queue_full": lambda: _mail("m2"),
        "duplicate": lambda: _mail(),
        "too_large": lambda: _mail("m3", body=SENTINEL * (100 * 1024)),
    }
    if name == "closed":
        await d.aclose(timeout=0)
        attempts["closed"] = lambda: _mail("m4")
    try:
        d.submit(attempts[name]())
    except (QueueFull, ValueError) as exc:
        errors.append(exc)
    assert errors
    for exc in errors:
        assert SENTINEL not in str(exc) + repr(exc)
        assert exc.__cause__ is None
        assert exc.__context__ is None
    return [d]


@pytest.mark.parametrize(
    "name",
    [
        "sent",
        "retry",
        "permanent",
        "quota",
        "auth",
        "internal",
        "queue_full",
        "shutdown",
        "duplicate",
        "too_large",
        "closed",
        "suppressed_submit",
        "suppressed_worker",
        "stray_cancel",
    ],
)
async def test_sentinel_never_leaks(
    h: Harness, caplog: pytest.LogCaptureFixture, name: str
) -> None:
    await _scenario(h, name)
    assert SENTINEL not in caplog.text
    for mail_id in ("m1", "m2", "m3", "m4"):
        record = h.store.get(mail_id)
        assert SENTINEL not in repr(record)
    assert [r for r in caplog.records if r.exc_info] == []


async def test_log_keys_whitelist(h: Harness, caplog: pytest.LogCaptureFixture) -> None:
    for name in ("retry", "permanent", "quota", "auth", "internal", "shutdown", "queue_full"):
        await _scenario(h, name)
        h.store = StatusStore(now=lambda: NOW)
    lines = [r.getMessage() for r in caplog.records if r.name == "app.delivery.dispatcher"]
    assert lines
    for line in lines:
        assert line.startswith(("mail_", "alert_"))
        assert set(KEY_RE.findall(line)) <= ALLOWED_KEYS


class _Fatal(BaseException):
    pass


def _fatal() -> None:
    raise _Fatal(SENTINEL)


async def test_dead_worker_is_not_silent(h: Harness, caplog: pytest.LogCaptureFixture) -> None:
    d = h.make(FakeTransport([_fatal]))
    mail = _mail()
    ref = weakref.ref(mail)
    d.submit(mail)
    d.start()
    del mail
    await _spin()
    gc.collect()
    assert _lines(caplog, "mail_failed") == [
        "mail_failed id=m1 type=T_TYPE app=app kind=internal exc_type=_Fatal"
    ]
    assert _lines(caplog, "dispatcher_stopped") == []
    assert h.status("m1") == "failed"
    assert SENTINEL not in caplog.text
    assert all(r.exc_info is None for r in caplog.records)
    with pytest.raises(DispatcherClosed):
        d.submit(_mail("m2"))
    assert ref() is None


async def test_dead_worker_without_mail_logs_dispatcher_stopped(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    d = h.make()

    async def broken_get() -> Any:
        raise _Fatal(SENTINEL)

    d._queue.get = broken_get  # type: ignore[method-assign]
    d.start()
    await _spin()
    gc.collect()
    assert _lines(caplog, "dispatcher_stopped") == ["dispatcher_stopped exc_type=_Fatal"]
    assert set(KEY_RE.findall("dispatcher_stopped exc_type=_Fatal")) <= ALLOWED_KEYS
    assert SENTINEL not in caplog.text
    with pytest.raises(DispatcherClosed):
        d.submit(_mail())


async def test_submit_refuses_after_stray_worker_cancel(h: Harness) -> None:
    d = h.make()
    d.start()
    await _spin()
    assert d._worker is not None
    d._worker.cancel()
    await _spin()
    with pytest.raises(DispatcherClosed):
        d.submit(_mail("x"))


class _BadMessage(EmailMessage):
    def as_bytes(self, *args: Any, **kwargs: Any) -> bytes:
        raise UnicodeEncodeError("ascii", SENTINEL, 0, 1, SENTINEL)


async def test_submit_unserialisable_maps_to_value_error(h: Harness) -> None:
    d = h.make()
    bad = _BadMessage()
    bad.set_content("x")
    mail = OutboundMail(
        id="m1", type="T_TYPE", app="app", priority="normal", to=ADDRESS, message=bad
    )
    with pytest.raises(ValueError, match="not serialisable") as info:
        d.submit(mail)
    assert info.value.__context__ is None
    assert SENTINEL not in str(info.value)
    assert h.status("m1") is None


async def test_aclose_propagates_cancellation_and_still_drops(h: Harness) -> None:
    d = h.make(FakeTransport(["block"]))
    d.submit(_mail("a"))
    d.submit(_mail("b"))
    d.start()
    await _spin()
    worker = d._worker
    assert worker is not None
    closer = asyncio.create_task(d.aclose(timeout=10))
    await _spin()
    closer.cancel()
    with pytest.raises(asyncio.CancelledError):
        await closer
    await _spin()
    assert worker.done()
    assert (h.status("a"), h.status("b")) == ("dropped", "dropped")


class _SlowCancel:
    def __init__(self) -> None:
        self.release = asyncio.Event()

    async def send(self, mail: OutboundMail) -> None:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await self.release.wait()
            raise


async def test_aclose_propagates_cancel_while_awaiting_worker(h: Harness) -> None:
    t = _SlowCancel()
    d = h.make(t)
    d.submit(_mail("a"))
    d.submit(_mail("b"))
    d.start()
    await _spin()
    closer = asyncio.create_task(d.aclose(timeout=0))
    await _spin(20)
    assert not closer.done()
    closer.cancel()
    await _spin(20)
    t.release.set()
    with pytest.raises(asyncio.CancelledError):
        await closer
    assert (h.status("a"), h.status("b")) == ("dropped", "dropped")


async def test_suppressed_at_submit(h: Harness, caplog: pytest.LogCaptureFixture) -> None:
    t = FakeTransport()
    d = h.make(t, allowlist=frozenset({"other@example.com"}))
    mail = _mail()
    assert d.submit(mail) == "suppressed"
    record = h.store.get("m1")
    assert record is not None
    assert (record.status, record.attempts) == ("suppressed", 0)
    assert d._queue.qsize() == 0
    assert t.calls == []
    assert _lines(caplog, "mail_suppressed") == ["mail_suppressed id=m1 type=T_TYPE app=app"]
    assert mail.message["Message-ID"] is None


async def test_suppressed_in_worker(h: Harness, caplog: pytest.LogCaptureFixture) -> None:
    t = FakeTransport()
    d = h.make(t, allowlist=frozenset({"other@example.com"}))
    d._allowlist = None  # bypass the submit check: only the transport wrapper is left
    assert d.submit(_mail()) == "queued"
    d.submit(_mail("m2"))
    d.start()
    await _settle(d)
    for mail_id in ("m1", "m2"):
        record = h.store.get(mail_id)
        assert record is not None
        assert (record.status, record.attempts, record.last_error_kind) == ("suppressed", 0, None)
    assert t.calls == []
    assert _lines(caplog, "mail_suppressed") == [
        "mail_suppressed id=m1 type=T_TYPE app=app",
        "mail_suppressed id=m2 type=T_TYPE app=app",
    ]
    assert d._worker is not None
    assert not d._worker.done()


async def test_allowlisted_recipient_is_sent(h: Harness) -> None:
    t = FakeTransport()
    d = h.make(t, allowlist=frozenset({ADDRESS.lower()}))
    assert d.submit(_mail()) == "queued"
    d.start()
    await _settle(d)
    assert h.status("m1") == "sent"
    assert len(t.calls) == 1


async def test_suppressed_check_after_duplicate_and_size(h: Harness) -> None:
    d = h.make(allowlist=frozenset({"other@example.com"}))
    assert d.submit(_mail()) == "suppressed"
    with pytest.raises(ValueError, match="duplicate message id"):
        d.submit(_mail())
    with pytest.raises(ValueError, match="message too large"):
        d.submit(_mail("m3", body=SENTINEL * (100 * 1024)))


async def test_stray_cancel_logs_and_drops_in_flight(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    d = h.make(FakeTransport(["block"]))
    mail = _mail("m1")
    ref = weakref.ref(mail)
    d.submit(mail)
    queued = _mail("m2")
    queued_ref = weakref.ref(queued)
    d.submit(queued)
    del mail, queued
    d.start()
    await _spin()
    assert d._worker is not None
    d._worker.cancel()
    await _spin()
    gc.collect()
    (stopped,) = _lines(caplog, "dispatcher_stopped")
    assert stopped == "dispatcher_stopped exc_type=CancelledError"
    assert set(KEY_RE.findall(stopped)) <= ALLOWED_KEYS
    assert (h.status("m1"), h.status("m2")) == ("dropped", "dropped")
    assert ref() is None
    assert queued_ref() is None  # the queue is released now, not at shutdown
    assert _lines(caplog, "mail_dropped") == ["mail_dropped reason=shutdown count=2"]
    assert d._closing is False
    assert d._stopped is True
    assert d._worker is None
    assert d._in_flight is None
    with pytest.raises(DispatcherClosed):
        d.submit(_mail("m3"))
    await d.aclose(timeout=0)
    assert _lines(caplog, "mail_dropped") == ["mail_dropped reason=shutdown count=2"]
    assert SENTINEL not in caplog.text


async def test_start_refused_after_stray_cancel(h: Harness) -> None:
    d = h.make()
    d.start()
    await _spin()
    assert d._worker is not None
    d._worker.cancel()
    await _spin()
    d.start()
    assert d._worker is None


async def test_stray_cancel_during_aclose_drain_drops_in_flight(h: Harness) -> None:
    d = h.make(FakeTransport(["block"]))
    d.submit(_mail("m1"))
    d.start()
    await _spin()
    worker = d._worker
    assert worker is not None
    closer = asyncio.create_task(d.aclose(timeout=1))
    await _spin()
    worker.cancel()  # from outside, while `aclose` is draining
    await asyncio.wait_for(closer, 5)
    assert h.status("m1") == "dropped"


class _BrokenStore(StatusStore):
    def update(self, mail_id: str, **changes: Any) -> bool:
        if changes.get("last_error_kind") == "internal":
            raise RuntimeError(SENTINEL)
        return super().update(mail_id, **changes)


async def test_bookkeeping_error_does_not_end_worker(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    h.store = _BrokenStore(now=lambda: NOW)
    t = FakeTransport([_internal, None])
    d = h.make(t)
    d.submit(_mail("a"))
    d.submit(_mail("b"))
    d.start()
    await _settle(d)
    assert h.status("b") == "sent"
    assert d._worker is not None
    assert not d._worker.done()
    assert d._in_flight is None
    assert d.submit(_mail("c")) == "queued"
    assert SENTINEL not in caplog.text
