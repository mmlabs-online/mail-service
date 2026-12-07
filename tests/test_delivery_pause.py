"""MAIL-005: pause on Gmail quota/auth, probe-on-resume, one alert per outage."""

import asyncio
import logging
import smtplib
import time
from collections.abc import AsyncIterator, Callable
from datetime import timedelta
from typing import Any, Literal

import httpx
import pytest
from pydantic import SecretStr

from app.core.errors import RETRY_AFTER_SECONDS
from app.delivery import dispatcher as dispatcher_module
from app.delivery.alerts import Alert, ZaloAlertClient, alert_text
from app.delivery.allowlist import RecipientNotAllowed
from app.delivery.dispatcher import (
    Dispatcher,
    DispatcherClosed,
    SendingPaused,
)
from app.delivery.status import StatusStore
from tests.test_delivery_dispatcher import (
    ADDRESS,
    NOW,
    SENTINEL,
    FakeTransport,
    Harness,
    Timing,
    _fail,
    _lines,
    _mail,
    _settle,
    _spin,
)
from tests.test_delivery_transports import FakeSMTP, _mailpit

Mode = Literal["ok", "raise", "hang"]


@pytest.fixture
async def h() -> AsyncIterator[Harness]:
    harness = Harness()
    yield harness
    for d in harness.created:  # the test loop is session-scoped: never leak a worker
        await d.aclose(timeout=0)


@pytest.fixture(autouse=True)
def _caplog_info(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="app.delivery.dispatcher")


class GatedTiming(Timing):
    """Sleeps of 60 s or more block until `release()`; shorter ones return at once."""

    def __init__(self) -> None:
        super().__init__()
        self.waiters: list[asyncio.Future[None]] = []

    async def sleep(self, delay: float) -> None:
        if delay < 60:
            await super().sleep(delay)
            return
        self.sleeps.append(delay)
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self.waiters.append(future)
        await future
        self.t += delay

    async def release(self) -> None:
        waiters, self.waiters = self.waiters, []
        for future in waiters:
            future.set_result(None)
        await _spin(30)


class FakeAlertClient:
    def __init__(self, mode: Mode = "ok") -> None:
        self.mode: Mode = mode
        self.alerts: list[Alert] = []
        self.closed = False
        self.gate: asyncio.Event | None = None  # when set, `notify` waits on it first

    async def notify(self, alert: Alert) -> None:
        if self.mode == "raise":
            raise RuntimeError(f"boom {SENTINEL} {ADDRESS}")
        if self.mode == "hang":
            await asyncio.Event().wait()
        if self.gate is not None and alert.event == "paused":
            await self.gate.wait()
        self.alerts.append(alert)

    async def aclose(self) -> None:
        self.closed = True

    @property
    def events(self) -> list[str]:
        return [f"{a.event}:{a.reason}" if a.reason else a.event for a in self.alerts]


def _gated(h: Harness) -> GatedTiming:
    timing = GatedTiming()
    h.timing = timing
    return timing


def _start(d: Dispatcher, *ids: str) -> None:
    for mail_id in ids:
        d.submit(_mail(mail_id))
    d.start()


async def test_quota_pauses_one_hour_then_sends_queue_in_order(h: Harness) -> None:
    times: list[float] = []
    order: list[str] = []

    class Recording(FakeTransport):
        async def send(self, mail: Any) -> None:
            times.append(h.timing.t)
            order.append(mail.id)
            await super().send(mail)

    d = h.make(Recording([_fail("quota", 550)]))
    d.submit(_mail("m1", priority="high"))
    d.submit(_mail("m2"))
    d.submit(_mail("m3"))
    d.start()
    await _settle(d)
    assert order == ["m1", "m1", "m2", "m3"]
    assert times[1] - times[0] >= 3600  # no transport call in the pause
    assert [h.status(i) for i in ("m1", "m2", "m3")] == ["sent"] * 3
    record = h.store.get("m1")
    assert record is not None and record.attempts == 2


async def test_auth_pauses_like_quota(h: Harness) -> None:
    t = FakeTransport([_fail("auth", 535), None])
    d = h.make(t)
    _start(d, "m1")
    await _settle(d)
    assert max(h.timing.sleeps) >= 3600 - 1
    assert len(t.calls) == 2
    assert h.status("m1") == "sent"


async def test_held_mail_stays_queued_with_last_error_kind(h: Harness) -> None:
    timing = _gated(h)
    d = h.make(FakeTransport([_fail("quota", 550), None, None]))
    _start(d, "m1", "m2")
    await _spin(30)
    record = h.store.get("m1")
    assert record is not None
    assert (record.status, record.last_error_kind, record.attempts) == ("queued", "quota", 1)
    assert h.status("m2") == "queued"
    assert d.sending_state().kind == "paused"
    await timing.release()
    await _settle(d)
    assert (h.status("m1"), h.status("m2")) == ("sent", "sent")


async def test_quota_not_counted_in_transient_budget(h: Harness) -> None:
    d = h.make(FakeTransport([_fail("quota"), _fail("transient"), _fail("transient"), None]))
    _start(d, "m1")
    await _settle(d)
    record = h.store.get("m1")
    assert record is not None and (record.status, record.attempts) == ("sent", 4)
    d2 = h.make(FakeTransport([_fail("quota")] + [_fail("transient")] * 3))
    _start(d2, "m2")
    await _settle(d2)
    record = h.store.get("m2")
    assert record is not None
    assert (record.status, record.attempts, record.last_error_kind) == ("failed", 4, "transient")


async def test_repeat_quota_extends_pause_without_alert(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    timing = _gated(h)
    client = FakeAlertClient()
    d = h.make(
        FakeTransport([_fail("quota")] * 4 + [None]),
        alert=client,
        now=lambda: NOW + timedelta(seconds=timing.t),
    )
    _start(d, "m1")
    await _spin(30)
    untils = [d.sending_state().paused_until]
    for _ in range(3):
        await timing.release()
        untils.append(d.sending_state().paused_until)
        assert client.events == ["paused:quota"]  # silent extension
        assert d.sending_state().kind == "paused"
    stamps = [u.timestamp() for u in untils if u is not None]
    assert len(stamps) == 4 and stamps == sorted(set(stamps))  # the deadline moves each cycle
    lines = _lines(caplog, "mail_paused")
    assert [line.split(" repeat=")[1] for line in lines] == ["false", "true", "true", "true"]
    await timing.release()
    await _settle(d)
    assert client.events == ["paused:quota", "resumed:quota"]


async def test_resume_after_probe_success(h: Harness, caplog: pytest.LogCaptureFixture) -> None:
    timing = _gated(h)
    client = FakeAlertClient()
    d = h.make(FakeTransport([_fail("quota"), None]), alert=client)
    _start(d, "m1")
    await _spin(30)
    with pytest.raises(SendingPaused):
        d.submit(_mail("m2"))
    await timing.release()
    await _settle(d)
    await _spin()
    assert d.sending_state().kind == "ok"
    assert client.events == ["paused:quota", "resumed:quota"]
    assert _lines(caplog, "mail_resumed") == ["mail_resumed reason=quota"]
    assert _lines(caplog, "alert_sent") == ["alert_sent event=paused", "alert_sent event=resumed"]
    assert d.submit(_mail("m3")) == "queued"


async def test_resume_on_permanent_probe(h: Harness) -> None:
    timing = _gated(h)
    client = FakeAlertClient()
    d = h.make(FakeTransport([_fail("quota"), _fail("permanent", 550)]), alert=client)
    _start(d, "m1")
    await _spin(30)
    await timing.release()
    await _settle(d)
    await _spin()
    assert h.status("m1") == "failed"
    assert d.sending_state().kind == "ok"
    assert client.events == ["paused:quota", "resumed:quota"]


async def test_transient_probe_keeps_pause(h: Harness, caplog: pytest.LogCaptureFixture) -> None:
    timing = _gated(h)
    client = FakeAlertClient()
    seen: list[tuple[str, int | None]] = []

    class Watching(FakeTransport):
        async def send(self, mail: Any) -> None:
            if self.calls:  # the call after the transient answer comes from the backoff retry
                state = d.sending_state()
                seen.append((state.kind, state.retry_after))
                with pytest.raises(SendingPaused):
                    d.submit(_mail("m2"))
            await super().send(mail)

    d = h.make(Watching([_fail("quota"), _fail("transient"), _fail("quota"), None]), alert=client)
    _start(d, "m1")
    await _spin(30)
    await timing.release()  # first probe: transient, then quota again (a silent extension)
    await timing.release()  # second probe: sent
    await _settle(d)
    await _spin()
    assert seen[1] == ("paused", RETRY_AFTER_SECONDS)  # during the transient backoff
    assert h.status("m1") == "sent"
    assert d.sending_state().kind == "ok"
    assert client.events == ["paused:quota", "resumed:quota"]
    lines = _lines(caplog, "mail_paused")
    assert [line.split(" repeat=")[1] for line in lines] == ["false", "true"]


async def test_transient_budget_resets_per_probe(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    timing = _gated(h)
    client = FakeAlertClient()
    q, t = _fail("quota"), _fail("transient")
    d = h.make(FakeTransport([q, t, q, t, q, t, q, None]), alert=client)
    _start(d, "m1")
    await _spin(30)
    for _ in range(3):  # each hourly probe: one transient, then quota again
        await timing.release()
        assert h.status("m1") == "queued"  # still held: the transients did not add up
        assert d.sending_state().kind == "paused"
        assert client.events == ["paused:quota"]
    await timing.release()
    await _settle(d)
    await _spin()
    record = h.store.get("m1")
    assert record is not None and (record.status, record.attempts) == ("sent", 8)
    assert client.events == ["paused:quota", "resumed:quota"]
    lines = _lines(caplog, "mail_paused")
    assert [line.split(" repeat=")[1] for line in lines] == ["false", "true", "true", "true"]


async def test_suppressed_probe_resumes(h: Harness) -> None:
    timing = _gated(h)
    client = FakeAlertClient()

    def refuse() -> None:
        raise RecipientNotAllowed

    d = h.make(FakeTransport([_fail("quota"), refuse]), alert=client)
    _start(d, "m1")
    await _spin(30)
    await timing.release()
    await _settle(d)
    await _spin()
    assert h.status("m1") == "suppressed"
    assert d.sending_state().kind == "ok"
    assert client.events == ["paused:quota", "resumed:quota"]


async def test_internal_error_on_probe_ends_the_pause(h: Harness) -> None:
    timing = _gated(h)
    client = FakeAlertClient()

    def boom() -> None:
        raise RuntimeError(f"internal {SENTINEL}")

    d = h.make(FakeTransport([_fail("quota"), boom]), alert=client)
    _start(d, "m1")
    await _spin(30)
    await timing.release()
    await _settle(d)
    await _spin()
    record = h.store.get("m1")
    assert record is not None
    assert (record.status, record.last_error_kind) == ("failed", "internal")
    assert d.sending_state().kind == "ok"
    assert client.events == ["paused:quota", "resumed:quota"]
    assert d.submit(_mail("m2")) == "queued"


async def test_internal_error_right_after_entering_pause_ends_it(h: Harness) -> None:
    timing = _gated(h)
    d = h.make(FakeTransport([_fail("quota"), None]))

    def boom(alert: Alert) -> None:
        raise RuntimeError(f"internal {SENTINEL}")

    d._alert = boom  # type: ignore[method-assign]  # raises inside `_enter_pause`, deadline ahead
    _start(d, "m1")
    await _spin(30)
    assert h.status("m1") == "failed"
    assert d.sending_state().kind == "ok"  # a final outcome ends the pause: no stuck 503
    assert d.submit(_mail("m2")) == "queued"
    await timing.release()


async def test_resume_raising_still_fails_the_mail_and_logs_it(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    timing = _gated(h)
    d = h.make(FakeTransport([_fail("quota"), None]))

    def boom(alert: Alert) -> None:
        raise RuntimeError(f"internal {SENTINEL}")

    d._alert = boom  # type: ignore[method-assign]  # raises in `_enter_pause` and in `_resume`
    _start(d, "m1")
    await _spin(30)
    await timing.release()
    assert h.status("m1") == "failed"
    assert _lines(caplog, "mail_failed") == [
        "mail_failed id=m1 type=T_TYPE app=app kind=internal exc_type=RuntimeError"
    ]


async def test_transient_probe_exhausted_resumes(h: Harness) -> None:
    timing = _gated(h)
    client = FakeAlertClient()
    d = h.make(FakeTransport([_fail("quota")] + [_fail("transient")] * 3), alert=client)
    _start(d, "m1")
    await _spin(30)
    await timing.release()
    await _settle(d)
    await _spin()
    assert h.status("m1") == "failed"
    assert d.sending_state().kind == "ok"
    assert client.events == ["paused:quota", "resumed:quota"]


async def test_new_outage_after_resume_alerts_again(h: Harness) -> None:
    client = FakeAlertClient()
    d = h.make(FakeTransport([_fail("quota"), None, _fail("auth", 535), None]), alert=client)
    _start(d, "m1", "m2")
    await _settle(d)
    await _spin()
    assert client.events == ["paused:quota", "resumed:quota", "paused:auth", "resumed:auth"]


async def test_one_alert_per_outage_many_queued(h: Harness) -> None:
    client = FakeAlertClient()
    d = h.make(FakeTransport([_fail("quota")] * 4), alert=client)  # 1 pause + 3 repeat cycles
    _start(d, *[f"m{i}" for i in range(50)])
    await _settle(d)
    await _spin()
    assert client.events == ["paused:quota", "resumed:quota"]
    assert all(h.status(f"m{i}") == "sent" for i in range(50))


async def test_submit_raises_sending_paused_mid_pause(h: Harness) -> None:
    timing = _gated(h)
    d = h.make(FakeTransport([_fail("quota")]))
    _start(d, "m1")
    await _spin(30)
    with pytest.raises(SendingPaused) as exc:
        d.submit(_mail("m2"))
    assert (exc.value.reason, exc.value.retry_after) == ("quota", 3600)
    timing.t += 100.5
    state = d.sending_state()
    assert state.kind == "paused" and state.retry_after == 3500
    assert state.paused_until == NOW + timedelta(hours=1)
    with pytest.raises(SendingPaused) as exc2:
        d.submit(_mail("m2"))
    assert exc2.value.retry_after == 3500
    timing.t += 10_000  # past the deadline, the probe still running: the standard 30 s
    state = d.sending_state()
    assert state.retry_after == RETRY_AFTER_SECONDS
    assert state.paused_until == NOW + timedelta(seconds=RETRY_AFTER_SECONDS)
    with pytest.raises(SendingPaused) as exc3:
        d.submit(_mail("m2"))
    assert exc3.value.retry_after == RETRY_AFTER_SECONDS


async def test_paused_submit_does_not_enqueue_or_record(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    _gated(h)
    d = h.make(FakeTransport([_fail("quota")]))
    _start(d, "m1")
    await _spin(30)
    size = d._queue.qsize()
    with pytest.raises(SendingPaused):
        d.submit(_mail("m2"))
    assert d._queue.qsize() == size
    assert h.store.get("m2") is None
    assert _lines(caplog, "mail_queued") == ["mail_queued id=m1 type=T_TYPE app=app"]


async def test_closed_beats_paused(h: Harness) -> None:
    _gated(h)
    d = h.make(FakeTransport([_fail("quota")]))
    _start(d, "m1")
    await _spin(30)
    await d.aclose(timeout=0)
    with pytest.raises(DispatcherClosed):
        d.submit(_mail("m2"))


async def test_too_large_beats_paused(h: Harness) -> None:
    from app.delivery.dispatcher import MessageTooLarge

    _gated(h)
    d = h.make(FakeTransport([_fail("quota")]))
    _start(d, "m1")
    await _spin(30)
    with pytest.raises(MessageTooLarge):
        d.submit(_mail("m2", body="x" * (600 * 1024)))


async def test_paused_beats_queue_full(h: Harness) -> None:
    _gated(h)
    d = h.make(FakeTransport([_fail("quota")]), max_size=1)
    _start(d, "m1")
    await _spin(30)
    d._queue.put_nowait((1, 99, _mail("m2")))  # the queue is now at max
    with pytest.raises(SendingPaused):
        d.submit(_mail("m3"))
    await d.aclose(timeout=0)  # no pause: the same submit would be QueueFull


async def test_failing_alert_keeps_pause_and_worker(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    timing = _gated(h)
    client = FakeAlertClient("raise")
    d = h.make(FakeTransport([_fail("quota"), None]), alert=client)
    _start(d, "m1")
    await _spin(30)
    assert d.sending_state().kind == "paused"
    assert _lines(caplog, "alert_failed") == ["alert_failed event=paused exc_type=RuntimeError"]
    await timing.release()
    await _settle(d)
    assert h.status("m1") == "sent"
    assert SENTINEL not in caplog.text
    assert all(r.exc_info is None for r in caplog.records)


ZALO_TOKEN = "SENTINEL-TOKEN-" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5"
ZALO_CHAT = "SENTINEL-CHAT"


def _zalo_500(request: httpx.Request) -> httpx.Response:
    return httpx.Response(500, text=f"{ZALO_CHAT} {ZALO_TOKEN}")


def _zalo_not_ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"ok": False, "description": ZALO_CHAT})


def _zalo_timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout(f"{request.url} {ZALO_CHAT}")


def _zalo_connect(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError(f"{request.url} {ZALO_CHAT}")


@pytest.mark.parametrize(
    ("handler", "fields"),
    [
        (_zalo_500, "http_status=500 exc_type=AlertDeliveryError"),
        (_zalo_not_ok, "exc_type=ZaloNotOk"),
        (_zalo_timeout, "exc_type=ReadTimeout"),
        (_zalo_connect, "exc_type=ConnectError"),
    ],
)
async def test_zalo_failure_kind_is_logged_and_pause_kept(
    h: Harness,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
    handler: Callable[[httpx.Request], httpx.Response],
    fields: str,
) -> None:
    timing = _gated(h)
    zalo = ZaloAlertClient(
        SecretStr(ZALO_TOKEN),
        SecretStr(ZALO_CHAT),
        "production",
        transport=httpx.MockTransport(handler),
    )
    d = h.make(FakeTransport([_fail("quota"), None, None]), alert=zalo)
    _start(d, "m1", "m2")
    await _spin(30)
    assert d.sending_state().kind == "paused"  # the failed alert did not touch the pause
    assert _lines(caplog, "alert_failed") == [f"alert_failed event=paused {fields}"]
    await timing.release()
    await _settle(d)
    await _spin(30)
    assert (h.status("m1"), h.status("m2")) == ("sent", "sent")  # the queue still ran
    assert d.sending_state().kind == "ok"
    assert _lines(caplog, "alert_failed") == [
        f"alert_failed event=paused {fields}",
        f"alert_failed event=resumed {fields}",
    ]
    out = capsys.readouterr()
    assert "SENTINEL" not in caplog.text + out.out + out.err
    await zalo.aclose()


async def test_hanging_alert_does_not_block_worker_or_shutdown(h: Harness) -> None:
    timing = _gated(h)
    client = FakeAlertClient("hang")
    d = h.make(FakeTransport([_fail("quota"), None]), alert=client)
    _start(d, "m1")
    await _spin(30)
    await timing.release()
    await _settle(d)
    assert h.status("m1") == "sent"
    tasks = list(d._alert_tasks)
    assert tasks and not any(t.done() for t in tasks)
    await asyncio.wait_for(d.aclose(0), 1)
    assert all(t.done() for t in tasks)
    assert not d._alert_tasks


async def test_alert_that_swallows_cancel_does_not_hang_shutdown(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dispatcher_module, "ALERT_CANCEL_SECONDS", 0.05)
    stop = asyncio.Event()

    class Stubborn(FakeAlertClient):
        async def notify(self, alert: Alert) -> None:
            while not stop.is_set():
                try:
                    await stop.wait()
                except asyncio.CancelledError:  # swallowed on purpose
                    await asyncio.sleep(0.01)

    timing = _gated(h)
    d = h.make(FakeTransport([_fail("quota"), None]), alert=Stubborn())
    _start(d, "m1")
    await _spin(30)
    await timing.release()
    await _settle(d)
    started = time.monotonic()
    await asyncio.wait_for(d.aclose(0), 2)
    assert time.monotonic() - started < 1
    stop.set()
    await _spin(30)


async def test_alert_timeout_is_logged(
    h: Harness, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dispatcher_module, "ALERT_TIMEOUT_SECONDS", 0.01)
    _gated(h)
    d = h.make(FakeTransport([_fail("quota")]), alert=FakeAlertClient("hang"))
    _start(d, "m1")
    await asyncio.sleep(0.1)
    assert _lines(caplog, "alert_failed") == ["alert_failed event=paused exc_type=TimeoutError"]


async def test_alerts_are_ordered(h: Harness) -> None:
    timing = _gated(h)
    client = FakeAlertClient()
    client.gate = asyncio.Event()  # the `paused` alert is slow
    d = h.make(FakeTransport([_fail("quota"), None]), alert=client)
    _start(d, "m1")
    await _spin(30)
    await timing.release()
    await _settle(d)
    await _spin()
    assert client.alerts == []  # `resumed` is queued behind the slow `paused`
    client.gate.set()
    await _spin()
    assert client.events == ["paused:quota", "resumed:quota"]


async def test_alert_skipped_logged_once_without_client(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    d = h.make(FakeTransport([_fail("quota"), None, _fail("quota"), None]))
    _start(d, "m1", "m2")
    await _settle(d)
    assert _lines(caplog, "alert_skipped") == ["alert_skipped reason=not_configured"]
    assert d._alert_tasks == set()


async def test_alert_never_carries_mail_content(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    timing = _gated(h)
    client = FakeAlertClient()
    FakeSMTP.instances = []
    FakeSMTP.fail = {
        "send_message": smtplib.SMTPDataError(550, f"5.4.5 limit for <{ADDRESS}>".encode())
    }
    try:
        d = h.make(_mailpit(), alert=client)
        _start(d, "m1")
        for _ in range(100):
            await asyncio.sleep(0.01)
            if client.alerts:
                break
        FakeSMTP.fail = {}
        assert d.sending_state().kind == "paused"
        with pytest.raises(SendingPaused) as exc:
            d.submit(_mail("m2"))
        blob = " ".join(
            [
                repr(client.alerts),
                *(alert_text(a, "production") for a in client.alerts),
                caplog.text,
                repr(h.store.get("m1")),
                repr(d.sending_state()),
                str(exc.value) + repr(exc.value),
            ]
        )
        assert SENTINEL not in blob
        assert ADDRESS not in blob
        await timing.release()
        await _settle(d)
    finally:
        FakeSMTP.fail = {}


async def test_aclose_during_pause_skips_drain(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    _gated(h)
    d = h.make(FakeTransport([_fail("quota")]))
    _start(d, "m1", "m2", "m3")
    await _spin(30)
    started = time.monotonic()
    await d.aclose(5.0)
    assert time.monotonic() - started < 1
    assert [h.status(i) for i in ("m1", "m2", "m3")] == ["dropped"] * 3
    assert _lines(caplog, "mail_dropped") == ["mail_dropped reason=shutdown count=3"]


async def test_drop_skips_final_records_during_pause(
    h: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    _gated(h)
    d = h.make(FakeTransport([_fail("quota")]))
    _start(d, "m1", "m2", "m3")
    await _spin(30)
    h.store.update("m3", status="failed")
    await d.aclose(5.0)
    assert (h.status("m1"), h.status("m2"), h.status("m3")) == ("dropped", "dropped", "failed")
    assert _lines(caplog, "mail_dropped") == ["mail_dropped reason=shutdown count=2"]


async def test_stray_cancel_during_pause_reports_stopped(h: Harness) -> None:
    _gated(h)
    d = h.make(FakeTransport([_fail("quota")]))
    _start(d, "m1", "m2")
    await _spin(30)
    assert d._worker is not None
    d._worker.cancel()
    await _spin(30)
    assert d.sending_state().kind == "stopped"
    assert (h.status("m1"), h.status("m2")) == ("dropped", "dropped")
    with pytest.raises(DispatcherClosed):
        d.submit(_mail("m4"))


def test_state_ok_before_start() -> None:
    d = Dispatcher(FakeTransport(), status=StatusStore(now=lambda: NOW), msgid_domain="x.test")
    assert d.sending_state().kind == "ok"
