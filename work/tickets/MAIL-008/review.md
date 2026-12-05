## Attempt 1 — 2026-12-05
Verdict: REWORK

Reviewed `git diff origin/main...HEAD` at `1d18f24` (C1 `e289bba` engine, C2 `7bd3785` layout, C3 `4878b98` identity, `1d18f24` impl-log).
The implementation is correct and matches the plan; the one blocker is a missing test for a safety property the plan names (mutation 7 survives).

### Checks (run by reviewer)
- `make check` — exit 0: ruff check clean, `83 files already formatted`, mypy `Success: no issues found in 34 source files`, pytest `422 passed in 2.97s`. Matches impl-log.
- `docker build .` — not run locally (no Docker daemon). CI on PR #17 at `1d18f24`: `docker` success, `check` success, `tier` success.
- Generator re-run in a throwaway copy (`git archive HEAD`, `git init`): `python3 -I -B tests/tools/gen_identity_golden.py --source /home/user/mmlabs-online/org-admin-api` → exit 0, `git status` clean (all 12 snapshots, `cases.json`, `SOURCE` byte-identical). org-admin-api at `eee8c47`, working tree clean.
- Generator not run in CI: no reference in `.github/`, `Makefile` or `pyproject.toml`; `tests/tools/` has no `test_*` file.

### Mutation check (throwaway copies, worktree untouched)
| # | Mutation | Result | Killing tests |
|---|---|---|---|
| 1 | token regex `{43}` → `{42,44}` | killed (7 failed) | `test_bad_link_422[short_token-*, long_token-*]` |
| 2 | drop `"?" in base` | killed (7) | `test_bad_link_422[query-*, empty_query-*]` |
| 3 | drop `parts.path != path` | killed (11) | `test_bad_link_422[wrong_path-*, trailing_slash-*, bare_origin-*]`, `test_wrong_path_for_type_422` |
| 4a | attach every inline part twice | killed (3) | `test_message.py::test_inline_part_attached_once_as_related`, `::test_build_twice_one_part_each`, `::test_inline_logo_attached_once` |
| 4b | drop the `cid:` condition in `inline_parts` | killed (1) | `test_assets.py::test_inline_parts_only_when_cid_referenced` |
| 5 | `{{ org_name }}` in the invitation subject | killed (5) | `test_subjects_are_constants`, `test_no_data_in_any_header`, `test_upstream_parity[invitation*]`, `test_valid_link_200[invitation]` |
| 6 | remove `_subject` from the HTML context | killed (24) | `test_assets.py::test_subject_in_html_and_text_context`, `test_upstream_parity[*]`, goldens |
| 7 | `assert_upstream_parity` rewrites the snapshot when `UPDATE_GOLDEN=1` (with a template change that breaks parity) | **survived** (422 passed) | none — see Issue 1 |
| x1 | `fullmatch` → `match` | killed (7) | `test_bad_link_422[long_token-*, extra_param-*]` |
| x2 | drop userinfo check | killed (3) | `test_bad_link_422[userinfo-*]` |
| x3 | drop `not sep` | survived — equivalent mutant (empty fragment fails `fullmatch`), no action |
| x4 | drop the entity canonicalisation | killed (2) | `test_upstream_parity[invitation*]` (proves the two entity pairs are the only HTML diff) |

### Acceptance criteria
- [x] AC1 Each type matches org-admin-api's subject, text and HTML for the same input — evidence: `tests/test_identity.py:86` `test_upstream_parity[4 cases]` pass; `tests/golden_helper.py:29,40-43` canonicalises only `&#x27;`/`&quot;` in upstream HTML; subject/text compared byte-for-byte (`newline=""`); snapshots reproduced by my generator re-run; x4 shows only those entity spellings differ. `SOURCE` names `eee8c47` + sha256s. However the guard that keeps these snapshots upstream-only is untested — Issue 1.
- [x] AC2 Link without `#token=` / non-http(s) → 422 — evidence: `test_bad_link_422` (14 shapes × 3 types, `invalid_data` / `token_link_invalid`), `test_non_http_scheme_422` (`url_scheme`), `test_foreign_origin_422` (`link_not_allowed`), `test_valid_link_200`; rule at `app/registry/identity.py:15,24-33` matches D9 exactly (fixed path per type, no query, no userinfo, fragment fullmatch `token=[A-Za-z0-9_-]{43}`, fixed error text). Mutations 1–3, x1, x2 killed.
- [x] AC3 Subjects constant; no data in any header — evidence: `app/registry/identity.py:60-91` literal subjects; `test_subjects_are_constants` (`find_undeclared_variables == set()`), `test_no_data_in_any_header` walks every part; mutation 5 killed.
- [x] AC4 Logo attached once as inline part — evidence: `app/render/message.py:36-43` `add_related` on the HTML body, `cid=<logo-text@mmlabs.online>` constant (`app/render/assets.py:25`), only when referenced (`assets.py:31`); `test_inline_logo_attached_once` (one Content-ID in the tree, inline, no filename, bytes == file), `test_logo_asset_pinned` (sha256 `8fe73f9b…7405`, equals `SOURCE`); mutations 4a/4b killed. CI docker build green (asset ships via `COPY templates`).

Other plan items checked:
- `_subject` in HTML and text context, subject rendered first (`app/render/env.py:45-53`); no `_app_url` anywhere in `app/`/`templates/`.
- Inline parts generic: `InlinePart` / `RenderedMail.inline` (`app/mail/types.py:12-30`), `LAYOUT_INLINE` keyed by layout, tested with a synthetic part (`PIC`) — MAIL-007 can add one entry.
- `app/registry/__init__.py`: exactly one import + one tuple entry. `tests/conftest.py`: exactly one `admin` line.
- No `|safe` / `Markup` in `app/` or `templates/` (grep empty); template guard passes.
- `CALECHIP_EXAMPLE_NOTICE.*` unchanged; only `SIMAP_EXAMPLE_NOTICE.html` regenerated (plan's Acceptable diff 6).
- Scope: every changed file is in the plan's file list except `tests/test_assets.py`, justified under impl-log "Out-of-plan files". No unplanned High path.

### Issues
#### Issue 1 — 🔴 blocker — missing test for a plan-named safety property (mutation 7 survives)
- **Where**: `tests/golden_helper.py:32-43` (`assert_upstream_parity`); no test references it except `tests/test_identity.py:87`.
- **Expected**: plan "Files" row for `tests/golden_helper.py` and "Golden generation tool": `assert_upstream_parity` ignores `UPDATE_GOLDEN` and fails on a missing file, so `UPDATE_GOLDEN=1 pytest` (which plan step 6 tells developers to run, and MAIL-007/009 will run again) can never overwrite org-admin-api's snapshots with mail-service output. This guard is what keeps AC1's evidence meaningful.
- **Actual**: the code is correct today, but no test pins it. Adding an `UPDATE_GOLDEN` branch that writes the snapshot (mutation 7) leaves all 422 tests green, and a real parity regression is then silently "fixed" by rewriting the upstream file.
- **Fix instruction**: in `tests/test_golden.py` (or `tests/test_identity.py`) add a test that `monkeypatch.setenv("UPDATE_GOLDEN", "1")`, points the helper at a `tmp_path` copy of one upstream snapshot set (make `assert_upstream_parity` take an optional `directory: Path = UPSTREAM_DIR` like `assert_golden`), calls it with a `RenderedMail` whose text differs, asserts `pytest.raises(AssertionError, match="upstream parity mismatch")`, and asserts the snapshot files' bytes are unchanged afterwards. Add a second case: missing snapshot under `UPDATE_GOLDEN=1` raises `AssertionError(match="missing upstream snapshot")` and creates no file. Re-run mutation 7 to confirm it is killed.

### Rules (CLAUDE.md)
No violations found. R1: fixed-text `PydanticCustomError`, no new logging, `test_token_never_leaks_on_422` covers bodies and `caplog`. R2: `test_other_app_gets_403`. R3: one registry entry + golden per type. R4: autoescape only, link origin check kept as second layer, constant subjects, `EmailMessage`. R5: no transport touched. R8: org-admin-api only read (generator re-run left it clean).

### Blockers from review agents
None (appsec-engineer output, if any, is merged by the orchestrator).

### Nits (do not block)
- `tests/test_identity.py:229-237` `test_invitation_missing_fields`: second request asserts only `422`; assert `{"field": "data.app_name", "reason": "missing"}` as the plan lists.
- `tests/test_identity.py:59` `_client(registry)` lacks a type annotation (tests are outside `mypy app`, so harmless).
- `/home/user/mmlabs-online/org-admin-api/app/modules/email/__pycache__/` exists (gitignored, timestamp 03:06Z, before implementation; not created by the `-B` generator run). Harmless, but it is a write into another repo from this session's earlier stages; Ming may delete it.

### Follow-ups (out of scope)
- Dotted app names 422 under `PlainText` (debt 1, P6c), as planned.
- Preview echoes identity tokens (debt 4, MAIL-006), as planned.

### Ming verification after merge
None for this ticket (plan). Logo look in a real mail client is checked at P6c on staging.
