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
