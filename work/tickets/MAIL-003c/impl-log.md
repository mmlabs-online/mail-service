# Impl log — MAIL-003c

## Attempt 1 — 2026-12-05

Five commits, in plan order, each with `make check` green. Defaults taken for Q27–Q34 (Q30: no `MAIL_FROM` change, debt spaceM#97).

### Adaptations from the plan
- `_process` suppression: the update sets only `status="suppressed"` and leaves `attempts` alone (the wrapper refuses before any send, so it stays 0 on attempt 1). Same result as the plan, one less argument.
- `aclose`: the pre-cancel read of `_in_flight` is replaced by one read in the final `finally` (after the worker ended), then cleared. It covers both the normal cancel and a stray cancel during the drain.
- Existing test `test_cancelled_error_propagates` asserted the in-flight mail stays `queued` after a stray cancel. It now asserts `dropped`, which is the intended new behaviour (commit 3).
- `tests/test_health.py`: the `_client` helper passes `FakeTransport()` for every row, not only the two gmail rows (it is the only constructor there).
- `test_lifespan_uses_default_drain`: the spy takes `drain` with no default, so a call without the argument fails (M19). The 5 s value is checked by the spy; the slow path by `test_lifespan_shutdown_drops_and_logs`.
- `_StdoutHandler` needs `# type: ignore[type-arg]` (untyped generic base under `mypy --strict`).

### Files touched
| File | Required because |
|---|---|
| `app/core/config.py` | allowlist validator, `recipient_allowlist` (fail closed), staging gate for any non-console transport, production refusal, `repr=False` (Q31) |
| `app/delivery/allowlist.py` (new) | `recipient_allowed`, `RecipientNotAllowed`, `AllowlistTransport` |
| `app/delivery/dispatcher.py` | `allowlist=` kwarg and wrapper, submit suppression, `_process` suppression, `_stopped` and stray-cancel branch, `aclose` in-flight read |
| `app/main.py` | `create_app(transport=)`, fail-fast transport, dispatcher and store on `app.state`, lifespan, stdout logging, `_SafeFormatter`, asyncio handler |
| `tests/conftest.py` | `running_app` helper |
| `tests/test_config.py`, `tests/test_delivery_allowlist.py` (new), `tests/test_delivery_dispatcher.py`, `tests/test_main.py` (new), `tests/test_health.py`, `tests/test_startup.py` | plan test list |

### Tests added / changed
- test_config: `test_staging_requires_allowlist[mailpit/gmail]` (flipped), `test_staging_console_needs_no_allowlist`, `test_allowlist_refused_in_production`, `test_allowlist_normalised`, `test_allowlist_bad_entry_refused` x8, `test_allowlist_non_json_refused_hides_value`, `test_recipient_allowlist_property` x4 + `_none_in_production` + `_fail_closed`, `test_settings_repr_hides_addresses`; edited `test_production_error_names_not_values`, `test_mailpit_real_mail_ports_refused`.
- test_delivery_allowlist: `test_recipient_allowed` x7, `test_empty_allowlist_matches_nothing`, `test_comment_form_matches_envelope`, `test_allowlist_transport_blocks_before_inner`, `test_recipient_not_allowed_shape`.
- test_delivery_dispatcher: `test_suppressed_at_submit`, `_in_worker`, `test_allowlisted_recipient_is_sent`, `test_suppressed_check_after_duplicate_and_size`, `test_stray_cancel_logs_and_drops_in_flight`, `test_start_refused_after_stray_cancel`, `test_stray_cancel_during_aclose_drain_drops_in_flight`, `test_bookkeeping_error_does_not_end_worker`; new rows in `test_sentinel_never_leaks` (suppressed_submit, suppressed_worker) and `test_outbound_mail_released_after_final_state[suppressed]`.
- test_main (new): lifespan start/stop, shutdown drop and log, default drain, staging wiring, fail closed, Message-ID domain, app.state, fail fast, logging idempotent, current stdout, formatter strips exc_info, asyncio handler type only.
- test_startup: 4 import-failure subprocess tests and `test_app_info_logs_reach_stdout`.
- Mutations spot-checked locally and killed: M1, M3, M6, M13, M23. The rest were checked by reading against the tests.

### Checks (actual output summary)
- lint: `ruff check` All checks passed; `ruff format --check` 94 files already formatted
- typecheck: `mypy app` Success: no issues found in 39 source files
- test: `646 passed, 1 xfailed` (baseline before this ticket: 607 passed, 1 xfailed)
- build: `docker build .` not run locally (CI `docker` job)

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- Q33 items are the orchestrator's (spaceM#88 comment, MAIL-004 plan line, MAIL-005 `/health/ready` 503 branch).
- `_StdoutHandler` / formatter: if a root handler is added later (uvicorn `--log-config`), lines print twice.

### Scope self-check
- Could the diff be smaller? No; about 220 app lines changed, the rest is tests.
- Diff size: +822 / -21 lines in total vs `09e6e54` (app: +219 / -14).

## Attempt 1 rework

| Item | Commit | Tests |
|---|---|---|
| Issue 1: validator ASCII check pinned | 8ca1490 | `test_allowlist_bad_entry_refused[non_ascii_domain]`, `[non_ascii_comment]` (`a@exämple.com`, `a(é)@example.com`) |
| Issue 2: asyncio handler restore order-independent | 11513d6 | `test_asyncio_handler_logs_type_only`: unique `marker` handler installed first, asserted restored after exit, original restored in `finally` |
| Issue 3: case-insensitive sentinel in production refusal | 8ca1490 | `test_allowlist_refused_in_production`, `test_import_fails_production_with_allowlist` |
| Issue 4: `stray_cancel` sentinel row | 4396274 | `test_sentinel_never_leaks[stray_cancel]` (block, cancel the worker, `aclose(timeout=0)`) |
| Security 🟢-1: stray cancel drains the queue | 4396274 | `test_stray_cancel_logs_and_drops_in_flight` extended (below) |
| Nits: `start()` inside lifespan `try`; `isinstance(r.exc_info, tuple)` guard | 11513d6 | existing tests |
| Nits: dead `inner` lines removed; `KEY_RE` on the captured line; duplicate `test_staging_gmail_requires_allowlist` removed | 475e10b, 4396274, 8ca1490 | n/a |

### Adaptation from security review (🟢-1, approved by the orchestrator)
In `_on_worker_done`'s stray-cancel branch, `_drop(ref[0])` became `_drop_all(ref[0] if ref else None)`. Queued mails now end `dropped` and are released at once, with one `mail_dropped reason=shutdown count=N` line (reason allowed by D7). `_closing` stays false, `_stopped` true. A later `aclose()` finds nothing `queued`, so it logs no second drop line. The test asserts: both mails `dropped`, both weakrefs dead, exactly one `mail_dropped ... count=2` line before and after `aclose`.

### Mutation confirmations (throwaway copy of HEAD, full suite)
- M2b (no `isascii()`): killed by `test_allowlist_bad_entry_refused[non_ascii_domain]`.
- M2c (`isascii()` on the parsed value): killed by `[non_ascii_comment]`.
- M25b (handler not restored): killed by `test_asyncio_handler_logs_type_only` in the full suite (422 passed before it failed, so earlier tests had run).
- X17 (production message includes the entries): killed by `test_allowlist_refused_in_production`.
- Extra: stray branch back to `_drop` only: killed by `test_stray_cancel_logs_and_drops_in_flight`.
- X27 (restore ordering) still not pinned; nit only.

### Checks
- `make check` exit 0: ruff clean, format clean, mypy clean, `648 passed, 1 xfailed` (646 + 2 bad-entry rows + `stray_cancel` row - 1 removed duplicate).

### Out-of-plan files
None.
