## Attempt 1 — 2026-12-07

### Files touched
| File | Required because |
|---|---|
| `app/core/idempotency.py` | `IdempotencyConflict(message_id)` carries the caller's own stored id (AC 1) |
| `app/core/errors.py` | `IdempotencyConflictError(message_id)` -> `details={"id": ...}`; `ErrorBody.details` description (AC 1, 3) |
| `app/modules/messages/router.py` | id captured in the `except`, error raised after it (no `await` added); 409 response description (AC 1, 3) |
| `docs/spec-v1.md` | §6.1 409 row and §9 paragraph: `details.id`, owner-only, Q77 sentence on 404 after expiry (AC 3) |
| `tests/test_idempotency.py` | `test_conflict_raises` updated; `test_conflict_carries_own_app_id` added |
| `tests/test_messages_api.py` | `test_conflict_409[*]`, `test_conflict_409_while_paused`, `test_guest_token_counts_in_fingerprint` updated; `test_conflict_409_id_scoped_to_app` added |

### Tests added / changed
- tests/test_idempotency.py › test_conflict_raises (updated), test_conflict_carries_own_app_id (new)
- tests/test_messages_api.py › test_conflict_409 x4 (updated: details.id, GET 200, replay id), test_conflict_409_while_paused, test_guest_token_counts_in_fingerprint (updated), test_conflict_409_id_scoped_to_app (new)

### Checks (actual output summary)
- `make check` exit=0 (ruff lint + format, mypy --strict, pytest): 1285 passed, 1 xfailed (2 new tests).
- docker build: not run, no Docker daemon in this sandbox (no Dockerfile or dependency change).
- Mutations (scratch copy, removed afterwards; run on messages_api + idempotency tests):
  - `details=None` again: FAILS (`test_conflict_409[to]`).
  - wrong id (`"msg_wrong"`): FAILS (`test_conflict_409[to]`).
  - id taken from another app's entry: FAILS (`test_conflict_409_id_scoped_to_app`).

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- StatusStore eviction vs idempotency retention gap stays in spaceM#100 (documented in the spec per Q77).

### Scope self-check
- Could the diff be smaller? No.
- Diff size: +78 / -19 lines (before this log).

## Follow-up after review 1
- security-review 🟢1: spec 404 wording (docs/spec-v1.md, both places) now says the status record may have "expired or been evicted" (status store cap 10k vs idempotency store 100k keys / 24 h, spaceM#100).
- security-review 🟢2: `IdempotencyConflictError` passes `headers={"Cache-Control": "no-store"}` (app/core/errors.py); the error handler already emits `AppError.headers`. `test_conflict_409` asserts the header.
- Mutation (scratch copy, removed afterwards): headers removed -> `test_conflict_409[*]` FAILS.
