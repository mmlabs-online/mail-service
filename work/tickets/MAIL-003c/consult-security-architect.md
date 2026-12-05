# Consult: security-architect — MAIL-003c

I did a delta security consult on MAIL-003c against the merged code. It was read-only: nothing was edited, committed or pushed, and I did not open any `.env*` file or anything under `~/.config`.

**Sources read:** the ticket; `work/tickets/MAIL-003b/plan.md` (Split proposal, slice 2); `work/tickets/MAIL-003b/consult-security-architect.md`; `work/tickets/MAIL-003b/security-review.md`; `docs/spec-v1.md` §6.2, §7 and §8; `work/decisions.md` D1–D10; project `CLAUDE.md` R1–R8.

**Code read:** `app/core/config.py`, `app/main.py`, `app/delivery/{dispatcher,transports,mail,ids}.py`, `app/core/errors.py`, `Dockerfile`, `tests/test_health.py`, `tests/conftest.py`.

**Checks I ran:** small Python snippets in the worktree venv (`-I`, no side effects) to test recipient parsing, `msgid_domain`, the pydantic-settings parse-error text, and whether a cancelled asyncio task keeps its locals alive.

## Findings

1. **Medium (D6, R5): the allowlist can fail open in the planned `Settings.recipient_allowlist` property.**
   - The plan returns `None` "in production or when empty", so the `_staging_allowlist_gate` validator is the only thing between staging and real recipients.
   - `Settings` is not frozen and has no `validate_assignment`, so the gate can be skipped:
     - `create_app(settings=...)` with settings changed after validation, or
     - `Settings.model_construct(...)`.
   - In either case staging + mailpit/gmail with an empty list gets `allowlist=None`: no wrapper and no check at submit.

2. **Info, verified (D6): no bypass found through how recipients are normalised.** `parse_single_recipient` (`app/delivery/mail.py:13`) behaves like this:
   - It strips comments and redundant quotes: `a(c)@x.com`, `a@x.com(c)` and `"a"@x.com` all become `a@x.com`. That is the same mailbox, so a match is correct.
   - It refuses: trailing dot (`a@x.com.`), display names (`Bob <a@x.com>`), `..`, an empty quoted local part, and U+212A (Kelvin sign).
   - It keeps as-is: `+tag`, domain literals and `xn--` A-labels.
   - It passes non-ASCII through: `a@bücher.ch`, `a@x.coс` (Cyrillic с). These never match under the `isascii()` rule; an IDN U-label is suppressed even when its A-label is listed (fails closed).
   - The allowlist check and the SMTP envelope use the same frozen, normalised `mail.to`: `to_addrs=[mail.to]` in `transports.py:132,159`. So the decision always matches the real envelope.
   - Multiple recipients: `OutboundMail` holds one recipient, and `_prepare_headers` refuses `Cc`/`Bcc`. Because `to_addrs` is explicit, `To`, `Resent-*` and `Bcc` headers can never add envelope recipients.
   - The `To`-header comparison uses `casefold` (`transports.py:45`). That is header-only and not a bypass, but it differs from D6's lowercase rule.
   - Lowercasing the local part merges `Alice@` and `alice@` on the same domain. This is accepted residual risk (same domain, staging only).

3. **Medium (D6): the order of `isascii()` and `lower()` matters.** `"K".lower() == "k"`, which is ASCII. If code lowercases before the ASCII check, a non-ASCII recipient or entry can match an ASCII entry.
   - The plan's order (`to.isascii() and to.lower() in allowlist`) is correct.
   - The config validator must likewise run strip → `isascii()` → parse → lower, and nothing pins this order today.

4. **Medium (§7.2, ticket's carried item): the stray-cancel path can keep the in-flight mail alive.**
   - Verified: a cancelled `asyncio.Task` stores its `CancelledError` with the traceback. That holds the `_run`/`_process` frames, and so `mail`, until the task object is released.
   - The ticket says to keep `_closing` false so that `submit`'s `self._worker.done()` check refuses new mail (`dispatcher.py:80`). Keeping `self._worker` set for that check keeps the rendered body and recipient in memory until `aclose()`.
   - The in-flight record also stays `queued` until shutdown.

5. **Medium (AC1 of 003c, D2): `RecipientNotAllowed` in the worker.**
   - `_process` catches only `MailDeliveryError` (`dispatcher.py:233`).
   - If the new `except RecipientNotAllowed` is missing or misordered, the error reaches `_run`'s catch-all. The result is `failed kind=internal exc_type=RecipientNotAllowed`. That still fails closed (no send) but gives the wrong status.
   - If `RecipientNotAllowed` ever subclassed `MailDeliveryError`, it would be treated as a delivery kind and could be retried.

6. **Medium (R1, D7, D8): the planned logging handler would print exception text and stacks.**
   - `logging.Formatter.format` appends `exc_text`/`stack_info` whenever a record carries them, whatever the format string.
   - Today no `app.*` code uses `exc_info` or `logger.exception` (grep is clean).
   - But one future `logger.exception` under `app.*` would print SMTP reply text (which quotes the recipient) or `UnicodeEncodeError.object` straight to stdout.
   - Also, `asyncio`'s "Task exception was never retrieved" and "Exception in callback" messages are outside `app.*`. They go to `logging.lastResort` (stderr) with full exception text. Only the dispatcher's own done-callback guards against that today.

7. **Low (R1, R6): startup failures leak no values today. Verified:**
   - `hide_input_in_errors=True` is set.
   - pydantic-settings 2.16.4 reports a non-JSON `MAIL_RECIPIENT_ALLOWLIST` as `error parsing value for field "…" from source "…"`. The chained `JSONDecodeError` reads "Expecting value: line 1 column 1 (char 0)", with no value.
   - `build_transport` names keys only.
   - Tracebacks print source lines, not locals.
   - The remaining risk is a new validator raising inside an `except`: stdlib `Address` errors quote their input.

8. **Low (R1): `Settings.__repr__` would print allowlist addresses, `smtp_username` and `mail_from`.** These are plain `str` fields; only the passwords and tokens are `SecretStr`. Nothing logs `Settings` today, but `app.state.settings` makes that one `repr` away.

9. **Low (R4): the Message-ID domain is safe for headers. Verified:**
   - Input with CR/LF, a trailing `>`, or `a@b@evil.com` falls back to `localhost`.
   - Display-name `MAIL_FROM` works.
   - The regex allows only `[a-z0-9.-]`, so header injection is impossible.
   - Cosmetic gaps:
     - All-numeric domains (`1.2.3.4`) are accepted.
     - Labels over 63 characters, or totals over 253, are not refused.
     - `MAIL_FROM` itself is never validated, so a malformed one in production silently produces `@localhost` Message-IDs (deliverability), and the raw value goes to the envelope.

10. **Low (AC3, R8): lifespan and deployment.**
    - The Dockerfile CMD has no `--workers` (good: there must be exactly one dispatcher per process). It also has no `--timeout-graceful-shutdown`.
    - With Docker's default 10 s grace, a send still running in its thread after the 5 s drain can be SIGKILLed or delay exit. This is the already-accepted residual risk.
    - The plan's `create_app(..., dispatcher=...)` parameter skips the allowlist wiring entirely.

11. **Info (D2, D7): the `dispatcher_stopped exc_type=` event is not in §7.4, D2 or D7.** It already ships in `dispatcher.py:137`, and the ticket extends it. `security-review.md` asked for this choice to be recorded, and no D-entry exists yet.

12. **Info (R1): `_log` formats `type`/`app` with `%s`.** They are safe only if MAIL-004 builds `OutboundMail` from registry-validated keys. A raw request `type` containing CR/LF would let someone inject fake log lines.

## Recommendations

1. **Make the allowlist fail closed (AC1, D6).**
   - `recipient_allowlist` should return `frozenset(entries)` in staging for every non-console transport, even when empty. Empty means everything is suppressed.
   - Return `None` only for production, for local/test with no entries, and for console with no entries.
   - In `create_app`, add an assertion: `settings.app_env == "staging" and settings.mail_transport != "console"` implies `allowlist is not None`.
   - Test: build `Settings` for staging + mailpit with an entry, set `mail_recipient_allowlist = []` afterwards, and check the dispatcher still suppresses (0 transport calls).

2. **Config validator order (D6):** strip → `isascii()` → `parse_single_recipient` → `.lower()` → `sorted(set(...))`.
   - Set a flag inside any `try`, and raise `ValueError("MAIL_RECIPIENT_ALLOWLIST entries must each be one plain ASCII address")` after it, outside the `except`.
   - Tests for `app/delivery/allowlist.py › recipient_allowed`:
     - `"K@x.com"` and `"a@x.coс"` must not match `k@x.com` / `a@x.com`.
     - `"A@X.COM"` matches; `a+t@x.com` and `a@sub.x.com` do not.
     - `OutboundMail(to="a(c)@x.com")` matches `a@x.com`, and the fake transport receives exactly `mail.to`.
   - Keep the check on `mail.to` only; never on request input or the `To` header.

3. **Enforce on both paths (AC1):**
   - **Submit path:** in `submit`, after the size check and before Message-ID, a mismatch → `status.add(... status="suppressed", attempts=0)`, `mail_suppressed`, return `"suppressed"`. Never queue it. Add `suppressed` to the weakref-release test parametrisation.
   - **Worker path:**
     - `RecipientNotAllowed(Exception)` gets a fixed message and must not subclass `MailDeliveryError`.
     - `_process` gets its own `except RecipientNotAllowed` → update to `suppressed` only if the record is still `queued`.
     - `attempts` = real transport calls (0).
     - Log `mail_suppressed attempt=` and return; never retry.
     - Add a test that it does not end `failed/internal`.
   - Wrap the transport inside `Dispatcher.__init__`, as planned.
   - Drop the `dispatcher=` parameter from `create_app`; tests can inject `transport=` instead, which is still wrapped. If you keep it, refuse it when `app_env` is `staging` or `production`.

4. **Stray cancel (ticket's carried item, §7.2):**
   - Add a separate `_stopped` flag, checked by `submit` (`DispatcherClosed`) and by `start` (no restart).
   - In `_on_worker_done`, when `task.cancelled()`: log `dispatcher_stopped exc_type=CancelledError`, mark the in-flight id `dropped` if it is still `queued`, clear `_in_flight`, and set `self._worker = None` to release the stored `CancelledError` traceback.
   - Do not set `_closing`. `test_submit_refuses_after_stray_worker_cancel` stays meaningful because `submit` refuses via `_stopped`, not `_closing`.
   - Add a weakref test: the in-flight mail is dead after a stray cancel plus `gc.collect()`.
   - Add the requested test for the `suppress(Exception)` bookkeeping (`dispatcher.py:178`): make `status.update` raise, then check the next mail is still sent and the sentinel is absent from logs.

5. **Logging handler (AC4, R1, D7, D8):** in `app/main.py`, add `_SafeFormatter(logging.Formatter)` whose `format()` runs on a copy of the record (`copy.copy`) with `exc_info`, `exc_text` and `stack_info` set to `None`, and appends ` exc_type=<qualname>` when `exc_info` was set.
   - Attach it to one `StreamHandler(sys.stdout)` named `mail-service` on logger `app`, at INFO.
   - Add the handler only if no handler with that name exists. Leave `propagate` on.
   - Tests:
     - Two `create_app()` calls leave exactly one named handler at INFO.
     - A record logged with `exc_info=RuntimeError(SENTINEL)` produces output with no sentinel and no "Traceback".
     - `app.delivery` INFO lines reach the handler's stream (AC4).

6. **asyncio exception handler (R1):** in the lifespan, call `asyncio.get_running_loop().set_exception_handler(...)` with a handler that logs `asyncio_error exc_type=<qualname>` only, never `context["message"]` or the exception. Test it with a sentinel.

7. **Lifespan (AC3):**
   - Build the transport in `create_app`, as planned (fail fast at import).
   - Write the lifespan as `dispatcher.start(); try: yield; finally: await dispatcher.aclose()` (default 5.0).
   - `tests/test_startup.py`:
     - In a subprocess, put a sentinel in an allowlist entry and in `SMTP_USERNAME` (gmail without a password), and in a non-JSON allowlist.
     - Assert a non-zero exit, the key name present in stderr, and the sentinel absent.

8. **`Field(repr=False)`** on `mail_recipient_allowlist`, `smtp_username` and `mail_from` in `app/core/config.py`. It is cheap and stops a future `repr(settings)` from leaking addresses.

9. **Message-ID:** pass `msgid_domain(settings.mail_from)` into the dispatcher, as planned.
   - Add a test that `create_app` with `MAIL_FROM="mmlabs <noreply@mmlabs.online>"` produces Message-IDs ending `@mmlabs.online>`.
   - Optionally tighten `_HOST` with a length check (≤ 253 total, labels ≤ 63) and an alphabetic TLD. Not required for safety.

## Risks (accepted or residual)

- In staging, callers can tell allowlist membership from `queued` vs `suppressed`. Accepted.
- Lowercasing ASCII local parts merges case variants on the same domain. Accepted.
- An IDN recipient written in U-label form is always suppressed in staging (fails closed).
- A send still running in its thread after the 5 s drain can still deliver while the record shows `dropped`. Process exit may also wait on the executor thread until Docker's 10 s SIGKILL. Already accepted; the uvicorn and Docker grace settings are a deployment (R8) item.
- A future `uvicorn --workers N` would multiply the 1 mail/s pacing and split the status store across processes. This is not enforced in code.
- Ming must set `MAIL_RECIPIENT_ALLOWLIST` in staging before deploying (M-7). Otherwise staging mailpit/gmail now refuses to start: fails closed, and an availability risk on deploy day.

## Open questions (each with a proposed default)

1. Should `recipient_allowlist` return an empty frozenset (suppress all) instead of `None` for staging non-console when the list is empty (Rec 1)? **Default: yes.** Defence in depth, no behaviour change when the gate works. Reversible.
2. Record `dispatcher_stopped exc_type=` (worker death and stray cancel) as a D-entry addendum to D2/D7 (Finding 11)? **Default: yes, a new D11.** Same field rules: class name only.
3. Add `_SafeFormatter` plus a type-only asyncio loop exception handler in this ticket (Recs 5–6)? **Default: yes.** Both live in `app/main.py`, which slice 2 already owns, about 20 lines.
4. Validate `MAIL_FROM` in production: refuse to start when `msgid_domain(mail_from) == "localhost"`, or when it is not one ASCII address after `parseaddr` (Finding 9)? **Default: yes, a production-gate check in `config.py`** (message: "MAIL_FROM must be one plain ASCII address in production"). If Ming prefers to keep scope tight, open a `debt` issue instead.
5. Drop `create_app(dispatcher=...)` and keep only `transport=` for tests (Rec 3)? **Default: yes.**
6. Stray cancel: mark the in-flight record `dropped` (Rec 4), or leave it `queued` until `aclose`? **Default: `dropped`**, so the in-flight mail is released at a final state (§7.2).
7. Open a `debt` issue (`project:mail-service`) to set `--timeout-graceful-shutdown` and a Docker `stop_grace_period` of about 20 s, and to pin single-worker in the deploy entry? **Default: yes, debt.** Out of scope under R8.
8. MAIL-004 follow-up: validate `type`/`app` against the registry before building `OutboundMail` (log injection, Finding 12)? **Default: yes**, as a line in MAIL-004's plan; no change in MAIL-003c.
