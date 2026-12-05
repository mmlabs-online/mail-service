Status: READY

# Plan — MAIL-003b: Dispatcher: in-memory priority queue, pacing, retry, drain, staging allowlist, status store, lifespan

> **Size:** the whole ticket is about 1 400 changed lines (≈ 500 app + ≈ 900 tests), well over the ~400-line guide.
> `## Split proposal` (question 16, default **yes**) splits it into **slice 1 = this plan** (the dispatcher core, `app/delivery/`
> only, ACs 1–3 and AC4 at dispatcher level, ≈ 1 000 lines, ~60 % tests) and **slice 2 = MAIL-003c** (allowlist, config
> gates, lifespan/wiring, logging handler: AC5 and AC4 end to end, ≈ 450 lines). Slice 2's design is settled in the
> Split proposal so its plan is mechanical. **If Ming answers "no split"**, the implementer builds both slices in this
> PR, using the Split proposal's slice-2 section as the rest of this plan.
> Every orchestrator default (questions 1–15) is listed under `## Blocking questions` with the slice it lands in.

## Scope summary
Ticket `## Scope` (quoted), with the slice that covers each line:
- "`PriorityQueue` (rank, sequence), max 1000, one worker, ≤ 1 mail/s; `submit()` returns `queued`/`suppressed`, raises `QueueFull`" — slice 1 (`suppressed` path: slice 2)
- "Retry 3 attempts 2 s / 8 s ±20 % inline; permanent → failed; quota/auth → failed until MAIL-005" — slice 1
- "Shutdown drain ≤ 5 s, `mail_dropped reason=shutdown count=N`; worker started from the FastAPI lifespan" — drain: slice 1; lifespan: slice 2
- "Staging allowlist: exact case-insensitive match at submit and before send; refused at startup if set in production" — slice 2
- "Status store (24 h, cap 10 000, no recipient field); log events `mail_suppressed`, `mail_dropped` (D2)" — slice 1 (`mail_suppressed`: slice 2)

Scope sources:
- spec §7.1: "In-memory priority queue (high before normal, then FIFO), max 1000, one worker, ≤ 1 mail/s." · "`transient` → up to 3 attempts, backoff 2 s / 8 s ±20 %. `permanent` → `failed`." · "Clean shutdown drains up to 5 s, then logs `mail_dropped reason=shutdown count=N`."
- spec §7.2: "Idempotency keys and message status: 24 h, bounded (oldest evicted first). Lost on restart." · "Nothing about a message (recipient, data, rendered body) is kept after it reaches a final state; status keeps only id, type, app, timestamps, attempts, error kind."
- spec §6.2 (status shape MAIL-004 will serve): "`{id, type, status, attempts, last_error_kind, created_at, sent_at}` … Status: `queued`, `sent`, `failed`, `dropped`, `suppressed`".
- spec §6.1: "`503 queue_full` | in-memory queue full (default 1000)".
- spec §7.4: "`mail_queued|mail_sent|mail_retry|mail_failed|mail_paused id= type= app= attempt= smtp_code=` only. Never address, data, link or SMTP reply text."
- spec §8: "staging | `mailpit` or `gmail` + `MAIL_RECIPIENT_ALLOWLIST` | anyone else → `suppressed`" (slice 2).
- `work/decisions.md` D2: "Add `mail_suppressed` (staging allowlist) and `mail_dropped` (shutdown, queue full) to spec §7.4's event list. Same fields only: id, type, app, attempt, SMTP code." (addendum for `reason`/`count`: question 5).
- Batch 2026-12-04-1 Q12 (accepted): "inline retry as ported; quota/auth → `failed` until MAIL-005; allowlist exact case-insensitive match, checked at submit and before send, refused if set in production; status store cap 10 000; new log events `mail_suppressed`/`mail_dropped` (D2)".
- Parent plan `work/tickets/MAIL-003/plan.md` → Split proposal, "Slice 2 design" (dispatcher interface, `(rank, seq, mail)`, injected clock and sleep, single pause check, status record written in the same synchronous step as `put_nowait`, `OutboundMail` reference dropped at every final state, `new_message_id()`).
- MAIL-003 `review.md` follow-up: "keep 'delivered, then QUIT failed = sent' in the retry loop". `security-review.md` 💭: "MAIL-003b/005 workers log kind/code only and any error tracker disables local-variable capture."
- CLAUDE.md R1 (no leaks), R5 (no real mail outside production), R8 (stay inside the plan).

## Acceptance criteria → verification
Slice 1 (this plan). AC wording follows the defaults in questions 4 and 5.

| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | A `transient` error is attempted at most **3 times in total** (2 retries, backoff 2 s then 8 s, each ±20 %); `permanent`, `quota` and `auth` are not retried and end `failed` | `tests/test_delivery_dispatcher.py › test_transient_retried_then_sent` (attempts 3, sleeps `[2.0, 8.0]` at `rand=0.5`), `› test_transient_three_times_fails` (3 transport calls, `failed`, `last_error_kind="transient"`), `› test_backoff_jitter_bounds` (`rand=0` → `[1.6, 6.4]`, `rand=1` → `[2.4, 9.6]`), `› test_not_retried[permanent/quota/auth]` (1 call, `failed`, kind kept) |
| 2 | High-priority mail is sent before normal mail queued earlier; FIFO within a priority; ≤ 1 transport call per second (retries included) | `› test_high_priority_first` (submit N1, N2, H1 before `start()` → send order H1, N1, N2), `› test_pacing_one_per_second` (3 mails → pacing sleeps `[1.0, 1.0]` on the fake clock), `› test_pacing_counts_retries` |
| 3 | Logs carry only event, id, type, app, attempt, SMTP code (plus `reason`/`count` on `mail_dropped`, `kind`/`exc_type` on `mail_failed`: questions 5, 17); no address, data, link/token or SMTP reply text anywhere (sentinel test over every path) | `› test_sentinel_never_leaks[sent/retry/permanent/quota/auth/internal/queue_full/shutdown/duplicate/too_large/closed]`: the sentinel is in `to`, the subject, the body and in the `__context__` of the raised `MailDeliveryError`; asserts it is absent from `caplog.text`, from `repr()` of every status record, and from `str()`/`repr()` of every exception `submit` raises. `› test_log_keys_whitelist` parses every `mail_*` record and checks its keys ⊂ {`id`,`type`,`app`,`attempt`,`smtp_code`,`reason`,`count`,`kind`,`exc_type`}. `grep -nE "exc_info|logger\.exception|str\(exc|repr\(exc" app/delivery/dispatcher.py app/delivery/status.py` returns nothing. |
| 4 | (dispatcher level) `aclose()` with a non-empty queue returns within its timeout (default 5.0 s), marks the queued and in-flight mail `dropped`, logs one `mail_dropped reason=shutdown count=N`, and never calls the transport again for a cancelled item | `› test_aclose_drops_after_timeout` (blocking fake transport, 3 queued, `aclose(timeout=0.2)` returns in < 0.7 s, 4 records `dropped`, exactly one log line `count=4`, transport called once), `› test_aclose_default_timeout_is_5s` (`inspect.signature`), `› test_aclose_drains_when_fast` (queue empties inside the timeout → all `sent`, no `mail_dropped` line), `› test_aclose_interrupts_backoff` (an 8 s backoff does not delay `aclose(0.2)`), `› test_submit_after_aclose_raises_closed`. Lifespan wiring: slice 2. |
| 5 | (slice 2) Staging: a recipient outside the allowlist ends `suppressed`; the transport is never called | MAIL-003c (Split proposal). |
| — | The worker never dies; a mail's `OutboundMail` is released at its final state | `› test_worker_survives_unexpected_error` (fake raises `RuntimeError(SENTINEL)`, record `failed`/`internal`, the next mail is `sent`, sentinel absent from logs), `› test_outbound_mail_released_after_final_state[sent/failed/internal/dropped]` (`weakref.ref(mail)` dead after `del mail; gc.collect()` while the worker keeps running) |
| — | "Delivered, then QUIT failed" stays `sent` through the dispatcher | `› test_quit_failure_after_delivery_is_sent` (real `MailpitTransport` + `FakeSMTP` failing `quit` with 421: status `sent`, attempts 1, one `send_message`) |
| — | Whole slice | `make check` green; `docker build .` green (CI `docker` job if ghcr.io is blocked locally). |

## Ming verification after merge
None for slice 1: the dispatcher is not wired into the app until MAIL-003c, so nothing can send. (Slice 2 adds a Ming-todo:
set `MAIL_RECIPIENT_ALLOWLIST` in the staging deploy env before deploying it.)

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/delivery/ids.py` | create: `new_message_id() -> str` (`"msg_" + uuid4().hex`); `msgid_domain(mail_from: str \| None) -> str` (domain after the last `@`, lower-cased, must be non-empty ASCII without `<>` or whitespace, else `"localhost"`) | Parent Split proposal (ids); question 7 (Message-ID domain from `MAIL_FROM`, never the container hostname) | **High** |
| `app/delivery/status.py` | create: `MailStatus`, `ErrorKind`, `FINAL_STATES`, frozen/slotted `StatusRecord`, `StatusStore` (TTL 24 h, cap 10 000, evicts final records only) | Ticket scope "Status store"; spec §7.2, §6.2; question 9 | **High** |
| `app/delivery/dispatcher.py` | create: `QueueFull`, `DispatcherClosed(QueueFull)`, `Dispatcher` (`submit`, `start`, `aclose`, worker, retry, pacing, `_log`) | Ticket scope items 1–3, 5; ACs 1–4 | **High** |
| `tests/test_delivery_ids.py` | create | Pure helpers | no |
| `tests/test_delivery_status.py` | create | Pure store logic, eviction and TTL edge cases | no |
| `tests/test_delivery_dispatcher.py` | create | ACs 1–4, sentinel, weakref, QUIT integration | no |

No other file. Slice 1 does **not** touch `app/main.py`, `app/core/config.py`, `app/delivery/transports.py`,
`app/render/**`, `app/registry/**`, `pyproject.toml`, `Dockerfile` or any existing test. No new dependency.

## Data model / migration
None (M11: no database). In-memory structures only:
- `StatusRecord(id: str, type: str, app: str, status: MailStatus, attempts: int, last_error_kind: ErrorKind | None, created_at: datetime, sent_at: datetime | None)`, `@dataclass(frozen=True, slots=True)`. Exactly the §6.2 fields plus `app` (MAIL-004's own-app check). No recipient, subject, body or SMTP code field.
- `MailStatus = Literal["queued", "sent", "failed", "dropped", "suppressed"]`; `FINAL_STATES = frozenset({"sent", "failed", "dropped", "suppressed"})`.
- `ErrorKind = DeliveryErrorKind | Literal["internal"]`.

## API contract
None. No endpoint changes (MAIL-004 maps `QueueFull`/`DispatcherClosed` → 503 `queue_full`, and `StatusRecord` → `GET /v1/messages/{id}`).

## Tests to write
Fakes live in `tests/test_delivery_dispatcher.py`: `FakeTransport` (records `(mail.id, mail.message["Message-ID"])` per call; a script of outcomes per call: `None` = ok, a `MailDeliveryError`, an `Exception`, or `"block"` = `await asyncio.Event().wait()`), `FakeClock` (monotonic float), `fake_sleep` (records the delay, advances `FakeClock`, then `await asyncio.sleep(0)`), `rand` fixed at `0.5`. A `dispatcher` fixture always runs `await d.aclose(timeout=0)` in teardown (the test loop is session-scoped: a leaked worker breaks later tests). Mails are built with a sentinel address and sentinel token like `tests/test_delivery_transports.py › _msg`.

| Test (file › name) | Covers |
|---|---|
| `test_delivery_ids.py › test_new_message_id_format` | `msg_` + 32 hex chars; two calls differ |
| `test_delivery_ids.py › test_msgid_domain[...]` | `"a@mmlabs.online"` → `mmlabs.online`; `"A@MMLabs.Online"` → lower; `None`, `""`, `"no-at"`, `"a@"`, `"a@bad domain"`, `"a@xn--ü.vn"` (non-ASCII) → `"localhost"` |
| `test_delivery_status.py › test_record_fields_have_no_recipient` | `{f.name for f in fields(StatusRecord)}` equals exactly the 8 names above |
| `test_delivery_status.py › test_add_get_update` | add → get; `update(id, status="sent", attempts=1)` returns `True`, record replaced (frozen) |
| `test_delivery_status.py › test_add_duplicate_raises` | `ValueError("duplicate message id")`, text has no id |
| `test_delivery_status.py › test_update_missing_is_noop` | returns `False`, no exception, store unchanged |
| `test_delivery_status.py › test_ttl_prunes_final_on_write` | injected `now`: a final record older than 24 h is gone after the next `add`/`update`; a `queued` one of the same age is kept |
| `test_delivery_status.py › test_cap_evicts_oldest_final_only` | `cap=3`: queued, queued, sent, failed + one add → the oldest **final** (`sent`) goes; queued records stay; with only queued records the store grows past the cap |
| `test_delivery_status.py › test_defaults` | `ttl == timedelta(hours=24)`, `cap == 10_000` |
| `test_delivery_dispatcher.py › test_submit_returns_queued_and_records` | `"queued"`, record `queued`/attempts 0, one `mail_queued id= type= app=` line |
| `› test_submit_sets_message_id_and_date_once` | Absent headers → `Message-ID` ends with `@mmlabs.test>`, `Date` from the injected UTC `now`; caller-set headers kept; `socket.getfqdn` monkeypatched to raise is never called |
| `› test_retry_keeps_message_id` | Two transient failures then ok → the 3 recorded Message-IDs are equal (question 7; Gmail can dedupe) |
| `› test_submit_duplicate_id_raises` | Second `submit` with the same id → `ValueError`, queue size unchanged (question 15) |
| `› test_submit_too_large_raises` | Body > 512 KiB → `ValueError("message too large")`, no record, not queued (question 6) |
| `› test_queue_full` | 1000 submits (not started) then one more → `QueueFull`; no record for the 1001st; one `mail_dropped reason=queue_full id= type= app=` line |
| `› test_submit_after_aclose_raises_closed` | After `aclose()` starts → `DispatcherClosed`, which `isinstance(…, QueueFull)` (question 12); message `"dispatcher closed"` |
| `› test_high_priority_first` | AC2 |
| `› test_pacing_one_per_second` / `› test_pacing_counts_retries` | AC2 pacing |
| `› test_transient_retried_then_sent` / `› test_transient_three_times_fails` / `› test_backoff_jitter_bounds` / `› test_not_retried[...]` | AC1 |
| `› test_transient_after_data_is_retried` | A `MailDeliveryError("transient")` raised by the fake on the 1st call is retried (question 8: post-DATA timeout stays `transient`) |
| `› test_worker_survives_unexpected_error` | Catch-all (software-architect R-D, security Rec 9) |
| `› test_cancelled_error_propagates` | Cancel while a send blocks → worker task ends cancelled; no retry; transport called once |
| `› test_worker_skips_non_queued_record` | An item whose record is already final (forced) is not sent |
| `› test_outbound_mail_released_after_final_state[...]` | §7.2, security Rec 10 |
| `› test_aclose_drops_after_timeout` / `› test_aclose_default_timeout_is_5s` / `› test_aclose_drains_when_fast` / `› test_aclose_interrupts_backoff` / `› test_aclose_without_start` / `› test_aclose_idempotent` | AC4 at dispatcher level; `aclose_without_start` marks all queued `dropped` immediately |
| `› test_start_idempotent` | Second `start()` does not create a second worker |
| `› test_sentinel_never_leaks[...]` / `› test_log_keys_whitelist` | AC3 |
| `› test_quit_failure_after_delivery_is_sent` | QUIT rule at loop level (software-architect R-I). Imports `FakeSMTP`, `_mailpit`-style construction from `tests/test_delivery_transports.py` and resets `FakeSMTP.instances`/`fail` itself |

## Approach
1. **`app/delivery/ids.py`** (pure, stdlib only): `new_message_id()`, `msgid_domain()` as in the file table.
2. **`app/delivery/status.py`** (pure; imports only `app.delivery.errors.DeliveryErrorKind`):
   - `StatusStore(*, ttl: timedelta = timedelta(hours=24), cap: int = 10_000, now: Callable[[], datetime] = lambda: datetime.now(UTC))`, backed by an `OrderedDict[str, StatusRecord]` (insertion order = age).
   - `__contains__`, `get(id) -> StatusRecord | None`, `add(record)` (duplicate → `ValueError("duplicate message id")`), `update(id, **changes) -> bool` (`dataclasses.replace`; missing id → `False`).
   - `_prune()` on every `add`/`update`: walk from the oldest; drop final records older than `ttl`; then, while `len > cap`, drop the oldest **final** record. Never drop a non-final record, so the cap can be exceeded by at most the queue max + 1 (question 9). The walk stops once a pass removes nothing (bounded: ≤ ~1 001 non-final records).
3. **`app/delivery/dispatcher.py`** (imports `app.delivery.{mail,errors,status,transports.Transport}`; **never** `app.core.config`; software-architect R-A):
   - Constants: `QUEUE_MAX = 1000`, `MAX_ATTEMPTS = 3`, `BACKOFF_SECONDS = (2.0, 8.0)`, `JITTER = 0.2`, `PACING_SECONDS = 1.0`, `MAX_MESSAGE_BYTES = 512 * 1024`, `SHUTDOWN_DRAIN_SECONDS = 5.0`, `_RANK = {"high": 0, "normal": 1}` (works for both `Priority` types: software-architect Finding 5).
   - `class QueueFull(Exception)` with fixed message `"queue full"`; `class DispatcherClosed(QueueFull)` with `"dispatcher closed"`. No mail fields in either.
   - `Dispatcher(transport, *, status: StatusStore, msgid_domain: str, clock=time.monotonic, sleep=asyncio.sleep, rand=random.random, now=lambda: datetime.now(UTC), max_size=QUEUE_MAX)`. Builds `asyncio.PriorityQueue[tuple[int, int, OutboundMail]](maxsize=max_size)` (lazy loop binding on 3.12: safe without a running loop), `itertools.count()` for `seq`, `_closing = False`, `_worker: asyncio.Task[None] | None = None`, `_in_flight_id: str | None = None` (an **id**, never the mail), `_last_call = -inf`.
   - `submit(mail) -> Literal["queued", "suppressed"]`, **synchronous, no `await`**, in this order:
     1. `_closing` → raise `DispatcherClosed()`.
     2. `mail.id in status` → raise `ValueError("duplicate message id")`.
     3. `len(mail.message.as_bytes()) > MAX_MESSAGE_BYTES` → raise `ValueError("message too large")`.
     4. *(slice 2 inserts the allowlist check here.)*
     5. If absent: `msg["Message-ID"] = make_msgid(domain=self._msgid_domain)`; `msg["Date"] = format_datetime(self._now())`. Never call `make_msgid()` without `domain` (it calls `socket.getfqdn()`).
     6. `put_nowait((rank, next(seq), mail))`; on `asyncio.QueueFull` set a flag, then **outside** the `except`: `_log(WARNING, "mail_dropped", mail, reason="queue_full")` and `raise QueueFull() from None`. No record is written.
     7. `status.add(StatusRecord(..., status="queued", attempts=0, created_at=now))` in the same synchronous step; `_log(INFO, "mail_queued", mail)`; return `"queued"`.
   - `start()`: if no worker, `self._worker = asyncio.create_task(self._run(), name="mail-dispatcher")`.
   - `_run()` loop: `item = await queue.get()`; `mail = item[2]; del item`; `self._in_flight_id = mail.id`; `try: await self._process(mail)` / `except CancelledError: raise` / `except Exception as exc: name = type(exc).__qualname__` then, **after** the block, mark `failed` with `last_error_kind="internal"` (only if still `queued`) and `_log(WARNING, "mail_failed", …, kind="internal", exc_type=name)` / `finally: self._in_flight_id = None; del mail` (guard with a sentinel so `del` is safe); `queue.task_done()`. Never `exc_info`, `logger.exception`, `str(exc)`, `repr(exc)`, never keep `exc` past its block (software-architect Finding 8, security Rec 9).
   - `_process(mail)`:
     - If `status.get(mail.id)` is missing or not `queued` → return (security Rec 8).
     - For `attempt` in `1..MAX_ATTEMPTS`:
       - `# MAIL-005: the single pause check goes here.` (one marked line, no hook abstraction).
       - Pacing: `wait = PACING_SECONDS - (clock() - _last_call)`; if `wait > 0`: `await sleep(wait)`. Then `_last_call = clock()`.
       - `await self._transport.send(mail)` **directly**: never wrapped in `wait_for`/`asyncio.timeout` (the SMTP 15 s timeout is the only one; security Rec 6). A normal return means `sent`, with no further check (QUIT rule, software-architect Finding 1).
       - `except MailDeliveryError as exc: kind, code = exc.kind, exc.smtp_code` (copy only these two).
       - ok → `update(status="sent", attempts=attempt, sent_at=now())`, `_log(INFO, "mail_sent", attempt=)`, return.
       - `transient` and `attempt < MAX_ATTEMPTS` → `update(attempts=attempt, last_error_kind=kind)`, `_log(INFO, "mail_retry", attempt=, smtp_code=)`, `await sleep(BACKOFF_SECONDS[attempt-1] * (1 + JITTER * (2 * rand() - 1)))`, continue.
       - otherwise (`permanent`, `quota`, `auth`, or the 3rd `transient`) → `update(status="failed", attempts=attempt, last_error_kind=kind)`, `_log(WARNING, "mail_failed", attempt=, smtp_code=, kind=)`, return.
   - `aclose(timeout: float = SHUTDOWN_DRAIN_SECONDS)`: idempotent. Set `_closing = True`. If a worker runs: `with contextlib.suppress(TimeoutError): await asyncio.wait_for(queue.join(), timeout)`; then `worker.cancel()` and `with suppress(CancelledError): await worker` (cancelling also interrupts a backoff sleep longer than the drain, security Rec 16). Then collect the in-flight id (if its record is still `queued`) and every item left (`get_nowait` + `task_done`), mark each `dropped`, drop the references, and if `N > 0` log once `mail_dropped reason=shutdown count=N` (aggregate line: no id/type/app). Docstring: a send already running in a thread may still deliver after this, so a `dropped` mail may have been sent (ticket technical note).
   - `_log(level, event, mail: OutboundMail | None = None, *, attempt: int | None = None, smtp_code: int | None = None, reason: Literal["shutdown", "queue_full"] | None = None, count: int | None = None, kind: str | None = None, exc_type: str | None = None)`: the **only** log path in the module. Emits `event id=%s type=%s app=%s` from `mail.id/type/app`, then only the non-`None` keys in that fixed order, `%s` formatting. It never receives the mail's `to` or `message`. `logger = logging.getLogger(__name__)`; queued/sent/retry at INFO, failed/dropped at WARNING.
   - `rand=random.random` is jitter, not security: if ruff `S311` flags it, add `# noqa: S311` with that reason.
4. Tests as listed, then `make check`.

CLAUDE.md rules:
- **R1**: one `_log` helper with typed, non-personal arguments; fixed exception messages; `exc` never stored or printed; the record has no recipient field; sentinel tests over every path; grep check in AC3.
- **R5**: nothing is wired in slice 1, so no new send path exists; tests use fakes and the autouse network guard.
- **R8**: only the files above. The error-tracker rule (question 10) is recorded by the orchestrator, not in code.

Orchestrator actions (not the implementer's): record D-entries for questions 3, 5 (D2 addendum, including question 17) and 10; fix the ticket's AC1 wording (question 4); open the `debt` issue for question 14; create MAIL-003c (question 16) and make MAIL-004 and MAIL-005 depend on it.

## Specialist input used
software-architect:
- **Adopted (slice 1):** Finding 1 / R-C (normal return = `sent`; loop order; single marked pause site), Finding 5 (rank dict), Finding 6 (teardown fixture; no lifespan in slice 1), Finding 7 (3 attempts total; `reason`/`count`), Finding 8 / R-D (catch-all, copy kind/code only), R-A (no `Settings` import; injected clock/sleep/rand), R-F (drain, cancel, `dropped`, default 5.0 test), R-G (record in the same step as `put_nowait`; duplicate id `ValueError`; lazy TTL prune; evict final only; field-set test), R-H (one `_log` helper; key whitelist test), R-I (QUIT integration test).
- **Moved to slice 2 (MAIL-003c):** Finding 2–4 / R-E (allowlist and gates), R-B (lifespan and wiring in `create_app`), R-H logging handler (question 11), Q7 (transport built in `create_app`).
- **Changed:** R-D said `mail_failed` for an internal error logs `id type app attempt` only; this plan adds `kind=internal exc_type=<class name>` (question 17) so an internal failure can be told apart from an SMTP one.
- **Rejected:** none. Q8 (Dockerfile/shutdown timing) → debt issue (question 14).

security-architect:
- **Adopted (slice 1):** Rec 6 (no `wait_for` around send; no retry after cancel), Rec 7 (Message-ID/Date once, `make_msgid(domain=…)`), Rec 8 (duplicate id refused; skip non-queued records), Rec 9 (catch-all, never store/print `exc`), Rec 10 (weakref test), Rec 11 (one `_log` helper; sentinel over every path, including records' `repr` and exceptions), Rec 13 (`put_nowait`, `QueueFull`, no record left), Rec 14 (frozen slotted record with a field-set test; TTL on write; evict final only), Rec 15 (512 KiB cap in `submit`), Rec 16 (closed flag first; cancel interrupts backoff; aggregate drop log).
- **Changed:** Rec 14 "updating a missing id … plus a `kind=internal` log" → silent `False` and the worker skips the item; with final-only eviction a missing live record cannot happen, and a log would need another event. Rec 16 `QueueClosed` → `DispatcherClosed(QueueFull)` (question 12). Rec 14 record fields: no `smtp_code`/`updated_at` (spec §6.2/§7.2 list "id, type, app, timestamps, attempts, error kind").
- **Moved to slice 2:** Recs 1–5 (allowlist validator, gates, enforcement, `AllowlistTransport`).
- **Policy only:** Rec 12 / question 10 (no error tracker in v1) — a D-entry, no code.

## Assumptions
- **Hotspots:** slice 1 creates new files only, under `app/delivery/` and `tests/`. It does not touch `app/main.py`, `app/core/config.py` or `app/registry/model.py`, so it cannot conflict with MAIL-002b (which touches `app/main.py` only to include the `/v1` router, and `app/registry/model.py`). Slice 2 (MAIL-003c) changes `app/main.py` **only** in the lifespan, the transport/dispatcher wiring and the logging setup; whichever of MAIL-002b / MAIL-003c lands second merges `main` first.
- `asyncio.PriorityQueue` built outside a running loop is fine on Python 3.12+ (lazy loop binding; software-architect R-B).
- `OutboundMail` is a frozen dataclass without slots, so `weakref.ref` works; its `message` stays mutable, so setting `Message-ID`/`Date` in `submit` is allowed and is the only mutation the dispatcher makes.
- `app/render/message.py:10`'s docstring ("No From/Date/Message-ID: the transport sets them") becomes inaccurate (the dispatcher sets Message-ID/Date). It is owned by MAIL-002/002b, so it is not edited here; the orchestrator adds it to the MAIL-004 plan input.
- The 512 KiB cap is measured on `as_bytes()` of the rendered message before Message-ID/Date are added (a few dozen bytes).
- Worst-case memory after the cap: 1 001 × 512 KiB ≈ 0.5 GiB. This is documented in the module docstring; MAIL-004 adds a request body limit.
- `mail_dropped reason=shutdown` is logged only when `count > 0`.
- The status record stays `queued` while a mail is between attempts (spec §6.2 has no `sending` state).
- No error tracker in v1 (question 10): nothing in this slice installs one.

## Blocking questions
None blocking the plan; Ming answers the batch in one round. Each has a default; "slice" says where it lands.

1. **Staging allowlist for every non-console transport** (slice 2). Default: **yes**. Flips `tests/test_config.py:104 › test_staging_mailpit_needs_no_allowlist`; Ming-todo: set `MAIL_RECIPIENT_ALLOWLIST` in the staging deploy env before deploying MAIL-003c, or staging will not start. Why: staging `MAILPIT_HOST` is unrestricted (both reviews).
2. **Refuse `MAIL_RECIPIENT_ALLOWLIST` in production** (slice 2). Default: **yes**, names-only error.
3. **ASCII-only allowlist entries, stored `.lower()`; a non-ASCII recipient never matches** (slice 2). Default: **yes**, recorded as a new D-entry (it changes Q12's "case-insensitive"/the parent plan's "casefold": `casefold()` maps `ß` → `ss`, matching another mailbox).
4. **3 attempts in total (2 retries, 2 s / 8 s)** per spec §7.1 (slice 1). Default: **yes**; the orchestrator rewrites AC1 to "Transient errors are attempted at most 3 times (2 retries); permanent not retried".
5. **`mail_dropped` may carry `reason` and `count`** (slice 1). Default: **yes**, as a D2 addendum (spec §7.1 names them; D2 listed only the five fields).
6. **512 KiB cap per message in `submit`** (slice 1). Default: **yes** (`ValueError("message too large")`; MAIL-004 maps it and adds its own body limit).
7. **Set `Message-ID` (domain from `MAIL_FROM`, `localhost` when unset, never the container hostname) and `Date` once, before the first attempt** (slice 1; the domain is passed in by slice 2's wiring). Default: **yes**.
8. **A timeout after DATA stays `transient`** (retry; a duplicate to the same recipient is possible, mitigated by question 7). Default: **yes**; revisit with MAIL-005.
9. **Evict only final-state records** from the status store (cap may be exceeded by ≤ 1 001 live records). Default: **yes**.
10. **No error tracker in v1; any later one must disable local-variable capture (and default PII)**. Default: **yes**, recorded as a D-entry.
11. **Minimal, idempotent `app.*` INFO logging handler in `app/main.py`** (slice 2). Default: **yes** (without it §7.4/D2 lines are invisible under plain `uvicorn`).
12. **`submit` raises `DispatcherClosed` (subclass of `QueueFull`) once `aclose` has started** (slice 1). Default: **yes**; MAIL-004 maps it to 503 `queue_full`.
13. **Build the transport in `create_app` so startup fails fast** (slice 2). Default: **yes**; `tests/test_health.py` gmail rows inject a fake transport; `/health/ready` unchanged.
14. **No `Dockerfile`/graceful-shutdown change; open a `debt` issue for P5** (`--timeout-graceful-shutdown 3`, deploy `stop_grace_period` ≥ 15 s). Default: **yes**; the orchestrator opens it (workspace repo, labels `debt`, `project:mail-service`).
15. **`submit` raises `ValueError` on a duplicate id** (slice 1). Default: **yes** (programming error; MAIL-004 owns idempotency).
16. **Split MAIL-003b into MAIL-003b (this plan, ≈ 1 000 lines, ~60 % tests) and MAIL-003c (allowlist + config + wiring, ≈ 450 lines)**; MAIL-004 and MAIL-005 depend on MAIL-003c. Default: **yes**. Why: the whole ticket is ≈ 1 400 lines; slice 1 changes only new `app/delivery/` files (no hotspots, no live send path), slice 2 holds every shared-file change. If **no**, the implementer builds both in one PR from this plan.
17. **`mail_failed` may carry `kind` (`transient|permanent|quota|auth|internal`) and, for `internal`, `exc_type` (class name only)** (slice 1). Default: **yes**, in the same D2 addendum as question 5. Why: without `kind`, an internal bug and an SMTP rejection log the same line.

## Split proposal
| Slice | Ticket | Content | Est. lines |
|---|---|---|---|
| 1 (this plan) | MAIL-003b | `ids.py`, `status.py`, `dispatcher.py` + tests. ACs 1–3; AC4 at dispatcher level. Questions 4–10, 12, 15, 17. | ≈ 360 app + ≈ 640 tests |
| 2 | MAIL-003c (new; depends on MAIL-003b; MAIL-004 and MAIL-005 then depend on MAIL-003c) | Allowlist (config + enforcement), production refusal, lifespan and wiring, logging handler, fail-fast transport. AC5; AC4 end to end. Questions 1–3, 7 (wiring), 11, 13. | ≈ 140 app + ≈ 310 tests |

Slice 2 design (settled; plan approval for MAIL-003c is then mechanical). Same gate (P1, High).

**Files**
| File | Change | High? |
|---|---|---|
| `app/core/config.py` | `field_validator("mail_recipient_allowlist")`: strip each entry; refuse non-ASCII; `parse_single_recipient` (import from `app.delivery.mail`: stdlib-only, no cycle); store `sorted(set(e.lower()))`. Any failure → `ValueError("MAIL_RECIPIENT_ALLOWLIST entries must each be one plain ASCII address")`, raised outside the `except`. `_production_gate`: non-empty allowlist → `ValueError("MAIL_RECIPIENT_ALLOWLIST must not be set in production")`. `_staging_allowlist_gate` (lines 108-117): `mail_transport != "console"` instead of `== "gmail"`, message "… must be set in staging unless MAIL_TRANSPORT=console". Property `recipient_allowlist -> frozenset[str] \| None`: `None` in production or when empty; else the frozenset (staging non-console is never empty by the gate). | **High** |
| `app/delivery/allowlist.py` | `recipient_allowed(to, allowlist) -> bool` (`to.isascii() and to.lower() in allowlist`; exact, no `+tag` stripping, no wildcards); `RecipientNotAllowed(Exception)` (`"recipient not allowed"`); `AllowlistTransport(inner, allowlist)` whose `send` raises `RecipientNotAllowed` **before** calling `inner.send` on a mismatch (every attempt). Imports `Transport` from `transports.py`. | **High** |
| `app/delivery/dispatcher.py` | `allowlist: frozenset[str] \| None = None` kwarg; when not `None`, `__init__` wraps the transport in `AllowlistTransport` (the dispatcher is the only holder, so no unwrapped path exists). `submit` step 4: no match → add record `suppressed`, `_log(INFO, "mail_suppressed", mail)`, return `"suppressed"` (never queued). `_process`: `except RecipientNotAllowed` → `suppressed` + `mail_suppressed attempt=`. | **High** |
| `app/main.py` | **Only** lifespan, wiring and logging (MAIL-002b owns the router include). `create_app(settings=None, registry=None, *, transport=None, dispatcher=None)`; `_configure_logging()`: one `StreamHandler` named `mail-service` on logger `app` at INFO, added only if no handler with that name exists, `propagate` left on (caplog still works); builds `transport or build_transport(settings)` (fails fast, question 13) and `Dispatcher(..., status=StatusStore(), allowlist=settings.recipient_allowlist, msgid_domain=msgid_domain(settings.mail_from))`; sets `app.state.dispatcher`; `lifespan` = `dispatcher.start()`, `yield`, `await dispatcher.aclose()` (default 5.0). | **High** |
| `tests/test_config.py` | Flip line 104 into `test_staging_mailpit_requires_allowlist`; set `MAIL_RECIPIENT_ALLOWLIST` in `test_mailpit_real_mail_ports_refused` (lines 284-294; otherwise the staging row fails on the allowlist gate first); add `test_allowlist_refused_in_production`, `test_allowlist_normalised` (`" A@Example.COM "` → `a@example.com`, deduped), `test_allowlist_bad_entry_refused[comma/display name/CRLF/non-ASCII/empty]` (key named, sentinel absent), `test_recipient_allowlist_property[local/test/staging/production]`. | no |
| `tests/test_delivery_allowlist.py` | `test_recipient_allowed[...]` (case, non-ASCII never matches, `+tag` and subdomain do not match); `test_allowlist_transport_blocks_before_inner` (inner call list empty). | no |
| `tests/test_delivery_dispatcher.py` | `test_suppressed_at_submit` (AC5: `"suppressed"`, record `suppressed`, transport 0 calls, not queued); `test_suppressed_in_worker` (AC5: item forced onto the queue with a `queued` record → `suppressed`, transport 0 calls); add `suppressed_submit`/`suppressed_worker` to the sentinel parametrization. | no |
| `tests/test_main.py` (new) | `test_lifespan_starts_and_closes_dispatcher` (enter `app.router.lifespan_context(app)` with a fake dispatcher: `start` then `aclose`), `test_lifespan_drains_with_default_timeout`, `test_create_app_wires_allowlist_in_staging`, `test_logging_handler_idempotent` (two `create_app` calls → one named handler, level INFO). | no |
| `tests/test_health.py` | Gmail rows (lines 26-44) pass `transport=<fake>` to `create_app`, because building a gmail transport without credentials now fails at startup. | no |
| `tests/test_startup.py` | `test_import_fails_staging_gmail_without_credentials` (non-zero exit, stderr names `SMTP_USERNAME`, sentinel absent); `test_import_fails_production_with_allowlist`. | no |

**AC5 verification:** `test_suppressed_at_submit`, `test_suppressed_in_worker`, `test_allowlist_transport_blocks_before_inner`. **AC4 end to end:** `test_lifespan_drains_with_default_timeout`.
**Ming-todo (slice 2):** set `MAIL_RECIPIENT_ALLOWLIST` (JSON list of plain ASCII addresses) in the staging deploy env before deploying, and make sure it is **not** set in production.
**Ming verification after merge (slice 2):** staging starts with the allowlist; a staging send to an address outside it shows `mail_suppressed` in the container logs and nothing in the Mailpit/Gmail outbox.
