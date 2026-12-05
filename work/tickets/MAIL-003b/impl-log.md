## Attempt 1 — 2026-12-04

Slice 1 only (dispatcher core in `app/delivery/`). Slice 2 (allowlist, config, lifespan, logging handler) is MAIL-003c.

### Files touched
| File | Required because |
|---|---|
| `app/delivery/ids.py` | `new_message_id`, `msgid_domain` (plan: ids, question 7) |
| `app/delivery/status.py` | `StatusRecord`, `StatusStore` (TTL 24 h, cap 10 000, final-only eviction) |
| `app/delivery/dispatcher.py` | `Dispatcher`, `QueueFull`, `DispatcherClosed`: queue, pacing, retry, drain, single `_log` path |
| `tests/test_delivery_ids.py`, `tests/test_delivery_status.py`, `tests/test_delivery_dispatcher.py` | tests listed in the plan |

### Tests added / changed
- `test_delivery_ids.py`: format, domain fallbacks.
- `test_delivery_status.py`: fields, add/get/update, duplicate, missing update, TTL, cap, defaults.
- `test_delivery_dispatcher.py`: every test in the plan's table, including sentinel over 11 paths (`test_sentinel_never_leaks[...]`), `test_log_keys_whitelist`, weakref release (4 outcomes) and the QUIT-after-delivery integration test.

### Checks (actual output summary)
- lint: `All checks passed!`, `71 files already formatted`
- typecheck: `Success: no issues found in 26 source files`
- test: `262 passed`
- grep `exc_info|logger.exception|str(exc|repr(exc` over dispatcher.py and status.py: no matches
- build: `docker build` not run locally (CI `docker` job)

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- `uv run mypy app tests` reports 16 pre-existing errors in 4 older test files (`make check` types `app` only). Not touched.

### Scope self-check
- Could the diff be smaller? No; new files only.
- Diff size: about +1 015 / -0 lines (about 340 app, 675 tests).
- Notes: `submit` calls `QueueFull`/`DispatcherClosed` with fixed messages; `aclose` clears `self._worker` and `start()` is a no-op once closing began (a finished task keeps its traceback, and so the mail, alive). `aclose` carries `# noqa: ASYNC109` (the drain budget is applied with `wait_for`). The weakref test yields one loop turn before `gc.collect()` for the same reason.

## Attempt 2 — 2026-12-04

Rework for the appsec 🟡 and 💭 findings (review.md Attempt 1 was PASS).

### Files touched
| File | Required because |
|---|---|
| `app/delivery/dispatcher.py` | dead-worker done-callback, `submit` closed when worker done, bookkeeping inside protected block, `as_bytes` mapped to `ValueError("message not serialisable")`, `aclose` try/finally + `gather`, memory docstring |
| `app/delivery/ids.py` | `msgid_domain` via `parseaddr` + strict hostname regex |
| `tests/test_delivery_dispatcher.py`, `tests/test_delivery_ids.py` | new tests below |

### Choices
- Dead worker log (D7 allows `kind`/`exc_type`): with an in-flight mail, `mail_failed id type app kind=internal exc_type=<qualname>` (status set to `failed`); with none, `dispatcher_stopped exc_type=<qualname>`. Exactly one line either way. The in-flight reference is an `(id, type, app)` tuple, never the mail, and stays set when the task dies so the callback can read it.
- Post-failure bookkeeping is wrapped in `contextlib.suppress(Exception)` so it cannot end the loop.
- `aclose`: wait, cancel and `gather(worker, return_exceptions=True)` in try/finally; the drop step is in an inner finally, so a cancel aimed at the caller propagates and the queue is still dropped.

### Tests added
- `test_dead_worker_is_not_silent` (one line, sentinel absent incl. after `gc.collect()`, next submit raises `DispatcherClosed`, weakref released)
- `test_dead_worker_without_mail_logs_dispatcher_stopped`
- `test_submit_unserialisable_maps_to_value_error` (no `__context__`)
- `test_aclose_propagates_cancellation_and_still_drops`
- ids: display-name form `mmlabs <noreply@x.com>`, `a@localhost`, backslash domain

### Out-of-plan files
None.

### Follow-ups
None new.

### Checks (actual output summary)
- `make check`: `All checks passed!`, `71 files already formatted`, `Success: no issues found in 26 source files`, `269 passed`
- `pytest tests/test_delivery_dispatcher.py -q` x3: `49 passed` each time

## Attempt 3 — 2026-12-04
Rework for review.md Attempt 2 (two untested fixes). Tests only; no production code changed.

### Files touched
| File | Required because |
|---|---|
| `tests/test_delivery_dispatcher.py` | Issue 1 and Issue 2 tests; `dispatcher_stopped` keys checked against the allowlist |
| `tests/test_delivery_ids.py` | `a@intranet` single-label host case |

### Tests added
- `test_submit_refuses_after_stray_worker_cancel` (Issue 1, pins the dead-worker check in `submit`)
- `test_aclose_propagates_cancel_while_awaiting_worker` (Issue 2, pins `gather` in `aclose`)
- `test_dead_worker_without_mail_logs_dispatcher_stopped`: added the `ALLOWED_KEYS` assertion
- ids: `a@intranet` -> `localhost`

### Mutation results (throwaway `git archive` copy, worktree untouched)
- M2 (`submit` checks only `_closing`): `test_submit_refuses_after_stray_worker_cancel` fails (1 failed, 50 passed). Killed.
- M3 (`gather` replaced by `suppress(CancelledError)` + `await worker`): `test_aclose_propagates_cancel_while_awaiting_worker` fails (1 failed, 50 passed). Killed.

### Out-of-plan files
None.

### Follow-ups
- Not implemented: logging a `dispatcher_stopped`-style event when the worker is cancelled by something other than `aclose` (`_on_worker_done`, `task.cancelled()` branch). Setting `_closing` there would make the `submit` dead-worker check unreachable and un-pinnable (Issue 1's test would no longer kill M2), so the two need a joint decision. Left for a later ticket.

### Checks
- `make check`: exit 0, `272 passed`
- `pytest tests/test_delivery_dispatcher.py -q` x3: `51 passed` each time
