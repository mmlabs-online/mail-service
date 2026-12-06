## Attempt 1 — 2026-12-06 (MAIL-004 Part B)

### Adaptations from the plan
- **Fingerprint input (Ming's instruction, Q46).** The canonical JSON is built from the request as received:
  `{"type": body.type, "to": body.to, "locale": body.locale, "data": body.data}`, not from `body.model_dump`.
  `data` is the plain parsed dict, so a field that a registry model excludes from its dump still counts.
- **NaN / Infinity in `data`.** pydantic's JSON parser accepts them, and `canonical_json(allow_nan=False)` would
  raise `ValueError`, which would be a 500. The router catches it (flag pattern) and answers 422 `invalid_data`
  `[{"field": "data", "reason": "invalid_json_value"}]`. Test: `test_nan_in_data_422`. Not in the plan.
- **`IdempotencyStore`** is a `dataclass(slots=True)` with `ttl_seconds`, `cap`, `clock`, `secret` (repr off), as the plan
  describes. `status` is stored as `str`; the router always passes and returns `"queued"` (Q42).
- **Idempotency-Key header** is validated by a single `pattern=r"^[\x21-\x7e]{1,128}$"` (no separate min/max_length), so
  the OpenAPI parameter has one rule. Behaviour is the plan's.
- **Cache-Control** is set at the top of the POST handler (before any raise), so it is also on the 200 replay; error
  envelopes carry none.
- **GET OpenAPI** lists 200, 401, 404 and also 422 (FastAPI adds it for any path parameter, although no path constraint
  exists and a malformed id is a 404). `test_messages_get_openapi` asserts `{200, 401, 404, 422}`. A custom `openapi`
  tweak to hide it was judged out of scope (follow-up below).
- **Test placement.** The allowlist test (`test_allowlist_suppressed_post_queued_get_suppressed`) is in
  `test_messages_status_api.py`, because it needs GET. `test_messages_api.py` exports the `env` fixture and helpers
  that the status tests import. Extra tests: `test_key_length_boundaries_accepted`, `test_post_body_incomplete_422`
  (raw ASGI), `test_outbound_mail_type_and_app_from_registry` (M19 behaviourally), `test_get_d4_staging_production_401`,
  `test_total_length_boundary`. Raw ASGI helpers reuse `_raw` from `test_body.py`, which wraps the call in
  `asyncio.wait_for` (MAIL-004a lesson), so a regression fails instead of hanging.
- Tests set `app.delivery.dispatcher.PACING_SECONDS = 0` (autouse fixture in `test_messages_api.py`) so two sends do not
  wait one second.
- `test_to_variants_422_no_echo` uses cc, bcc, reply_to, object, int, non-ascii, two addresses, display name and CRLF.

### Files touched
| File | Required because |
|---|---|
| `app/api/recipient.py` (new) | `strict_recipient` (AC15) |
| `app/core/idempotency.py` (new) | `canonical_json`, `IdempotencyConflict`, `IdempotencyStore` (AC2, AC3, AC7-AC9) |
| `app/core/errors.py` | `QueueFullError`, `IdempotencyConflictError`, `ErrorBody` code list (AC3, AC11) |
| `app/delivery/dispatcher.py` | `MessageTooLarge(ValueError)`, raised with the same text (Q53) |
| `app/modules/messages/{__init__,schemas,router}.py` (new) | POST and GET (AC1-AC23) |
| `app/api/v1.py` | mount the messages router unconditionally |
| `app/main.py` | `app.state.idempotency = IdempotencyStore()` |
| `tests/test_recipient.py`, `tests/test_idempotency.py`, `tests/test_messages_api.py`, `tests/test_messages_status_api.py` (new) | plan's test list |
| `docs/spec-v1.md` | §6.1, §6.2, §9 edits (Ming verification 3) |

### Tests added / changed
- `test_recipient.py`: valid, invalid (22 cases), total_length_boundary, error_text_fixed.
- `test_idempotency.py`: canonical_json (order/whitespace, ascii and NFC vs NFD, NaN), get/put/replay, conflict, scope per
  app, key case, TTL boundary, cap eviction, put-existing, no caller strings, HMAC not plain sha256, secret per instance.
- `test_messages_api.py`: 52 cases covering AC1-AC5, AC7-AC11, AC14-AC22 (see plan list).
- `test_messages_status_api.py`: exact keys, sent status, never recipient, other-app 404, 8 malformed/unknown/expired
  ids, 401, D4 staging/production, allowlist suppressed, OpenAPI.
- No existing test was modified.

### Mutations run
Run by hand on the working tree and reverted (`git status` clean afterwards). All killed unless noted.
- M1 (`put` removed): `test_replay_200_same_id_no_second_submit`.
- M2 (`put` before `submit`): killed (the later `put` raises; first failure `test_post_202_reaches_transport_once`).
- M3 (fingerprint over `data` only; without `locale`): `test_conflict_409[to]`, `[locale]`.
- M4 (scope key without app): `test_same_key_two_apps_independent`.
- M5 (lookup after compose, by moving the compose block up): `test_conflict_409[type]`, `test_replay_before_compose`.
- M6 (`await asyncio.sleep(0)` between lookup and `put`): `test_concurrent_same_key_one_send`.
- M9 (plain sha256): `test_hmac_not_plain_sha256`. M10 (`ensure_ascii=False`): `test_canonical_json_ascii_and_vietnamese`.
- M11 (GET without app check): `test_other_app_404_identical`.
- M12 (422 for a malformed id): `test_404_bodies_identical`.
- M13 (GET returns `asdict(record)` incl. `app`): killed by `test_get_own_200_exact_keys` (500: `MessageStatus` is
  `extra="forbid"`, so response validation fails closed). Corrected after review; the first entry wrongly said it survives.
- Equivalent mutants (reviewer): M14a (drop `isascii`: stdlib `NonASCIILocalPartDefect` and the LDH regex already
  refuse); M19 (`OutboundMail(type=body.type, ...)`: the registry lookup is exact, so `rendered.type == body.type`).
- M16 (max 129; allow space): `test_bad_key_422[129]`, `[space]`.
- M17 (QueueFull before DispatcherClosed): `test_dispatcher_closed_503`.
- M18 (`Retry-After` removed from `QueueFullError`): `test_queue_full_503_retry_after`.
- M23 (`Cache-Control` removed, POST and GET): `test_post_202_reaches_transport_once`, `test_get_own_200_exact_keys`.
- M25 (`MessageTooLarge` uncaught): `test_message_too_large_422` (500).
- Not run: M7, M8 (store unit tests assert the boundary and the oldest-first eviction directly), M14, M15, M19 (code read:
  the router passes `rendered.type` / `rendered.app`; `test_outbound_mail_type_and_app_from_registry` pins the values),
  M20-M22 and M24 (Part A, run in MAIL-004a).

### Checks (actual output summary)
- `make check`: ruff `All checks passed!`, `114 files already formatted`, mypy `Success: no issues found in 48 source files`,
  `1102 passed, 1 xfailed`. Exit 0. (Before Part B: 1000 passed, 1 xfailed.)
- build: not run (no Docker change).

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- GET OpenAPI documents a 422 that cannot happen. Hide it with a small `openapi` post-processor if the contract matters.
- `MessageAccepted.status` and the store's `status` are fixed to `queued` (Q42); revisit if POST should ever report
  `suppressed` (spaceM#94 is untouched, Q50).

### Scope self-check
- Could the diff be smaller? Not materially: the router, store and recipient validator are the plan's minimum; most lines
  are tests.
- Diff size: see `git diff --shortstat origin/main...HEAD -- app tests docs`.

## Attempt 1 follow-up — 2026-12-06 (orchestrator; reviewer PASS, appsec PASS)
- Reviewer 🟡1: M13 entry corrected above; M14a and M19 listed as equivalent.
- Reviewer 🟡2: spec §6.1 422 row lists `validation_error` / `unprocessable` and the `invalid_json_value` / `message_too_large` reasons.
- Appsec 🟢1: all-numeric TLD refused (`a@1.2.3.4`, `a@x.123`); mutant "drop the check" killed by `test_invalid[2]`.
- Appsec 🟢2 (option b, no API change): 409 text in §6.1 and §9 says the first request was accepted and to use the original 202's id. Returning the id in the 409 body would be an API change outside the approved plan; noted as a follow-up for Ming.
- Appsec 🟢3 / reviewer nit 5: `test_guest_token_counts_in_fingerprint` (real registry, same key, new `guest_token` → 409, original → 200).
- Reviewer nit 3: "any error response" does not consume the key.
- Not taken: nit 1 (NaN check before compose gives 422 over 403; harmless), nit 4 (move shared fixtures to `conftest.py`).
- `make check`: 1105 passed, 1 xfailed.
