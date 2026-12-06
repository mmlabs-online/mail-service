

## Attempt 1

# Security review (appsec-engineer): MAIL-004 Part B, `ticket/MAIL-004` @ `6bf95e9`, draft PR mmlabs-online/mail-service#23

## Verdict: **PASS** (no 🔴, no 🟡)

None of my probes produced a duplicate send, a cross-app key collision, a fingerprint bypass, an oracle on GET ids, a recipient bypass, a leak of the recipient, data, token or key, or a 500. The single-worker, no-await-between-`get`-and-`put` invariant holds against real uvicorn. All findings below are 🟢 hardening or 💭 notes.

**Scope**
- Reviewed `git diff origin/main...HEAD` after `git fetch origin`: `app/api/recipient.py`, `app/core/{idempotency,errors}.py`, `app/delivery/dispatcher.py`, `app/modules/messages/*`, `app/main.py`, `app/api/v1.py`, plus the tests and the spec.
- Context read: CLAUDE.md R1–R8, ticket, plan, impl-log, the security consult, D2–D12, MAIL-007b security-review, spec §6.1/§6.2/§9. Also the code these changes call: `body.py`, `caller.py` (D4 stub), `compose.py`, `status.py`, `dispatcher.submit`.

**How I probed**
- Everything ran in throwaway copies (`git archive HEAD`), venv symlinked:
  - `/tmp/claude-0/s/800010598047/scratchpad/as004`
  - `/tmp/claude-0/s/800010598047/scratchpad/as004m` (mutant)
- Probe scripts: `/tmp/claude-0/s/800010598047/scratchpad/probes004/p1.py` … `p4.py`.
- Full `pytest` in the copy: **1102 passed, 1 xfailed**.
- No edits, commits or pushes in the worktree. The one untracked file there is `work/tickets/MAIL-004/review.md`, which I did not create. I did not read `.env*` or `~/.config`, and I did not dump the environment.

## What I probed and the results

### 1. Duplicate sends and concurrency
| Probe | Result |
|---|---|
| 300 parallel POSTs, same key and body (ASGI) | 1×202 + 299×200, 1 distinct id, `submit` called once |
| **Real uvicorn** (`python -m uvicorn`, one worker, as the Dockerfile CMD): 200 parallel same key | 1×202 + 199×200, 1 id |
| Real uvicorn: two connections, same key, bodies trickled so the second one finishes first | 202 + 200, same id |
| 50 parallel requests, same key, 50 different bodies | 1×202 + 49×409, 1 submit |
| Same key from two apps | independent (simap `get-1` accepted after calechip `get-1`) |
| Replay after the mail was `sent` | 200, same id, no new submit (transport calls = unique ids sent = submits) |
| Replay paths for failed, dropped, suppressed | same code path: the entry is only added after a successful `submit` |
| 4xx and 503 responses (queue_full, closed, too_large, compose 503) | key not consumed, by code reading |

### 2. Key confusion and the store
- **Scope.** The key is `HMAC(secret, app ‖ 0x00 ‖ key)`. NUL cannot appear (key pattern `0x21–0x7e`) and app keys are fixed, so the scope is injective.
- **Store contents.** `repr` of the entries holds no key, token or recipient.
- **Header checks.** A non-ASCII key is refused with 422. So is a 500-character key, but only after authentication.

### 3. Fingerprint
| Variant | Result |
|---|---|
| Reordered keys + indentation + `S` escapes | 200 replay (equal parsed value) |
| Duplicate JSON keys, last-wins equal | 200 |
| Duplicate JSON keys, last-wins different | 409 (the fingerprint uses the same parsed value the renderer uses) |
| `locale: null` vs absent | 200 |
| NaN, ±Infinity, `1e999` | 422 `invalid_json_value` |
| Big ints: ≤4299 digits | parse, then 422 `extra_forbidden` |
| Big ints: ≥4301 digits | jiter 422 |
| `-0`, `-0.0` | 422 (model) |
| Lone surrogate | jiter 422 |
| Nesting ≥199 | jiter 422 recursion |
| Any of the above | no 500 in any case |
| **Guest token** (`exclude=True` in its model): same key, different `guest_token` | 409; the original token gives 200 |

Mutant check: building the canonical value from `body.model_dump(mode="json")` instead still gives 409 on a token change. `data` is a plain dict on `MessageRequest`, so `exclude=True` never applies there. The mutant is equivalent and all 75 messages/idempotency tests pass with it (see 🟢3).

Why the fingerprint can't collide: `json.dumps(sort_keys, ensure_ascii, allow_nan=False)` is injective over parsed JSON values (int vs float vs bool are all distinguishable). The digest is compared with `compare_digest`.

### 4. GET oracles
- **Bodies.** Other app, unknown, malformed (`msg_XYZ`), uppercase, `%0A`, and a 5000-character id all return the same 404: byte-identical body, the same header set (no `Cache-Control`), the same length.
- **Auth first.** Without auth the answer is 401.
- **Timing.** 3000 requests each, two rounds: other ≈457/478 µs, unknown ≈480/466 µs, malformed ≈441/455 µs. That is noise, with no stable ordering.
- **Enumeration.** Ids are `uuid4` (122 random bits).

### 5. Recipient validator (57 inputs)
**Refused with 422, never echoed:**
- CRLF+`Bcc:`, `,`, `;`
- quoted local parts, comments, display name
- Unicode/homoglyph domain, fullwidth local part, `ⅹ`, U+2028, NUL, tab, leading or trailing space
- trailing dot, `..`, leading or trailing dot in the local part
- `a@x`, `a@localhost`, `[1.2.3.4]`, 65-character local part, 255 total
- `-x`, `x_y`, `@@`, empty parts
- list, object, int and null as `to`

**Accepted:**
- uppercase
- `+tag`
- `xn--` A-labels
- RFC atext such as `%`, `!`, `/`, `{`, `'`
- **`a@1.2.3.4` and `a@x.123`** (🟢1)

### 6. Memory
- **IdempotencyStore at its 100k cap, 128-character keys and a 60 KB canonical value:** 40.0 MB, 400 B per entry (digests only, so body size does not matter). `put` at the cap takes 26 µs and evicts the oldest entry.
- **Can the cap be reached?** Not in production: accepted sends are bounded by queue drain (1/s pacing, under 100k per 24 h). In staging the suppressed path skips the queue, so it can be flooded (183 req/s in-process). Staging is 401 for everyone until MAIL-006.
- **StatusStore.** At its 10k cap, each `add`/`update` costs about 1.7–1.9 ms (two `list()` copies per prune). This is existing code; see 💭2.

### 7. Leaks
- **In-process, every logger at DEBUG:** 18,496 log lines captured. Zero hits for the recipient, its local part, either guest token, the key, the inviter name or the event name.
- **Real uvicorn with `--log-level trace`:** headers are masked (`'headers': '<...>'`), the body is not logged, and there are zero sentinel hits. The only "leak" was a query string I put in deliberately; uvicorn's access log prints it, which is existing behaviour and caller-controlled.
- **Error bodies:** 409 carries `details: null`. Recipient errors say "invalid recipient". The key-pattern 422 has no input.
- **GET body:** never includes app, recipient or data.

### 8. Staging allowlist
- POST answers `202 {"status":"queued"}` for both allowed and not-allowed recipients, with an identical body. GET then shows `sent` vs `suppressed`, and uppercase input matches the allowlist (D6).
- POST timing over 800 interleaved pairs: median 3007 µs (allowed) vs 3084 µs (suppressed), p10 2846 vs 2905. The gap is within noise. GET discloses membership to the owning app anyway, by spec design.

### 9. Error ordering
| Request | Answer |
|---|---|
| No auth + no key + `text/plain` body | 401 |
| Bad app + 500-character key | 401 |
| Authenticated, no key, bad body | 422 for the missing header, before the body is read |
| Body over 64 KiB, after the header checks | 413 |

## Findings

### 🟢1 The recipient validator accepts all-numeric TLDs, including bare dotted IPv4 (`a@1.2.3.4`, `a@x.123`)
- **Where:** `app/api/recipient.py:13,22-23`.
- **Evidence:** both return 202. The module docstring and AC15 ("no domain literal") mean to rule out IP targets. A bare dotted quad is not syntactically a literal, but no real TLD is all-numeric.
- **Risk:** low. The caller already picks the recipient, and Gmail would reject or bounce it. It is a validator promise gap, not an exploit.
- **Fix:** after the label loop, refuse an all-numeric last label:
  ```python
  if labels[-1].isdigit():
      return False
  ```
  Add `"a@1.2.3.4"` and `"a@x.123"` to `tests/test_recipient.py::test_invalid`.

### 🟢2 The `409` tells the caller to "read `GET /v1/messages/{id}`" but carries no id
- **Where:** `docs/spec-v1.md:179,272` and `app/core/errors.py:92-96`.
- **Risk:** the usual reason for a retry is a lost 202, so the caller has no id. Example: a calechip retry that regenerates the guest token gets a permanent 409 and cannot learn whether the first mail (with the old token) went out. Returning the id is safe, because the key is scoped to the authenticated app.
- **Fix, either one:**
  - (a) Return the original id: have `IdempotencyConflict` carry `message_id`, then `IdempotencyConflictError(details={"id": message_id})`, and update the `ErrorBody.details` description and the spec row.
  - (b) Change the spec text to: "permanent: the original request was accepted; do not retry with this key".

### 🟢3 No API-level regression test pins "an excluded field (guest token) counts in the fingerprint"
- **Where:** `app/modules/messages/router.py:83`, Ming's Q46 instruction.
- **Evidence:** `test_conflict_409[data]` uses the example type, which has no excluded field, and the `model_dump` mutant is equivalent (75/75 pass).
- **Risk:** a future refactor could fingerprint the type's *validated* model after compose (`model.model_dump()`). The guest token would then drop out: a retry with a new token would replay 200 while the old-token mail went out.
- **Fix:** add a `test_messages_api.py` case with the real `CALECHIP_INVITATION_GUEST`: same key, a different `guest_token`, expect 409, then the original token gives 200.

### 💭1 Existing: an unknown key **name** is echoed in `details.field`
- **Evidence:** `data.victim@example.com` with reason `extra_forbidden`. This is spaceM#94, deferred under Q50; it only echoes the caller's own input back to that caller. No action in this ticket.

### 💭2 Existing: StatusStore cap (10k) vs idempotency TTL/cap (24 h / 100k)
- **Evidence:** after 12k suppressed sends, replaying key `f0` returns 200 with an id whose GET is 404. At the cap, each `add`/`update` costs about 1.8 ms on the event loop.
- **Status:** already tracked as debt spaceM#100. When it is fixed, align the two retentions, or document "the replay id may 404 after eviction". Per-app eviction fairness of the idempotency store is spaceM#101.

## Follow-ups (out of scope)
- MAIL-006: when real auth replaces the stub, re-run the error-ordering probes and the uvicorn trace-log check. Bearer tokens will then sit in headers; uvicorn trace masks headers today.
- uvicorn's access log prints query strings. The service defines no query parameters, so callers should never put PII there. Consider `--no-access-log`, or an access-log filter, in the deployment entry (a ticket in `mmlabs-online/deployment`, R8).
