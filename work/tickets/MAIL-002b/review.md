## Attempt 1 — 2026-12-04
Verdict: PASS

Reviewed `git diff origin/main...HEAD` at `a1e88cd` (3 implementation commits on top of the approved plan). Plan
approval: batch 2026-12-04-2, all questions Q1–Q11 at their defaults; D4 and D5 are on `main` (`work/decisions.md:19-23`).

### Checks (run by reviewer)
- `make check` (worktree, `a1e88cd`) — exit 0: `ruff check` All checks passed; `ruff format --check` 78 files already
  formatted; `mypy app` Success: no issues found in 32 source files; `pytest -q` **294 passed**. Matches impl-log.
- `docker build .` — not runnable in the sandbox (no Docker daemon). Taken from CI on PR #14, head SHA
  `a1e88cdbb0e04125e412126766874f5c79e35db9` (equals local HEAD): `docker` completed/success, `check` completed/success,
  `tier` completed/success (label `risk:high`).
- Golden snapshots: `git diff --stat origin/main...HEAD -- tests/golden` empty; `tests/test_golden.py` green in the run above.

Mutation checks (throwaway copy from `git archive HEAD` in the scratchpad, never in the worktree; baseline 294 passed):
| Mutation | Result |
|---|---|
| Stub env check weakened: `STUB_ENVS` + `staging` | killed — 3 failed (`test_stub_refused_in_staging_and_production[admin-staging]`, `[simap-staging]`, `test_preview_mounted_in_staging`) |
| Stub env check as denylist (`== "production"`) | killed — same 3 |
| Stub env check removed | killed — 5 failed (staging + production params) |
| `PlainText` link rule removed (`_LINKISH.search` dropped) | killed — 19 failed (18 `test_plain_text_rejects[...]`, `test_plain_text_error_has_no_value`, `test_preview_plain_text_link_reason`) |
| Each `_LINKISH` alternative dropped alone | `://`, `\w@\w`, scheme list, domain token, dotted quad: each killed; `www\.` survives (redundant, see Nits) |
| NFKC removed / U+3002 mapping removed / `Cf`,`Zl`,`Zp` removed | each killed (3 / 1 / 3 failures) |
| Leaf walker accepts bare `str` (`str` added to `_SCALARS`) | killed — 3 failed (`test_leaf_allowlist_refuses[str]`, `[constr]`, `test_leaf_allowlist_refuses_nested_path`) |
| Walker treats any `str` as `PlainText` (marker check dropped) | killed — 2 failed (`[str]`, `[constr]`, by message) |
| `max_length` requirement removed / recursion guard removed | killed (`test_plain_text_needs_max_length` / `test_recursive_model_refused`) |
| Preview mounted in every env | killed (`test_preview_absent_in_production`) |
| `Cache-Control` removed / `extra="forbid"` removed | killed (`test_preview_ok` / `test_preview_rejects_to_accepts_locale`) |
| `copy.deepcopy` removed in `/v1/types` | **survives** (see Issue 2) |

### Acceptance criteria
- [x] AC1 `/v1/types` lists only the caller's types, sorted, each with `name`, `priority`, `link_fields`, `data_schema`;
  none → `{"types": []}` — evidence: `tests/test_types_api.py` › `test_types_lists_only_callers_types`,
  `test_types_empty_for_app_without_types`, `test_types_data_schema_pinned` (pass); filter/sort via
  `app/registry/model.py:142-146` (`for_app`, pre-existing); handler `app/modules/types/router.py:26-42`.
- [x] AC2 `/v1/preview` returns `{subject, html, text}`, `no-store`, 403/422 codes as MAIL-002, never echoes data —
  evidence: `tests/test_preview_api.py` › `test_preview_ok`, `test_preview_foreign_type_403`,
  `test_preview_unknown_type_422[SIMAP_NOPE]` and `[../x]` (covers the planned `test_preview_odd_type_name_is_unknown_type`),
  `test_preview_type_too_long_validation_error`, `test_preview_invalid_data_paths_only_no_sentinel`,
  `test_preview_off_origin_link_no_url`, `test_preview_rejects_to_accepts_locale`, `test_preview_logs_no_data` (pass);
  `caller_app` only from the dependency `app/modules/preview/router.py:43,49`.
- [x] AC3 preview mounted only in `local`/`test`/`staging`; production 404 envelope for POST and GET, absent from
  OpenAPI with docs on — evidence: `app/api/v1.py:8,15-16`; `test_preview_absent_in_production` (also asserts the
  OpenAPI paths, covering the planned `test_preview_absent_from_openapi_in_production`), `test_preview_mounted_in_staging`
  (pass); mount mutation killed.
- [x] AC4 stub authenticates only in `local`/`test`; identical 401 body + `WWW-Authenticate: Bearer`; 401 before body
  validation; header not in OpenAPI — evidence: `app/api/caller.py:11,31-36` (env check before the header is read);
  `tests/test_caller.py` › `test_stub_401_variants_identical`, `test_stub_refused_in_staging_and_production` (8 params),
  `test_unauthenticated_bad_body_is_401_not_422`, `test_stub_header_not_in_openapi`; `tests/test_startup.py` ›
  `test_import_fails_gmail_when_app_env_unset` (pass); three env-check mutations killed.
- [x] AC5 (#86) `PlainText` rejects URLs, e-mails, domains, IPs, control/format chars with `plain_text_link`; registry
  default-deny leaf allowlist; `PlainText` needs `max_length` — evidence: `app/mail/text.py:16-43`,
  `app/registry/model.py:66-92`; `tests/test_plain_text.py` (17 accept, 23 reject, nfkc/strip, no-value, schema marker),
  `tests/test_registry.py` › `test_leaf_allowlist_refuses` (14), `test_leaf_allowlist_refuses_nested_path`,
  `test_leaf_allowlist_accepts`, `test_plain_text_needs_max_length`, `test_recursive_model_refused`;
  `test_preview_plain_text_link_reason` (pass); link-rule and bare-`str` mutations killed.
- [x] Golden snapshots unchanged — `git diff --stat ... tests/golden` empty; golden tests pass.
- [x] All checks — `make check` green locally; `check` and `docker` green in CI on the same SHA.

Ming verification after merge: none (plan: nothing deployed; staging/production refuse the stub per D4).

Scope: every changed file is in the plan's file list (`work/decisions.md` was planned for C3 but D4/D5 already landed on
`main` in `5cbfc40`, so it is correctly absent from the diff). `app/main.py` is the planned two lines. No unplanned High
path. Not touched as promised: `app/core/config.py`, `app/core/errors.py`, `tests/conftest.py`, `.env.example`, `Dockerfile`.

### Issues
#### Issue 1 — 🟡 should-fix — `max_length` can be exceeded after NFKC
- **Where**: `app/mail/text.py:36-37,61-66` (`StringConstraints(strip_whitespace=True)` + `max_length` run before the
  `AfterValidator` that applies NFKC).
- **Expected**: the stored/rendered value respects the field's `max_length` ("what is checked is what renders").
- **Actual**: `PlainText = Field(max_length=10)` with input `"ﷺ" * 10` validates and stores a 180-character value
  (reproduced in the scratch copy). Recorded in impl-log as a known deviation; no security impact beyond size (subject
  and body grow up to ~18x), body-size cap only arrives with MAIL-004.
- **Fix instruction**: normalise before the length check, e.g. put
  `BeforeValidator(lambda v: unicodedata.normalize("NFKC", v) if isinstance(v, str) else v)` as the first `PlainText`
  metadata item (before `StringConstraints`), keep the check in `_check_plain_text`, and add a test
  `test_plain_text_max_length_after_nfkc` (`"ﷺ"` × 10 with `max_length=10` → `string_too_long`). Can be a follow-up
  if Ming prefers not to rework.

#### Issue 2 — 🟡 should-fix — `test_types_does_not_mutate_registry_schema` cannot fail
- **Where**: `tests/test_types_api.py:48-53`; code `app/modules/types/router.py:39`.
- **Expected**: the test fails if `copy.deepcopy` is removed.
- **Actual**: removing `copy.deepcopy` leaves all 4 types tests green — nothing in the request path mutates the returned
  dict, so the test checks nothing.
- **Fix instruction**: assert identity instead, e.g. call `list_types` directly (or patch `registry.schema`) and assert
  `resp.types[0].data_schema is not example_registry.schema(...)` and that mutating the returned nested dict leaves the
  registry schema unchanged.

### Rules (CLAUDE.md)
No violations found.
- R1: errors carry field paths and reasons only (`app/render/compose.py` unchanged; `PreviewRequest` has
  `hide_input_in_errors=True`); `PlainText` message is fixed (`app/mail/text.py:16-19,32-33`); registry messages name
  type and path only; no logging added; sentinel tests pass.
- R2: `caller_app` from `get_caller` only; foreign type 403 tested; one recipient N/A (no `to`; rejected by `extra="forbid"`).
- R4: origins passed unchanged (`preview/router.py:53`); `PlainText` closes the free-text link gap.
- R5: preview never sends (no transport used). R6: no new config key. R7: all errors via `AppError` envelopes (401, 403,
  404, 422 tested). R8: only planned files.

### Blockers from review agents
None (to be filled by the orchestrator from `security-review.md` if appsec reports 🔴).

### Nits (do not block)
- `app/mail/text.py:24` — the `www\.` alternative is redundant: dropping it changes no test outcome because the domain
  token rule already rejects `www.evil`. Keep it (cheap, explicit) or drop it; either is fine.
- `tests/test_registry.py:146-161` — plan listed `EmailStr` in the refused table; it is absent (likely because
  `email-validator` is not installed). A bare `str = Field(max_length=…)` case would also make the "walker treats any
  `str` as PlainText" mutant die on behaviour, not just on the error message.
- impl-log says "all tests in the plan table" but `test_preview_odd_type_name_is_unknown_type` and
  `test_preview_absent_from_openapi_in_production` were folded into `test_preview_unknown_type_422[../x]` and
  `test_preview_absent_in_production`. Coverage is present; only the names differ.
- AC1 "sorted by name" is not exercised at the API level (one type per app in the fixture); covered only by
  `Registry.for_app` (`app/registry/model.py:142-146`).
- `ticket.md` `PR` field still `—` although PR #14 is open (orchestrator updates it).

### Follow-ups (out of scope)
- `docs/spec-v1.md:340` ("Check the render with `POST /v1/preview` on staging") is not possible until MAIL-006 because
  of D4; adjust wording when MAIL-006 lands or now as a docs `/solo`.
- Per plan: orchestrator opens the `debt` issue for the `APP_ENV` image default (Q9), the `tests/test_template_guard.py`
  R4/R5 docstring drift (security consult Finding 4), and closes spaceM #86 with the PR link.
