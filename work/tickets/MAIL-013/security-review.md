# MAIL-013 — Security review (appsec-engineer), attempt 1

**Verdict: PASS** — no 🔴, no 🟡. Two 🟢 hardening items and three 💭 notes.

Scope: `git diff origin/main...HEAD` (`app/core/idempotency.py`, `app/core/errors.py`,
`app/modules/messages/router.py`, `docs/spec-v1.md`, tests). Inputs read: ticket, `plan.md`,
`consult-api-platform-engineer.md` (Risks), `work/tickets/MAIL-004/security-review.md` (🟢2),
`impl-log.md`, `work/decisions.md`.

## What I checked

| Question | Result |
|---|---|
| Can an app receive another app's id? | No. The id comes only from `self._entries.get(self._scope(app, key))` (`app/core/idempotency.py:80-84`); the scope is `HMAC(secret, app NUL key)` (`:61-62`) with a per-process random 32-byte secret. `app` is `caller.app_key` from `get_caller` (`app/modules/messages/router.py:108`), never from the body or a free header in staging/production. |
| Apps sharing key text | Separate entries; tests `test_conflict_carries_own_app_id`, `test_conflict_409_id_scoped_to_app` pin it. |
| NUL-separator ambiguity | None: `Idempotency-Key` is `^[\x21-\x7e]{1,128}$` (no NUL) and every `APP_KEYS` entry is NUL-free (probed). |
| Stored id vs status record owner | The stored id is `mail.id` with `mail.app = rendered.app`, and `compose` refuses unless `mail_type.app == caller_app` (`app/render/compose.py:37-38`), so the id under app A's scope always has a status record owned by A. The 409 runs before `compose`, but only ever returns the caller's own scope. |
| Concurrency | Probe: 40 SIMAP + 40 CALECHIP requests with key `shared` and differing bodies via `asyncio.gather`: exactly one 202 per app; every 409 carried that app's own id; no response text contained the other app's id; no log line contained the key. |
| Eviction / TTL | Probe: with `cap=1` and with TTL expiry, after app A's entry is evicted and app B stores the same key text, A gets a miss (fresh send), never B's id. |
| Existence oracle across apps | None new. Another app's key is a dict miss on a different HMAC, the same path as an unused key. The 409/202 split was already per app; the id adds nothing the owner's 202 did not already give. |
| Timing | `get()` cost unchanged: one HMAC + `compare_digest`; carrying `entry.message_id` adds no branch. Cross-app requests never reach the comparison. |
| Logging (R1) | No new log line. `_app_error_handler` (`app/core/errors.py:198-205`) does not log; the id is never logged with the key. The id is an allowed log field anyway. |
| No-`await` invariant | Holds: the only `await` is `read_json_body` (`router.py:84`), before the invariant comment; between `store.get` (`:108`) and `store.put` (`:169`) the diff adds none. |
| Spec wording / retries | Says "do not retry with this key", "returned only to the app that owns the key", and "404 … outcome unknown … do not resend blindly". Does not invite an unsafe resend. See 🟢1 for one accuracy gap. |
| Checks (scratch worktree, removed) | `tests/test_messages_api.py` + `tests/test_idempotency.py`: 75 passed; `mypy --strict app`: clean; 4 probe tests passed. |

## Findings

### 🟢1 Spec says the id 404s only "once the status record has expired"; it can also be evicted by the cap
- **Where:** `docs/spec-v1.md:181` and `docs/spec-v1.md:276`.
- **Risk:** `StatusStore` evicts final records at a 10k cap, while the idempotency store keeps 100k
  entries for 24 h (MAIL-004 💭2, spaceM#100). Under volume a caller can get the 409 id and then a
  404 within minutes. A caller reading "expired" as "only after 24 h" might treat an early 404 as
  "never sent" and resend under a new key: a duplicate mail. The "do not resend blindly" sentence
  already covers it, so this is accuracy, not a hole.
- **Fix:** "A `404` on that id once the status record has expired **or been evicted** means …" in
  both places.

### 🟢2 The 409 that now carries an id has no `Cache-Control: no-store`
- **Where:** `app/core/errors.py:109-110` (the `response.headers["Cache-Control"]` set at
  `app/modules/messages/router.py:94` is on the injected `Response`, which a raised `AppError` does
  not use).
- **Risk:** Low: POST responses are not cached by shared caches without explicit freshness, and
  the id is useless without the owner's credential. But the 202 and 200 bodies with the same id
  are `no-store`, and the 409 now carries the same id.
- **Fix:** `super().__init__(..., details={"id": message_id}, headers={"Cache-Control": "no-store"})`
  (`AppError.__init__` already takes `headers`), plus one assert in
  `test_conflict_409`.

### 💭1 The scope is only as good as `caller.app_key`
`app/api/caller.py` is still the test-only stub (`X-Mail-App`, local/test only). MAIL-006 must
derive `app_key` from the verified org-admin-api credential (the app, not a caller-supplied claim),
or this 409 becomes a cross-app id disclosure. Worth an explicit AC in MAIL-006.

### 💭2 Shared or compromised app credential
Anyone holding app A's credential can learn A's ids by replaying A's key text with any body. That
credential already reads A's `GET`s, so nothing new; residual noted in the consult Risks.

### 💭3 Per-process store
The store is per process (M8). Behind more than one worker, a 409 is per worker; today there is one
worker, and the invariant comment covers it. No change.

## Follow-ups (out of scope)
- MAIL-006: AC "`Caller.app_key` comes from the verified credential's app; never from a request
  header or body" (💭1).
- spaceM#100 (StatusStore cap vs idempotency retention) stays open.
