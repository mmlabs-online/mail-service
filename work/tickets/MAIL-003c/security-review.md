# Security review — appsec-engineer (MAIL-003c, attempt 1, 2026-12-05)

# Security review: MAIL-003c (appsec-engineer)

**Scope:** `git diff origin/main...HEAD` at `a28ccb0` on `ticket/MAIL-003c` (draft PR mmlabs-online/mail-service#19). App changes are in `app/core/config.py`, `app/delivery/allowlist.py` (new), `app/delivery/dispatcher.py` and `app/main.py`. I also read the tests, ticket, plan, impl-log, consult-security-architect, decisions D2/D6/D7/D8/D11 and project `CLAUDE.md` R1–R8.

**How I worked:** read-only. Nothing in the worktree was edited, committed or pushed, and I opened no `.env*` file and nothing under `~/.config`. All probes ran in a throwaway copy (`git archive HEAD` → `/tmp/claude-0/s/800010598047/scratchpad/as3c`) with the worktree `.venv`. I confirmed that `app` imported from the copy. Probe scripts are in `/tmp/claude-0/s/800010598047/scratchpad/probes/`. Startup probes ran under `env -i` with sentinel values I set myself. The full suite passes in the copy: 646 passed, 1 xfailed.

## Verdict: PASS (no 🔴, no 🟡)

I found no path for a non-allowlisted recipient to reach `transport.send` in staging. Production refuses an allowlist. Startup errors, logs and the status store carry no secret or address values. The in-flight mail is released after a stray cancel. All findings below are 🟢 notes or follow-ups; none blocks the merge.

## What I probed and the results

### 1. Normalising allowlist entries (`_normalise_allowlist`)

**Accepted and normalised:**
- `A@X.COM` → `a@x.com`
- ` a@x.com `, `a@x.com\n`, `a@x.com\t` → stripped
- `a(c)@x.com`, `"a"@x.com` → `a@x.com`
- `a@xn--bcher-kva.ch` kept as is
- `*@x.com` and `a%b@x.com` are kept as literal entries. The match is exact, so they act as no wildcard and no routing hack.

**Refused with the fixed message:** `""`, `" "`, the Kelvin sign `K@x.com`, `a@bücher.ch`, `Bob <a@x.com>`, `a@x.com,b@y.com`, `a@x.com b@y.com`, `"a b"@x.com`, `a@x.com.`, `@x.com`, `a@`, `@evil.com:a@x.com`.

### 2. Matching recipients (`recipient_allowed`) against `{a@x.com, k@x.com, a+t@x.com, a@xn--bcher-kva.ch}`

**Allowed (all are the same mailbox by RFC, or differ only in ASCII case):**
- `A@X.COM`, `a@X.com`
- `a(c)@x.com`, `a@x.com(c)`, `(c)a@x.com`, `a@(c)x.com`
- `"a"@x.com`, `"a"(c)@x.com`
- `A@XN--BCHER-KVA.CH`
- `a+t@x.com`

**Suppressed:**
- `a+u@x.com`, `a@sub.x.com`
- `a@x.coс` (Cyrillic), `a@bücher.ch` (U-label of a listed A-label: fails closed)
- `a@x.com​`, `a@x。com`
- `"a\""@x.com`, `a@[x.com]`

**Refused by `OutboundMail`:** the Kelvin sign, fullwidth `ａ`, `a​@…`, combining accents, and inner or leading whitespace.

The decision and the SMTP envelope use the same frozen `mail.to`. I checked this with the real `MailpitTransport` and a fake `smtplib.SMTP`: the envelopes were exactly `['ok@example.com']` or `['OK@EXAMPLE.COM']`, and nothing else was sent.

### 3. Config states

| Environment | Transport | Allowlist | Result |
|---|---|---|---|
| staging | console | empty | `None` |
| staging | console | set | enforced |
| staging | mailpit or gmail | empty | **refused** (key name only) |
| staging | mailpit or gmail | set | enforced |
| production | gmail | `[]` | ok, `None` |
| production | gmail | set | **refused** |
| local | gmail | any | refused (existing gate) |

### 4. Config mutated after validation, and `model_construct`

| Case | `recipient_allowlist` | Outcome |
|---|---|---|
| List emptied after validation | `frozenset()` | fails closed |
| `console` → `gmail` after validation | `frozenset()` | fails closed |
| `model_construct(staging, gmail)` | `frozenset()` | fails closed |
| `model_construct` with raw `["A@X.COM", "K@x.com"]` | — | matches nothing (fails closed) |
| `model_construct` with a bare string | set of single characters | matches nothing |
| `.append("evil@y.com")` after validation | includes the entry, unvalidated | see 🟢-4 |
| `app_env` changed to `"production"` after validation | `None` | see 🟢-4 |

The value is read once in `create_app`. Changes after `create_app` have no effect, because the frozenset is held by both `Dispatcher._allowlist` and the wrapper.

### 5. Wiring and bypass

- `create_app(settings)` with no `transport=`: `_transport` is `AllowlistTransport(MailpitTransport)`.
- `create_app(transport=fake)` is wrapped too.
- There is no `dispatcher=` parameter.
- Nothing else in `app/` calls `build_transport`, constructs a transport or calls `.send(`. The only call sites are `dispatcher.py:269` → `allowlist.py:31`.

### 6. Submit path and worker path

- Submit path: every non-matching recipient returned `suppressed` and never reached the queue.
- Worker path: I enqueued a non-allowlisted mail directly, skipping `submit`. It ended `suppressed`, the transport was not called, and its `OutboundMail` was released (weakref dead after `gc.collect()`).
- Retries: the wrapper re-checks on every attempt against an immutable frozenset. `RecipientNotAllowed` is not a `MailDeliveryError`, so it is never retried and never classified as `failed/internal`.

### 7. Startup error leakage (subprocess, sentinels in env values)

Each case exited 1 with 0 sentinel lines in stdout or stderr:
- a bad allowlist entry
- a Kelvin entry
- a non-JSON value
- a JSON object
- `[1, "SENTINEL…"]`
- production with an allowlist plus sentinel `SMTP_USERNAME`/`SMTP_PASSWORD`/`MAIL_FROM`
- staging gmail without a password
- staging mailpit on port 587

A valid staging start printed no sentinel either.

### 8. `_SafeFormatter` and the asyncio handler

Records that went to stdout:

| Record | stdout line |
|---|---|
| `logger.exception` with `RuntimeError("SENTINELEXC")` | `boom exc_type=RuntimeError` |
| `stack_info=True` | the message only, no stack |
| Chained `KeyError from ValueError` | `exc_type=KeyError` only, no chain text |
| `loop.call_exception_handler({"message": SENTINEL, "exception": RuntimeError(SENTINEL)})` | `asyncio_error exc_type=RuntimeError` |
| A never-retrieved task exception | `asyncio_error exc_type=RuntimeError` |

Only a call-site misuse leaked: `logger.error("%s", exc)` printed its argument. That is expected and not the formatter's job (see 💭).

### 9. Status store

`StatusRecord` holds only id, type, app, status, attempts, error kind and timestamps. Suppressed and dropped records hold no address.

### 10. Stray cancel

- The in-flight mail ends `dropped` and its `OutboundMail` is released.
- `_stopped` is set: `submit` raises `DispatcherClosed`, and `start()` does not restart the worker.
- One line is logged: `dispatcher_stopped exc_type=CancelledError`.
- Mails still in the queue stay `queued` and in memory until the lifespan shutdown (🟢-1).
- The in-flight send that was already running in its thread still delivered after being marked `dropped`. This is the documented, accepted residual risk (§7.2).

### 11. Lifespan shutdown

- With 3 queued mails and a 0.2 s drain, the lifespan exited in 0.20 s, all 3 ended `dropped`, and one `mail_dropped reason=shutdown count=3` line was logged.
- `asyncio.run` then waited 1.5 s more for the executor thread, whose send then delivered (🟢-5).
- The previous loop exception handler is restored in a `finally` block.

### 12. `repr(settings)` and `str(settings)`

`smtp_username`, `mail_from` and the allowlist are absent. Secrets are `SecretStr`.

### 13. Log injection

`OutboundMail(type="t\n2026 INFO … mail_sent id=FORGED")` produced a forged, separate stdout line (🟢-3).

## Findings

### 🟢-1. After a stray cancel, queued mails stay in memory as `queued` until shutdown

- **Where:** `app/delivery/dispatcher.py:148-156` (`_on_worker_done`, cancelled branch).
- **Evidence:** probe p4. After `d._worker.cancel()`, mail `b` (queued) was still alive and still `queued`. It was released only by `aclose()` at lifespan exit.
- **Risk:** `/health/ready` still answers ok (`app/modules/health/router.py:17`), so the process can keep running and holding recipients and rendered bodies in memory indefinitely. Their status never reaches a final state.
- **Why it is only a note:** nothing in the app cancels the worker except `aclose`. The ticket asked only for the in-flight mail to be dropped, and that is done.
- **Fix (small, optional here):** in that branch, call `self._drop_all(ref[0] if ref else None)` in place of `self._drop(ref[0])`. This drains the queue to `dropped` and logs `mail_dropped reason=shutdown count=N`; the reason value is allowed by D7. If it is deferred, add it to MAIL-005, whose `/health/ready` 503 branch should also cover `_stopped`.

### 🟢-2. `propagate` stays on, so a future root handler would print full tracebacks of `app.*` records

- **Where:** `app/main.py:50-63`.
- **Risk:** `_SafeFormatter` protects only its own handler. If someone later adds a root handler (`logging.basicConfig`, uvicorn `--log-config`, a library), `app.*` records with `exc_info` would print their traceback and exception text through that handler's plain formatter. That breaks R1 and D8. The impl-log mentions only the double printing.
- **Today:** nothing under `app/` logs `exc_info` (grep is clean), and uvicorn's default `LOGGING_CONFIG` sets no root handler (checked). The risk is latent.
- **Fix (follow-up):** set `log.propagate = False` on `app` once the tests capture through the named handler or a `caplog` handler attached to `app`. Alternatively, add a test that fails when the root logger has a handler without `_SafeFormatter`. File a `debt` issue with label `project:mail-service`.

### 🟢-3. Log injection through `type` / `app` now reaches stdout

- **Where:** `app/delivery/dispatcher.py:_log` uses `%s` with `mail.type` and `mail.app`. `OutboundMail` does not validate either field.
- **Evidence:** probe p3 forged a line `2026 INFO app.delivery.dispatcher mail_sent id=FORGED`.
- **Why it is only a note:** there is no HTTP caller yet. MAIL-004 already says "Build `OutboundMail` only from registry-validated `type` and `app` (log-injection guard; … Q33c)" (`work/tickets/MAIL-004/ticket.md:49`).
- **Optional extra defence:** in `OutboundMail.__post_init__`, reject `id`, `type` or `app` values that do not match `[A-Za-z0-9_.:-]{1,64}`, raising a fixed `ValueError("invalid identifier")`.

### 🟢-4. Accepted residual risks, confirmed

- **ASCII case:** the allowlist compares lowercased, but the SMTP envelope keeps the caller's case (`OK@EXAMPLE.COM` is sent as is). On a server that treats local parts as case-sensitive, this could reach a different mailbox on the same domain. This is accepted residual risk (consult Risks, D6).
- **Settings mutated in process:** `.append()` to `mail_recipient_allowlist`, or changing `app_env`, after validation and before `create_app` is not re-validated. Only in-process code can do this, so it is not an attacker path.
- **Optional hardening:** make `Settings` frozen (`model_config = SettingsConfigDict(..., frozen=True)`), if no test relies on mutating it. Today `test_allowlist_fail_closed_when_settings_mutated` does mutate it, which is fine.

### 🟢-5. Shutdown takes longer than the drain if a send is running in its thread

- **Evidence:** probe p4. The lifespan returned after the 0.2 s drain, but `asyncio.run` waited about 1.5 s more for the executor thread. In production that wait is bounded by the per-operation SMTP timeout (15 s for each socket operation, not in total), which is longer than Docker's 10 s default grace.
- **Status:** already accepted. Consult Q7 proposed a debt issue for `--timeout-graceful-shutdown`, `stop_grace_period` and a single-worker pin.
- **Action:** the orchestrator should confirm that the debt issue was actually filed, since the impl-log leaves Q33 items to the orchestrator.

### 💭-6. Python's logging error path can print the arguments of a misused call

- **Where:** `logging.Handler.handleError`.
- **Risk:** if a future call site passes format arguments that do not match the message, Python prints "--- Logging error ---" to stderr with `Arguments: …`, and those arguments could include personal data. A wrong-but-valid call such as `logger.error("%s", exc)` would also print the exception text through `_SafeFormatter`.
- **Today:** neither can happen, because `_log` builds the format and arguments together.
- **Option:** keep `_log` as the only log path (R1 already says so), or set `logging.raiseExceptions = False` in `_configure_logging`. No action needed now.

### 💭-7. A non-ASCII recipient domain passes `parse_single_recipient`

- **Example:** `a@x.com​` (zero-width space) is accepted.
- **Staging:** it never matches the allowlist (fails closed).
- **Production:** it would be handed to SMTP. This existed before this ticket and is outside the MAIL-003c diff. Consider an ASCII-or-IDNA check on recipients in MAIL-004.

## Follow-ups (out of scope)

1. MAIL-005: `/health/ready` should return 503 when `dispatcher._stopped` is set or the worker is gone (it pairs with 🟢-1).
2. Debt: `propagate=False`, or a guard test against a root handler that bypasses `_SafeFormatter` (🟢-2).
3. Confirm that the shutdown and grace debt (consult Q7) and the `MAIL_FROM` debt (spaceM#97) exist.
4. MAIL-004: validate recipients as ASCII or IDNA, and accept only registry-validated `type`/`app`; the latter is already in the ticket.
