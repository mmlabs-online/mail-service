

## Findings

Current 409 path
- `app/modules/messages/router.py:~92-101`: `store.get(caller.app_key, key, canonical)` raises `IdempotencyConflict`. The router catches it, sets `conflict=True`, and then raises `IdempotencyConflictError`. The catch is deliberately outside any `await` (invariant noted at ~L73).
- `app/core/errors.py:92-96`: `IdempotencyConflictError.__init__` calls `super().__init__("Idempotency-Key reused with a different body", details=None)`. `IdempotencyConflict` (`app/core/idempotency.py:31`) is a bare `Exception` with no payload.
- `app/core/idempotency.py:69-80`: the matching `_Entry` (L35-40) already holds `message_id` and `status`. `get()` has the entry in hand at the moment it raises, so carrying the id costs nothing. `put()` stores only accepted messages (see the next point).

What the store holds and key scoping
- The entry key is `HMAC(secret, app NUL key)` (`_scope`, L57-58), so it is per app. The same key text from two apps gives independent entries. The existing test is `tests/test_messages_api.py:330` (`test_same_key_two_apps_independent`, which checks the 202 path only).
- The 409 lookup uses `caller.app_key` from the authenticated caller, so only the owning app can ever reach its own entry.
- Entries are written only after a successful `dispatcher.submit` (router, right before `return`). So a 409 always refers to an accepted message. A 422, `queue_full`, `sending_paused` or closed dispatcher never creates an entry, and no 409 can point at a message that was never accepted.
- `GET /messages/{id}` (router ~L135-155) returns 404 unless `record.app == caller.app_key`. The owner can therefore always use the id from a 409. The one gap is MAIL-004 appsec 💭2: the StatusStore cap is 10k against 100k for idempotency, so the id can occasionally 404 after eviction. That already applies to the 200 replay today.

Existing 409 tests that pin `details: None`, and will need updating
- `tests/test_messages_api.py:146-170` (`test_conflict_409[to|data|type|locale]`) asserts the full body with `"details": None`.
- `tests/test_messages_api.py:403-408` (`test_conflict_409_while_paused`) asserts only the code.
- `tests/test_messages_api.py:660-671` (guest token) asserts only 409 and that the token is absent.
- `tests/test_idempotency.py:53-57` (`test_conflict_raises`) uses `pytest.raises(IdempotencyConflict)` with no attribute check.

Doc locations to update
- `docs/spec-v1.md:181` (§6.1 status table) and `:272-275` (§9 usage text). The ASCII flow at `:84-86` needs no change.
- `app/core/errors.py` `ErrorBody.details` description (~L137-141) currently says "otherwise null".
- The router has `409: {"model": ErrorEnvelope}` with no description (~L51).

## Recommendations

1. **Shape of `details`.** Use `{"id": "msg_…"}`. This matches appsec fix (a). It is an object, like `rate_limited` and `sending_paused`, and it is a plain additive change (`null` becomes an object on a code that is documented as permanent, so no consumer breakage). The `id` name matches the `202` body and `MessageStatus.id`. Message text stays fixed. Do not put the id in `message`, so callers key off `details.id` and never parse prose.
2. **Do not also return `status`.** Status is mutable. A stored `"queued"` would be stale and misleading (the store holds only the accepted-time status, not the live one), and the live status is one `GET` away. This keeps the 409 body minimal. The 200 replay also returns `status: "queued"` from the store, which is the existing behaviour and is out of scope. If the caller wants to know more than "accepted", they call `GET /v1/messages/{id}`. State this in the spec.
3. **Implementation sketch (for the planner).**
   - `IdempotencyConflict.__init__(self, message_id: str)` stores `.message_id`. In `get()` use `raise IdempotencyConflict(entry.message_id)`.
   - In the router, capture it from the caught exception: `except IdempotencyConflict as exc: conflict_id = exc.message_id`, then `raise IdempotencyConflictError(conflict_id)` after the `except` block. Keep the no-`await` invariant and the existing structure, which avoids holding the exception in a way that keeps the frame alive.
   - `IdempotencyConflictError.__init__(self, message_id: str)` gives `details={"id": message_id}`.
   - Add a small `class IdempotencyConflictDetails(BaseModel): id: str`. A dedicated 409 response model is optional, but it documents the shape in OpenAPI. Simpler alternative: leave `ErrorEnvelope` and fix the descriptions. I recommend the simple option for an XS ticket.
4. **OpenAPI and `ErrorBody` docs.**
   - Extend the `ErrorBody.details` description: "an object for rate_limited, sending_paused (`{reason}`) and idempotency_conflict (`{id}`: the message accepted under this key)".
   - Give the router's `409` response a description: "idempotency_conflict: same key, different body; `details.id` is the original message id".
   - Check whether an OpenAPI snapshot test exists (none found in the listing; run `make check` to confirm).
5. **Spec edits.** §6.1 row (L181): "...permanent: the first request with this key was accepted; `details.id` is its message id: read it with `GET /v1/messages/{id}`; do not retry with this key". §9 (L272-275): same, replacing "use the id from the original 202". Also add a clause in §6.1 saying the id is only ever returned to the app that owns the key.
6. **Interaction with other paths.**
   - 503 `sending_paused`: replay 200 and 409 are decided before submit (spec L84-86). So 409 while paused still returns 409 with the id, never 503. This is already pinned by `test_conflict_409_while_paused`; extend it to assert `details.id`. A paused-time 503 stores no key, so a later retry gets a fresh send. This is unchanged.
   - Replay 200: unchanged (`MessageAccepted(id, status)`). The id is the same in 200 and 409, which is a useful consistency assert: for one key the 202, 200 and 409 all carry the same id.
   - 422: validation comes after the idempotency lookup for a stored key, so same key plus bad body yields 409 (existing behaviour at `tests/test_messages_api.py:323`). No change.
7. **Consistency with MAIL-012 (error body contract).** MAIL-012 changes 422 details to a fixed location with no caller key names. The 409 `details` is a system-generated id and never caller-chosen text, so it stays R1-clean and does not conflict. The envelope stays `{"error": {"code","message","details"}}` with `details` always present (R7). If MAIL-012 edits the `ErrorBody.details` description (L137-141), both tickets touch the same lines. Expect a trivial merge conflict. Suggest whichever ticket merges second rebases, or the planner sequences MAIL-013 after MAIL-012 and edits the already-updated sentence.
8. **Tests to add or update.**
   - Update `test_conflict_409` to expect `details == {"id": first.json()["id"]}`, and add `GET /v1/messages/{id}` with the same app returning 200.
   - Add `tests/test_messages_api.py`: cross-app isolation. Post key `shared` as SIMAP (202, id A). Post the same key with a different body as CALECHIP: expect a normal 202 (independent entry) or the relevant type error, and never a 409 carrying A. Then replay SIMAP with a different body: 409 with id A, and assert `A not in` any CALECHIP response text. A CALECHIP `GET /messages/A` must still be 404. (This covers acceptance criterion 2.)
   - `tests/test_idempotency.py`: `with pytest.raises(IdempotencyConflict) as exc: ...; assert exc.value.message_id == "msg_1"`, plus a per-app check that app B's `get` with a different body on the same key text returns `None`, not a conflict.
   - Extend the paused case (`test_conflict_409_while_paused`) to assert `details.id`.
   - Guest-token case (L660-671): assert 409 `details.id` equals the first id, and that the token is still absent from the body.

## Risks

- **Id disclosure.** Low. The key is scoped by `HMAC(app NUL key)` and `caller.app_key` comes from authentication, so only the owner reaches the entry. A message id is a 128-bit random `msg_<32 hex>`, so it is not guessable. The id reveals nothing beyond what the owner's 202 already gave. Main residual: an app credential that is shared or compromised (already full access to that app's GETs).
- **Oracle / timing.** The 409 vs 202 distinction already exists today and is intentionally per app. Adding an id to the body adds no new existence oracle across apps. Timing: `get()` does one HMAC lookup plus a `compare_digest`, with no extra work added by returning the id. Cross-app timing is unchanged.
- **Stale id.** An id may 404 on `GET` after StatusStore eviction (appsec 💭2: 10k vs 100k cap). Callers should treat a 404 on that id as "outcome unknown, mail may have been sent". Worth one sentence in the spec, not a code change.
- **Compatibility.** Additive: the `details` value moves from `null` to an object on a documented code. A strict client that asserts `details is None` would break, which is unlikely to exist in v1. The envelope shape is unchanged.
- **Logging (R1).** Do not log the id alongside the key or app beyond the existing `message id` log fields. The id is an allowed log field per R1, and this change adds no new log lines.
- **Merge overlap** with MAIL-012 on the `ErrorBody` description (see 7).

## Open questions (each with a proposed default)

1. Return `status` in the 409 `details` too? Default: no. The id alone is enough, and live status comes from `GET`. Keeping the stored status out avoids stale data.
2. Key name: `id` or `message_id`? Default: `id`, to match `202`, `GET` and the appsec suggestion.
3. Add a dedicated `IdempotencyConflictDetails` model for OpenAPI, or only description text? Default: description text only (XS size). Revisit if an SDK is generated.
4. Should the 200 replay and the 409 also repeat a `Location` header (`/v1/messages/{id}`)? Default: no, out of scope and not in the ticket.
5. Sequence relative to MAIL-012 for the shared `ErrorBody.details` sentence? Default: MAIL-013 rebases on MAIL-012 if it lands first; otherwise the second to merge resolves the one-line conflict.
6. Gate: the ticket says plan-approval and touches `app/**` (High tier), so Ming reviews the PR. No further decision is needed for the shape above.

Files referenced (absolute): /home/user/wt-MAIL-013/app/core/idempotency.py, /home/user/wt-MAIL-013/app/core/errors.py, /home/user/wt-MAIL-013/app/modules/messages/router.py, /home/user/wt-MAIL-013/docs/spec-v1.md, /home/user/wt-MAIL-013/tests/test_messages_api.py, /home/user/wt-MAIL-013/tests/test_idempotency.py, /home/user/wt-MAIL-013/work/tickets/MAIL-004/security-review.md, /home/user/wt-MAIL-013/work/tickets/MAIL-012/ticket.md. Line numbers marked with ~ are approximate; the others were read directly.
