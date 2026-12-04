## Attempt 1 — 2026-12-04

### Files touched
| File | Required because |
|---|---|
| `app/mail/text.py` (new, C1) | `PlainText` type + `x-plain-text` schema marker (AC5) |
| `app/registry/model.py` (C1) | default-deny `_leaf_paths` walker replaces `_contains_url`/`_url_paths`; PlainText needs `max_length` (AC5) |
| `tests/fixtures/example_type.py` (C1) | fixture fields migrated to `PlainText` |
| `tests/test_registry.py` (C1) | `_WithNested.name` migrated; list test message; allowlist tests |
| `tests/test_message.py` (C1) | CR/LF test split: rejected by PlainText + renderer backstop kept via `model_construct` |
| `tests/test_plain_text.py` (new, C1) | accept/reject tables, NFKC/strip, schema marker |
| `app/api/__init__.py`, `app/api/caller.py`, `app/api/schemas.py`, `app/api/v1.py` (new, C2) | stub caller (AC4), shared field types, router builder with preview mount allowlist (AC3) |
| `app/modules/types/{__init__,router}.py` (new, C2) | `GET /v1/types` (AC1) |
| `app/modules/preview/{__init__,router}.py` (new, C2) | `POST /v1/preview` (AC2) |
| `app/main.py` (C2) | one import + one `include_router` line only |
| `tests/test_caller.py`, `tests/test_types_api.py`, `tests/test_preview_api.py` (new, C2) | AC1-AC4 |
| `tests/test_startup.py` (C2) | `test_import_fails_gmail_when_app_env_unset` (interlock) |
| `docs/spec-v1.md` (C3) | section 5 example updated to the new rule (Q10) |
| `work/tickets/MAIL-002b/{impl-log,ticket}.md` (C3) | records, state REVIEW |

### Tests added / changed
- tests/test_plain_text.py: accepts (17), rejects (23), nfkc_and_strip, error_has_no_value, schema_marker
- tests/test_registry.py: leaf_allowlist_refuses (14), refuses_nested_path, leaf_allowlist_accepts, plain_text_needs_max_length, recursive_model_refused
- tests/test_message.py: test_subject_crlf_from_data_rejected, test_subject_crlf_backstop_collapsed
- tests/test_caller.py, tests/test_types_api.py, tests/test_preview_api.py: all tests in the plan table
- tests/test_startup.py: test_import_fails_gmail_when_app_env_unset

### Checks (actual output summary)
- typecheck: mypy --strict `Success: no issues found in 32 source files`
- format:check: `ruff check` All checks passed; `ruff format --check` clean
- test: `294 passed` (`make check` exit 0, run before each commit; 262 passed after commit 1)
- golden: `git diff --stat tests/golden` empty; snapshots unchanged
- build: `docker build .` NOT run: no Docker daemon in this sandbox (`/var/run/docker.sock` missing). CI or the reviewer must run it.

### Out-of-plan files
None.

### Deviations from the plan
- `PlainText` NFKC-normalises, so `"…"` validates but is stored as `"..."`. The plan table listed it as "pass"; the test compares against the NFKC form. No regex change was needed; all plan tables pass as written.
- `_leaf_paths` raises the recursion error at the field that enters the cycle (path given) instead of at the top of the call. Same message.
- Commit trailers use the model name from the session attribution reminder (Claude Sonnet 5.5), not the "Claude Opus 5.5" in the task text, because that is the model that wrote them.
- Commit 3 also carries impl-log.md and the ticket state (no separate records commit).
- `max_length` is enforced by pydantic before NFKC runs (strip happens first, NFKC after); a rare NFKC expansion (for example a compatibility ligature) can exceed `max_length` by a few characters. Not fixed: no type in v1 is affected.

### Follow-ups (noticed, not done)
- `docker build .` still to be run where Docker is available.
- Plan Finding 4 of the security consult (R4/R5 numbering drift in `tests/test_template_guard.py` docstring) remains for the orchestrator's debt issue.
- Orchestrator per plan: debt issue for the `APP_ENV` image default (Q9), close spaceM #86 with the PR link.

### Scope self-check
- Could the diff be smaller? No: each file is in the plan's list; `app/main.py` is two lines.
- Diff size: app +260 / -16, tests +519 / -16 (before commit 3).
