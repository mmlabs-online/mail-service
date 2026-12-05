Status: APPROVED (Ming, 2026-12-05, batch 2026-12-05-1: Q27–Q34 defaults)

# Plan — MAIL-003c: Dispatcher slice 2: staging allowlist, production refusal, lifespan and wiring, app logging

> Ticket 4 of batch `2026-12-05-1`. Tier **High** (every file under `app/**`); gate: plan approval (P1, High paths).
> The design starts from `work/tickets/MAIL-003b/plan.md` → `## Split proposal` → "Slice 2 design". Where that design
> is stale against the merged code, the two delta consults (`consult-software-architect.md` = **SA**,
> `consult-security-architect.md` = **SEC**) win. Every point where they agree is adopted. Each point where they differ, or
> where one proposes something extra, is decided below and listed in `## Questions for Ming` with a default. The plan
> is written as if every default is accepted.

## Scope summary
Ticket `## Scope` (quoted):
- "Allowlist config validator (parse, ASCII-only, lowercase), staging requires it for every non-console transport, production refuses it (D6)"
- "`AllowlistTransport` wrapper + check in `submit` and before every send"
- "FastAPI lifespan: build transport in `create_app` (fail fast), start the worker, `aclose(5.0)` on shutdown"
- "Minimal idempotent `app.*` INFO logging handler"
- "Message-ID domain from `MAIL_FROM`; flip `test_staging_mailpit_needs_no_allowlist`; `test_health` gmail tests inject a fake transport"
- "Carried from MAIL-003b review: when the worker is cancelled outside `aclose` (not `_closing`), log `dispatcher_stopped exc_type=CancelledError` and drop the in-flight id, without setting `_closing` (keep `test_submit_refuses_after_stray_worker_cancel` meaningful); add a test for the `suppress(Exception)` bookkeeping in `dispatcher.py`"

Out of scope (ticket): "Pause, `/v1/status`, alert (MAIL-005); HTTP send API (MAIL-004)".

Scope sources:
- spec §8: "staging | `mailpit` or `gmail` + `MAIL_RECIPIENT_ALLOWLIST` | anyone else → `suppressed`" · "production | `gmail` | refuses to start without every key below".
- spec §7.1: "Clean shutdown drains up to 5 s, then logs `mail_dropped reason=shutdown count=N`."
- spec §7.2: "Nothing about a message (recipient, data, rendered body) is kept after it reaches a final state".
- spec §7.4: "`mail_queued|mail_sent|mail_retry|mail_failed|mail_paused id= type= app= attempt= smtp_code=` only. Never address, data, link or SMTP reply text."
- spec §6.2: "Status: `queued`, `sent`, `failed`, `dropped`, `suppressed` (staging allowlist)."
- D2: "Add `mail_suppressed` (staging allowlist) and `mail_dropped` (shutdown, queue full) to spec §7.4's event list. Same fields only: id, type, app, attempt, SMTP code."
- D6: "In staging, `MAIL_RECIPIENT_ALLOWLIST` must be non-empty for any transport except console; it is refused in production. Entries are parsed, must be ASCII, and are compared lowercased (`mail.to.lower()`); a non-ASCII recipient never matches."
- D7: "`mail_failed` may carry `kind` … and, for `internal`, `exc_type` (class name only). Still never an address, data, subject, reply text or exception message."
- D8: "traceback frames hold the rendered message and the recipient (R1)."
- CLAUDE.md R1 (no leaks), R5 ("staging uses a recipient allowlist"), R6 ("Production refuses to start without SMTP and auth settings"), R8 (stay inside the plan).
- MAIL-003b `review.md` Attempt 3 follow-up: "Stray worker cancel (`dispatcher.py:129`) … log `dispatcher_stopped exc_type=CancelledError` and fail or drop the in-flight id. Keep the `submit` dead-worker check pinned."
- MAIL-003b `security-review.md` follow-ups for MAIL-003c: "Pass `msgid_domain=msgid_domain(settings.mail_from)` to the `Dispatcher`" · "Make the staging allowlist wrapper the only transport the dispatcher can hold" · "the configured handler and formatter must not add `exc_info` or stack info to `app.delivery.*` records. Also make sure asyncio's default exception handler, if it is ever reached, cannot print exception messages."

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | Staging: a recipient outside the allowlist ends `suppressed`, and the transport is never called. This holds on the submit path and on the worker path. | `tests/test_delivery_dispatcher.py › test_suppressed_at_submit` (`submit` returns `"suppressed"`, record `suppressed` with attempts 0, queue size 0, 0 transport calls, one `mail_suppressed id=m1 type=T_TYPE app=app` line, no `Message-ID` stamped). `› test_suppressed_in_worker` (submit check bypassed by setting `d._allowlist = None` after construction, so only the wrapper is left: record `suppressed`, attempts 0, 0 inner calls, **not** `failed`/`internal`, worker still alive). `› test_allowlisted_recipient_is_sent` (case-different `A@EXAMPLE.COM` → `sent`, 1 call). `tests/test_delivery_allowlist.py › test_allowlist_transport_blocks_before_inner`. End to end: `tests/test_main.py › test_create_app_wires_allowlist_in_staging` (real `create_app` plus the lifespan: a stranger gets `suppressed` with 0 calls, an allowlisted address gets 1 call). Fail closed: `tests/test_main.py › test_allowlist_fail_closed_when_settings_mutated` (Q1). |
| 2 | Staging with a non-console transport and no allowlist refuses to start. Production with an allowlist refuses to start. Errors carry key names only. | `tests/test_config.py › test_staging_requires_allowlist[mailpit/gmail]` (flipped from `test_staging_mailpit_needs_no_allowlist`), `› test_staging_console_needs_no_allowlist`, `› test_allowlist_refused_in_production` (sentinel entry: `MAIL_RECIPIENT_ALLOWLIST` is in the error, the sentinel is not), `› test_allowlist_bad_entry_refused[...]`, `› test_allowlist_non_json_refused_hides_value`. Process level: `tests/test_startup.py › test_import_fails_staging_mailpit_without_allowlist`, `› test_import_fails_production_with_allowlist`, `› test_import_fails_staging_gmail_without_credentials`, `› test_import_fails_non_json_allowlist` (non-zero exit, key name in stderr, sentinel absent). |
| 3 | Shutdown with a non-empty queue returns in about 5 s through the lifespan and logs the dropped count. | `tests/test_main.py › test_lifespan_shutdown_drops_and_logs` (drain budget patched to 0.05 s, blocking fake transport, 3 mails: exit takes < 1 s, 3 records `dropped`, exactly one `mail_dropped reason=shutdown count=3`). `› test_lifespan_uses_default_drain` (a spy on `Dispatcher.aclose` sees `5.0`, without waiting 5 s). `› test_lifespan_starts_and_stops_worker`. The 5 s bound itself is MAIL-003b's `test_aclose_drops_after_timeout` / `test_aclose_default_timeout_is_5s`. |
| 4 | `app.*` INFO log lines reach stdout in the container. | `tests/test_startup.py › test_app_info_logs_reach_stdout`: a subprocess runs `import app.main, logging; logging.getLogger('app.probe').info('probe_line')`. `probe_line` must be in **stdout** and not in stderr. `tests/test_main.py › test_logging_handler_idempotent`, `› test_logging_handler_uses_current_stdout`, `› test_log_formatter_strips_exc_info` (Q2). Optional, if Docker is available locally: `docker build -t mail-svc-check . && docker run --rm mail-svc-check /app/.venv/bin/python -c "import app.main, logging; logging.getLogger('app.probe').info('probe_line')"` prints `probe_line` on stdout. |
| 5 | Carried item: a stray cancel of the worker logs `dispatcher_stopped exc_type=CancelledError`, drops the in-flight id and releases the mail, without setting `_closing`. The `suppress(Exception)` bookkeeping is tested. | `tests/test_delivery_dispatcher.py › test_stray_cancel_logs_and_drops_in_flight`, `› test_submit_refuses_after_stray_worker_cancel` (existing, unchanged), `› test_start_refused_after_stray_cancel`, `› test_stray_cancel_during_aclose_drain_drops_in_flight`, `› test_bookkeeping_error_does_not_end_worker`. |
| — | Message-ID domain comes from `MAIL_FROM`. | `tests/test_main.py › test_create_app_msgid_domain_from_mail_from` (`MAIL_FROM="mmlabs <noreply@mmlabs.online>"` → the Message-ID the fake transport records ends with `@mmlabs.online>`). |
| — | No leaks (R1, D7, D8). | `› test_sentinel_never_leaks[suppressed_submit/suppressed_worker/stray_cancel]` (new rows). `tests/test_main.py › test_asyncio_handler_logs_type_only` (Q3). `grep -nE "exc_info=|logger\.exception|str\(exc|repr\(exc" app/` returns nothing new. |
| — | Whole ticket | `make check` green; `docker build .` green (CI `docker` job if ghcr.io is blocked locally). |

## Ming verification after merge
- **Before deploying (M-7, already in `work/ming-todo.md`):** set `MAIL_RECIPIENT_ALLOWLIST` in the mail-service staging deploy env. It is a JSON list of plain ASCII addresses, e.g. `["you@example.com"]`. A bare non-JSON value is refused at startup. Make sure it is **not** set in production. Without it, staging with mailpit or gmail refuses to start. That is intended (fail closed), but it is an outage on deploy day.
- After the deploy: the staging container starts. Its logs are on **stdout**, which is new: INFO lines such as `mail_queued` are now visible. Until MAIL-004 there is no HTTP send path, so the "stranger → `mail_suppressed`, nothing in Mailpit/Gmail" check moves to MAIL-004's Ming verification.
- Production (when P5 deploys): the container must start with no `MAIL_RECIPIENT_ALLOWLIST`.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/core/config.py` | Add `field_validator("mail_recipient_allowlist")`. `_staging_allowlist_gate` (lines 97-107) changes to `!= "console"`. Production refusal goes first inside `_production_gate` (lines 62-81). Add property `recipient_allowlist`. Add `Field(repr=False)` on `mail_recipient_allowlist`, `smtp_username`, `mail_from` (Q5). Import `parse_single_recipient` from `app.delivery.mail` (stdlib only, no cycle: SA F1). | Scope item 1; AC2; D6 | **High** |
| `app/delivery/allowlist.py` | **Create.** `recipient_allowed`, `RecipientNotAllowed(Exception)`, `AllowlistTransport` | Scope item 2; AC1 | **High** |
| `app/delivery/dispatcher.py` | Add the `allowlist=` kwarg and wrap the transport in `__init__`. Add the `submit` allowlist step. Add `except RecipientNotAllowed` in `_process` (lines 235-240). Add the `_stopped` flag and the stray-cancel branch in `_on_worker_done` (lines 127-130), plus the `_stopped` checks in `submit` (line 81) and `start` (line 123). `aclose` reads `_in_flight` after awaiting the worker (lines 157-173). | Scope items 2, 6; AC1, AC5 | **High** |
| `app/main.py` | `create_app(settings=None, registry=None, *, transport=None)`. It builds the transport (fail fast), the `StatusStore` and the `Dispatcher` (allowlist, `msgid_domain`). It sets `app.state.dispatcher` and `app.state.status_store`, and adds the `_lifespan`. Add `_configure_logging()` with `_StdoutHandler` + `_SafeFormatter` (Q2). Add the type-only asyncio exception handler in the lifespan (Q3). **No router changes.** | Scope items 3, 4, 5; AC3, AC4 | **High** |
| `tests/conftest.py` | Add the `running_app(...)` async context manager helper: builds via `create_app` and runs `app.router.lifespan_context(app)`. MAIL-004 reuses it. | AC1, AC3; MAIL-004 needs a started worker (SA F5) | no |
| `tests/test_config.py` | Flip line 104. Set the allowlist in `test_mailpit_real_mail_ports_refused` (lines 284-294, staging row). Remove the allowlist line from `test_production_error_names_not_values` (lines 55-67, see Approach 1.4). Add the new tests listed below. | AC2 | no |
| `tests/test_delivery_allowlist.py` | **Create.** | AC1, D6 pure logic | no |
| `tests/test_delivery_dispatcher.py` | New tests below. New sentinel rows in `_scenario` (line 477) and the parametrize (line 521). | AC1, AC5, R1 | no |
| `tests/test_main.py` | **Create.** Lifespan, wiring, logging tests. | AC1, AC3, AC4 | no |
| `tests/test_health.py` | The gmail rows (lines 26-44) pass `transport=FakeTransport()` to `create_app`. Building gmail without credentials now fails at startup. | Scope item 5 | no |
| `tests/test_startup.py` | Add 5 subprocess tests (below). | AC2, AC4 | no |

No other file. Not touched: `Dockerfile`, `pyproject.toml`, `uv.lock`, the `.env.example` file (no new key), `app/api/**`, `app/registry/**`, `app/render/**`, `app/mail/**`, `app/delivery/{transports,ids,mail,status,errors}.py`. No new dependency.

## Data model / migration
None (M11). In memory only: the new `Dispatcher._stopped: bool` and `Dispatcher._allowlist: frozenset[str] | None`, plus `app.state.dispatcher` and `app.state.status_store`.

## API contract
None. No endpoint changes. Internal contract for MAIL-004 (SA R9): `request.app.state.dispatcher: Dispatcher` and `request.app.state.status_store: StatusStore`. MAIL-004 adds its own typed dependencies in `app/api/`. `create_app(..., transport=...)` is the test seam.

## Tests to write
Reused fakes: `FakeTransport`, `_mail`, `Harness`, `SENTINEL`, `KEY_RE`, `ALLOWED_KEYS` from `tests/test_delivery_dispatcher.py`. That file already imports from `tests/test_delivery_transports.py`, so this follows the same pattern. Every lifespan test enters it through `async with running_app(...)`, never a manual `__aenter__`, because the test loop is session scoped.

| Test (file › name) | Covers |
|---|---|
| `test_delivery_allowlist.py › test_recipient_allowed[...]` | Allowlist `{"a@x.com","k@x.com"}`: `A@X.COM` matches. These do **not** match: `"K@x.com"` (Kelvin sign: proves `isascii()` runs before `lower()`), `a@x.coс` (Cyrillic с), `a+t@x.com`, `a@sub.x.com`, `b@x.com`. An empty allowlist matches nothing. |
| `test_delivery_allowlist.py › test_comment_form_matches_envelope` | `OutboundMail(to="a(c)@x.com")` matches `a@x.com`, and the inner fake receives a mail whose `.to == "a@x.com"` (the check and the envelope use the same value: SEC F2) |
| `test_delivery_allowlist.py › test_allowlist_transport_blocks_before_inner` | On a mismatch, `RecipientNotAllowed` is raised, the inner call list is empty and the message has no `To`/`From` added (`_prepare_headers` never ran). On a match, the inner transport is called once. |
| `test_delivery_allowlist.py › test_recipient_not_allowed_shape` | `str(e) == "recipient not allowed"`, and `not issubclass(RecipientNotAllowed, MailDeliveryError)` (never retried: SEC F5) |
| `test_config.py › test_staging_requires_allowlist[mailpit/gmail]` | Flipped from line 104. `MAIL_RECIPIENT_ALLOWLIST` is in the error. |
| `test_config.py › test_staging_console_needs_no_allowlist` | Staging + console + no allowlist → OK, `recipient_allowlist is None` |
| `test_config.py › test_allowlist_refused_in_production` | `PRODUCTION_ENV` + `["<SENTINEL>@example.com"]` → the error names `MAIL_RECIPIENT_ALLOWLIST`, the sentinel is absent. Also with `SMTP_USERNAME` missing: the allowlist error is still the one reported (deterministic, SA Q7). |
| `test_config.py › test_allowlist_normalised` | `[" A@Example.COM ", "a@example.com", "b@example.com"]` → `["a@example.com", "b@example.com"]` |
| `test_config.py › test_allowlist_bad_entry_refused[comma/display_name/crlf/non_ascii/kelvin/empty/whitespace_inside/two_at]` | Fixed message `MAIL_RECIPIENT_ALLOWLIST entries must each be one plain ASCII address`. The sentinel inside the entry is absent from `str(exc.value)`. |
| `test_config.py › test_allowlist_non_json_refused_hides_value` | `MAIL_RECIPIENT_ALLOWLIST=<SENTINEL>@x.com` (not JSON) → `SettingsError`. `"mail_recipient_allowlist"` appears in `str(exc).lower()`, the sentinel does not (SA R1). |
| `test_config.py › test_recipient_allowlist_property[...]` | local/test, no entries → `None`. local/test with entries → frozenset. staging console, no entries → `None`. staging mailpit with entries → frozenset. production → `None`. Fail closed (Q1): a staging mailpit `Settings` built with an entry, then `mail_recipient_allowlist = []` set afterwards → `frozenset()`, not `None`. |
| `test_config.py › test_settings_repr_hides_addresses` | `repr(Settings(...))` holds no allowlist entry, `smtp_username` or `mail_from` sentinel (Q5) |
| `test_config.py › test_mailpit_real_mail_ports_refused` (edit) | The staging row sets `MAIL_RECIPIENT_ALLOWLIST`, so it still fails on `MAILPIT_PORT` |
| `test_delivery_dispatcher.py › test_suppressed_at_submit` | AC1, submit path (see the AC table) |
| `› test_suppressed_in_worker` | AC1, worker path (see the AC table) |
| `› test_allowlisted_recipient_is_sent` | AC1, positive case |
| `› test_suppressed_check_after_duplicate_and_size` | A duplicate id still raises `ValueError` and an oversize message still raises `ValueError("message too large")` for a non-allowlisted recipient (check order: SA R3) |
| `› test_stray_cancel_logs_and_drops_in_flight` | `FakeTransport(["block"])`, 2 mails, start, spin, `d._worker.cancel()`, spin. Exactly one `dispatcher_stopped exc_type=CancelledError` line with keys ⊂ `ALLOWED_KEYS`. `m1` is `dropped`, `m2` is still `queued`. A `weakref` to `m1` is dead after `gc.collect()`. `d._closing is False`, `d._worker is None`, `submit` raises `DispatcherClosed`. A later `aclose(0)` logs `mail_dropped reason=shutdown count=1` (only `m2`). |
| `› test_start_refused_after_stray_cancel` | After a stray cancel, `start()` creates no new task (`d._worker is None`) |
| `› test_stray_cancel_during_aclose_drain_drops_in_flight` | `aclose(timeout=1)` started as a task while `m1` blocks. The worker is cancelled from outside during the drain. After `aclose` returns, `m1` is `dropped`, not left `queued`. |
| `› test_bookkeeping_error_does_not_end_worker` | A `StatusStore` subclass whose `update(..., last_error_kind="internal")` raises `RuntimeError(SENTINEL)`. Script `[_internal, None]` for `a`, `b`: `b` ends `sent`, the worker is alive, `submit` still works, `d._in_flight is None`, the sentinel is absent from `caplog.text` (SA R5) |
| `› test_sentinel_never_leaks[suppressed_submit/suppressed_worker/stray_cancel]` | New rows: the existing assertions over logs, records and exceptions |
| `› test_outbound_mail_released_after_final_state[suppressed]` | New row (worker path): the mail is released |
| `test_main.py › test_lifespan_starts_and_stops_worker` | Inside `running_app`: the `app.state.dispatcher._worker` task is running. After exit, `_closing` is true and `submit` raises `DispatcherClosed`. |
| `test_main.py › test_lifespan_shutdown_drops_and_logs` | AC3 (see the AC table) |
| `test_main.py › test_lifespan_uses_default_drain` | AC3: the spy sees `timeout == 5.0` (`app.main.SHUTDOWN_DRAIN_SECONDS` is not patched) |
| `test_main.py › test_create_app_wires_allowlist_in_staging` | AC1 end to end (staging + mailpit + `["ok@example.com"]` + fake transport) |
| `test_main.py › test_allowlist_fail_closed_when_settings_mutated` | Q1: staging mailpit settings with an entry, then `mail_recipient_allowlist = []`, then `create_app(settings, transport=fake)`. Any recipient → `"suppressed"`, 0 calls. |
| `test_main.py › test_create_app_msgid_domain_from_mail_from` | Message-ID domain (see the AC table) |
| `test_main.py › test_app_state_exposes_dispatcher_and_status_store` | `isinstance(app.state.dispatcher, Dispatcher)`, and `app.state.status_store` is the same store the dispatcher writes to (submit → `status_store.get(id)` is `queued`) |
| `test_main.py › test_create_app_fails_fast_on_transport_error` | Staging + gmail + allowlist with no SMTP keys and no injected transport → `ValueError` naming `SMTP_USERNAME`, raised from `create_app` |
| `test_main.py › test_logging_handler_idempotent` | Two `create_app` calls → exactly one handler named `mail-service` on `logging.getLogger("app")`. Handler and logger are at INFO, and `propagate` is true. |
| `test_main.py › test_logging_handler_uses_current_stdout` | `monkeypatch.setattr(sys, "stdout", io.StringIO())` **after** the handler exists. An `app.x` INFO record lands in that StringIO (no stale stream: SA R7). |
| `test_main.py › test_log_formatter_strips_exc_info` | Q2: the handler's formatter on a record with `exc_info` from `RuntimeError(SENTINEL)` and `stack_info="S-" + SENTINEL`. Output has no sentinel and no `Traceback`, ends with ` exc_type=RuntimeError`, and the original record keeps its `exc_info` (a copy is formatted). |
| `test_main.py › test_asyncio_handler_logs_type_only` | Q3: inside `running_app`, `loop.call_exception_handler({"message": SENTINEL, "exception": RuntimeError(SENTINEL)})` → caplog has exactly `asyncio_error exc_type=RuntimeError` and no sentinel. After exit, `loop.get_exception_handler()` is the previous one again. |
| `test_health.py › test_ready_gmail_missing_keys_503`, `› test_ready_503_body_has_no_key_names` (edit) | Pass `transport=FakeTransport()`; the assertions stay the same |
| `test_startup.py › test_import_fails_staging_mailpit_without_allowlist` | `APP_ENV=staging MAIL_TRANSPORT=mailpit MAILPIT_HOST=mailpit` → non-zero exit, `MAIL_RECIPIENT_ALLOWLIST` in stderr |
| `test_startup.py › test_import_fails_production_with_allowlist` | `PRODUCTION_ENV` + `MAIL_RECIPIENT_ALLOWLIST=["<SENTINEL>@example.com"]` → key in stderr, sentinel absent |
| `test_startup.py › test_import_fails_staging_gmail_without_credentials` | Staging + gmail + allowlist + `SMTP_USERNAME=<SENTINEL>` (no password) → `SMTP_PASSWORD` in stderr, sentinel absent (fail fast) |
| `test_startup.py › test_import_fails_non_json_allowlist` | `MAIL_RECIPIENT_ALLOWLIST=<SENTINEL>@x.com` → non-zero exit, `mail_recipient_allowlist` in stderr (case-insensitive), sentinel absent |
| `test_startup.py › test_app_info_logs_reach_stdout` | AC4 (see the AC table) |

### Mutations the reviewer runs (each must fail at least one test)
| # | Mutation | Killed by |
|---|---|---|
| M1 | `recipient_allowed`: `to.lower()` before the ASCII check (e.g. `to.lower().isascii() and …`) | `test_recipient_allowed[kelvin]` |
| M2 | Config validator: `lower()` before `isascii()` | `test_allowlist_bad_entry_refused[kelvin]` |
| M3 | Config validator: drop `strip()` | `test_allowlist_normalised` |
| M4 | Remove the allowlist step in `submit` | `test_suppressed_at_submit` (returns `"queued"`) |
| M5 | Do not wrap the transport in `Dispatcher.__init__` | `test_suppressed_in_worker`, `test_create_app_wires_allowlist_in_staging` (after M4) |
| M6 | Remove `except RecipientNotAllowed` in `_process` | `test_suppressed_in_worker` (ends `failed`/`internal`) |
| M7 | `RecipientNotAllowed(MailDeliveryError)` | `test_recipient_not_allowed_shape` |
| M8 | `_staging_allowlist_gate` back to `== "gmail"` | `test_staging_requires_allowlist[mailpit]`, `test_import_fails_staging_mailpit_without_allowlist` |
| M9 | Remove the production refusal | `test_allowlist_refused_in_production`, `test_import_fails_production_with_allowlist` |
| M10 | `recipient_allowlist` returns `None` when empty (old design) | `test_recipient_allowlist_property[fail_closed]`, `test_allowlist_fail_closed_when_settings_mutated` |
| M11 | `create_app` does not pass `allowlist=` | `test_create_app_wires_allowlist_in_staging` |
| M12 | Stray-cancel branch: drop `self._worker = None` | `test_stray_cancel_logs_and_drops_in_flight` (weakref) |
| M13 | `submit` no longer checks `_stopped` | `test_submit_refuses_after_stray_worker_cancel` |
| M14 | Stray-cancel branch sets `_closing = True` instead of `_stopped` | `test_stray_cancel_logs_and_drops_in_flight` (`_closing is False`) |
| M15 | `start()` no longer checks `_stopped` | `test_start_refused_after_stray_cancel` |
| M16 | `aclose` reads `_in_flight` only when the worker is still running (old code) | `test_stray_cancel_during_aclose_drain_drops_in_flight` |
| M17 | Remove `contextlib.suppress(Exception)` in `_run` (line 213) | `test_bookkeeping_error_does_not_end_worker` |
| M18 | Lifespan without `aclose` / without `start` | `test_lifespan_starts_and_stops_worker` |
| M19 | Lifespan calls `aclose()` with no argument (patched constant ignored) | `test_lifespan_shutdown_drops_and_logs` (slow) |
| M20 | `msgid_domain` not passed (`"localhost"`) | `test_create_app_msgid_domain_from_mail_from` |
| M21 | `create_app` catches the `build_transport` error or builds lazily | `test_create_app_fails_fast_on_transport_error`, `test_import_fails_staging_gmail_without_credentials` |
| M22 | `_configure_logging` without the name check | `test_logging_handler_idempotent` |
| M23 | Handler binds `sys.stdout` once at creation | `test_logging_handler_uses_current_stdout` |
| M24 | `_SafeFormatter` keeps `exc_info` / `stack_info` | `test_log_formatter_strips_exc_info` |
| M25 | asyncio handler logs `context["message"]`, or does not restore the previous handler | `test_asyncio_handler_logs_type_only` |
| M26 | Handler attached to the root logger instead of `app`, or to stderr | `test_app_info_logs_reach_stdout`, `test_logging_handler_idempotent` |

## Approach
Five commits, prefix `MAIL-003c:`. Each one leaves `make check` green.

**Commit 1 — `MAIL-003c: allowlist config (validator, staging gate for any non-console transport, production refusal)`**
(`app/core/config.py`, `tests/test_config.py`)
1. `field_validator("mail_recipient_allowlist")` (mode after). For each entry, in this order (SEC F3): `e = raw.strip()` → `e.isascii()` → `parse_single_recipient(e)` → `.lower()`. Inside a `try`, only set `ok = False`. **After** the block, `raise ValueError("MAIL_RECIPIENT_ALLOWLIST entries must each be one plain ASCII address")`, so nothing is chained. Return `sorted(set(entries))`.
2. `_staging_allowlist_gate`: the condition becomes `app_env == "staging" and mail_transport != "console" and not mail_recipient_allowlist`. Message: `"MAIL_RECIPIENT_ALLOWLIST must be set in staging unless MAIL_TRANSPORT=console"`.
3. `_production_gate`: right after the `mail_transport != "gmail"` check and **before** the missing-keys list, `if self.mail_recipient_allowlist: raise ValueError("MAIL_RECIPIENT_ALLOWLIST must not be set in production")`.
4. `tests/test_config.py › test_production_error_names_not_values` (lines 55-67) sets `MAIL_RECIPIENT_ALLOWLIST` and asserts `SMTP_USERNAME`. With step 3, it would now report the allowlist instead. Remove that one env line. Its sentinel-in-allowlist purpose moves to the new `test_allowlist_refused_in_production`.
5. Property `recipient_allowlist -> frozenset[str] | None` (Q1, fail closed):
   `None` if `app_env == "production"`; else `frozenset(entries)` if entries; else `frozenset()` if `app_env == "staging" and mail_transport != "console"`; else `None`.
   Docstring: "empty frozenset = suppress everything; `None` = no allowlist".
6. `Field(default=None, repr=False)` on `smtp_username` and `mail_from`, and `Field(default_factory=list, repr=False)` on `mail_recipient_allowlist` (Q5, R1).
7. Tests as listed.

**Commit 2 — `MAIL-003c: AllowlistTransport and suppression at submit and in the worker`**
(`app/delivery/allowlist.py`, `app/delivery/dispatcher.py`, `tests/test_delivery_allowlist.py`, `tests/test_delivery_dispatcher.py`)
1. `allowlist.py` (imports `OutboundMail` and `Transport` only):
   - `recipient_allowed(to: str, allowlist: frozenset[str]) -> bool`: `return to.isascii() and to.lower() in allowlist`. Exact match: no `+tag` stripping, no wildcard, no casefold (D6).
   - `class RecipientNotAllowed(Exception)` with the fixed message `"recipient not allowed"`. It is **not** a `MailDeliveryError`.
   - `class AllowlistTransport` with `__init__(inner, allowlist)` and `async send(mail)`. On a mismatch it raises `RecipientNotAllowed()` **before** `inner.send`, on every call. Otherwise it awaits `inner.send(mail)`.
2. `Dispatcher.__init__`: new kwarg `allowlist: frozenset[str] | None = None`. Set `self._allowlist = allowlist`. If it is not `None`, `self._transport = AllowlistTransport(transport, allowlist)`. The dispatcher is the only holder of the transport, so no unwrapped path exists (SEC Rec 3).
3. `submit`: new step after the size check (line 93) and before the Message-ID stamp (line 94):
   if `self._allowlist is not None and not recipient_allowed(mail.to, self._allowlist)`, then `status.add(StatusRecord(..., status="suppressed", attempts=0, last_error_kind=None, created_at=now, sent_at=None))`, `_log(INFO, "mail_suppressed", mail)`, `return "suppressed"`. Never queued, no headers stamped.
   Order stays closed → duplicate → serialisable/size → **allowlist** → stamp → enqueue (SA R3).
4. `_process`: add `except RecipientNotAllowed: suppressed = True` next to `except MailDeliveryError` (lines 239-240). Copy out only the flag. After the `try`, if `suppressed`: update the record to `status="suppressed"` (it was `queued`, checked at the top of `_process`), keep `attempts` at real transport calls (0, because the wrapper raises before the inner send: SEC Rec 3), `_log(INFO, "mail_suppressed", mail)`, `return`. Never retried. No extra pre-loop check (SA R3; costs at most one 1 s pacing slot).
5. Tests as listed. Add the `suppressed_submit` / `suppressed_worker` rows to `_scenario` and the sentinel parametrize, and `suppressed` to the weakref parametrize.

**Commit 3 — `MAIL-003c: stray worker cancel stops the dispatcher; bookkeeping test`**
(`app/delivery/dispatcher.py`, `tests/test_delivery_dispatcher.py`)
1. `self._stopped = False` in `__init__`. The flag means the worker ended outside `aclose`. It is distinct from `_closing`.
2. `_on_worker_done`, replacing `if task.cancelled(): return` (lines 129-130):
   ```
   if task.cancelled():
       if self._closing:          # aclose's own cancel
           return
       self._stopped = True
       ref, self._in_flight = self._in_flight, None
       if ref is not None:
           self._drop(ref[0])     # dropped = "may have been sent" (§7.2 final state)
       self._log(logging.ERROR, "dispatcher_stopped", exc_type="CancelledError")
       self._worker = None        # the cancelled task's traceback holds the mail (SA F4, SEC F4)
       return
   ```
   One log line only, with no extra `mail_dropped` line, because D7 allows `reason` = `shutdown|queue_full` only (SA Q2). The exception branch is unchanged: it still sets `_closing`.
3. `submit` line 81: `if self._closing or self._stopped or (self._worker is not None and self._worker.done())`. Keep `done()`: it covers the gap before the `call_soon` done-callback runs. `start()` line 123: `if self._worker is None and not self._closing and not self._stopped`.
4. `aclose`: after the worker has been awaited (or found already done), read `self._in_flight` unconditionally, clear it, and pass its id to `_drop_all`. `_in_flight` stays set when the task ends cancelled (line 220 is skipped). Today it is read only while the worker is still running (lines 165-167). So a stray cancel that lands while `aclose` is draining (callback returns early because `_closing` is set) would otherwise leave the in-flight record `queued` forever. `_drop` already ignores non-`queued` records.
5. `test_bookkeeping_error_does_not_end_worker` and the stray-cancel tests as listed. The existing `test_submit_refuses_after_stray_worker_cancel` stays as is. It now passes through `_stopped`, so M13 kills it.

**Commit 4 — `MAIL-003c: wire the dispatcher into the app (fail-fast transport, lifespan, app.state)`**
(`app/main.py`, `tests/conftest.py`, `tests/test_main.py`, `tests/test_health.py`, `tests/test_startup.py`)
1. `create_app(settings: Settings | None = None, registry: Registry | None = None, *, transport: Transport | None = None) -> FastAPI`. There is **no** `dispatcher=` kwarg (SA R6, SEC Rec 3: an injectable dispatcher would bypass `settings.recipient_allowlist`).
2. Build order, before `FastAPI(...)`, so a failure stops startup:
   `transport = transport if transport is not None else build_transport(settings)` (fail fast; `build_transport` names keys only),
   `status_store = StatusStore()`,
   `dispatcher = Dispatcher(transport, status=status_store, msgid_domain=msgid_domain(settings.mail_from), allowlist=settings.recipient_allowlist)`.
   `asyncio.PriorityQueue` binds to a loop lazily on 3.12, so the import-time `app = create_app()` stays safe (SA R6).
3. `FastAPI(..., lifespan=_lifespan)`. Set `app.state.dispatcher = dispatcher` and `app.state.status_store = status_store`.
4. `_lifespan(app)` (`@asynccontextmanager`): `dispatcher = app.state.dispatcher`; `dispatcher.start()`; `try: yield` / `finally: await dispatcher.aclose(SHUTDOWN_DRAIN_SECONDS)`. `SHUTDOWN_DRAIN_SECONDS` is imported into `app.main` from `app.delivery.dispatcher` and read at call time, so tests can monkeypatch `app.main.SHUTDOWN_DRAIN_SECONDS` (SA R6/R8). Commit 5 adds the asyncio handler here.
5. `tests/conftest.py`: `@asynccontextmanager async def running_app(settings=None, *, transport=None, registry=None) -> AsyncIterator[FastAPI]`. It does `app = create_app(settings or make_settings(), registry, transport=transport)` and then `async with app.router.lifespan_context(app): yield app`. Not `TestClient`: it runs the lifespan on its own loop in a portal thread, which clashes with the session-scoped asyncio loop (SA R8).
6. `tests/test_health.py`, `tests/test_startup.py` and `tests/test_main.py` (wiring and lifespan tests) as listed.

**Commit 5 — `MAIL-003c: app.* logging to stdout without exception text; type-only asyncio handler`**
(`app/main.py`, `tests/test_main.py`, `tests/test_startup.py`)
1. `class _StdoutHandler(logging.StreamHandler)`. `emit(record)` sets `self.stream = sys.stdout` before `super().emit(record)`, so the stream is looked up at emit time. This is mypy-friendly, with no property override.
2. `class _SafeFormatter(logging.Formatter)`. `format(record)`: `r = copy.copy(record)`, `name = type(r.exc_info[1]).__qualname__ if r.exc_info and r.exc_info[1] is not None else None`, `r.exc_info = r.exc_text = r.stack_info = None`, `text = super().format(r)`, then append ` exc_type=<name>` when it was set. Format string: `%(asctime)s %(levelname)s %(name)s %(message)s` (Q2).
3. `_configure_logging()`: `log = logging.getLogger("app")`. If no handler has `name == "mail-service"`: create the handler, set its name, level INFO and formatter, and add it. Always `log.setLevel(logging.INFO)`. Leave `propagate` on, so caplog still works. Docstring: a future root handler (e.g. uvicorn `--log-config`) would print lines twice. Called at the top of `create_app` (idempotent; covers non-import callers).
4. Asyncio handler (Q3), in `_lifespan`: `loop = asyncio.get_running_loop()`, `previous = loop.get_exception_handler()`, `loop.set_exception_handler(_asyncio_exception_handler)`, and in the `finally` (after `aclose`), `loop.set_exception_handler(previous)`. `_asyncio_exception_handler(loop, context)` logs only `logger.error("asyncio_error exc_type=%s", type(exc).__qualname__ if isinstance(exc := context.get("exception"), BaseException) else "-")`, where `logger = logging.getLogger(__name__)` (`app.main`). It never logs `context["message"]`, the exception or its traceback.
5. Tests as listed.

CLAUDE.md rules:
- **R1**:
  - New log lines carry only event + id/type/app (`mail_suppressed`) or `exc_type` (`dispatcher_stopped`, `asyncio_error`, formatter suffix).
  - `RecipientNotAllowed` has a fixed message, and the config errors are fixed and unchained.
  - Settings `repr` hides addresses (Q5), and the formatter drops tracebacks (Q2).
  - Sentinel tests cover every new path.
- **R5**: staging refuses any real-SMTP transport without an allowlist. The allowlist is enforced at submit and again in the wrapper on every send, and it fails closed when emptied (Q1). Tests only use `FakeTransport`, and the autouse network guard stays in place.
- **R6**: config from env only, no new key. Production refuses an allowlist, and messages name keys only.
- **R8**: only the files listed. The orchestrator handles D11 and the debt items (Q6, Q7).

Size: about 160 app lines and about 380 test lines, roughly 540 changed lines. That is above the ~400 guide, but this is the slice MAIL-003b's split already designed (Size S, mostly tests). No further split is proposed (Q8).

## Specialist input used
Adopted where both consults agree:
- Drop `create_app(dispatcher=)` and keep only `transport=` (SA R6 / Q1, SEC Rec 3 / Q5).
- Stray cancel: a separate `_stopped` flag, `_worker = None`, in-flight → `dropped`, one `dispatcher_stopped exc_type=CancelledError` line, `_closing` untouched, `submit` and `start` refuse (SA R4 / Q2, SEC Rec 4 / Q6).
- `except RecipientNotAllowed` in `_process` next to `MailDeliveryError`, and not a `MailDeliveryError` subclass (SA F1/R3, SEC F5/Rec 3).
- Suppressed at submit after the duplicate and size checks, before the stamp, never queued (SA R3, SEC Rec 3).
- `isascii()` before `lower()` in both config and match (SA R1/R2, SEC F3/Rec 2).
- Handler on `app`, stdout looked up at emit, idempotent by name, `propagate` on (SA R7, SEC Rec 5).
- Lifespan tests through `app.router.lifespan_context`, not `TestClient`, plus the shared `running_app` helper (SA R8).
- Bookkeeping test for `suppress(Exception)` (SA R5, SEC Rec 4).
- Message-ID domain passed through `msgid_domain(settings.mail_from)` (SA F1, SEC Rec 9).
- `app.state.status_store` for MAIL-004 (SA R9 / Q3).
- Subprocess startup tests with a sentinel (SA R8, SEC Rec 7).
- Non-JSON allowlist test (SA R1, SEC F7).

Decided here (no disagreement, so not put to Ming):
- Worker-path suppression records `attempts=0`, meaning real transport calls (SEC Rec 3), not the attempt number (SA R3). The wrapper always refuses on attempt 1, so the two only differ in wording.
- Production allowlist error reported first (SA Q7).
- No pre-loop allowlist check in `_process` (SA Q4).
- Logging configured in `create_app` (SA Q5).
- `aclose` reads `_in_flight` after awaiting the worker. This is my addition, found while checking SA R4: it closes the race between `aclose` and a stray cancel. One line, same carried item.

Differences and extras, decided as Ming questions:
- SEC Rec 1 (fail-closed empty frozenset) → Q1, adopt.
- SEC Rec 5 `_SafeFormatter` → Q2, adopt.
- SEC Rec 6 asyncio handler → Q3, adopt, with restore on exit (my addition: the session-scoped test loop must not keep it).
- SEC Q4 `MAIL_FROM` production validation → Q4, **not** adopted (not in ticket scope), proposed as debt.
- SEC Rec 8 `Field(repr=False)` → Q5, adopt.
- SEC Q2 D11 → Q6.
- Debt items (SEC Q7/Q8, SA Q6) → Q7.

Rejected:
- SEC Rec 1's extra `assert` in `create_app`. It is redundant with the property, and `assert` is stripped under `-O`. The mutation test covers it.
- SEC Rec 9's optional `_HOST` length tightening (cosmetic, outside this ticket).

## Assumptions
- **Hotspots:**
  - MAIL-007 (REVIEW) touches `app/registry/**`, `app/render/**` (incl. `links.py`, which `config.py` imports), `app/mail/identifier.py` and templates. It touches none of this ticket's files, so no rebase conflict is expected.
  - MAIL-004 and MAIL-005 (BACKLOG, depend on this ticket) will edit `app/main.py` and `app/core/config.py` after it merges.
  - Merge `main` right before review.
- The F2 finding: with fail-fast, the `/health/ready` 503 branch cannot be reached in a deployed app (production gate plus `build_transport`). Its tests keep passing with an injected fake. MAIL-005 owns "ready degraded" (§7.3), so nothing changes here. The orchestrator should make sure MAIL-005's plan covers it (SA Q6).
- uvicorn applies its logging config before importing `app.main` and does not disable existing loggers (SA F3), so the handler survives. The Dockerfile `CMD` keeps no `--log-config` and no `--workers`.
- `mail_suppressed` on the submit path carries no `attempt` (none was made). That is within D2's fields.
- Existing apps built with `PRODUCTION_ENV` in tests (`test_caller`, `test_errors`, `test_preview_api`) now build a real `GmailSmtpTransport`. Its constructor opens no connection, and the worker is not started without the lifespan, so nothing sends.
- Graceful-shutdown timing (uvicorn `--timeout-graceful-shutdown`, Docker grace) is already tracked under P5 debt spaceM#88. The `Dockerfile` does not change here.

## Blocking questions
None. Every open point below has a default, and the plan assumes it.

## Questions for Ming
Batch numbering continues from batch 2026-12-05-1 Q26, so these are **Q27–Q34**.

1. **(Q27) Fail-closed allowlist when it ends up empty in staging.** In staging with a non-console transport, should `Settings.recipient_allowlist` return an empty set (every recipient `suppressed`) instead of `None` (no check)?
   *Why:* `Settings` is mutable, and `model_construct` skips validators. With `None`, a mutated or constructed settings object would send to anyone from staging. No behaviour change while the startup gate works.
   **Default: yes, empty set = suppress all.**
2. **(Q28) `_SafeFormatter` on the new stdout handler.** Should it strip `exc_info`/`stack_info` and append only ` exc_type=<class>`?
   *Why:* `logging.Formatter` prints the traceback text whenever a record carries one. A single future `logger.exception` under `app.*` would print SMTP reply text (which quotes the recipient) to stdout (R1, D8). About 10 lines in `app/main.py`.
   **Default: yes.**
3. **(Q29) Type-only asyncio exception handler.** Install it in the lifespan (logs `asyncio_error exc_type=<class>`, never the message), and restore the previous handler on shutdown?
   *Why:* asyncio's default handler ("Task exception was never retrieved", "Exception in callback") prints `str(exc)` and the full traceback to stderr, outside `app.*`. MAIL-003b's appsec review listed this as a MAIL-003c follow-up. About 10 lines plus 1 test.
   **Default: yes.**
4. **(Q30) Validate `MAIL_FROM` in production.** Refuse to start when it is not one plain ASCII address, or when its domain falls back to `localhost`?
   *Why:* a malformed `MAIL_FROM` silently produces `@localhost` Message-IDs, which hurts deliverability, and the raw value goes into the envelope. It is not in this ticket's scope, though, and it touches the production gate.
   **Default: no change here. A `debt` issue (`project:mail-service`) instead, to land before P5.**
5. **(Q31) `Field(repr=False)` on `mail_recipient_allowlist`, `smtp_username` and `mail_from`.**
   *Why:* these are plain `str` fields. `app.state.settings` is one `repr()` away from printing the allowlist addresses and the Gmail account (R1). 3 lines plus 1 test.
   **Default: yes.**
6. **(Q32) Record D11 for the new log events.** Proposed text: "`dispatcher_stopped exc_type=<class>` (worker ended outside `aclose`: an unexpected exception with no in-flight mail, or a stray cancel; no id), `asyncio_error exc_type=<class>` (loop exception handler), and an ` exc_type=<class>` suffix from the stdout formatter. Class name only; same field rules as D7."
   *Why:* `dispatcher_stopped` already ships (MAIL-003b) but is not in spec §7.4, D2 or D7. MAIL-003b's security review asked for the choice to be recorded.
   **Default: yes, the orchestrator appends D11.**
7. **(Q33) Debt and follow-ups (none filed by me).**
   (a) Add "uvicorn `--timeout-graceful-shutdown` + Docker `stop_grace_period` ≥ 15 s + pin single worker" to the existing P5 debt **spaceM#88** (comment) rather than a new issue.
   (b) The Q30 `MAIL_FROM` debt issue.
   (c) One line in MAIL-004's plan: build `OutboundMail` only from registry-validated `type`/`app`, because `_log` prints them with `%s` and a CR/LF would forge log lines (SEC F12).
   (d) Make sure MAIL-005's plan covers the now-unreachable `/health/ready` 503 branch; open a debt issue only if it does not.
   **Default: yes to all four.**
8. **(Q34) One PR at about 540 changed lines (about 70 % tests).** This is above the ~400-line guide, but it is the already-split slice 2.
   **Default: one PR, no further split.**

## Split proposal
None. This is slice 2 of MAIL-003b's approved split. See Q34 for the size note.
