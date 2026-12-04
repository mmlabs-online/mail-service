<!-- Consult: software-architect — MAIL-003b (2026-12-04, read-only), saved verbatim -->

# Consult: software-architect, MAIL-003b

This was read-only. I read the agent definition, ticket, project `CLAUDE.md`, spec §7 and §8, D2, and the MAIL-003 plan (its Split proposal and the earlier architect consult). I also read batch Q12, MAIL-003 `review.md`, `security-review.md` and `impl-log.md`, plus `app/delivery/*`, `app/core/config.py`, `app/main.py`, `app/core/errors.py`, `app/modules/health/router.py`, `tests/conftest.py`, `Dockerfile` and `pyproject.toml`.

## Findings

1. **The split design still fits the merged code.** `Transport.send(mail)` either returns or raises `MailDeliveryError(kind, smtp_code)`, and the kind is classified outside the `except` block. `_deliver` already treats "delivered, then QUIT failed" as success (`app/delivery/transports.py:63-88`). The dispatcher only needs one rule: a normal return means `sent`. It must not re-check SMTP state.
2. **The staging allowlist currently covers Gmail only, and a test locks that in.** `_staging_allowlist_gate` (`config.py:108-117`) requires the allowlist only for `staging + gmail`. `tests/test_config.py:104` `test_staging_mailpit_needs_no_allowlist` asserts that staging with Mailpit needs no allowlist. In staging, `MAILPIT_HOST` can be any host, and only ports 25, 465 and 587 are blocked. A relay on 2525 would get real mail. The appsec follow-up ("allowlist on every non-console transport") is therefore a config contract change and touches an existing test, not just dispatcher logic.
3. **Allowlist entries are not normalised.** `mail_recipient_allowlist: list[str]` takes the strings as given. Nothing strips them, casefolds them, parses them, or refuses the key in production. The plan's "normalised at config load, startup error naming the key" is not built yet.
4. **The `app` loggers have no handler in the container.** `CMD` runs plain `uvicorn app.main:app` without `--log-config`, and `app/` never configures logging. Uvicorn's default config sets up only the `uvicorn.*` loggers, so `app.*` INFO records reach no handler. Python's last-resort handler prints WARNING and above only. As a result, `mail_queued`, `mail_sent` and `mail_console` lines (§7.4, D2) would be invisible in staging and production. The `caplog` tests pass anyway, which hides the gap.
5. **Two `Priority` types exist.** `app/delivery/mail.py:8` has a `Literal["high","normal"]` and `app/mail/types.py:6` has a `StrEnum`. A rank lookup `{"high": 0, "normal": 1}[mail.priority]` works for both, because StrEnum members hash and compare as `str`. A lookup like `Priority.HIGH`/`is` checks would not.
6. **The app is built at import, and the test loop is session-scoped.** `create_app` runs at import time (`main.py:32`). `pyproject.toml` sets `asyncio_default_test_loop_scope = "session"`. The `client` fixture uses httpx `ASGITransport`, which does **not** run the lifespan. So existing API tests will not start a worker, and any test that starts one must close it, or the task leaks into later tests.
7. **The spec, D2 and the ticket disagree in two places:**
   - **Retry count.** Spec §7.1 says "up to 3 attempts, backoff 2 s / 8 s", which is 3 attempts in total. The ticket AC says "retried up to 3 times", which would be 4 attempts. The spec wins: 3 attempts.
   - **Log fields.** Spec §7.1 requires `mail_dropped reason=shutdown count=N`. D2 and AC3 allow only "id, type, app, attempt, SMTP code", so `reason` and `count` are outside the literal field list.
8. **Exception objects keep personal data alive.** A `MailDeliveryError` raised from `_deliver` carries a `__traceback__` whose frames (`_send_sync`, `send`) hold `msg` and `to`. Storing the exception, or letting it reach asyncio's default "Task exception was never retrieved" handler, keeps the data in memory and can print `str(exc)` of unexpected errors.
9. **Shutdown is bounded by uvicorn and Docker.** Uvicorn has no `--timeout-graceful-shutdown`, so it waits for open connections without a limit before the lifespan shutdown runs. Docker's default stop grace is 10 s, and the 5 s drain must fit inside it.

## Recommendations

**R-A: Module layout (dependency direction, inward only).**
- `app/delivery/dispatcher.py` takes plain constructor arguments: `transport`, `allowlist: frozenset[str] | None`, `status: StatusStore`, `clock`, `sleep`, `rand`, `max_size=1000`. It does **not** import `Settings`.
- `app/delivery/status.py` and `app/delivery/ids.py` are as in the Split proposal.
- `app/main.py` is the only place that maps `Settings` to a transport and a dispatcher.
- Ties to ACs 1, 2 and 5; keeps the code testable with fakes.

**R-B: Lifespan wiring.**
- Change the signature to `create_app(settings=None, registry=None, *, transport=None, dispatcher=None)`.
- `create_app` builds the dispatcher and sets `app.state.dispatcher`. This is safe: on Python 3.12, `asyncio.PriorityQueue` binds to a loop lazily, so building it without a running loop is fine, and MAIL-004 tests without a lifespan can still `submit`.
- The lifespan only calls `start()` and `await aclose(5.0)`.
- Test the lifespan by entering `app.router.lifespan_context(app)` directly (no new dependency, because `pyproject.toml` is High). Use a fixture that always calls `aclose`.

**R-C: Worker loop shape (AC1, AC2, AC4; MAIL-005 seam).** For each item, in this order:
1. Pop the item.
2. Recheck the allowlist. If the recipient is not on it, mark `suppressed`.
3. For each attempt 1 to 3:
   - **[single pause check site: MAIL-005 adds it here]**
   - Wait for pacing, at least 1 s since the last transport call (injected monotonic clock).
   - Call `await transport.send`.
   - On `transient`, sleep the backoff (2 s, then 8 s, each ±20 % from injected `rand`).
   - On `permanent`, `quota` or `auth`, mark the mail final and stop.
4. Mark the final state and drop the `OutboundMail` reference.

Do not add a hook abstraction for the pause; one marked line is enough. Copy only `exc.kind` and `exc.smtp_code` out of the `except` block, and never store `exc` (Finding 8).

**R-D: The worker must not die (R1, reliability).**
- Catch `MailDeliveryError` per attempt.
- Add an outer catch-all `except Exception` around the processing of one item. It marks the mail `failed` with `last_error_kind="internal"` and logs `mail_failed id type app attempt` only. Never log `str(exc)`, `exc_info` or `logger.exception`.
- Let `CancelledError` propagate.
- Without this, one unexpected bug, such as a header policy mismatch (the 💭 finding about `msg["To"].addresses`), stops all sending silently.
- Add a sentinel test: the fake transport raises `RuntimeError(f"{SENTINEL}@x")`. Assert the worker keeps running and the sentinel does not appear in `caplog`.

**R-E: Allowlist as one predicate, decided at startup (AC5, R5).**
- In `Settings`, add a `field_validator` that strips, parses with the pure `parse_single_recipient` and casefolds each entry. On failure it raises a new `ValueError("MAIL_RECIPIENT_ALLOWLIST ...")` that names the key only and is not chained.
- `app.core.config` importing `app.delivery.mail` is acceptable. `mail.py` is stdlib-only and has no back-import, and config already imports `app.render.links`.
- Production with a non-empty allowlist is refused at startup.
- Enforcement is on iff `app_env != "production"` and the allowlist is non-empty.
- Staging with any non-console transport **requires** a non-empty allowlist, extending `_staging_allowlist_gate`. This fails closed and covers Mailpit in staging (Finding 2).
- The match is exact: `mail.to.casefold() in allowlist`. Check it in `submit`, so a non-match is never queued, logs `mail_suppressed` and returns `"suppressed"`. Check it again before `transport.send`.
- Test the worker-side check by placing an item straight on the queue, then assert the fake transport has 0 calls.

**R-F: Shutdown (AC4).**
- `aclose(timeout)` sets `closing`; after that, `submit` raises (see Q4).
- It waits up to `timeout` for the queue to empty and the in-flight item to finish, then cancels the worker. Cancelling also interrupts a backoff sleep, which can be 8 s, longer than the 5 s drain.
- It marks the leftover queued and in-flight items `dropped` and logs one `mail_dropped reason=shutdown count=N`.
- Document that the in-flight thread may still deliver, so an item counted as `dropped` may in fact be sent.
- Test with a small timeout and a blocking fake transport. Assert separately that the default is 5.0.

**R-G: Status store.**
- Write the record in the same synchronous step as `put_nowait`, with no `await` in between. On `QueueFull`, no record is written.
- Reject a duplicate `id` in `submit` (raise `ValueError`), so one mail can never overwrite another's record. MAIL-004 owns idempotency.
- Prune by 24 h TTL lazily on each write.
- At the 10 000 cap, evict the oldest **final** entry first. At most ~1 001 entries are non-final, so the scan is bounded and a queued record cannot be evicted, even under a flood of suppressed mail.
- Add a type-level test that the record dataclass has no recipient-like field.

**R-H: Logging (AC3, D2, Finding 4).**
- Use one helper, `_log(event, mail, *, attempt=None, smtp_code=None)`, as the only log path in the dispatcher. `mail_dropped reason=shutdown count=N` is the one aggregate exception, and `mail_dropped reason=queue_full id type app` is logged when `QueueFull` is raised (per D2).
- Make the AC3 sentinel test a whitelist of keys: `id`, `type`, `app`, `attempt`, `smtp_code`, plus `reason` and `count` (see Q2).
- Configure a minimal handler for the `app` logger at INFO, idempotently, in `create_app` or the lifespan (see Q1).

**R-I: QUIT rule test.** Add an integration test that runs the dispatcher with a real `MailpitTransport` and a `FakeSMTP` that fails on `quit` with 421. Expect status `sent`, attempts 1, and exactly one `send_message`. This pins the appsec follow-up at the loop level, not just in the transport.

## Risks

- **Inline retry blocks the queue.** A transient failure holds all mail, high-priority included, for up to about 10 s. This was accepted for v1 in Q12. Under a Gmail incident, 1 000 queued mails × 3 attempts can make the queue fill and return 503 within minutes. MAIL-005's pause reduces this only for quota/auth.
- **A dropped mail may still be delivered.** It is documented, but if the caller retries, the recipient gets a duplicate, possibly carrying a live token. Status is lost on restart anyway (§7.2).
- **The shutdown budget is tight.** Uvicorn's unbounded connection wait plus the 5 s drain must fit in Docker's 10 s. Changing `Dockerfile` (a High path) or the deployment repo (R8) is outside this ticket.
- **Staging Mailpit with an empty allowlist will now refuse to start** (R-E). Ming has to set the allowlist in the staging deploy environment before this merges and deploys, or staging goes down.
- **Test-loop leakage.** With the session-scoped loop, a test that forgets `aclose` leaves a worker running and makes later tests flaky. Use a fixture that guarantees teardown.
- **Merge hotspots.** `config.py`, `main.py` and `tests/test_config.py` are shared with MAIL-002b, MAIL-004 and MAIL-005. Whichever lands later must merge main first.

## Open questions (proposed defaults)

1. **Logging handler (Finding 4).** Should MAIL-003b add a minimal logging setup so `app.*` INFO lines reach stdout in the container? **Default: yes, a small idempotent setup in `app/main.py`. Without it, §7.4 and D2 logs do not exist in production.**
2. **`reason` and `count` vs D2 and AC3.** May `mail_dropped` carry `reason` and `count`, which spec §7.1 names but D2 and AC3 do not list? **Default: yes, the spec wins. Record it as an addendum to D2, and make the sentinel test whitelist these two keys.**
3. **Retry count.** The spec says "3 attempts" and the AC says "retried up to 3 times". **Default: 3 attempts in total (2 retries, backoffs 2 s and 8 s), per spec §7.1. Fix the AC wording.**
4. **`submit` after `aclose` has started.** **Default: raise a `DispatcherClosed` (a subclass of `QueueFull`), so MAIL-004 maps it to the same 503 without a new error code.**
5. **Staging with a non-console transport and no allowlist.** **Default: refuse at startup, which changes `test_staging_mailpit_needs_no_allowlist`. Add a Ming-todo to set `MAIL_RECIPIENT_ALLOWLIST` in staging before the deploy.** The alternative, an empty allowlist meaning "suppress everyone", also fails closed but makes staging Mailpit silently useless.
6. **Allowlist in local and test.** **Default: optional, enforced only when set. Required in staging, refused in production.**
7. **Gmail in staging without credentials at lifespan time.** `build_transport` raises, but `/health/ready` currently reports 503. **Default: build the transport in `create_app`, so the process fails fast. Keep `/ready` unchanged; MAIL-005 owns degraded status.**
8. **Shutdown timing.** **Default: no `Dockerfile` change in this ticket. Open a `debt` issue (`project:mail-service`) for `--timeout-graceful-shutdown 3` and a deployment `stop_grace_period` of at least 15 s, to be handled at P5.**
9. **Duplicate `id` in `submit`.** **Default: raise `ValueError` (a programming error; MAIL-004 generates ids with `new_message_id()`).**
