# Consult: software-architect — MAIL-003 (2026-12-04, read-only)

## Findings
1. org-admin-api `OutgoingEmail` carries `to/subject/body/html` and the **sender builds the `EmailMessage` and adds the inline logo**. In mail-service MAIL-002 owns `EmailMessage` building and layouts, so porting `send()` verbatim duplicates MAIL-002 work.
2. The reference `enqueue()` **drops silently** on `QueueFull`. MAIL-004 needs `503 queue_full`, so enqueue must report the outcome.
3. The reference **drops mail while paused** and starts the worker lazily in `enqueue`. Spec §7.1 keeps mail queued while paused (MAIL-005), and `app/main.py` has no lifespan yet.
4. Retry backoff sleeps inside the single worker: a transient failure stalls the whole queue for about 10 s, including high-priority mail.
5. `tests/test_config.py:155-169` sets `MAIL_TRANSPORT=gmail` under `APP_ENV=test`. The new gate will break these tests.
6. Spec §8 has no host/port keys for Mailpit, and `SMTP_HOST` defaults to `smtp.gmail.com`.

## Recommendations
1. **Boundary (MAIL-002 ∥ MAIL-003 ∥ MAIL-004).** MAIL-003 owns `app/delivery/` and defines `OutboundMail`: frozen; `id, type, app, priority: Literal["high","normal"]`; `to` and `message: EmailMessage` with `repr=False`. MAIL-003 does not import registry/render, and MAIL-002 does not import delivery. MAIL-004 is the glue (render → `OutboundMail` → `submit`). The transport sends `message` exactly as built: it adds no logo and no template code, only `From` if absent. Tests build a tiny `EmailMessage` in a fixture.
2. **Dispatcher API:** `submit(mail) -> Literal["queued","suppressed"]`, raising `QueueFull`. `start()`/`aclose(5.0)` are called from a new FastAPI lifespan, never at import (`create_app` runs at import). Status is registered in the same synchronous step as `put_nowait`, with no `await` in between, so a full queue leaves no record.
3. **Queue:** `asyncio.PriorityQueue` with entries `(rank, seq, mail)`. `seq` comes from `itertools.count()`, which gives FIFO order and means `mail` is never compared. Pacing uses an injected clock and sleep, with ≥ 1 s between transport calls (retries included). Keep the inline retry (port), but document finding 4 as accepted.
4. **Port `classify_smtp_error` and its test table unchanged.** Keep the "raise outside `except`" pattern so no reply text gets chained. In MAIL-003, `quota|auth` → status `failed`, no retry, no pause. Pause is checked in exactly one place (top of each attempt) so MAIL-005 adds a gate there and does not have to restructure the loop.
5. **Transports:** a `Transport` Protocol with `async send(mail)`. `Gmail` (port), `Console` (logs `id`/`type` only) and `Mailpit` (plain SMTP, no TLS or login, refused in production by the existing validator).
6. **Allowlist** check sits in `submit` (before the queue), not in a transport wrapper. It applies only when `APP_ENV=staging`, matches the case-folded exact address, sets status `suppressed`, logs `mail_suppressed`, and makes no transport call.
7. **Status store** `app/delivery/status.py`: an `OrderedDict` holding `id, type, app, status, attempts, last_error_kind, created_at, sent_at`. It has no recipient field, which is enforced by a type-level test. TTL is 24 h on an injected UTC clock, with a cap and oldest-first eviction. The dispatcher drops its `OutboundMail` reference at the final state (§7.2). Shutdown marks leftovers `dropped`.
8. **Config gate:** add the `_local_test_gmail_gate` validator, with the message naming `MAIL_TRANSPORT` only. Rewrite the `transport_configured` cases in `test_config.py` under `APP_ENV=staging`.
9. **No-real-SMTP guard:** an autouse conftest fixture that makes `smtplib.SMTP` and `socket.create_connection` raise. This turns AC6 from a claim into a test. The Gmail transport tests use the ported `FakeSMTP`.
10. **Log events:** extend §7.4 with `mail_suppressed` and `mail_dropped`. One helper `_log(event, mail, **ints)` is the only logging path.

## Risks
- **Spec drift:** `MAILPIT_*` keys and the extra log events are not in spec §8 / §7.4. Record them in `work/decisions.md` so R6 and `.env.example` stay consistent.
- **Merge conflicts with MAIL-002** on `config.py`, `conftest.py` and `CONFIG_KEYS` if both add keys. Keep the MAIL-003 additions small and rebase whichever lands second.
- **Status-store eviction** could drop a still-`queued` entry if the cap ≤ queue max. Set cap ≥ 10× queue max.
- **Lifespan shutdown:** uvicorn's graceful timeout must exceed the 5 s drain, and the Docker grace period is 10 s.
- **Frozen dataclass holding a mutable `EmailMessage`:** the transport must not mutate the message apart from `From`.

## Open questions (default in bold)
1. Mailpit host/port: new keys `MAILPIT_HOST`/`MAILPIT_PORT` vs reuse `SMTP_HOST`/`SMTP_PORT`? **New keys, defaults `localhost`/`1025`; record as D1.**
2. Should `MAIL_RECIPIENT_ALLOWLIST` set in production be refused at startup? **Yes, refuse (otherwise real mail gets silently suppressed).**
3. Allowlist entries: exact addresses only, or also `@domain`? **Exact only.**
4. Status-store cap? **10 000 entries.**
5. On a retry, should a high-priority message jump a normal message that is mid-backoff (re-queue with a not-before time) instead of inline sleep? **No, keep the port's inline retry for v1.**
6. Who generates `msg_…` ids? **`app/delivery/ids.py` (`msg_` + uuid4 hex), called by MAIL-004.**
