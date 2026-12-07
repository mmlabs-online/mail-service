Status: READY (blocking questions Q76–Q77 have defaults; awaiting Ming)

# Plan — MAIL-013: 409 idempotency_conflict returns the original message id

## Scope summary
- Ticket scope: "`IdempotencyConflict` carries the stored `message_id`; the 409 body returns it in `details`
  (e.g. `{"id": "msg_…"}`); spec §6.1/§9 and `ErrorBody.details` description updated." and "The key is scoped
  to the authenticated app, so the id is only returned to its owner."
- MAIL-004 appsec 🟢2 (`work/tickets/MAIL-004/security-review.md:121-126`): "the usual reason for a retry is a
  lost 202, so the caller has no id … Returning the id is safe, because the key is scoped to the authenticated
  app." Fix (a): "have `IdempotencyConflict` carry `message_id`, then `IdempotencyConflictError(details={"id":
  message_id})`, and update the `ErrorBody.details` description and the spec row." Ming 2026-12-06: deferred to
  this ticket (default = fix (a)).
- `docs/spec-v1.md:181` (§6.1): "`409 idempotency_conflict` | same key, different body (permanent: the first
  request with this key was accepted; do not retry with this key — use the id from the original `202`)".
  `docs/spec-v1.md:273-275` (§9): "A `409` is permanent … (use the id from the original `202` with
  `GET /v1/messages/{id}`)".
- `docs/spec-v1.md:201` (§6.2): `GET /v1/messages/{id}` is "own app only … Another app's id, an unknown,
  expired or malformed id: the same `404 not_found`" (unchanged; relied on for AC 2).
- CLAUDE.md R1 (never echo address/data/link/token/reply text: a server-generated message id is an allowed
  field), R2 (keys per app), R7 (one error shape, `details` always present).
- `work/decisions.md`: no entry on this; nothing contradicts it.

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | 409 returns the original id; GET with that id works for the owner. | `tests/test_messages_api.py › test_conflict_409[to\|data\|type\|locale]` asserts the full body with `details == {"id": first.json()["id"]}` and `GET /v1/messages/{id}` as the same app → 200 with that `id`. Also `test_conflict_409_while_paused` (409, not 503, with the id) and `test_idempotency.py › test_conflict_raises` (`exc.value.message_id == "msg_1"`). |
| 2 | Another app reusing the same key text never sees the first app's id. | `tests/test_messages_api.py › test_conflict_409_id_scoped_to_app`: SIMAP and CALECHIP both use key `shared`; each app's 409 carries only its own id; the SIMAP id never appears in any CALECHIP response text; CALECHIP `GET /v1/messages/{simap_id}` → 404. Unit: `test_idempotency.py › test_scope_per_app` (unchanged) plus the conflict-carries-own-id check. |
| 3 | Spec §6.1/§9 and `ErrorBody.details` description updated (ticket scope). | Diff review of `docs/spec-v1.md` (409 row, §9 paragraph) and `app/core/errors.py` `ErrorBody.details`; `GET /openapi.json` shows the new description and the 409 response description. |
| 4 | No leak (R1) and envelope unchanged (R7). | `test_guest_token_counts_in_fingerprint` still asserts the token is absent from the 409 and now asserts `details == {"id": first_id}`; `make check` green. |

## Ming verification after merge
None.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/core/idempotency.py` | L31-32: `IdempotencyConflict.__init__(self, message_id: str)` stores `.message_id`; L79: `raise IdempotencyConflict(entry.message_id)`; docstring L70-73 mentions the id. | AC 1: the store has the entry in hand when it raises. | **High** |
| `app/core/errors.py` | L105-109: `IdempotencyConflictError.__init__(self, message_id: str)` → `details={"id": message_id}`; L177-182: `ErrorBody.details` description adds `idempotency_conflict ({id}: the message accepted under this key)`. Message text unchanged. | AC 1, AC 3. | **High** |
| `app/modules/messages/router.py` | L55: 409 response gets a description (`idempotency_conflict: same key, different body; details.id is the message accepted under this key`); L102-107: `except IdempotencyConflict as exc: conflict_id = exc.message_id`, then `raise IdempotencyConflictError(conflict_id)` after the `except` block. No `await` added (invariant L73-75). | AC 1, AC 3. | **High** |
| `docs/spec-v1.md` | L181 (§6.1 409 row) and L273-275 (§9): the 409 carries `details.id`, the id of the accepted message; read it with `GET /v1/messages/{id}`; only the app that owns the key ever gets it; (if Q77 = yes) a 404 on it means "outcome unknown, may have been sent". | AC 3 (ticket scope). | no |
| `tests/test_messages_api.py` | Update `test_conflict_409`, `test_conflict_409_while_paused`, `test_guest_token_counts_in_fingerprint`; add `test_conflict_409_id_scoped_to_app`. | AC 1, AC 2, AC 4. | no |
| `tests/test_idempotency.py` | Update `test_conflict_raises`; add `test_conflict_carries_own_app_id`. | AC 1, AC 2 (unit). | no |

Expected size: ~70-100 changed lines.

## Data model / migration
None (in-memory store; `_Entry.message_id` already exists, `app/core/idempotency.py:35-40`).

## API contract
| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| POST | `/v1/messages` | unchanged | 409 body: `{"error": {"code": "idempotency_conflict", "message": "Idempotency-Key reused with a different body", "details": {"id": "msg_<32 hex>"}}}` (was `details: null`) | 409 only; 202/200/4xx/503 unchanged | caller's own key (`HMAC(app NUL key)`, `caller.app_key` from auth) |

Additive change on a documented, permanent code: `details` goes from `null` to an object. Envelope unchanged (R7).

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_idempotency.py › test_conflict_raises` (update) | `pytest.raises(IdempotencyConflict) as exc`; `exc.value.message_id == "msg_1"`. |
| `tests/test_idempotency.py › test_conflict_carries_own_app_id` (new) | simap puts `msg_1`, calechip puts `msg_2` under the same key text; a different body from calechip raises with `message_id == "msg_2"`, from simap with `"msg_1"`. |
| `tests/test_messages_api.py › test_conflict_409[to\|data\|type\|locale]` (update) | Full body with `details == {"id": first.json()["id"]}`; then `GET /v1/messages/{id}` with SIMAP → 200 and same `id`; original body still replays 200 with the same id (202, 200, 409 all carry one id). |
| `tests/test_messages_api.py › test_conflict_409_while_paused` (update) | 409 (not 503) and `details.id` == first id. |
| `tests/test_messages_api.py › test_guest_token_counts_in_fingerprint` (update) | 409 `details == {"id": first.json()["id"]}`; token still absent from the text. |
| `tests/test_messages_api.py › test_conflict_409_id_scoped_to_app` (new) | SIMAP key `shared` → 202 (id A); CALECHIP key `shared` → 202 (id B, independent); CALECHIP same key, different body → 409 `details.id == B`; SIMAP same key, different body → 409 `details.id == A`; A absent from every CALECHIP response text; CALECHIP `GET /v1/messages/A` → 404 `not_found`. Reuse the payloads of `test_same_key_two_apps_independent` (L330-337). |

## Approach
1. Merge `main` into `ticket/MAIL-013` after MAIL-012 merges (see Assumptions); re-locate line numbers.
2. `idempotency.py`: give `IdempotencyConflict` a `message_id` attribute and raise it with `entry.message_id`.
   Only after `hmac.compare_digest` failed for the caller's own scoped entry, so the id is always the caller's (R2).
3. `errors.py`: `IdempotencyConflictError(message_id)` → `details={"id": message_id}`; update the `ErrorBody.details`
   description to name `idempotency_conflict` (`{id}`) next to `rate_limited`/`sending_paused` objects.
4. `router.py`: capture `exc.message_id` inside the `except`, raise after it (keep the existing shape and the
   no-`await` invariant); add the 409 description in `responses`.
5. Spec §6.1 row and §9 paragraph (ticket scope).
6. Tests as listed; `make check`, `docker build .`.

Rules: R1 — the id is a server-generated `msg_<32 hex>`, an allowed field; no new log line, nothing from the
request is echoed. R2 — lookup is scoped by `caller.app_key`, proven by `test_conflict_409_id_scoped_to_app`.
R7 — envelope unchanged, `details` always present. R8 — no change to other repos (callers adopt `details.id` at
their own pace; additive).

## Specialist input used
`consult-api-platform-engineer.md`:
- Rec 1 (`details = {"id": …}`, fixed message text): adopted (matches ticket and appsec fix (a)); confirmed in Q76.
- Rec 2 (no `status` in `details`): adopted as the default of Q76 — stored status is the accepted-time value and would be stale.
- Rec 3 (implementation sketch): adopted as is.
- Rec 3/4 (dedicated `IdempotencyConflictDetails` model): rejected for XS; description text only (Q76 default).
- Rec 5 (spec edits incl. "only returned to the owning app"): adopted; the stale-id sentence is Q77.
- Rec 6 (409 before 503, same id for 202/200/409): adopted in tests.
- Rec 7 (MAIL-012 overlap): adopted, see Assumptions.
- Rec 8 (tests): adopted.
- Open Q4 (`Location` header): rejected, not in the ticket (no question raised).
- Risks: disclosure/oracle/timing judged Low; no new log lines (R1). Agreed.

## Assumptions
- **Sequencing with MAIL-012 (batch 2026-12-07-1, ordered first).** MAIL-013 is built after MAIL-012 merges:
  merge `main` into `ticket/MAIL-013` before implementing. Shared hotspots: `app/core/errors.py`
  `ErrorBody.details` description (L177-182) and `docs/spec-v1.md` §6.1 table (MAIL-012 edits the 422 row L184,
  MAIL-013 the 409 row L181), possibly `tests/test_messages_api.py`. MAIL-013 edits only the
  `idempotency_conflict` clause of the description sentence and the 409 row/§9 paragraph, keeping overlap to
  one sentence.
- No OpenAPI snapshot test exists (`tests/` greps for `openapi` hit only schema-shape asserts in
  `test_messages_api.py`, `test_caller.py`, `test_preview_api.py`, `test_errors.py`); `make check` confirms.
- The StatusStore-eviction gap (id from a 409 may 404 later, appsec 💭2) stays tracked in spaceM#100; no code change here.
- The 200 replay body is unchanged (`MessageAccepted(id, status="queued")`).
- Gate: touches `app/**` (High): plan approval and Ming reviews the PR (or merges under D19).

## Blocking questions
- **Q76 — Shape of the 409 `details`.** Ticket says "e.g. `{"id": "msg_…"}`"; this is a public `/v1` contract
  change (Ming's call). Options: (a) `{"id": "msg_…"}` only, documented by description text in OpenAPI; (b) also
  `status`; (c) key `message_id`; (d) a dedicated `IdempotencyConflictDetails` OpenAPI model.
  **Default: (a)** — matches the 202/GET field name and appsec fix (a); stored status would be stale; a model is
  overkill for XS.
- **Q77 — Document the stale-id case in the spec?** The id from a 409 can 404 after StatusStore eviction
  (10k vs 100k, appsec 💭2, spaceM#100); the 200 replay has the same gap today. Options: (a) one sentence in
  §6.1/§9: "a `404` on that id means the outcome is unknown; the mail may have been sent — do not resend
  blindly"; (b) no spec text, leave to spaceM#100. **Default: (a)** — the 409 now tells callers to GET the id,
  so they need to know a 404 is possible; doc only, removed when spaceM#100 aligns the retentions.

## Split proposal
None.
