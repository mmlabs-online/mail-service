<!-- appsec-engineer output, saved verbatim by the orchestrator -->

# Security review: MAIL-003b slice 1 (appsec-engineer)

## Attempt 1

**Scope:** `git diff origin/main...HEAD` on `ticket/MAIL-003b`. It adds `app/delivery/{ids,status,dispatcher}.py` and their tests.

**What I read:** the ticket, plan, impl-log, both consult files, decisions D2 and D6–D8, project `CLAUDE.md`, and the existing `app/delivery/{errors,mail,transports}.py`, which define the retry classification and the QUIT rule.

**What I ran:**
- `pytest` on the three new test files: 62 passed.
- One scratch script, kept outside the repo, that makes the worker die. Its output is quoted below.

**Verdict: no 🔴 blockers.** The security architect's consult asked for these controls, and they are in place and tested:
- **R1:**
  - `_log` is the only log path, and it logs only id, type, app, attempt, smtp_code, reason, count, kind and exc_type.
  - No code uses `exc_info`, `str(exc)` or `repr(exc)`.
  - `QueueFull` and `DispatcherClosed` have fixed messages. `QueueFull` is raised outside the `except`, so it has no `__context__`.
  - `StatusRecord` has no recipient, subject or reply field.
  - The sentinel test covers 11 paths, including exception `__cause__`/`__context__`. A log-key allowlist test is also in place.
- **Personal data lifetime:**
  - The worker runs `del item` and `del mail`. A `MailDeliveryError` is reduced to `kind` and `code` inside its handler, and an internal error to its class name.
  - `aclose` clears `self._worker`, so a finished task's traceback does not keep the mail alive.
  - weakref tests prove the mail is released after `sent`, `failed`, `internal` and `dropped`.
- **Duplicate delivery:**
  - `transport.send` is not wrapped in `wait_for` or a timeout (`dispatcher.py:194-196`).
  - `CancelledError` is re-raised and never retried (`dispatcher.py:167-168`, with a test).
  - A normal return means `sent`, and `_deliver` treats a QUIT error after delivery as success. An integration test with FakeSMTP covers this.
  - `Message-ID` and `Date` are set once, in `submit`, so retries keep the same Message-ID (tested).
  - `submit` refuses a duplicate id, and the worker skips records that are not `queued`.
  - A retry after a timeout or disconnect after DATA can still send a duplicate. This is accepted: consult Q5, approved with its default. A test pins it, and the stable Message-ID lets the mailbox merge the copies.
- **Bounded memory:**
  - `PriorityQueue(maxsize=1000)` is filled with `put_nowait`.
  - `submit` enforces a 512 KiB cap with `as_bytes()`.
  - The status store purges by TTL on every write and evicts final-state records only, so it holds at most about 10 000 + 1 001 records.
- **Message-ID:**
  - It is built with `make_msgid(domain=self._msgid_domain)`. No `make_msgid()` without a domain exists anywhere in `app/`, and no `getfqdn` or `gethostname` call either.
  - `msgid_domain` comes from `MAIL_FROM` and falls back to `localhost`. The id also carries the PID and a timestamp, which is acceptable.

### Findings

- 🟡 **app/delivery/dispatcher.py:113-115, 158-179, 129-136: the worker can still die silently, and when it does, asyncio logs the exception message.**
  - `_run` catches only `Exception`. Two things still end the task:
    - A `BaseException` that is not `CancelledError`. Examples: a `SystemExit` or `KeyboardInterrupt` passed back through `asyncio.to_thread`, or a library's custom `BaseException`.
    - A stray cancellation from outside `aclose`.
  - An error inside the post-failure block (lines 174-178, outside the try) would also end it.
  - Nothing watches the task: there is no done-callback. After it dies:
    - `submit` keeps returning `"queued"`. Every new mail stays `queued` until shutdown, and the caller gets 202.
    - Nothing logs the stop at the moment it happens.
    - `aclose` sees `worker.done()` and never awaits the task, so the exception is never retrieved. At GC, asyncio's default handler logs `Task exception was never retrieved` with the full traceback and `str(exc)`. That bypasses R1.
    - Until GC, the dead task's traceback also keeps the in-flight `OutboundMail` alive.
  - Reproduced with a scratch transport that raises a `BaseException` carrying an address:
    ```
    worker done: True
    submit after death: queued
    status 2: queued
    ERROR:asyncio:Task exception was never retrieved ... exception=Boom('leak a@b.c') ... Boom: leak a@b.c
    ```
  - The trigger is unlikely, which is why this is not 🔴. It is still exactly the "cannot die silently" and R1 requirement (consult finding 7, last bullet).
  - **Fix:**
    1. In `start()`, call `self._worker.add_done_callback(self._on_worker_done)`. In the callback:
       - Return if `task.cancelled()`.
       - Otherwise read `exc = task.exception()`. This marks it retrieved, which silences asyncio's handler.
       - Log `logger.error("dispatcher_stopped exc_type=%s", type(exc).__qualname__)`, with no `exc_info` and no message.
       - Set `self._closing = True`, run `del exc`, and drop the task reference (`self._worker = None`) so its traceback and the mail are released.
    2. In `submit`, also raise `DispatcherClosed` when `self._worker is not None and self._worker.done()`.
    3. Move the post-failure status update and log (lines 174-178) inside a `try/except Exception: pass`, or into the existing `finally`, so a bookkeeping error cannot end the loop.
    4. Add tests:
       - A transport raises `class _Fatal(BaseException)` with the sentinel as its message.
       - Assert one `dispatcher_stopped exc_type=_Fatal` line, the sentinel absent from caplog (also after `gc.collect()`), and the next `submit` raising `DispatcherClosed`.
       - Assert the mail is released, with a weakref.
    5. The event name `dispatcher_stopped` is not in spec §7.4 or D2/D7. If you want to stay strictly inside the list, use `mail_failed kind=internal exc_type=…` with the in-flight id instead. Either way, record the choice.

- 💭 **app/delivery/dispatcher.py:129-136: `aclose` can lose a cancellation of its caller, or skip the drop step.**
  - `contextlib.suppress(asyncio.CancelledError)` around `await worker` also swallows a cancellation aimed at `aclose` itself, for example lifespan shutdown being cancelled.
  - If that cancellation arrives during `wait_for(self._queue.join())`, it propagates. The worker is then never cancelled and the queue is never marked `dropped`.
  - **Fix:**
    - Cancel and await the worker in a `try/finally`, so the cancel and drop always run.
    - Re-raise the outer cancellation: check `asyncio.current_task().cancelling()` after the suppress, or use `await asyncio.gather(worker, return_exceptions=True)`.
    - This only matters once MAIL-003c wires the lifespan.

- 💭 **app/delivery/dispatcher.py:83: `as_bytes()` runs before any size bound, inside `submit`.**
  - An oversized message is fully serialised before it is refused, synchronously on the event loop.
  - If serialisation itself raises, the exception (for example `UnicodeEncodeError`, whose `.object` holds the header value) leaves `submit` unmapped.
  - Today rendered data is bounded by `PlainText` `max_length` (D5), and the `To` header is built safely. So this is a note.
  - **Fix:** wrap the call so any error maps to `ValueError("message not serialisable")`, raised outside the handler (no `__context__`), the same pattern as `parse_single_recipient`. Rely on the MAIL-004 body limit for the CPU bound.

- 💭 **app/delivery/dispatcher.py:3-4: the stated memory bound is the serialised size only.**
  - The docstring says 1 001 × 512 KiB, about 0.5 GiB. A live `EmailMessage` tree plus Python `str` overhead is typically 2–3× the serialised bytes. During a MAIL-005 pause the queue stays full for up to an hour.
  - **Fix:** state "≈0.5 GiB serialised; plan for ~1–1.5 GiB resident worst case" in the docstring. Carry it to the deployment memory limit, and to the MAIL-004 body limit, which is the real bound.

- 💭 **app/delivery/ids.py:15-20: `msgid_domain` accepts characters that are not valid in a domain.**
  - It accepts `"`, `(`, `\`, `[`, `;`. A `MAIL_FROM` written with a display name (`mmlabs <noreply@x>`) falls back to `localhost` because of the trailing `>`.
  - This is not exploitable: the value is operator config, `EmailMessage` refuses CR/LF, and whitespace is rejected. It only affects deliverability.
  - **Fix:**
    - Take the domain with `email.utils.parseaddr(mail_from)[1]`.
    - Require `re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+", domain)`, else `localhost`.
    - Add a test for the display-name form.

- 💭 **app/delivery/status.py:68-72: TTL pruning assumes `created_at` only increases.**
  - `created_at` uses the wall clock (`datetime.now(UTC)`). An NTP step backwards can stop the early `break` before older final records, which delays eviction.
  - The cap still bounds memory, so this has no security impact. It only means a status can be read longer than 24 h.
  - **Fix (optional):** drop the `break`, or prune by a monotonic insertion timestamp.

### Follow-ups (out of scope)

- **MAIL-003c (lifespan):**
  - Pass `msgid_domain=msgid_domain(settings.mail_from)` to the `Dispatcher`.
  - Make the staging allowlist wrapper the only transport the dispatcher can hold (consult Rec 5).
  - Make sure the lifespan awaits `aclose()` with a budget below uvicorn's `timeout_graceful_shutdown`.
- **MAIL-003c (logging handler):** the configured handler and formatter must not add `exc_info` or stack info to `app.delivery.*` records. Also make sure asyncio's default exception handler, if it is ever reached, cannot print exception messages. One option is a loop exception handler that logs type names only, like `errors.py` `_log_unhandled`.
- **Deployment (R8):**
  - Uvicorn's graceful-shutdown timeout and the Docker stop grace period must exceed the 5 s drain plus margin.
  - The container memory limit must allow for the resident worst case above.
  - A send still running in a thread when the container stops can deliver a mail that shows as `dropped`. This is already documented as accepted.
- **MAIL-004:**
  - Set a request body limit, the real memory and CPU bound.
  - Map `QueueFull` and `DispatcherClosed` to 503 and `ValueError("message too large")` to 413 or 422, with fixed messages and no exception text.
  - Never log a `submit` exception with `exc_info`. Its traceback frames hold the mail (D8).
- **MAIL-005:** the pause check goes at `dispatcher.py:186` (the marked line). A paused worker holds up to 1 001 rendered mails for up to 1 h, so confirm the dead-worker detection from the 🟡 finding covers the paused state.
- **Accepted residual risk (consult Q5, approved):** a retry after a timeout or disconnect after DATA can send a duplicate. Revisit with MAIL-005, as the consult says.
