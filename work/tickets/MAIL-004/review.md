

## Attempt 1 — 2026-12-06

Verdict: PASS

I found no blockers. There are two 🟡 should-fix items. Both are documentation fixes; neither is a code defect.

I did not edit, commit or push anything in `/home/user/wt-MAIL-004`, and `git status` there is clean. I did not write `review.md` either, because the caller told me not to touch the worktree: this message is the review. All mutations ran in `/tmp/claude-0/s/800010598047/scratchpad/rev004` (a `git archive HEAD` copy, venv symlinked, run with `python -B`, `PYTHONDONTWRITEBYTECODE=1` and `-p no:cacheprovider`). After the run, that copy's `app/` matches HEAD (same md5).

### Checks
| Check | Result |
|---|---|
| `make check` (clean copy of HEAD, no bytecode) | exit 0: ruff `All checks passed!`, `114 files already formatted`, mypy `Success: no issues found in 48 source files`, `1102 passed, 1 xfailed`. Same as impl-log. |
| `docker build .` | Not run: no Docker daemon here (`/var/run/docker.sock` missing). The diff does not touch `Dockerfile`, `pyproject.toml`, `uv.lock` or `.github/**`. |
| Scope | All 19 changed files are in the plan's Part B file list or under `work/`. No other High path is touched. |

### Mutation table
"Mine" means I ran it. "Impl" means only the implementer reports it.

| # | Mutant | Result | Killed by |
|---|---|---|---|
| M1 | remove `store.put` | KILLED (mine) | `test_replay_200_same_id_no_second_submit` |
| M2 | `put` before `submit` | KILLED (mine) | `test_failed_request_does_not_consume_key[422_data]` |
| M3 | fingerprint without `type` | KILLED (mine) | `test_conflict_409[type]` (impl also reports `[to]` and `[locale]`) |
| M3' | fingerprint from `body.model_dump(mode="json")` | survives, equivalent | `body.data` is a plain `dict[str, Any]`, so the dump is the same. The guest-token concern sits at the registry model, after the lookup. |
| M4 | scope key without app | KILLED (mine) | `test_scope_per_app` |
| M5 | lookup after compose | impl: KILLED | `test_conflict_409[type]`, `test_replay_before_compose` |
| M6 | `await asyncio.sleep(0)` before `put` | KILLED (mine) | `test_concurrent_same_key_one_send` |
| M6' | `await asyncio.sleep(0)` right after the lookup | KILLED (mine) | same test. So the `gather` really interleaves and the test is a real guard. |
| M7a | TTL `>` changed to `>=` | KILLED (mine) | `test_ttl_boundary` |
| M7b | TTL prune removed from `get` | KILLED (mine) | `test_ttl_boundary` |
| M8 | cap evicts the newest | KILLED (mine) | `test_cap_evicts_oldest` |
| M9 | plain sha256 | KILLED (mine) | `test_hmac_not_plain_sha256` |
| M10 | `ensure_ascii=False` | KILLED (mine) | `test_canonical_json_ascii_and_vietnamese` |
| M11 | GET without the app check | KILLED (mine) | `test_other_app_404_identical` |
| M12 | 422 for a malformed id | impl: KILLED | `test_404_bodies_identical` |
| M13 | GET returns `dataclasses.asdict(record)` | **KILLED (mine)**, impl-log says it survives | `test_get_own_200_exact_keys`: 500, because `MessageStatus` has `extra="forbid"`, so the extra `app` key fails response validation. It fails closed, not filtered. See 🟡-1. |
| M14a | drop `isascii` | survives, equivalent | stdlib `Address` raises `NonASCIILocalPartDefect`, and the LDH regex refuses non-ASCII domains (checked by hand). |
| M14b | drop the dot rule | KILLED (mine) | `test_invalid[a@localhost]` |
| M14c | drop the LDH/literal rule | KILLED (mine) | `test_invalid[a@[1.2.3.4]]` |
| M14d | drop local part ≤ 64 | KILLED (mine) | `test_invalid[65×a@x.com]` |
| M15 | validator error text includes the value | KILLED (mine) | `test_recipient.py::test_invalid` (`match=^invalid recipient$`) |
| M15b | `hide_input_in_errors` off | survives, equivalent at HTTP | the handler keeps only type/loc/msg and the validator text is fixed. It stays as defence in depth. |
| M16 | key max length 129 | KILLED (mine) | `test_bad_key_422[129]` |
| M17 | `except QueueFull` before `DispatcherClosed` | KILLED (mine) | `test_dispatcher_closed_503` |
| M18 | no `Retry-After` on `QueueFullError` | KILLED (mine) | `test_queue_full_503_retry_after` |
| M18' | no `Retry-After` on the DispatcherClosed 503 | KILLED (mine) | `test_dispatcher_closed_503` |
| M19 | `OutboundMail(type=body.type, app=caller.app_key)` | survives, equivalent | `registry.get` is an exact lookup, so `rendered.type == body.type` after compose. Code read: `router.py:118-125` uses `rendered.type` / `rendered.app`. Note: `test_outbound_mail_type_and_app_from_registry` passes under the mutant, so it pins the values, not the source. |
| M23 | no `Cache-Control` on POST | KILLED (mine) | `test_post_202_reaches_transport_once` |
| M24 | auth after the body read (dependency removed) | KILLED (mine) | `test_post_202_reaches_transport_once` (+ the 401-order tests) |
| M25 | `MessageTooLarge` not caught | KILLED (mine) | `test_message_too_large_422` (500) |
| Mx | GET without the `_ID` regex | survives, equivalent | `StatusStore.get` returns None for a malformed id anyway. |
| Mx | NaN `except` removed | KILLED (mine) | `test_nan_in_data_422` (500) |

M20–M22 are Part A and were reviewed in MAIL-004a.

### Adaptations
1. **NaN/Infinity → 422 `invalid_data` `invalid_json_value`: accepted.** It is a real fix. pydantic's JSON parser accepts `NaN`, and also `1e400` (parsed to inf, which I checked), and `allow_nan=False` would otherwise turn them into a 500. Mutation-killed. Side effect: it runs before compose, so a foreign type that also carries NaN gets 422 instead of 403 (nit 1). It runs before the lookup, so it never consumes or conflicts a key.
2. **One `pattern` on `Idempotency-Key`: accepted.** It behaves the same. `test_bad_key_422[empty,129,space,tab,non_ascii]` and `test_key_length_boundaries_accepted[1,128]` pass, and M16 is killed. The 422 `msg` quotes the pattern, not the value.
3. **GET OpenAPI also lists 422: accepted as a documented deviation from AC22.** FastAPI adds 422 for any path parameter. With `message_id: str` and no constraints it cannot happen, and 200/401/404 are present with no `x-mail-app`. Follow-up kept.
4. **Test layout: accepted.** The `env` fixture is re-exported as a module attribute, and `_raw`/`_hdr`/`_body` come from `test_body.py` (with its `wait_for` guard). It works and is deterministic. A `conftest.py` would be cleaner (nit 4).
5. **M13 "survivor, equivalent": incorrect.** The mutant is killed with a 500 because of `extra="forbid"`, not filtered by `response_model`. The code is fine; the impl-log entry is wrong (🟡-1).
6. **M7, M8, M14, M15, M19: run.** All killed except the equivalents explained in the table (M14a, M19).

### Acceptance criteria (Part B)
| # | Evidence | Met |
|---|---|---|
| 1 | `test_post_202_reaches_transport_once` (1 transport call, recipient and subject, `Cache-Control`) | ✅ |
| 2 | `test_replay_200_same_id_no_second_submit` (submit spy = 1), `test_replay_ignores_key_order_and_whitespace` | ✅ |
| 3 | `test_conflict_409[to,data,type,locale]` (`details: null`). Calechip guest token: in my scratch probe, posting `CALECHIP_INVITATION_GUEST` twice with the same key and a different `guest_token` gave 409, and neither token appeared in the response. The fingerprint is built from the request (`router.py:83-85`), not from the registry model's dump. | ✅ |
| 4 | `test_missing_key_422`, `test_to_list_422` | ✅ |
| 5 | `test_foreign_type_403` | ✅ |
| 6 | `test_other_app_404_identical`, `test_get_never_has_recipient` | ✅ |
| 7 | `test_failed_request_does_not_consume_key[422_data,403,queue_full,closed]`. `put` runs only after `submit` succeeds (`router.py:146`). | ✅ |
| 8 | `test_same_key_two_apps_independent`, `test_scope_per_app` (M4) | ✅ |
| 9 | `test_store_holds_no_caller_strings`, `test_leak_sentinels_everywhere` | ✅ |
| 10 | `test_bad_key_422[...]`, loc `["header","Idempotency-Key"]`, value not echoed | ✅ |
| 11 | `test_queue_full_503_retry_after`, `test_dispatcher_closed_503` (`Retry-After: 30`, `details: null`, `wait_for` 5 s) | ✅ |
| 12 | `test_404_bodies_identical` (unknown, expired, `x`, uppercase, truncated, 300 chars, `%20`, other app, framework 404, id never echoed). I also checked `/v1/messages/a/b`: same 404 envelope. | ✅ |
| 13 | `test_get_own_200_exact_keys` (M13 killed) | ✅ |
| 14 | `test_post_body_limits[411,413,415]`, `test_post_body_incomplete_422`, `test_401_before_header_and_body` (no auth, no key, text/plain: 401, 0 body reads), `test_422_header_before_body_read` | ✅ |
| 15 | `test_recipient.py` (21 invalid cases, boundaries, fixed text with no `__context__`), `test_to_variants_422_no_echo` | ✅ |
| 16 | `test_leak_sentinels_everywhere` (DEBUG, all loggers, 202/200/409/422/403/503×2/500; no `app.modules.messages` record) | ✅ |
| 17 | `test_concurrent_same_key_one_send` (M6 and M6' killed). Code read: no `await` after `read_json_body` (`router.py:68`). `compose`, `build_email` and `Dispatcher.submit` are all synchronous (`compose.py:25`, `message.py:9`, `dispatcher.py:90`). | ✅ |
| 18 | `test_d4_staging_production_401[staging,production]` (0 body reads, store empty, transport untouched), `test_get_d4_staging_production_401` | ✅ |
| 19 | `Cache-Control` asserted in the AC1, AC2 and AC13 tests (M23 killed). Error envelopes carry none (checked in my probe). | ✅ |
| 20 | `test_log_injection_type_422`, plus code read of `router.py:118-121` (M19 equivalent) | ✅ |
| 21 | `test_replay_before_compose` | ✅ |
| 22 | `test_messages_openapi` (POST: exact set, required header, no `x-mail-app`). GET also lists 422 (adaptation 3). | ✅ (deviation accepted) |
| 23 | `test_allowlist_suppressed_post_queued_get_suppressed` | ✅ |

**For Ming to check after merge** (carried to the PR from the plan):
1. Local curl against Mailpit (202, then 200 with one mail, then 409, then GET `sent`, then calechip 404, then chunked 411).
2. The `Content-Length` requirement for every caller, including the deployment proxy.
3. Review the spec §6.1/§6.2/§9 edits.

### Issues
- 🟡-1 **`work/tickets/MAIL-004/impl-log.md`, "Mutations run", M13 line: the claim is wrong.**
  - Expected: the impl-log records what actually happens.
  - Actual: it says the mutant "survives: `response_model=MessageStatus` filters the extra key". In fact `return dataclasses.asdict(record)` gives a 500 (`MessageStatus` is `extra="forbid"`) and `test_get_own_200_exact_keys` kills it.
  - Fix: change the line to "M13: killed by `test_get_own_200_exact_keys` (500: `extra="forbid"` fails response validation, so it fails closed)". Also add M14a (`isascii` is redundant with stdlib `NonASCIILocalPartDefect` and the LDH regex) and M19 (equivalent, because the registry lookup is exact) as equivalent mutants.
  - Low priority, but a mutation record that misstates test strength is how an earlier review got misled.
- 🟡-2 **`docs/spec-v1.md` §6.1 table: the codes the endpoint actually returns are not all documented.**
  - Expected: every code a caller can get is listed.
  - Actual: the `422` row lists only `unknown_type` / `invalid_data` / `link_not_allowed`. It omits `validation_error` (missing or bad `Idempotency-Key`, `to` not a single address, unknown fields) and the new `invalid_data` reason `invalid_json_value` (NaN/Infinity).
  - Fix: change the row to `422 validation_error` / `unprocessable` / `unknown_type` / `invalid_data` / `link_not_allowed` and add "(`invalid_data` reasons include `invalid_json_value` for NaN/Infinity and `message_too_large`)".

### Rules
- **R1:** ✅
  - No new log line in the router.
  - The store holds only HMAC digests, the message id and the status.
  - Error texts are fixed, and `details` carry only field paths or fixed reasons.
  - The GET body is built field by field, with no `app`, `to` or `data`.
  - Sentinel tests cover responses, headers and DEBUG logs.
  - The `extra_forbidden` loc echoes caller key names (e.g. `cc`). That is inherited and accepted under Q50 / spaceM#94.
- **R2:** ✅ Own types via compose (403), `strict_recipient`, required key, per-app scoping.
- **R4:** ✅ Headers only via `build_email`.
- **R5:** ✅ `Recorder` fake transport only.
- **R6:** ✅ No new env (constants per Q56).
- **R7:** ✅ All errors are `AppError` subclasses (`QueueFullError`, `IdempotencyConflictError`).
- **R8:** ✅ No other repo touched. The diff stays inside the plan's file list.

### Nits (no REWORK)
1. `router.py:82-89`: the NaN check runs before compose, so a foreign type plus NaN gives 422 instead of 403. It is harmless (type ownership follows the prefix), but you could run the check after `store.get` and compose, or accept it as is.
2. `docs/spec-v1.md` §6.1/§9 says "409 is permanent: read `GET /v1/messages/{id}`". A 409 returns no id, so a caller that lost the first response cannot act on this. The wording is from the approved plan; consider "use the id from the original 202".
3. Spec §6.1 says "any 4xx or 503" does not consume the key. Strictly, no non-2xx outcome does (a 500 doesn't either). "Any error response" would be more accurate.
4. Tests re-export `env` from `test_messages_api.py` and import private `_raw` from `test_body.py`. Moving the shared fixtures into `tests/conftest.py` would be cleaner.
5. There is no committed API-level test for the calechip `guest_token` 409, which Ming asked for explicitly (Q46). It is covered indirectly: a fingerprint built after compose would also kill M5 / `test_replay_before_compose`. A 10-line test using `GUEST_DATA` from `test_calechip_invitations.py` would pin it directly. My scratch probe of that case passed.

### Follow-ups
- Hide the unreachable 422 in GET OpenAPI with a small `openapi` post-processor if the contract matters (impl-log already lists this).
- Docker build was not verified here (no daemon). CI's build covers it, and nothing image-related changed.
- The existing debt issues spaceM#100 (StatusStore cap below the 24 h volume, so a replay id can 404 on GET) and spaceM#101 (per-app queue fairness) still apply.
