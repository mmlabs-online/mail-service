## Attempt 1 — 2026-12-07
Verdict: PASS

Reviewed head `d49c4b7` (code); `d4cda60` adds only `security-review.md`. Diff `origin/main...HEAD`:
6 code/doc/test files (+78 / -19) plus the ticket's work files.

### Checks (run by reviewer)
- `make check` — exit 0: ruff "All checks passed!", `ruff format --check` clean, mypy "Success: no issues found in
  51 source files", pytest "1285 passed, 1 xfailed". Matches impl-log.
- `docker build .` — not run locally (no Docker daemon); CI check-runs on head `d49c4b7`: `check` success,
  `docker` success, `tier` success. PR #29 is a draft (expected at this stage).
- OpenAPI (scratch test, staging app): `POST /v1/messages` 409 description = "idempotency_conflict: same key,
  different body; details.id is the message accepted under this key"; `ErrorBody.details` description ends
  "… an object for rate_limited and sending_paused, an object {id} (the message accepted under the key) for
  idempotency_conflict, otherwise null." — MAIL-012's list (`validation_error, unprocessable, invalid_data and
  link_not_allowed`) kept intact.
- Mutations (scratch worktree, removed afterwards; `tests/test_messages_api.py` + `tests/test_idempotency.py`):
  | Mutation | Result |
  |---|---|
  | M1 `details=None` again (errors.py) | killed — `test_conflict_409[to]` |
  | M2 router raises with `"msg_wrong"` | killed — `test_conflict_409[to]` |
  | M3 `_scope` ignores the app (key text only) | killed — `test_conflict_409_id_scoped_to_app`, `test_conflict_carries_own_app_id`, `test_scope_per_app`, `test_same_key_two_apps_independent` |
  | M4 conflict carries the last stored entry's id (any app) | killed — `test_conflict_409_id_scoped_to_app`, `test_conflict_carries_own_app_id` |
  | M5 conflict carries the first stored entry's id (any app) | killed — same two tests |
  | M6 `GET /v1/messages/{id}` drops the owner check | killed — `test_conflict_409_id_scoped_to_app` |
  | M7 conflict turned into a 200 replay of the stored id | killed — `test_conflict_409[to]` |

### Acceptance criteria
- [x] 1. 409 returns the original id; GET with that id works for the owner — evidence:
  `tests/test_messages_api.py:146` `test_conflict_409[to|data|type|locale]` asserts the full envelope with
  `details == {"id": first_id}`, owner GET → 200 same id, original body replays 200 same id;
  `test_conflict_409_while_paused` (409 not 503, same id); `tests/test_idempotency.py:53` `test_conflict_raises`
  (`message_id == "msg_1"`). All pass; M1/M2/M7 killed.
- [x] 2. Another app reusing the same key text never sees the first app's id — evidence:
  `tests/test_messages_api.py:343` `test_conflict_409_id_scoped_to_app`: both apps get 202 with distinct ids under
  key `shared` (proves the scope), each 409 carries only its own id, CALECHIP GET of SIMAP's id → 404 `not_found`,
  SIMAP id absent from every CALECHIP response text; unit `tests/test_idempotency.py:61`
  `test_conflict_carries_own_app_id`. M3–M6 killed, so the test really proves cross-app isolation.
- [x] 3. Spec §6.1/§9 and `ErrorBody.details` description updated — evidence: `docs/spec-v1.md:181` (409 row:
  `details.id`, owner-only, read with GET, Q77 404 sentence), `docs/spec-v1.md:273-278` (§9 same, Q77),
  consistent with §6.2 (`docs/spec-v1.md:201`: expired id → same 404); `app/core/errors.py:178-185`;
  `app/modules/messages/router.py:55-61`; OpenAPI output above.
- [x] 4. No leak (R1), envelope unchanged (R7) — evidence: `test_guest_token_counts_in_fingerprint` asserts the
  token absent and `details == {"id": first_id}`; only a server-generated `msg_<32 hex>` is added; no new log line.

Code points checked:
- `app/modules/messages/router.py:107-114`: no `await` between `store.get` and `dispatcher.submit`/`store.put`
  (invariant comment L87-89 holds); only the `str` id leaves the `except` (`exc` is unbound at block end, no
  traceback/frame kept alive); the HTTP error is raised after the `except`, so no implicit `__context__` chaining.
- `app/core/idempotency.py:31-36, 76-84`: id comes from `entry`, looked up by `_scope(app, key)`, only after
  `compare_digest` failed — always the caller's own entry (R2).
- `app/core/errors.py:106-110`: message text unchanged; `IdempotencyConflictError` has no other caller
  (grep: router only).

### Issues
None.

### Rules (CLAUDE.md)
No violations found. R1 (only a server-generated id), R2 (scope by authenticated `caller.app_key`), R7 (envelope
unchanged, `details` present), R8 (no other repo touched). Scope: every changed file is in the plan's file list;
High paths touched (`app/core/*.py`, `app/modules/messages/router.py`) are all named in the approved plan.

### Blockers from review agents
None (`security-review.md`, appsec attempt 1: PASS, no 🔴/🟡).

### Nits (do not block)
- 💭 `app/modules/messages/router.py:58-59`: the 409 description sets the OpenAPI response text for the whole
  status; fine today since 409 has a single code here.

### Ming verification after merge
None (plan).

### Follow-ups (out of scope)
- StatusStore eviction vs idempotency retention (id from a 409 may 404 earlier than 24 h) stays in spaceM#100;
  the spec sentence (Q77) should be revisited when that is fixed.
