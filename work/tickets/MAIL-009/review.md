## Attempt 1 — 2026-12-05
Verdict: PASS

Reviewed `git diff origin/main...HEAD` at `db1fc6f` (PR #16, draft).

### Checks (run by reviewer)
- all: `make check` — exit 0. ruff lint clean, `ruff format --check` "80 files already formatted", `mypy app` "Success: no issues found in 33 source files", pytest "370 passed, 1 xfailed in 2.20s". Matches impl-log.
- build: `docker build .` — not run locally (no Docker daemon). CI on PR #16 at `db1fc6f`: `check` success, `docker` success, `tier` success.

### Acceptance criteria
- [x] AC1 Valid data renders subject `A device was assigned to you: <device name>` plus HTML and text — evidence: `test_subject_full`, `test_golden_full` pass; `tests/golden/SIMAP_DEVICE_ASSIGN.full.subject.txt` = `A device was assigned to you: MBP-14 #23`; `.full.html`/`.full.txt` non-empty and read line by line.
- [x] AC2 Optional fields absent → rows omitted, no empty labels — evidence: `.minimal.html`/`.minimal.txt` have no `Inventory number`, `Type`, `View your devices` and no blank line inside the detail block; `test_optional_rows_omitted` (keys absent, and explicit `null` for `code`/`type`/`link`) passes; `{% if %}` guards at `templates/simap/device_assign.html.j2:4,5,8` and `.txt.j2:6,7,10`.
- [x] AC3 `assigned_at` renders in the given timezone; missing timezone → 422 — evidence: `test_assigned_at_keeps_offset` (`+07:00` → `(UTC+07:00)`, `-05:00` → `(UTC-05:00)`, `Z` → `(UTC+00:00)`, no conversion; goldens show `2026-12-04 09:00 (UTC+07:00)` and `2026-12-04 02:00 (UTC+00:00)`); `test_assigned_at_naive_422` (naive datetime and date-only → `InvalidDataError` details `[{"field": "data.assigned_at", "reason": "timezone_aware"}]`).
- [x] AC4 Golden test covers full and minimal data — evidence: `test_golden_full`, `test_golden_minimal`; 6 golden files present.
- [x] AC5 (R3/D5) Registered under the default-deny walker and in `ALL_TYPES` — evidence: `test_in_real_registry` passes; `app/registry/__init__.py:5` (one import) and `:9` (one tuple entry), no other edits.
- [x] AC6 (R2/M13) Only simap may send it — evidence: `test_foreign_app_403`.
- [x] AC7 (D3/R4) `link` only to simap origins, escaped — evidence: `test_link_off_origin_422` (details `data.link` / `origin_not_allowed`), `test_link_absent_no_origins_ok` (fail closed with `origins={}`), `test_html_escapes_data`; no `|safe` in `templates/simap/`.

Ming verification after merge: none (plan).

Ming's batch answers (2026-12-05-1 Q9–Q16, all defaults) are honoured: wire name `code` with label "Inventory number" (Q10), limits 120/60/60/100/100 at `app/registry/simap.py:11-20` (Q11), unix-timestamp gap as a strict xfail linked to spaceM#91 (Q12), time shown as given with its offset (Q13), no `note`/`expiry_date` (Q14), origin check only (Q15), PlainText rejections accepted and noted for simap in spaceM#90 (Q16). Decision issue spaceM#90 exists (Q9).

### Mutation check (throwaway `git archive HEAD` copy; worktree not touched)
| # | Mutation | Result |
|---|---|---|
| M1 | HTML `{% if device.code %}` guard removed | killed: `test_golden_minimal`, `test_optional_rows_omitted` ×2 |
| M2 | text `{% if device.type %}` guard removed | killed: same 3 |
| M3 | text `{% if link %}` guard removed | killed: same 3 |
| M4 | HTML `{% if link %}` guard removed | killed: same 3 |
| M5 | `AwareDatetime` → naive `datetime` | killed: `RegistryError` at import (D5 walker), test module errors |
| M6a/b/c | `device.code` max 60→61, `device.name` 120→119, `assigned_by` 100→200 | killed: matching `test_max_lengths[...]` each |
| M7a | `link_fields=("link",)` removed | killed: `RegistryError` "URL field link is not listed in link_fields" |
| M7b | origin check disabled in `compose.py` (`if bad:` → `if False:`) | killed: `test_link_off_origin_422`, `test_link_absent_no_origins_ok` |
| M8a/b | subject uses `device.code` / different wording | killed: goldens ×2, `test_subject_full`, `test_html_escapes_data` |
| M9 | text template converts with `astimezone()` | killed: `test_golden_full`, `test_assigned_at_keeps_offset` ×2 |
| M10 | type dropped from `ALL_TYPES` | killed: `test_in_real_registry` |
| M11 | priority NORMAL → HIGH | killed: `test_in_real_registry` |
| M12 | `|safe` on device name in HTML | killed: `test_html_escapes_data` |
| M13 | `app="calechip"` | killed: `RegistryError` prefix mismatch |

Baseline in the copy: 34 passed, 1 xfailed.

### Scope
Changed files = plan's file list plus workflow files (`ticket.md`, `plan.md`, `impl-log.md`, consult). No edits to `templates/_layouts/**`, `app/render/**`, `app/registry/model.py`, `app/mail/text.py` or `tests/conftest.py`. High paths changed (`app/registry/simap.py`, `app/registry/__init__.py`) are both named in the plan.

### Issues
None.

### Rules (CLAUDE.md)
No violations found. R1 no logging added; R2 prefix/app enforced (M13); R3 one registry entry + goldens; R4 autoescape, link guarded and origin-checked, subject from code, PlainText blocks CR/LF (`test_plain_text_rejections`); R8 no other-repo changes.

### Blockers from review agents
None.

### Nits (do not block)
- `templates/simap/device_assign.html.j2:9` and `.txt.j2:12`: the newline after the final `{% endif %}` (with `keep_trailing_newline=True`) leaves two blank lines before the layout footer in both HTML goldens and a trailing empty line at the end of both `.txt` goldens (`SIMAP_EXAMPLE_NOTICE` has one / none). Harmless in HTML and plain text; could be tidied when the goldens are regenerated after MAIL-008 merges.
- `plan.md` AC7 row says details `{"field":"link",...}`; the real (and tested) value is `data.link`.
- `test_plain_text_rejections` asserts `reason.startswith("plain_text")`, looser than the plan's `plain_text_link` (the CR/LF case has a different reason). Acceptable.
- `impl-log.md` labels spaceM#90 as "PlainText rejections"; it is the Q9 decision issue (it does carry the Q16 note for simap).
- `ticket.md` PR field still `—` although PR #16 exists.

### Follow-ups (out of scope)
- Whichever of MAIL-008/MAIL-009 merges second regenerates `SIMAP_DEVICE_ASSIGN.*.html` (`UPDATE_GOLDEN=1`).
- Deployment must set `MAIL_APP_ORIGINS={"simap":["https://simap.mmlabs.online"]}` (D3) or every `link` is rejected.
- spaceM#91 (strict aware datetime, Q12 option B) and spaceM#90 (does simap email at all) stay open.

## Attempt 2 — 2026-12-05
Verdict: PASS

Reviewed `git diff 42d2ce7..HEAD` (rework 1) and a sanity pass over `git diff origin/main...HEAD` at `f54dca8` (PR #16, draft; `origin/main` has not moved since the branch merge).

### Checks (run by reviewer)
- all: `make check` — exit 0. `ruff check` "All checks passed!", `ruff format --check` "80 files already formatted", `mypy app` "Success: no issues found in 33 source files", pytest "383 passed, 1 xfailed". Matches impl-log Attempt 2.
- build: `docker build .` — not run locally (no Docker daemon). CI on PR #16 at `f54dca8`: `check` success, `docker` success, `tier` success; PR mergeable_state `clean`.

### Acceptance criteria
AC1–AC7 as in Attempt 1; all still green (goldens regenerated only to drop the stray blank line, checked line by line in the diff). Appsec findings:
- [x] Appsec 🔴 1 (RFC 2047 encoded-word into Subject) — fixed at `app/mail/text.py:41` (`r"|=\?"` in `_LINKISH`, reason stays `plain_text_link`). Evidence: `tests/test_plain_text.py` reject rows (`=?utf-8?q?evil=2Eexample?=`, `=?utf-8?b?AA==?=`, `Laptop =?utf-8?q?x?= 1`) and accept row `a = b?`; `test_plain_text_rejections[=?utf-8?q?evil=2Eexample?=-*]` and `test_encoded_word_never_reaches_subject_header` in `tests/test_simap_device_assign.py`.
- [x] Appsec 🟡 2 (empty / whitespace required fields) — fixed at `app/registry/simap.py:12` (`NonEmptyText = Annotated[PlainText, StringConstraints(min_length=1)]`) on `device.name`, `member_name`, `assigned_by` (`:16,22,24`). Evidence: `test_required_text_not_empty_422` (`""`, `"   "` × 3 fields).

Independent probe (throwaway `git archive HEAD` copy, `compose` + `build_email`, `origins={}`):

| Input in `device.name` | Result |
|---|---|
| `=?UTF-8?Q?evil=2Eexample?=` (uppercase) | 422 `plain_text_link` |
| `=?UTF-8?B?ZXZpbC5leGFtcGxl?=` | 422 `plain_text_link` |
| `=?utf-8*en?q?evil=2Eexample?=` (RFC 2231 language tag) | 422 `plain_text_link` |
| `  =?utf-8?q?…?=  ` (padding) / `Laptop\t=?utf-8?q?x?=` (tab) | 422 `plain_text_link` |
| `=?utf-8?q?evil?= =?utf-8?q?=2Eexample?=` (split over two words) | 422 `plain_text_link` |
| `＝？utf-8?q?…?=` (fullwidth, NFKC → `=?`) / `=？…` / `﹦﹖…` (small forms) | 422 `plain_text_link` |
| `=́?utf-8?q?…?=` (combining mark between) | 422 `plain_text_link` (probe drops Mn) |
| `=?iso-8859-1?q?caf=E9?=`, RLO b64, NUL b64 | 422 `plain_text_link` |
| `a = b?`, `1+1=2?`, `Is it ?= x`, `x = ? y`, `MBP-14 #23` | accepted; raw header `Subject: A device was assigned to you: <value>` verbatim |
| `Máy tính Dell #5` | accepted; library-encoded `=?utf-8?q?M=C3=A1y_t=C3=ADnh?= Dell #5` (expected, not caller-controlled) |

No accepted input produced a caller-chosen encoded-word, NUL or decoded domain in the raw Subject. Required-field probe: `""`, `"   "`, `"\t"`, NBSP, U+3000 → 422 `too_short` on all three fields; U+200B, U+3164 → 422 `plain_text_link`; `" a "` accepted (stripped).

### Mutation check (throwaway copy; worktree not touched; baseline 383 passed, 1 xfailed)
| # | Mutation | Result |
|---|---|---|
| M1 | remove `r"|=\?"` from `_LINKISH` | killed: 6 (3 `test_plain_text_rejects[=?…]`, 2 `test_plain_text_rejections[=?…]`, `test_encoded_word_never_reaches_subject_header`) |
| M2 | `StringConstraints(min_length=1)` → `StringConstraints()` | killed: 6 (`test_required_text_not_empty_422` all) |
| M3 | `assigned_by` back to plain `PlainText` | killed: 2 (`test_required_text_not_empty_422[*-assigned_by]`) |
| M4 | min length via `Field(min_length=1)` (pre-strip) instead | killed: 5 (incl. `[   -device.name]`, proving the post-strip order matters) |

### Scope
Rework files are those listed in impl-log Attempt 2. `app/mail/text.py` is a High path outside the plan, justified under `Out-of-plan files` (service-wide encoded-word rule; appsec explicitly allowed this route). The appsec-suggested `tests/test_message.py` case and renderer defence in depth were skipped to avoid colliding with MAIL-008; the `build_email` guard lives in `tests/test_simap_device_assign.py` instead. Acceptable.

### Issues
None.

### Rules (CLAUDE.md)
No violations found. R1: error text fixed, value never echoed; R4: subject still from code, encoded-word path closed in PlainText.

### Blockers from review agents
Appsec 🔴 1 — resolved (see above). Appsec 🟡 2 — resolved.

### Attempt-1 nits
- Trailing blank lines in templates/goldens — fixed (`{% endif -%}`).
- `test_plain_text_rejections` now asserts `reason == "plain_text_link"` exactly (CR/LF case also gives it).
- impl-log spaceM#90 wording — fixed.
- `ticket.md` PR field — now the PR #16 URL.
- plan AC7 `field: link` vs `data.link` — noted in impl-log, plan unchanged (fine).

### Nits (do not block)
- `test_required_text_not_empty_422` checks only the field path, not `reason == "too_short"`; a future change that rejects blanks for the wrong reason would still pass.

### Follow-ups (out of scope)
- Appsec 💭 3 is filed as spaceM#94 (`debt`).
- Still open: regenerate `SIMAP_DEVICE_ASSIGN.*.html` goldens after whichever of MAIL-008/MAIL-009 merges second; deployment must set `MAIL_APP_ORIGINS["simap"]`; spaceM#90, #91.
- High-tier PR: Ming reviews and merges.
