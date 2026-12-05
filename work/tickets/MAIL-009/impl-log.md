## Attempt 1 — 2026-12-05

### Files touched
| File | Required because |
|---|---|
| `app/registry/simap.py` (new) | `Device`, `DeviceAssignData`, `SIMAP_DEVICE_ASSIGN`, `TYPES` (spec §5, M9/M13) |
| `app/registry/__init__.py` | one import + `ALL_TYPES = (*_simap.TYPES,)` |
| `templates/simap/device_assign.html.j2`, `.txt.j2` (new) | content templates, autoescape, no `\|safe` |
| `tests/test_simap_device_assign.py` (new) | plan's tests, ACs 1-7 |
| `tests/golden/SIMAP_DEVICE_ASSIGN.{full,minimal}.{subject.txt,html,txt}` (new) | AC 4 |
| `work/tickets/MAIL-009/ticket.md`, `impl-log.md` | state REVIEW, handoff, this log |

### Tests added / changed
- `tests/test_simap_device_assign.py`: 35 test cases (34 pass, 1 strict xfail `test_assigned_at_numeric_timestamp_known_gap`, reason links debt issue #91). Covers registry wiring, goldens full/minimal, subject, optional rows, offset display, naive 422, required/extra/max-length, PlainText rejections, foreign app, link origin, escaping, schema marks.

### Checks (actual output summary)
- typecheck: `mypy app` Success: no issues found in 33 source files
- format:check: 80 files already formatted; ruff lint clean
- test: 370 passed, 1 xfailed (`make check` exit 0)
- build: `docker build .` NOT run (no Docker daemon in this environment)

### Out-of-plan files
None (ticket.md/impl-log.md are workflow files).

### Follow-ups (noticed, not done)
- Debt #91 (unix-timestamp gap, Q4 option B) and decision #90 (the Q9 decision issue: does simap email at all; it also carries the Q16 PlainText note) already filed.
- Goldens `*.html` embed the current mmlabs layout; whichever of MAIL-008/MAIL-009 merges second must regenerate them (`UPDATE_GOLDEN=1`).
- Deployment must set `MAIL_APP_ORIGINS={"simap":["https://simap.mmlabs.online"]}`, else every link is rejected.

### Scope self-check
- Could the diff be smaller? No.
- Diff size: about +330 lines, 0 removed (tests and goldens the bulk).

## Attempt 2 — 2026-12-05 (rework 1)

Fixes appsec REWORK (security-review.md) and reviewer nits (review.md).

### Files touched
| File | Required because |
|---|---|
| `app/mail/text.py` | appsec 🔴 1: `_LINKISH` gains `=\?`, so PlainText rejects the RFC 2047 encoded-word introducer (reason stays `plain_text_link`) |
| `app/registry/simap.py` | appsec 🟡 2: `NonEmptyText = Annotated[PlainText, StringConstraints(min_length=1)]` for `device.name`, `member_name`, `assigned_by` (min_length runs after PlainText strips, so `""` and `"   "` fail; registry walker accepts it) |
| `templates/simap/device_assign.{html,txt}.j2` | nit: trailing `{% endif -%}` removes the stray blank line before the footer / at the end of the text |
| `tests/golden/SIMAP_DEVICE_ASSIGN.{full,minimal}.{html,txt}` | regenerated with `UPDATE_GOLDEN=1`, read by eye: only the stray blank line is gone |
| `tests/test_plain_text.py` | reject rows `=?utf-8?q?evil=2Eexample?=`, `=?utf-8?b?AA==?=`, `Laptop =?utf-8?q?x?= 1`; accept row `a = b?` |
| `tests/test_simap_device_assign.py` | encoded-word 422 on `data.device.name`; `test_plain_text_rejections` asserts `plain_text_link` exactly; `test_required_text_not_empty_422` (`""`, `"   "` x 3 fields); `test_encoded_word_never_reaches_subject_header` (build_email regression guard) |
| `work/tickets/MAIL-009/ticket.md`, `impl-log.md` | state REVIEW, this log; spaceM#90 corrected in Attempt 1 text (it is the Q9 decision issue) |

### Out-of-plan files
- `app/mail/text.py` (High path): the encoded-word rule protects every type whose subject carries caller data (MAIL-007 later), not only simap. No renderer defence-in-depth added (MAIL-008 edits `app/render/**`); `tests/test_message.py` untouched (MAIL-008).

### Notes
- Plan AC7 row says details `field: link`; the real, tested value is `data.link` (noted only, plan not edited).

### Mutation check (throwaway copy `/tmp/claude-0/s/800010598047/scratchpad/m9r1`)
- Remove `=\?` rule: killed, 6 failures (3 in test_plain_text rejects, 2 `test_plain_text_rejections`, `test_encoded_word_never_reaches_subject_header`).
- Remove `min_length=1`: killed, 6 failures (`test_required_text_not_empty_422` all cases).

### Checks
- `make check` exit 0: ruff clean, mypy ok, 383 passed, 1 xfailed. `docker build` not run (no daemon).

### Follow-ups
- Appsec 💭 3 (extra-key names echoed in 422 `details`, service-wide): to be filed as a `debt` issue by the caller; not in this ticket.

### Scope self-check
- Only files above. No `|safe`/Markup.
