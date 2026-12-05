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

## Attempt 2 — 2026-12-04
Verdict: PASS

Reviewed `git diff origin/main...HEAD` at `9308cde`, focus on the rework commit `087f96a` (appsec 🟡 findings 1–4, the
💭 items appsec raised, and attempt-1 Issues 1–2). `0e6d7da` and `9308cde` touch only ticket bookkeeping.

### Checks (run by reviewer)
- `make check` (worktree, `9308cde`) — exit 0: `ruff check` All checks passed; `ruff format --check` 78 files already
  formatted; `mypy app` Success: no issues found in 32 source files; `pytest -q` **328 passed**. Matches impl-log Attempt 2.
- `docker build .` — not runnable here (no Docker daemon). CI check-runs on head SHA
  `9308cdea14f1b660a802d23feebc3477533abc6d` (equals local HEAD): `docker` success, `check` success, `tier` success.

Mutation checks (throwaway copy from `git archive HEAD` in the scratchpad, never in the worktree; baseline 328 passed):
| # | Mutation | Result |
|---|---|---|
| 1a | Default_Ignorable range check removed (`or _is_ignorable(ch)` dropped) | **survives** (328 passed), see Issue 1 |
| 1b | Probe keeps Mn/Me (`_PROBE_DROPPED = frozenset()`) | killed — `test_plain_text_rejects[evil.c̶om]` |
| 2 | `model_config` check removed | killed — `test_model_config_checked_top_level[_AllowExtra]`; `-k model_config` 4 failed (top-level + nested) |
| 2b | only `extra` checked (`hide_input_in_errors` dropped) | killed — `test_model_config_checked_top_level[_ShowInput]` |
| 2c | plain/wrap `field_validator` check removed | killed — `test_decorator_validators_refused[plain]` |
| 3 | `body: PreviewRequest` parameter restored (parse before auth) | killed — `test_unauthenticated_malformed_json_is_401[test]` |
| 3b | `body` prefix dropped from re-raised `loc` | **survives**, see Issue 2 |
| 3c | `exc.errors()` with input/ctx/url | survives — expected: the existing handler strips `input`/`ctx` (defence in depth); the sentinel test passes |
| 3d | `openapi_extra` request body removed | killed — `test_preview_request_body_in_openapi` |
| 4 | NFKC moved back after the length check | killed — `test_plain_text_max_length_after_nfkc` |
| 5a | `copy.deepcopy` removed in `/v1/types` | killed — `test_types_does_not_mutate_registry_schema` |
| 5b | `copy.copy` (shallow) instead | killed — same test |
| 6a | `max_length` 1..2000 bound removed | killed — `test_plain_text_max_length_bounds[0]` |
| 6b | metadata Before/Plain/Wrap check removed | killed — `test_field_metadata_validators_refused[before]` |
| 6c | new schemes dropped from `_SCHEMES` | killed — `test_plain_text_rejects[skype:someone]` |

Hostile-input probes (same copy): `evil͏.com`, `evil️.com`, `evil᠋.com`, `evil.c️om`, `evil.c̶om`
all `plain_text_link`; decomposed `Nguyễn Văn À` accepted and stored precomposed; `"  hello  "` →
`hello`; `Note: hello`, `9:00` accepted; `"ﷺ" * 5` with `max_length=5` rejected in all four field forms (required/optional,
`= Field(...)` / `Annotated[..., Field(...)]`). HTTP (`test` env, authenticated): `{not json`, empty body, `\xff\xfe` →
422 `json_invalid` with `loc ["body"]`; extra key → `loc ["body","evil"]`, no value echoed. `staging`, no header, 5 MB
junk body → 401.

### Acceptance criteria (attempt-2 items; AC1–AC5 evidence from Attempt 1 still holds, all those tests still pass)
- [x] Item 1 — Default_Ignorable code points rejected after NFKC, probe without Mn/Me — `app/mail/text.py:23-35,66-72`;
  `tests/test_plain_text.py` REJECTED rows for the five appsec strings, ACCEPTED row for decomposed Vietnamese (`:20`);
  mutation 1b killed. The explicit range check is not pinned by a test (Issue 1).
- [x] Item 2 — walker refuses any visited model without `extra="forbid"` and `hide_input_in_errors=True` —
  `app/registry/model.py:79-84`; `test_model_config_checked_top_level`, `test_model_config_checked_nested`
  (`tests/test_registry.py:234,240`); mutations 2, 2b killed.
- [x] Item 3 — preview authenticates before reading/parsing; no body param; `model_validate_json`; `ValidationError` →
  `RequestValidationError` with `body` loc; no input echoed; OpenAPI request body kept — `app/modules/preview/router.py:34-40,46-65`;
  `test_unauthenticated_malformed_json_is_401[test|staging]` (`tests/test_caller.py:64`),
  `test_preview_malformed_json_authenticated_is_422_no_input` (`tests/test_preview_api.py:151`),
  `test_preview_request_body_in_openapi` (`:168`); mutations 3, 3d killed; `body` loc verified by probe only (Issue 2).
- [x] Item 4 — NFKC before length — `app/mail/text.py:58-63,93` (`BeforeValidator` first); `test_plain_text_max_length_after_nfkc`
  (`tests/test_plain_text.py:111`) asserts `string_too_long`; mutation 4 killed; impl-log deviation note corrected.
- [x] Item 5 — deepcopy test can fail — `tests/test_types_api.py:56-62` calls the handler, asserts non-identity and mutates
  the nested returned schema; mutations 5a and 5b killed (attempt-1 Issue 2 closed).
- [x] Item 6 — `max_length` 1..2000 (`app/registry/model.py:71,105-112`; bounds 0/2001/1e9 refused, 1/2000 accepted);
  Before/Plain/Wrap metadata validators refused except PlainText's own (`:97-102`, identity via `is_own_validator`);
  plain/wrap `field_validator` refused (`:85-89`); schemes extended (`app/mail/text.py:36-38`). Mutations 6a–6c, 2c killed.
  `EmailStr` row replaced by a bare-`str` row with an explanatory comment (attempt-1 nit addressed).
- [x] Item 7 — `docs/spec-v1.md:340` says preview on staging waits for MAIL-006 (D4), consistent with `work/decisions.md` D4.
- [x] All checks — `make check` green locally; `check` + `docker` green in CI on the same SHA.

Ming verification after merge: none (unchanged from Attempt 1).

Scope: `087f96a` touches only files already in the plan or in the review items (`app/mail/text.py`,
`app/modules/preview/router.py`, `app/registry/model.py`, `docs/spec-v1.md`, five test files, impl-log). No new High path;
`app/core/errors.py`, `app/core/config.py`, `work/backlog.md` untouched.

### Issues
#### Issue 1 — 🟡 should-fix — explicit Default_Ignorable check is not pinned by a test
- **Where**: `app/mail/text.py:67` (`or _is_ignorable(ch)`); tests `tests/test_plain_text.py` REJECTED list.
- **Expected**: removing the range check makes a test fail.
- **Actual**: mutation 1a leaves 328 passed. Every new REJECTED row is a domain, which the Mn/Me-free probe already
  catches; nothing exercises an ignorable that is not inside a domain or that is not Mn (`U+3164`, `U+115F`, `U+FFA0` are Lo).
- **Fix instruction**: add REJECTED rows that only the range check catches, e.g. `"aㅤb"` (Hangul filler, Lo),
  `"x️"` (VS16 outside a domain), `"a\U000e0100b"`. Fine as a follow-up in MAIL-007 if Ming prefers no third attempt.

#### Issue 2 — 🟡 should-fix — `body` prefix on re-raised errors is not asserted
- **Where**: `app/modules/preview/router.py:61`; `tests/test_preview_api.py:151-165`.
- **Expected**: the test pins the envelope shape FastAPI used before (loc starts with `"body"`), since MAIL-004 will copy it.
- **Actual**: mutation 3b (loc without `"body"`) leaves all tests green; correct today only by probe.
- **Fix instruction**: in `test_preview_malformed_json_authenticated_is_422_no_input` assert
  `r.json()["error"]["details"][0]["loc"] == ["body"]`, and add one well-formed-but-wrong-shape authenticated case asserting
  e.g. `["body", "evil"]` for an extra key. Fine as a follow-up.

### Rules (CLAUDE.md)
No violations found. R1: no value echoed (sentinel test; `include_input=False`; handler strips input/ctx; registry
messages name model path only). R2: `caller_app` still only from `get_caller`. R5: preview never sends. R7: 401/422 via the
existing envelopes. R8: only planned/review-item files.

### Blockers from review agents
None. `security-review.md` Attempt 1 had no 🔴; its four 🟡 and the relevant 💭 are implemented (items 1–6 above).

### Nits (do not block)
- `app/mail/text.py:67` — VS16 is now refused anywhere, so `"Chúc mừng ❤️"` or `"☎️ 9:00"` get `plain_text_link`
  ("links … not allowed"), a confusing message for an emoji. Safe default; if real names/notes need it, a reversible
  decision issue could choose to strip VS15/VS16 instead of rejecting.
- `app/mail/text.py:21-35` — unassigned (Cn) Default_Ignorable points (`U+2065`, `U+FFF0–FFF8`, `U+E0000`, `U+E0080–E00FF`,
  `U+E01F0–E0FFF`) pass. Not exploitable today (Python IDNA gives punycode, UTS 46 disallows them), but adding `Cn` to
  `_FORBIDDEN_CATEGORIES` is a one-word hardening.
- `app/modules/preview/router.py:56` — the body is parsed whatever the `Content-Type` (a `text/plain` JSON body is now
  accepted). Harmless while auth is a header (forces CORS preflight); worth a content-type check when MAIL-004 copies this.
- Optional `PlainText | None = Field(max_length=…)` and the `Annotated[PlainText, Field(...)]` form give reason `too_long`,
  required `= Field(...)` gives `string_too_long`. Pre-existing (same at `34a5c50`); clients see two reasons for one rule.
- `app/registry/model.py:85-89` — `model_validator` (before/wrap/after) and `model_post_init` are not inspected; same
  "deliberate code change" class as appsec 💭 1, leave to the R3 per-type review checklist.

### Follow-ups (out of scope)
- Issues 1 and 2 if not fixed in this PR: one `debt` issue (`project:mail-service`) or fold into MAIL-007.
- MAIL-004/006: body-size cap and content-type check when `/v1/messages` copies the auth-before-parse pattern (appsec
  follow-up still open).
- Orchestrator per plan: debt issues for the `APP_ENV` image default and the `test_template_guard.py` docstring drift;
  close spaceM #86 now that appsec Finding 1 is fixed.

## Attempt 3 — 2026-12-04
Verdict: PASS

### Checks (run by reviewer)
- all — `make check` exit 0: ruff lint + format clean, mypy --strict clean, `336 passed` (matches impl-log Attempt 3).
- build — `docker build .` not runnable locally (no Docker daemon); CI on `862cffa`: `check` success, `docker` success,
  `tier` success.

### Acceptance criteria
- [x] Attempt-2 Issue 1 (range check pinned) — `tests/test_plain_text.py` REJECTED rows `aㅤb`, `aᅟb`,
  `a\U000e0100b`, `a️b`, `a᠋b`. Verified with `unicodedata` (Python 3.12.13, UCD 15.0.0): categories Lo, Lo, Mn,
  Mn, Mn, all inside `_IGNORABLE_RANGES`, none Cn, none in a domain, so neither Cn nor the Mn/Me probe can catch them.
  (`U+3164` is NFKC-mapped to `U+1160`, which is still in range `0x115F–0x1160`.) Mutation R (drop `or _is_ignorable(ch)`):
  5 failed — killed.
- [x] Attempt-2 Issue 2 (`body` loc pinned) — `tests/test_preview_api.py:165` asserts `loc == ["body"]` for malformed JSON;
  new `test_preview_wrong_shape_loc_starts_with_body` (`:169-176`). Mutation B (`loc` without `"body"`,
  `app/modules/preview/router.py:61`): 2 failed — killed.
- [x] Attempt-2 Cn nit — `app/mail/text.py:20` adds `Cn`. Rows `a\U000e0080b`, `a⁥b` are Cn in the installed UCD and
  outside `_IGNORABLE_RANGES` (`U+2065` carries the Default_Ignorable property but is not in the explicit list), so they
  isolate Cn. Mutation C (drop `"Cn"`): 2 failed — killed.
- [x] No regression on legitimate text — Vietnamese NFC and NFD, CJK/kana/Hangul, plain emoji (`😀👍🎉🚀✅🇻🇳`) accepted.
- [x] All checks — see above.

Mutations were run in a fresh `git archive HEAD` copy outside the worktree; the worktree was not mutated.

Ming verification after merge: none (unchanged).

Scope: `af21997..862cffa` touches only `app/mail/text.py` (one word), `tests/test_plain_text.py`,
`tests/test_preview_api.py`, impl-log and ticket state. `work/backlog.md` untouched across the PR.

### Issues
None.

### Rules (CLAUDE.md)
No violations found.

### Blockers from review agents
None.

### Nits (do not block)
- `app/mail/text.py:21-22` — comment says the rest of Default_Ignorable "is already Cf"; unassigned DI points are Cn
  (now covered by `Cn`). Reword when the file is next touched.
- Cn depends on the interpreter's UCD: Python 3.12 ships Unicode 15.0, so characters added in 15.1+ (e.g. Emoji 16
  `U+1FAE9`, `U+1FAC6`, CJK Ext I `U+2EBF0`, Unicode 17 `U+20C1`) are rejected as `plain_text_link` today and become
  accepted after a Python upgrade. Fail-closed, so safe; behaviour silently shifts on a Python bump.
- Pre-existing (Cf/VS rule, not this rework): ZWJ emoji sequences (`👨‍👩‍👧`) and VS16 emoji (`❤️`) are rejected with a
  "links … not allowed" message.

### Follow-ups (out of scope)
- One `debt` issue (`project:mail-service`): decide strip-vs-reject for VS15/VS16 and ZWJ in emoji, and a clearer error
  message for control/format characters.
- Note in the debt/upgrade checklist that a Python bump changes the Cn set accepted by `PlainText`.
- Carried from Attempt 2: content-type check and body-size cap when MAIL-004/006 copy the auth-before-parse pattern;
  orchestrator debt issues (`APP_ENV` image default, `test_template_guard.py` docstring); close spaceM #86.
