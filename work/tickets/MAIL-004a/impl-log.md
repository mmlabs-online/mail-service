## Attempt 1 — 2026-12-06 (MAIL-004a)

### Adaptations from the plan
- `app/api/body.py` is a port of the local checkout `/home/user/mmlabs-online/org-admin-api/app/modules/releases/body.py`
  (it was available, so it was not written from the spec). Changes: credit line in the docstring and the module
  constants `MAX_BODY_BYTES = 64 * 1024` and `READ_TIMEOUT_S = 10.0`. The logic and the order are unchanged.
- `RETRY_AFTER_SECONDS = 30` lives in `app/core/errors.py` (Q48).
- A2 for production: `/v1/preview` is not mounted in production (D4; existing `test_preview_absent_in_production`),
  so the raw-ASGI test expects 404 there, not 401. `receive` is still never called. Test and staging give the
  identical 401 body (`UNAUTHORIZED`). The test is parametrized over oversized and chunked framing.
- The log line test uses the real type name `CALECHIP_CTX` (the plan wrote `CTX`).
- Part A test coverage in `test_body.py` also includes `test_auth_dependency_before_body` (a stub 401 dependency on
  the minimal app) and `test_module_constants`.
- `test_body_limit_errors_envelope` builds a tiny route inside the test (as `_test_app` does) with a fixed message.

### Files touched
| File | Required because |
|---|---|
| `app/core/errors.py` | `RETRY_AFTER_SECONDS`, `LengthRequiredError`, `PayloadTooLargeError`, `UnsupportedMediaTypeError`, `ErrorBody.code` description (A1, A4) |
| `app/api/body.py` (new) | bounded reader and `inline_schema` (A1-A5) |
| `app/modules/preview/router.py` | use `read_json_body`, `inline_schema`, add 411/413/415/503 to `responses` (A1, A5) |
| `app/render/compose.py` | `Retry-After` on the 503, `mail_type_unconfigured` WARNING (A6, D12) |
| `tests/test_body.py` (new) | A1-A5 |
| `tests/test_preview_api.py` | body limits on the real route, OpenAPI statuses (A1, A5) |
| `tests/test_render_context.py` | `test_no_origin_503_retry_after_and_log` (A6) |
| `tests/test_errors.py` | `test_body_limit_errors_envelope` (A4) |

### Tests added / changed
- `test_body.py`: ok_reads_and_validates, missing_length_411, non_digit_length_411, declared_over_cap_413_not_read,
  cap_boundary, streamed_over_declared_413, wrong_media_type_415, order_411_before_415, 413_before_415,
  short_body_422_incomplete, read_timeout_422_incomplete, client_disconnect_422_incomplete,
  malformed_json_422_validation_error_loc_body, errors_echo_nothing, auth_dependency_before_body,
  module_constants, inline_schema_has_no_defs, unauthenticated_body_never_read (test, staging, production x 2 framings).
- `test_preview_api.py`: test_preview_openapi_statuses, test_preview_body_limits_411/413/415 (413 also checks that
  exactly 64 KiB passes the size checks).
- `test_render_context.py`: test_no_origin_503_retry_after_and_log.
- `test_errors.py`: test_body_limit_errors_envelope[411,413,415].
- No existing test was modified (A7).

### Mutations run
Run by hand on the working tree and reverted (`git status` clean afterwards).
- M20 (no Content-Length check; `>` to `>=` on the cap; no `received > length` check): each killed by `test_body.py`
  (`test_non_digit_length_411` / `test_missing_length_411`, `test_cap_boundary`, `test_streamed_over_declared_413`).
- M21 (no content-type check; `startswith` prefix match): killed (`test_wrong_media_type_415`).
- M18 (compose 503 without `Retry-After`): killed by `test_no_origin_503_retry_after_and_log`.
- M22 (preview back to `request.body()`): killed (7 failures in `test_preview_api.py`, incl. `test_preview_body_limits_415`).
- M24 (`get_caller` reads `await request.body()` before the auth check): the unauthenticated raw-ASGI tests hang
  because `receive` blocks. This is detected only as a hang, not as an assertion failure. A reviewer needs a timeout.
- Log mutant (log `type_name` instead of `mail_type.name`): survives, as M19 does: they are equal after the registry
  lookup. The reviewer checks the line.
- Not run (Part B): M1-M17, M23, M25.

### Checks (actual output summary)
- `make check`: ruff `All checks passed!`, `ruff format --check` clean, `mypy --strict` clean on 43 source files,
  `997 passed, 1 xfailed` (before Part A: 984 passed, 1 xfailed). Exit 0.
- build: not run (no Docker change).

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- M24 shows as a hang. A `pytest-timeout` or an `asyncio.wait_for` in `_raw` would make it a failure. Not added (no new dependency).
- Preview is a behaviour change for dev clients: `Content-Length` and `Content-Type: application/json` are now required (note for the PR body).

### Scope self-check
- Could the diff be smaller? No: `body.py` is the port, tests cover the plan's list.
- Diff size: see `git diff --shortstat main...HEAD`; about 330 app+test lines as planned, plus this log.

## Attempt 1 follow-up — 2026-12-06 (orchestrator, review fixes; both reviews PASS)
- Appsec 🟡: `_declared_length` strips leading zeros and checks the digit count against the cap before `int()` (a >4300-digit value gave 500). Tests `test_leading_zeros_length_accepted` (5000 zeros + length → 200) and `test_huge_digit_length_413`.
- Reviewer 🟡1: `test_latin1_digit_like_length_411` (raw `b"\xb2"`). Mutant "drop `isascii()`" now killed (500 vs 411).
- Reviewer 🟡2: `_raw` wraps the app call in `asyncio.wait_for(..., timeout=5)`; hang mutants now fail in ~5 s.
- Nit: `test_errors_echo_nothing` asserts the sentinel is absent from `caplog` at DEBUG.
- Mutants checked by hand: drop `isascii` → killed; drop `lstrip("0")` → killed.
- `make check`: 1000 passed, 1 xfailed.
