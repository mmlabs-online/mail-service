"""In-memory priority dispatcher: one worker, paced, inline retry, bounded shutdown drain.

Nothing is persisted (M8). Memory: with the 512 KiB per-message cap the queue can hold about
1 001 x 512 KiB (~0.5 GiB serialised) in the worst case; a live `EmailMessage` is 2-3x its
serialised size, so plan for about 1-1.5 GiB resident in the worst case. The HTTP layer adds
its own body limit, which is the real bound.

R1: `_log` is the only log path. It never receives the recipient or the message, and no
exception object is stored, printed or logged (their text and context can quote the recipient).
"""

import asyncio
import contextlib
import itertools
import logging
import math
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime, make_msgid
from typing import Literal

from app.core.errors import RETRY_AFTER_SECONDS
from app.delivery.alerts import Alert, AlertClient
from app.delivery.allowlist import AllowlistTransport, RecipientNotAllowed, recipient_allowed
from app.delivery.errors import DeliveryErrorKind, MailDeliveryError
from app.delivery.mail import OutboundMail
from app.delivery.status import StatusRecord, StatusStore
from app.delivery.transports import Transport

logger = logging.getLogger(__name__)

QUEUE_MAX = 1000
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = (2.0, 8.0)
JITTER = 0.2
PACING_SECONDS = 1.0
MAX_MESSAGE_BYTES = 512 * 1024
SHUTDOWN_DRAIN_SECONDS = 5.0
PAUSE_SECONDS = 3600.0
ALERT_TIMEOUT_SECONDS = 10.0
ALERT_CANCEL_SECONDS = 1.0  # shutdown waits this long for cancelled alert tasks
_RANK = {"high": 0, "normal": 1}


class QueueFull(Exception):
    def __init__(self) -> None:
        super().__init__("queue full")


class DispatcherClosed(QueueFull):
    def __init__(self) -> None:
        Exception.__init__(self, "dispatcher closed")


class MessageTooLarge(ValueError):
    """The serialised message is over `MAX_MESSAGE_BYTES`; the text never names the message."""


class SendingPaused(Exception):
    """Sending is paused after a Gmail quota/auth refusal; not a `QueueFull`."""

    def __init__(self, reason: Literal["quota", "auth"], retry_after: int) -> None:
        super().__init__("sending paused")
        self.reason: Literal["quota", "auth"] = reason
        self.retry_after = retry_after


@dataclass
class _Pause:
    reason: Literal["quota", "auth"]
    until_mono: float
    until_dt: datetime


@dataclass(frozen=True)
class SendingState:
    kind: Literal["ok", "paused", "stopped"]
    reason: Literal["quota", "auth"] | None = None
    paused_until: datetime | None = None
    retry_after: int | None = None


class Dispatcher:
    def __init__(
        self,
        transport: Transport,
        *,
        status: StatusStore,
        msgid_domain: str,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        rand: Callable[[], float] = random.random,  # jitter only, not security
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        max_size: int = QUEUE_MAX,
        allowlist: frozenset[str] | None = None,
        alert: AlertClient | None = None,
        app_env: str = "local",
    ) -> None:
        # With an allowlist the dispatcher only ever holds the wrapper (D6, R5).
        self._allowlist = allowlist
        self._transport: Transport = (
            AllowlistTransport(transport, allowlist) if allowlist is not None else transport
        )
        self._status = status
        self._msgid_domain = msgid_domain
        self._clock = clock
        self._sleep = sleep
        self._rand = rand
        self._now = now
        self._queue: asyncio.PriorityQueue[tuple[int, int, OutboundMail]] = asyncio.PriorityQueue(
            maxsize=max_size
        )
        self._seq = itertools.count()
        self._closing = False
        self._stopped = False  # the worker ended outside `aclose` (a stray cancel)
        self._worker: asyncio.Task[None] | None = None
        self._in_flight: tuple[str, str, str] | None = None  # (id, type, app), never the mail
        self._last_call = float("-inf")
        self._pause: _Pause | None = None  # set and cleared only by the worker
        self._alert_client = alert
        self._app_env = app_env
        self._alert_lock = asyncio.Lock()  # alerts go out in order
        self._alert_tasks: set[asyncio.Task[None]] = set()
        self._alert_skipped_logged = False

    def _accepting(self) -> bool:
        return not (
            self._closing or self._stopped or (self._worker is not None and self._worker.done())
        )

    def _remaining(self, pause: _Pause) -> int:
        left = pause.until_mono - self._clock()
        if left <= 0:  # past the deadline, the probe (or its transient retry) is still running
            return RETRY_AFTER_SECONDS
        return min(int(PAUSE_SECONDS), math.ceil(left))

    def sending_state(self) -> SendingState:
        if not self._accepting():
            return SendingState("stopped")
        pause = self._pause
        if pause is None:
            return SendingState("ok")
        overdue = pause.until_mono <= self._clock()  # one clock read for both values
        retry_after = RETRY_AFTER_SECONDS if overdue else self._remaining(pause)
        until = pause.until_dt
        if overdue:  # an overdue deadline would mislead: next check
            until = self._now() + timedelta(seconds=retry_after)
        return SendingState("paused", pause.reason, until, retry_after)

    def submit(self, mail: OutboundMail) -> Literal["queued", "suppressed"]:
        """Synchronous (no await). Raises `QueueFull` (or closed), `SendingPaused`, `ValueError`."""
        if not self._accepting():
            raise DispatcherClosed
        if mail.id in self._status:
            raise ValueError("duplicate message id")
        size: int | None
        try:
            size = len(mail.message.as_bytes())
        except Exception:  # the error text can quote header values
            size = None
        if size is None:  # raised outside the handler: no __context__
            raise ValueError("message not serialisable")
        if size > MAX_MESSAGE_BYTES:
            raise MessageTooLarge("message too large")
        if self._pause is not None:
            raise SendingPaused(self._pause.reason, self._remaining(self._pause))
        if self._allowlist is not None and not recipient_allowed(mail.to, self._allowlist):
            self._status.add(
                StatusRecord(
                    id=mail.id,
                    type=mail.type,
                    app=mail.app,
                    status="suppressed",
                    attempts=0,
                    last_error_kind=None,
                    created_at=self._now(),
                    sent_at=None,
                )
            )
            self._log(logging.INFO, "mail_suppressed", mail)
            return "suppressed"
        msg = mail.message
        if msg["Message-ID"] is None:
            msg["Message-ID"] = make_msgid(domain=self._msgid_domain)
        if msg["Date"] is None:
            msg["Date"] = format_datetime(self._now())
        full = False
        try:
            self._queue.put_nowait((_RANK[mail.priority], next(self._seq), mail))
        except asyncio.QueueFull:
            full = True
        if full:
            self._log(logging.WARNING, "mail_dropped", mail, reason="queue_full")
            raise QueueFull from None
        self._status.add(
            StatusRecord(
                id=mail.id,
                type=mail.type,
                app=mail.app,
                status="queued",
                attempts=0,
                last_error_kind=None,
                created_at=self._now(),
                sent_at=None,
            )
        )
        self._log(logging.INFO, "mail_queued", mail)
        return "queued"

    def start(self) -> None:
        if self._worker is None and not self._closing and not self._stopped:
            self._worker = asyncio.create_task(self._run(), name="mail-dispatcher")
            self._worker.add_done_callback(self._on_worker_done)

    def _on_worker_done(self, task: "asyncio.Task[None]") -> None:
        """The worker died on its own: stop accepting, log the type only, release the mail."""
        if task.cancelled():
            if self._closing:  # `aclose`'s own cancel
                return
            self._stopped = True
            ref, self._in_flight = self._in_flight, None
            # `dropped`: the in-flight mail may have been sent (§7.2); the queue is released too
            self._drop_all(ref[0] if ref is not None else None)
            self._log(logging.ERROR, "dispatcher_stopped", exc_type="CancelledError")
            self._worker = None  # the cancelled task's traceback holds the mail
            return
        exc = task.exception()  # marks it retrieved, so asyncio never logs its message
        if exc is None:
            return
        name = type(exc).__qualname__
        del exc
        self._closing = True
        ref, self._in_flight = self._in_flight, None
        if ref is None:
            self._log(logging.ERROR, "dispatcher_stopped", exc_type=name)
        else:
            record = self._status.get(ref[0])
            if record is not None and record.status == "queued":
                self._status.update(ref[0], status="failed", last_error_kind="internal")
            self._log(logging.ERROR, "mail_failed", ref, kind="internal", exc_type=name)
        self._worker = None  # the task keeps its traceback, and so the mail, alive

    async def aclose(
        self,
        timeout: float = SHUTDOWN_DRAIN_SECONDS,  # noqa: ASYNC109  # drain budget for wait_for
    ) -> None:
        """Stop accepting, drain for up to `timeout`, then drop what is left. Idempotent.

        A send already running in a thread may still deliver after this, so a mail marked
        `dropped` may have been sent.
        """
        self._closing = True
        worker, self._worker = self._worker, None  # a finished task keeps its traceback alive
        try:
            # During a pause nothing can be sent, so there is nothing to drain.
            if worker is not None and not worker.done() and self._pause is None:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self._queue.join(), timeout)
        finally:
            try:
                if worker is not None and not worker.done():
                    worker.cancel()  # also interrupts a backoff sleep longer than the drain
                    # gather, not suppress(CancelledError): a cancel aimed at us still propagates
                    await asyncio.gather(worker, return_exceptions=True)
            finally:
                del worker
                # Read after the worker ended: a task that ended cancelled keeps `_in_flight`
                # set, also when a stray cancel landed during the drain.
                ref, self._in_flight = self._in_flight, None
                self._drop_all(ref[0] if ref is not None else None)
                await self._cancel_alerts()

    async def _cancel_alerts(self) -> None:
        tasks = list(self._alert_tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            # `wait`, not `gather`: a client that swallows the cancel must not hang shutdown
            await asyncio.wait(tasks, timeout=ALERT_CANCEL_SECONDS)

    def _drop_all(self, in_flight_id: str | None) -> None:
        dropped = 0
        if in_flight_id is not None:
            dropped += self._drop(in_flight_id)
        while True:
            try:
                item = self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break
            self._queue.task_done()
            dropped += self._drop(item[2].id)
            del item
        if dropped:
            self._log(logging.WARNING, "mail_dropped", reason="shutdown", count=dropped)

    def _drop(self, mail_id: str) -> int:
        record = self._status.get(mail_id)
        if record is None or record.status != "queued":
            return 0
        self._status.update(mail_id, status="dropped")
        return 1

    async def _run(self) -> None:
        while True:
            item = await self._queue.get()
            mail = item[2]
            del item
            self._in_flight = (mail.id, mail.type, mail.app)
            failure: str | None = None
            try:
                await self._process(mail)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # the worker must never die
                failure = type(exc).__qualname__
            finally:
                self._queue.task_done()
            if failure is not None:
                with contextlib.suppress(Exception):  # bookkeeping must not end the loop
                    pause = self._pause
                    if pause is not None and pause.until_mono <= self._clock():
                        self._resume()  # a final outcome (Q65) ends a probe's pause; an error
                        # right after entering a pause (deadline ahead) keeps it (fail closed)
                    record = self._status.get(mail.id)
                    if record is not None and record.status == "queued":
                        self._status.update(mail.id, status="failed", last_error_kind="internal")
                    self._log(
                        logging.WARNING, "mail_failed", mail, kind="internal", exc_type=failure
                    )
            self._in_flight = None  # stays set if the task dies: the done-callback reads it
            del mail

    async def _process(self, mail: OutboundMail) -> None:
        record = self._status.get(mail.id)
        if record is None or record.status != "queued":
            return
        attempt = 0  # every transport call, reported in `attempts`
        transient = 0  # the retry budget: quota/auth pauses do not count (Q69)
        while True:
            pause = self._pause
            if pause is not None:  # the single pause check; this mail is the probe after it
                while (remaining := pause.until_mono - self._clock()) > 0:
                    await self._sleep(remaining)
            wait = PACING_SECONDS - (self._clock() - self._last_call)
            if wait > 0:
                await self._sleep(wait)
            self._last_call = self._clock()
            attempt += 1
            kind: DeliveryErrorKind | None = None
            code: int | None = None
            suppressed = False
            try:
                # No timeout wrapper: the SMTP timeout is the only one, and a normal return is
                # `sent` even if QUIT failed afterwards.
                await self._transport.send(mail)
            except MailDeliveryError as exc:
                kind, code = exc.kind, exc.smtp_code
            except RecipientNotAllowed:  # the wrapper refused before any send: never retried
                suppressed = True
            if kind in ("quota", "auth"):
                # Kept queued, not failed: the same mail is the next probe.
                self._status.update(mail.id, attempts=attempt, last_error_kind=kind)
                self._enter_pause(kind)
                transient = 0  # quota/auth shows the connection works: a fresh budget per probe
                continue
            if suppressed:
                self._resume()  # a final outcome ends the pause (Q65)
                self._status.update(mail.id, status="suppressed")
                self._log(logging.INFO, "mail_suppressed", mail)
                return
            if kind is None:
                self._resume()
                self._status.update(mail.id, status="sent", attempts=attempt, sent_at=self._now())
                self._log(logging.INFO, "mail_sent", mail, attempt=attempt)
                return
            if kind == "transient":
                transient += 1
                if transient < MAX_ATTEMPTS:
                    self._status.update(mail.id, attempts=attempt, last_error_kind=kind)
                    self._log(logging.INFO, "mail_retry", mail, attempt=attempt, smtp_code=code)
                    delay = BACKOFF_SECONDS[transient - 1] * (1 + JITTER * (2 * self._rand() - 1))
                    await self._sleep(delay)
                    continue  # a transient answer keeps the pause: sending is not shown to work
            self._resume()
            self._status.update(mail.id, status="failed", attempts=attempt, last_error_kind=kind)
            self._log(
                logging.WARNING, "mail_failed", mail, attempt=attempt, smtp_code=code, kind=kind
            )
            return

    def _enter_pause(self, reason: Literal["quota", "auth"]) -> None:
        until_mono = self._clock() + PAUSE_SECONDS
        until_dt = self._now() + timedelta(seconds=PAUSE_SECONDS)
        pause = self._pause
        if pause is not None:  # a probe failed again: extend silently, no new alert
            pause.reason, pause.until_mono, pause.until_dt = reason, until_mono, until_dt
        else:
            self._pause = _Pause(reason, until_mono, until_dt)  # state first, then the alert
        self._log(
            logging.WARNING,
            "mail_paused",
            reason=reason,
            until=until_dt.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
            repeat="true" if pause is not None else "false",
        )
        if pause is None:
            self._alert(Alert("paused", reason, until_dt))

    def _resume(self) -> None:
        pause, self._pause = self._pause, None
        if pause is None:
            return
        self._log(logging.INFO, "mail_resumed", reason=pause.reason)
        self._alert(Alert("resumed", pause.reason))

    def _alert(self, alert: Alert) -> None:
        if self._alert_client is None:
            if not self._alert_skipped_logged:
                self._alert_skipped_logged = True
                self._log(logging.INFO, "alert_skipped", reason="not_configured")
            return
        task = asyncio.create_task(self._send_alert(self._alert_client, alert))
        self._alert_tasks.add(task)
        task.add_done_callback(self._alert_tasks.discard)

    async def _send_alert(self, client: AlertClient, alert: Alert) -> None:
        """Never touches the pause; a failure is logged by class name only (R1)."""
        async with self._alert_lock:
            name: str | None = None
            status: int | None = None
            try:
                async with asyncio.timeout(ALERT_TIMEOUT_SECONDS):
                    await client.notify(alert)
            except Exception as exc:
                name = type(exc).__qualname__
                detail = getattr(exc, "exc_type", None)  # `AlertDeliveryError`: a class name or
                if isinstance(detail, str):  # fixed token, never text from the response (R1)
                    name = detail
                raw = getattr(exc, "http_status", None)
                status = raw if isinstance(raw, int) else None
                del exc
            if name is None:
                self._log(logging.INFO, "alert_sent", alert_event=alert.event)
            else:
                self._log(
                    logging.WARNING,
                    "alert_failed",
                    alert_event=alert.event,
                    http_status=status,
                    exc_type=name,
                )

    def _log(
        self,
        level: int,
        event: str,
        mail: OutboundMail | tuple[str, str, str] | None = None,
        *,
        attempt: int | None = None,
        smtp_code: int | None = None,
        reason: Literal["shutdown", "queue_full", "quota", "auth", "not_configured"] | None = None,
        until: str | None = None,
        repeat: Literal["true", "false"] | None = None,
        alert_event: Literal["paused", "resumed"] | None = None,
        http_status: int | None = None,
        count: int | None = None,
        kind: str | None = None,
        exc_type: str | None = None,
    ) -> None:
        fields: list[tuple[str, object]] = []
        if mail is not None:
            ident = (mail.id, mail.type, mail.app) if isinstance(mail, OutboundMail) else mail
            fields += [("id", ident[0]), ("type", ident[1]), ("app", ident[2])]
        fields += [
            ("attempt", attempt),
            ("smtp_code", smtp_code),
            ("reason", reason),
            ("until", until),
            ("repeat", repeat),
            ("event", alert_event),
            ("http_status", http_status),
            ("count", count),
            ("kind", kind),
            ("exc_type", exc_type),
        ]
        shown = [(k, v) for k, v in fields if v is not None]
        text = event + "".join(f" {k}=%s" for k, _ in shown)
        logger.log(level, text, *(v for _, v in shown))
