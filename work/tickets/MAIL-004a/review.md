

## Attempt 1 — 2026-12-06
Verdict: PASS

The diff is a faithful port of org-admin-api `body.py`. Every Part A criterion has evidence, `make check` is green, and every Part A mutation in the plan is killed. I found two test gaps (🟡, test files only, Low tier). They do not block the PASS, but they should be fixed before the PR leaves draft, or filed as `debt`. Exact fixes are under Issues.

### Checks (run by reviewer)
- `git fetch origin`. HEAD `13b0547`, merge base with `origin/main` `4dc9e3a`, 7 commits. The worktree was clean before and after (`git status --short` empty). All mutations ran in a throwaway copy, `/tmp/claude-0/s/800010598047/scratchpad/mut`. A `diff -r` against a fresh `git archive HEAD` showed the copy was identical before the mutation runs.
- `make check`: exit 0.
  - ruff: `All checks passed!`
  - `ruff format --check`: `105 files already formatted`
  - mypy: `Success: no issues found in 43 source files`
  - pytest: `997 passed, 1 xfailed in 18.88s`
  - This matches the impl-log (997 passed, 1 xfailed).
- `docker build .`: not run locally. The diff changes no Docker or dependency file. The PR #22 head check-run `docker` is `completed/success`, as are `check` and `tier`. The PR is a draft, `mergeable_state: clean`.
- Port fidelity: I diffed `app/api/body.py` against `/home/user/mmlabs-online/org-admin-api/app/modules/releases/body.py`. The only differences are the docstring credit line and the two constants `MAX_BODY_BYTES = 64 * 1024` and `READ_TIMEOUT_S = 10.0`. Logic and order are byte-identical.
- Existing tests unmodified (A7): `git diff origin/main...HEAD -- tests/` removes only two import lines, in `test_errors.py` and `test_render_context.py`, which were widened. No existing test body changed.
- Scope: every changed `app/` and `tests/` file is in the plan's Part A file table. The `work/` files are board and ticket artifacts. The 4 commits follow the plan's commit sequence exactly. No unplanned High path is touched.

### Mutation check
Harness: one mutant at a time, `timeout 90 pytest -x` on `test_body.py`, `test_preview_api.py`, `test_render_context.py`, `test_errors.py`, `test_caller.py` and `test_calechip_types.py`. Bytecode is disabled and caches cleared between runs.

My first pass reused stale `.pyc` files, which made some results wrong. I fixed the harness and re-ran every mutant, so only the clean re-runs are reported here.

| # | Mutant | Result | Killed by |
|---|---|---|---|
| M20a | no Content-Length check (missing → 0) | killed | `test_missing_length_411` |
| M20a' | drop `isascii()` from the length check | **survived** | none (see Issue 1). A raw-byte probe `content-length: b"\xb2"` kills it (500 vs 411) |
| M20b | `length > cap` → `>=` | killed | `test_cap_boundary` |
| M20c | drop `received > length` (keep `> cap`) | killed | `test_streamed_over_declared_413` |
| M21a | no content-type check | killed | `test_wrong_media_type_415[text/plain]` |
| M21b | `startswith("application/json")` / `"application/json" in` | killed | `test_wrong_media_type_415[application/jsonx]` |
| M21c | no `;` parameter split | killed | `test_ok_reads_and_validates[...charset=utf-8]` |
| order | 415 check before 411/413 | killed | `test_order_411_before_415` |
| short | drop `received != length` | killed | `test_short_body_422_incomplete` |
| timeout | remove `asyncio.timeout` | killed **by hang only** | `test_read_timeout_422_incomplete` hangs (see Issue 2) |
| echo-411 / echo-415 | header value appended to the error message | killed | `test_errors_echo_nothing` |
| loc | `loc` not prefixed with `body` | killed | `test_malformed_json_422_validation_error_loc_body` |
| disconnect | swallow `ClientDisconnect` | survived, **equivalent** | the `received != length` check still gives 422 `incomplete` |
| input | drop `include_input=False` | survived, **equivalent** | `_validation_error_handler` keeps only type/loc/msg (defence in depth) |
| M22 | preview back to `request.body()` | killed | `test_preview_body_limits_411` (and others) |
| cap+1 | preview passes `MAX_BODY_BYTES + 1` | killed | `test_preview_body_limits_413` |
| route timeout | preview passes `timeout_s=3600` | survived | wiring not tested (nit) |
| OpenAPI | 503 or 411 removed from `responses` | killed | `test_preview_openapi_statuses` |
| inline | `model_json_schema()` instead of `inline_schema` | survived, **equivalent today** | `PreviewRequest` has no `$defs` (checked). Inlining is covered by `test_inline_schema_has_no_defs` |
| M24 (plan) | `get_caller` dependency removed and called after `read_json_body` | killed **by assertion, no hang** | `test_unauthenticated_body_never_read[*-test/staging]` (6 cases, 413/411 instead of 401) and `test_caller.py::test_unauthenticated_*` (3 cases) |
| M24 (impl-log variant) | `get_caller` does `await request.body()` first | killed **by hang only** | `test_unauthenticated_body_never_read` (see Issue 2) |
| no dependency | `caller` dependency removed outright | killed | `test_unauthenticated_body_never_read` |
| M18 | `Retry-After` removed from the compose 503 | killed | `test_no_origin_503_retry_after_and_log` |
| RA=31 | `RETRY_AFTER_SECONDS = 31` | killed | same |
| log removed / `info` instead of `warning` / `data=` added to the line | killed | same |
| log `type_name` instead of `mail_type.name` | survived, **equivalent** | the registry lookup is exact. Accepted, as the impl-log said |
| log `caller_app` instead of `mail_type.app` | survived, **equivalent** | compose refuses a foreign type (403) before this point, so `caller_app == mail_type.app` |
| 411 code renamed / 413 status changed | killed | `test_missing_length_411` / `test_declared_over_cap_413_not_read` |

Judgement on the three items the impl-log flagged:
1. **A2 in production expects 404.** Accepted. D4 plus `app/api/v1.py:7-16` mount preview only in a positive allowlist of environments. The production case still asserts `calls == 0`, so the body is never read. Test and staging assert the identical `UNAUTHORIZED` body in both framings.
2. **M24 detected only as a hang.** The plan's literal M24 is killed cleanly by assertion: with 1 MiB declared or chunked framing, the reader answers 413/411 before reading anything, so the test fails fast. Only the impl-log's variant, where `get_caller` itself reads the body, hangs; the timeout mutant also hangs. I treat both as killed.
   - A non-hanging guard is feasible with no new dependency. With `await asyncio.wait_for(app(scope, receive, send), timeout=5)` in `_raw`, all 33 `test_body.py` tests still pass.
   - With that guard, both hang mutants become `TimeoutError` failures in about 5 s. `.github/workflows/ci.yml` has no `timeout-minutes`, so today a hang would run until GitHub's 6 h job limit. See Issue 2.
3. **Log mutant `type_name` vs `mail_type.name`.** Equivalent, accepted. The code reads `mail_type.name`/`mail_type.app` (`app/render/compose.py:56`), as D12 requires.

### Acceptance criteria
- [x] **A1: order 401 → 411 → 413 → 415 → 413 (stream) → 422 incomplete / timeout → 422 validation_error.**
  - Code: `app/api/body.py:29-85`; preview `app/modules/preview/router.py:50-61` (dependency `get_caller`, then `read_json_body`).
  - Tests: `test_body.py` 33/33 pass (`test_missing_length_411`, `test_non_digit_length_411[6]`, `test_declared_over_cap_413_not_read`, `test_wrong_media_type_415[3]`, `test_order_411_before_415`, `test_413_before_415`, `test_streamed_over_declared_413`, `test_short_body_422_incomplete`, `test_read_timeout_422_incomplete` with `timeout_s=0.05`, `test_client_disconnect_422_incomplete`, `test_malformed_json_422_validation_error_loc_body`).
  - Real route: `test_preview_body_limits_411/413/415`.
- [x] **A2: an unauthenticated oversized or chunked body gets the identical 401 and is never read.**
  - `test_unauthenticated_body_never_read`: 8 cases (test with no header, test with an unknown app, staging, production → 404), each in oversized and chunked framing, all with `receive` calls == 0.
  - 401 always comes before any body read: the dependency resolves before the handler body. The plan's M24 is killed.
- [x] **A3: exactly 64 KiB passes the size checks; 64 KiB + 1 gives 413.**
  - `test_cap_boundary` (cap 1024: exact → 200, +1 → 413).
  - `test_preview_body_limits_413` on the real route: exactly `MAX_BODY_BYTES` → 422 `validation_error` (passed the size checks); +1 → 413. `test_module_constants` pins 64 KiB / 10 s.
- [x] **A4: R7 envelope with fixed text, nothing echoed.**
  - Tests: `test_errors_echo_nothing` (sentinel in body, Content-Type and Content-Length, across 411/415/422/413/422-incomplete); `test_body_limit_errors_envelope[3]` (exact `{"error":{"code","message","details":null}}`).
  - My probe on the real `/v1/preview` put a sentinel in body, Content-Type and Content-Length for 411, 415, 422 validation and 422 incomplete. The sentinel was absent from every response and from `caplog`. The only log lines were httpx's own request lines, carrying the status.
  - `body.py` has no logging.
- [x] **A5: preview OpenAPI lists 401/403/411/413/415/422/503; `requestBody` has no `$defs`; no `x-mail-app`.**
  - `test_preview_openapi_statuses` passes; the 503/411 removal mutants are killed.
  - The existing `test_preview_request_body_in_openapi` and `test_stub_header_not_in_openapi` pass unmodified.
- [x] **A6: compose 503 carries `Retry-After: 30` and logs one WARNING `mail_type_unconfigured type= app=` with registry values only.**
  - Code: `app/render/compose.py:55-60`. Test: `test_no_origin_503_retry_after_and_log` asserts the exact line `mail_type_unconfigured type=CALECHIP_CTX app=calechip`, WARNING level, one line, no data sentinel.
  - At HTTP level, my probe through `/v1/preview` (calechip type, no origins) got `503`, header `retry-after: 30` and envelope `service_unavailable`. The handler propagates `exc.headers` (`errors.py` `_app_error_handler`).
  - D12 holds: both values come from the registry and the line carries no address, data, subject or exception message.
- [x] **A7: existing preview behaviour is unchanged.**
  - The existing `test_preview_api.py`, `test_caller.py` and `test_calechip_types.py::test_preview_503_without_origin` pass, and their test bodies are untouched.

Ming verification after merge (not reviewer items; the PR should carry them):
- Item 2: every caller must send `Content-Length` (no chunked upload) and `Content-Type: application/json`. The P5 proxy must not re-chunk requests. This is also a behaviour change for dev clients of `/v1/preview`; put it in the PR body.
- Items 1 and 3 are Part B.

### Issues
#### Issue 1 — 🟡 should-fix — test gap (the `isascii` guard is not exercised)
- **Where**: `tests/test_body.py:146-153` (`test_non_digit_length_411`).
- **Expected**: the plan says the parameter `"١٢"` covers "A1 (`isascii` + `isdigit`)". Dropping `not value.isascii()` from `app/api/body.py:31` should fail a test.
- **Actual**: the mutant survives. `"١٢".encode()` sends UTF-8 bytes, and Starlette decodes headers as latin-1, so the value becomes mojibake that `isdigit()` already refuses. The guard only matters for latin-1 digit-like bytes, e.g. `b"\xb2"` (`²`): `isdigit()` is True, `int()` raises `ValueError`, and the response is 500 instead of 411. My probe confirmed this: 411 with the guard, 500 without it.
- **Fix instruction**: add a raw-bytes case to `test_non_digit_length_411`. The simplest way is a separate test:
  `status, body, calls = await _raw(_app(), [(b"content-length", b"\xb2"), (b"content-type", b"application/json")], [])`
  Then assert `status == 411`, `body["error"]["code"] == "length_required"` and `calls == 0`. Keep the existing parameters.

#### Issue 2 — 🟡 should-fix — test robustness (two mutants show only as a hang)
- **Where**: `tests/test_body.py:96` (`await app(scope, receive, send)` in `_raw`).
- **Expected**: a regression where the body is read before auth (`get_caller` reading the body), or where the read timeout is removed, should fail fast.
- **Actual**: the scripted `receive` sleeps 3600 s, so both mutants hang. `ci.yml` has no `timeout-minutes`, so CI would hang for up to 6 h before failing.
- **Fix instruction**: in `_raw`, replace `await app(scope, receive, send)` with `await asyncio.wait_for(app(scope, receive, send), timeout=5)`. `asyncio` is already imported. I verified that all 33 tests in the file still pass, and both hang mutants then fail with `TimeoutError` in about 5 s. No new dependency is needed. Adding a `timeout-minutes` to `ci.yml` is out of scope for this ticket (see Follow-ups).

No 🔴 blockers.

### Rules (CLAUDE.md)
- R1: no new log line carries request values. `body.py` does not log. `mail_type_unconfigured` carries registry type and app only (D2/D7/D12). Error messages are fixed strings; verified by tests and by my sentinel probe on responses and `caplog`.
- R4, R5, R6: not affected (no new settings or env names; tests use no real transport).
- R7: all new errors go through `AppError` → `_app_error_handler`, with `details=None`, or `[{"field":"body","reason":"incomplete"}]` for 422 `incomplete`.
- R8: changes stay inside Part A. Part B is untouched.

No violations found.

### Blockers from review agents
For the orchestrator to fill in from `security-review.md` (appsec-engineer is triggered by `app/**`). None known to the reviewer.

### Nits (do not block)
- 💭 The route-level timeout wiring is untested: preview passing `timeout_s=3600` survives. `test_module_constants` pins the constant but not that preview passes it. A real-route test that monkeypatches `app.modules.preview.router.READ_TIMEOUT_S` to 0.05 with a stalled `receive` would close this.
- 💭 A `Content-Length` of more than 4300 digits makes `int()` raise `ValueError`, so the reader returns 500 instead of 413. My probe confirmed this at app level. The port inherits it verbatim from org-admin-api. In production it is unreachable, because uvicorn[standard] uses httptools (llhttp), which rejects an overflowing Content-Length with 400 before the app sees it. If fixed, fix it upstream too, e.g. `len(value) > 19` → 413.
- 💭 `test_errors_echo_nothing` checks responses but not `caplog`. Adding `assert SENTINEL not in caplog.text` would pin the "no echo in logs" half of A4. I verified it by hand.
- 💭 `test_no_origin_503_retry_after_and_log` asserts the header twice (literal `"30"` and `str(RETRY_AFTER_SECONDS)`); one of the two is enough.
- 💭 `received > cap` in `_read` is unreachable because `length <= cap` is already enforced. Kept for port fidelity; fine.

### Follow-ups (out of scope)
- If Issues 1 and 2 are not fixed on this branch before the PR is marked ready, file them as `debt` + `project:mail-service`.
- `debt`: `.github/workflows/ci.yml` has no `timeout-minutes` on the check job; a hung test burns up to 6 h. Suggest 15.
- org-admin-api (R8, a ticket there): the same `isascii` test gap probably exists upstream, along with the >4300-digit `int()` 500.
- Part B must reuse `RETRY_AFTER_SECONDS` for `queue_full` (M18's second half) and must keep using `rendered.type`/`rendered.app` for logs and `OutboundMail` (M19).
