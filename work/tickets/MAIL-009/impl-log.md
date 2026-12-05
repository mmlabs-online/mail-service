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
- Debt #91 (unix-timestamp gap, Q4 option B) and decision #90 (PlainText rejections) already filed.
- Goldens `*.html` embed the current mmlabs layout; whichever of MAIL-008/MAIL-009 merges second must regenerate them (`UPDATE_GOLDEN=1`).
- Deployment must set `MAIL_APP_ORIGINS={"simap":["https://simap.mmlabs.online"]}`, else every link is rejected.

### Scope self-check
- Could the diff be smaller? No.
- Diff size: about +330 lines, 0 removed (tests and goldens the bulk).
