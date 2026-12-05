# Consult: software-architect — MAIL-003c

# Consult: software-architect, MAIL-003c (delta, read-only)

I only read files. Nothing was edited, committed or pushed, and I did not open any `.env*` file or anything under `~/.config`.

What I read:
- The agent definition and the MAIL-003c ticket.
- From MAIL-003b: the plan's Split proposal, the architect consult, `review.md` (attempts 2–3) and `impl-log.md`.
- `docs/spec-v1.md` §7–§8 and `work/decisions.md` D1–D10.
- Code: `app/delivery/{dispatcher,transports,mail,ids,status}.py`, `app/main.py`, `app/core/config.py`, `app/core/errors.py`, `app/modules/health/router.py`, `app/api/caller.py`, `Dockerfile`, `pyproject.toml`.
- Tests: `tests/{conftest,test_health,test_startup,test_config,test_delivery_dispatcher,test_delivery_transports}.py`.
- The MAIL-004 ticket.

## Findings

**F1. Most of the slice 2 design still fits; these parts are stale:**
- **Line references.** `_staging_allowlist_gate` is now at `app/core/config.py:131-141` (the plan says 108-117). It still checks `== "gmail"`, and its message ends "...when MAIL_TRANSPORT=gmail". `test_staging_mailpit_needs_no_allowlist` is at `tests/test_config.py:104` and `test_mailpit_real_mail_ports_refused` at `:284-294`. Model validators stop at the first error they raise, so the staging rows of the port test need `MAIL_RECIPIENT_ALLOWLIST` set, or they fail on the allowlist gate first. The plan already says this.
- **Message-ID domain is already built.** `msgid_domain()` exists in `app/delivery/ids.py:13`. `Dispatcher.__init__` already takes `msgid_domain` as a required keyword (`dispatcher.py:56`). The ticket line "Message-ID domain from MAIL_FROM" only means passing `msgid_domain(settings.mail_from)` in `create_app`. Nothing new goes into `ids.py`.
- **The plan's `Dispatcher` call matches the merged API**, apart from the `allowlist=` keyword, which is still to be added. `StatusStore()` has all-keyword defaults.
- **`_process` would mislabel a suppressed mail.** The plan says "`_process`: `except RecipientNotAllowed`", but in the merged code the send sits inside `try: await self._transport.send(mail) except MailDeliveryError` (`dispatcher.py:235-240`). If `AllowlistTransport` raises `RecipientNotAllowed`, the `_run` catch-all (`:208`) marks the mail `failed`/`internal`. That still fails closed, but the status is wrong and the log line is `mail_failed exc_type=RecipientNotAllowed`. The new `except` has to be added next to `MailDeliveryError`, inside the attempt loop.
- **No import cycle.** `config.py → app.delivery.mail` is safe: `mail.py` uses only the stdlib, and `app/delivery/__init__.py` holds only a docstring. `transports.py` already imports `config`. A new `allowlist.py` would import `transports` (for `Transport`), and `dispatcher.py` already imports both.
- **`parse_single_recipient` needs help** (`mail.py:13`). It refuses any whitespace, so entries must be stripped before parsing. It also accepts non-ASCII through `email.headerregistry.Address`, so the explicit `isascii()` check D6 requires is needed and is not redundant.

**F2. Fail-fast makes the `/health/ready` 503 branch unreachable in deployed code.**
- Production already requires the SMTP keys (`config.py:103-114`).
- Staging with gmail and no credentials will now fail in `create_app`, because `build_transport` raises (`transports.py:176-185`).
- So `transport_configured` is never false at runtime. The 503 tests in `tests/test_health.py:26-44` still pass with an injected fake transport, but they then test a branch production can never reach.
- MAIL-005 owns "ready degraded" (§7.3), so this needs no change now.

**F3. Logging today.**
- The only `app.*` log calls are the dispatcher `_log`, `ConsoleTransport` (`mail_console`) and `errors._log_unhandled`, which is ERROR, one line, and has no message or locals.
- All three currently reach only Python's last-resort handler, which prints WARNING and above to **stderr**. So the INFO events `mail_queued`, `mail_sent` and `mail_console` are invisible.
- `CMD` is plain `uvicorn app.main:app` with no `--log-config`. Uvicorn sets up its logging when it builds its config, before it imports the app, and it does not touch the `app` logger. A handler added at import time therefore survives.

**F4. Where the stray-cancel follow-up stands** (`dispatcher.py:127-130`).
- Today `if task.cancelled(): return`.
- `test_submit_refuses_after_stray_worker_cancel` (`tests/test_delivery_dispatcher.py:607`) passes only because `self._worker` stays set to the cancelled, done task, and `submit` checks `self._worker.done()` (`:81`).
- There is a second, unstated problem. On Python 3.11 and later, a cancelled task keeps the propagated `CancelledError` in `_cancelled_exc`. Its traceback holds the `_run`/`_process` frames, and those frames hold `mail` (the recipient and the rendered body). Keeping `self._worker` therefore keeps that personal data in memory. The exception branch avoids this with `self._worker = None` (`:145`).
- So the obvious fix, "log and null `_worker` without setting `_closing`", would break the test: `submit` would accept mail and `start()` would start a new worker. Keeping `_worker` set leaves the mail alive.

**F5. Neither existing test client runs the lifespan.** The `client` fixture (`tests/conftest.py:62`) and `_client` (`test_health.py:7`) use httpx `ASGITransport`, which skips it. The test loop is session-scoped (`pyproject.toml:44-45`). MAIL-004's acceptance criterion "the message reaches the transport once" needs a started worker, so it needs a fixture that runs the lifespan. Nothing provides one yet.

**F6. MAIL-004 has no way to read status yet.** `Dispatcher` has no public way to read its `StatusStore`, and `GET /v1/messages/{id}` (spec §6.2) needs it. The existing pattern for shared objects is `request.app.state.<x>`, as with `settings` in `caller.py:30` and `health/router.py`.

## Recommendations

**R1. Config** (`app/core/config.py`; D6 and the ticket's 2nd acceptance criterion). Follow the plan, with these details:
- Add a `field_validator("mail_recipient_allowlist")`, mode after. For each entry: `strip`, check `isascii()`, run `parse_single_recipient`, then `.lower()`. Store the result as `sorted(set(...))`.
- On failure, raise one fixed `ValueError("MAIL_RECIPIENT_ALLOWLIST entries must each be one plain ASCII address")` outside any `except`, so nothing is chained.
- Change `_staging_allowlist_gate` to check `mail_transport != "console"` and update its message to match.
- Add a production refusal. Put it inside `_production_gate` before the missing-keys check, or in its own validator, so the error names `MAIL_RECIPIENT_ALLOWLIST` even when other keys are also missing.
- Add a `recipient_allowlist -> frozenset[str] | None` property. It returns `None` in production or when the list is empty.
- Add one test the plan does not have: `MAIL_RECIPIENT_ALLOWLIST=<sentinel>@x.com`, a plain non-JSON value. Assert that it fails and the sentinel is absent from the error. Ming will type this value by hand (M-7), and pydantic-settings raises its own `SettingsError` for this case before any validator runs.

**R2. `app/delivery/allowlist.py`** (new file, as planned):
- `recipient_allowed(to, allowlist)` returns `to.isascii() and to.lower() in allowlist`.
- `RecipientNotAllowed(Exception)` carries a fixed message.
- `AllowlistTransport.send` raises before it calls `inner.send`, so `_prepare_headers` never runs either.

**R3. Dispatcher enforcement** (`app/delivery/dispatcher.py`; the 1st acceptance criterion):
- Add `allowlist: frozenset[str] | None = None` to `__init__`. When it is set, wrap the transport there. Keep the allowlist on `self` too, for `submit`.
- In `submit`, order the checks: closed → duplicate id → serialisable/size → **allowlist** → stamp headers → enqueue.
  - A refused recipient gets a `suppressed` record and `_log(INFO, "mail_suppressed", mail)`, and `submit` returns `"suppressed"` without queueing.
  - The allowlist check comes after the duplicate check so a suppressed id cannot collide with another.
  - It comes after the size checks so an invalid request is a `ValueError` in every environment.
  - `suppressed` is already a final state in `status.py:14-16`, so these records can be evicted.
- In `_process`, add `except RecipientNotAllowed:` next to `except MailDeliveryError`, copying out only a flag. It sets `status="suppressed", attempts=attempt`, logs `mail_suppressed attempt=N`, and returns.
- Do **not** add a third check before the attempt loop. On the worker path the cost is at most one pacing slot (1 s) for a mail that should never get there.

**R4. Stray-cancel follow-up, keeping the test meaningful** (F4):
- Add `self._stopped = False`. This flag means the worker ended on its own, which is different from `_closing` (an orderly close).
- New `cancelled()` branch in `_on_worker_done`: if `self._closing`, return (this is the `aclose` path). Otherwise:
  - set `self._stopped = True`;
  - take `ref, self._in_flight = self._in_flight, None`;
  - if `ref` is set, call `self._drop(ref[0])`, which marks the mail `dropped` (the only status meaning "may have been sent");
  - log `dispatcher_stopped exc_type=CancelledError`, one line, keys within D7 and `ALLOWED_KEYS`;
  - set `self._worker = None` so the mail is released.
- `submit` checks `self._closing or self._stopped or (self._worker is not None and self._worker.done())`. Keep the `done()` part: it covers the gap between the task finishing and its done-callback running, which is scheduled with `call_soon`.
- `start()` also refuses when `_stopped`.
- Leave the exception branch unchanged: it still sets `_closing`.
- Why the test stays meaningful: a stray cancel is now refused by `_stopped`, not by `_closing`, so mutation M2 ("`submit` checks only `_closing`") is still killed.
- Add `test_stray_cancel_logs_and_drops_in_flight`, using `FakeTransport(["block"])`:
  - the log has exactly one `dispatcher_stopped exc_type=CancelledError` line, within `ALLOWED_KEYS`;
  - the in-flight record is `dropped`;
  - after `gc.collect()`, a `weakref` to the mail is dead;
  - `d._closing is False`;
  - `submit` raises `DispatcherClosed`;
  - a later `aclose()` drops the rest of the queue and logs `count=` for only those.
- Mutations to run: removing `self._worker = None` must fail the weakref assertion, and removing the `_stopped` check must fail the existing test.

**R5. Test for the `suppress(Exception)` bookkeeping** (`dispatcher.py:213`):
- Use a `StatusStore` subclass whose `update(..., last_error_kind="internal")` raises `RuntimeError(SENTINEL)`, with a transport script of `[_internal, None]` for mails `a` and `b`.
- Assert:
  - `b` ends `sent`;
  - the worker is still alive and `submit` still works;
  - `d._in_flight is None`;
  - `SENTINEL not in caplog.text`.
- Removing the `suppress` must fail the test: the worker dies, the done-callback sets `_closing`, and `b` stays `queued`.

**R6. Wiring** (`app/main.py`):
- New signature: `create_app(settings=None, registry=None, *, transport: Transport | None = None)`.
- It does this:
  - `transport = transport or build_transport(settings)` (fail fast);
  - `status = StatusStore()`;
  - `dispatcher = Dispatcher(transport, status=status, msgid_domain=msgid_domain(settings.mail_from), allowlist=settings.recipient_allowlist)`;
  - `app.state.dispatcher = dispatcher` and `app.state.status_store = status`;
  - `FastAPI(..., lifespan=_lifespan)`, where `_lifespan(app)` reads `app.state.dispatcher`, calls `start()`, `yield`s, then `await dispatcher.aclose(SHUTDOWN_DRAIN_SECONDS)`.
- Pass the timeout explicitly, reading the module attribute at call time, so a test can shorten it with monkeypatch (see R8).
- **Drop the planned `dispatcher=` keyword.** The allowlist wrapping relies on the dispatcher being the only holder of the transport, and an injectable dispatcher in production code bypasses `settings.recipient_allowlist`. A real dispatcher with a fake transport covers every lifespan test.
- Because `asyncio.PriorityQueue` binds to a loop lazily, building the dispatcher at import time (`app = create_app()`) is safe.

**R7. Logging** (`app/main.py`; the 4th acceptance criterion):
- Add `_configure_logging()`. It puts one handler named `mail-service` on logger `app`, at INFO, only if no handler with that name exists. Leave `propagate` on, so caplog keeps working. Format: `%(asctime)s %(levelname)s %(name)s %(message)s`.
- The handler must look up `sys.stdout` when it emits a record, not when it is created. For example, a small `StreamHandler` subclass whose `stream` property returns `sys.stdout`. Otherwise the first `create_app` call inside a pytest `capsys` or `capfd` test binds a stream that is closed afterwards, and later tests print "--- Logging error ---".
- Call it from `create_app`. That is idempotent and covers non-import callers.
- Test 1, `tests/test_startup.py`: a subprocess runs `python -c "import app.main, logging; logging.getLogger('app.probe').info('probe_line')"` and asserts `probe_line` is in **stdout** and not in stderr. This is the real check for "reaches stdout in the container".
- Test 2, `tests/test_main.py`: `test_logging_handler_idempotent` calls `create_app` twice and asserts exactly one handler with that name.

**R8. Lifespan tests** (`tests/test_main.py`, new; the 3rd acceptance criterion). Use async tests that enter `app.router.lifespan_context(app)` on the session loop. Do not use `TestClient`: it runs the lifespan in a separate portal thread with its own loop, which mixes loops with the session-scoped asyncio loop.
- `test_lifespan_starts_and_stops_worker`: inside the context, `app.state.dispatcher._worker` is running. After exit, `_closing` is true and `submit` raises `DispatcherClosed`.
- `test_lifespan_shutdown_drops_and_logs`:
  - monkeypatch `app.main.SHUTDOWN_DRAIN_SECONDS = 0.05`, then build the app;
  - use a `FakeTransport(["block"])` and submit 3 mails;
  - exit the context;
  - assert it returns in well under 1 s, all 3 records are `dropped`, and the log has one `mail_dropped reason=shutdown count=3`.
- `test_lifespan_uses_default_drain`: wrap `Dispatcher.aclose` with a monkeypatched spy and assert it was called with `5.0`. Do not wait 5 s of real time.
- `test_create_app_wires_allowlist_in_staging`:
  - settings: staging, mailpit, allowlist `["ok@example.com"]`;
  - fake transport;
  - `submit` to another address returns `"suppressed"`, with 0 calls;
  - an allowlisted address gets 1 call.
- Add a shared fixture in `tests/conftest.py`: `running_app(make_settings, transport)`. It yields the app inside `lifespan_context` and always exits it. MAIL-004 reuses it for "reaches the transport once", alongside an httpx `ASGITransport` client on the same app.
- `tests/test_health.py`: the gmail rows pass `transport=FakeTransport()`.
- `tests/test_startup.py`: add the two planned subprocess tests (staging gmail without credentials; production with an allowlist). Both assert the key name is present and the sentinel absent.

**R9. How MAIL-004 reaches the dispatcher.** The contract is `request.app.state.dispatcher: Dispatcher` and `request.app.state.status_store: StatusStore`.
- MAIL-004 adds its own typed FastAPI dependencies in `app/api/`, in the same style as `get_caller`.
- MAIL-003c should not add API modules, to avoid merge hotspots with MAIL-002b and MAIL-004.
- `app/delivery/**` stays free of framework imports.

## Risks

- **Staging goes down if the allowlist is missing.** Without `MAIL_RECIPIENT_ALLOWLIST`, staging refuses to start under any non-console transport, Mailpit included. Ming must set it before the deploy (M-7). Keep this in the PR body and the Ming verification section.
- **A stray cancel now drops the in-flight mail as `dropped`.** It may in fact have been delivered by the running thread (this is already documented). The only realistic trigger is loop teardown without the lifespan, which R6 now closes.
- **Lifespan tests can leak workers.** On the session loop, a test that enters the lifespan without exiting leaves a worker running. The `running_app` fixture must use `async with`, never manual `__aenter__`.
- **Duplicate log lines** appear if someone later adds a root handler, for example through uvicorn `--log-config`, because `propagate` stays on. This is acceptable now; note it in the docstring.
- **The shutdown budget is unchanged.** Uvicorn has no graceful-shutdown timeout, and Docker's grace period is 10 s. This stays a debt item (it was MAIL-003b question 8). Check that the `debt` issue exists and do not change the `Dockerfile` here.
- **Merge hotspots.** `config.py`, `main.py` and `tests/test_config.py` are shared with MAIL-002b, MAIL-004 and MAIL-005. Merge main right before review.

## Open questions (proposed defaults)

1. **Keep `create_app(dispatcher=...)`?** Default: **no**. Only `transport=`, as argued in R6.
2. **What status does the in-flight mail get after a stray cancel?** Default: **`dropped`**, as the ticket says ("drop"); `failed/internal` is the alternative. Log one `dispatcher_stopped exc_type=CancelledError` line, with no extra `mail_dropped` line, because `reason` only allows `shutdown|queue_full` under D7.
3. **Expose the status store?** Default: **`app.state.status_store`**, set in `create_app` next to `app.state.dispatcher`. It is a two-line change and saves MAIL-004 from editing `main.py`.
4. **Allowlist check before the attempt loop in `_process`?** Default: **no**. The wrapper plus `except RecipientNotAllowed` is enough, at the cost of at most one 1 s pacing slot.
5. **Configure logging in `create_app` or at module level?** Default: **`create_app`**, idempotent, with a handler that looks up stdout when it emits (R7).
6. **`/health/ready` 503 branch, now unreachable when deployed (F2)?** Default: **leave it to MAIL-005** (degraded ready). Open a `debt` note only if MAIL-005's plan does not cover it.
7. **Production allowlist error when other keys are also missing.** Default: **report the allowlist error first, on its own**, so that error and its test stay deterministic.
