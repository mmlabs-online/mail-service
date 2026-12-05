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
- (Corrected in Attempt 2.) `max_length` was enforced before NFKC, so expansion could exceed it by up to about 18x (`"ﷺ"` becomes 18 characters), not "a few characters". Fixed in Attempt 2.

### Follow-ups (noticed, not done)
- `docker build .` still to be run where Docker is available.
- Plan Finding 4 of the security consult (R4/R5 numbering drift in `tests/test_template_guard.py` docstring) remains for the orchestrator's debt issue.
- Orchestrator per plan: debt issue for the `APP_ENV` image default (Q9), close spaceM #86 with the PR link.

### Scope self-check
- Could the diff be smaller? No: each file is in the plan's list; `app/main.py` is two lines.
- Diff size: app +260 / -16, tests +519 / -16 (before commit 3).


## Attempt 2 — 2026-12-04

Rework of the review and appsec items of Attempt 1 (HEAD 34a5c50).

### Files touched
- `app/mail/text.py`: NFKC as a first `BeforeValidator` (length check sees the normalised value); explicit Default_Ignorable_Code_Point reject; regex probe drops Mn/Me and maps `。` (stored value unchanged); `_SCHEMES` + `skype|callto|intent|wss?|sip|im|xmpp`; `is_own_validator` helper. Required by items 1, 4, 6c.
- `app/registry/model.py`: walker refuses any visited model without `extra="forbid"` + `hide_input_in_errors=True`, fields with Before/Plain/Wrap validators (other than PlainText's own), models with plain/wrap field validators, `PlainText` `max_length` outside 1..2000. Required by items 2, 6a, 6b.
- `app/modules/preview/router.py`: no body parameter; `get_caller` first, then `model_validate_json`; `ValidationError` re-raised as `RequestValidationError` so the existing handler builds the `validation_error` envelope (type/loc/msg only; `app/core/errors.py` untouched); body schema kept via `openapi_extra`. Required by item 3.
- `docs/spec-v1.md`: preview-on-staging step waits for MAIL-006 (D4). Item 7.
- `work/tickets/MAIL-002b/impl-log.md`: this section and the corrected deviation note (item 4).

### Tests added / changed
- `tests/test_plain_text.py`: 5 ignorable/combining rejects, 7 scheme rejects, decomposed Vietnamese accepted, `test_plain_text_max_length_after_nfkc`.
- `tests/test_registry.py`: top-level and nested `extra="allow"` / `hide_input_in_errors=False`, max_length bounds (0, 2001, 1e9 refused; 1, 2000 accepted), metadata validators refused (4), `field_validator` plain/wrap refused (2). Item 6d: the `EmailStr` row is dropped (needs `email-validator`, not installed; the comment in `_REFUSED` says so) and replaced by a bare `Annotated[str, Field(max_length=5)]` row.
- `tests/test_caller.py`: malformed JSON without header is 401 in `test` and `staging`.
- `tests/test_preview_api.py`: malformed JSON with header is 422 `validation_error`, only type/loc/msg, sentinel absent; request body present in OpenAPI.
- `tests/test_types_api.py`: deepcopy test calls the handler and mutates the nested returned schema. Verified in a throwaway `git archive` copy: with `copy.deepcopy` removed it fails (1 failed, 3 passed).

### Checks
- `make check` exit 0: ruff check and format clean, mypy clean, `328 passed`.
- `docker build .` not run (no Docker daemon).

### Out-of-plan files
None beyond the review items (`docs/spec-v1.md` and the router/registry were already in scope of the ticket).

### Scope self-check
Only the listed items; `work/backlog.md` and `app/core/errors.py` untouched.

## Attempt 3 — 2026-12-04

Rework of review Attempt 2 Issues 1 and 2 plus the `Cn` nit (HEAD af21997).

### Files touched
- `app/mail/text.py`: `Cn` added to `_FORBIDDEN_CATEGORIES` (one word). Required by the nit.
- `tests/test_plain_text.py`: REJECTED rows `aㅤb`, `aᅟb`, `a\U000e0100b`, `a️b`, `a᠋b` (only the explicit range check catches them) and `a\U000e0080b`, `a⁥b` (Cn). Required by Issue 1 and the nit.
- `tests/test_preview_api.py`: malformed-JSON test asserts `loc == ["body"]`; new `test_preview_wrong_shape_loc_starts_with_body` (extra key, every loc starts with `body`, `["body","evil"]` present). Required by Issue 2.
- `work/tickets/MAIL-002b/ticket.md`: State REVIEW.

### Mutation checks (throwaway copy outside the worktree, venv python)
- Range check removed (`or _is_ignorable(ch)` dropped): 5 failed (`a\U000e0100b`, `a️b`, `a᠋b`, and the two Lo fillers). Killed.
- `Cn` removed: 2 failed (`a\U000e0080b`, `a⁥b`). Killed.
- `body` prefix dropped from re-raised `loc`: 2 failed (malformed-JSON test, wrong-shape test). Killed.

### Checks
- `make check` exit 0: ruff and mypy clean, `336 passed`.

### Out-of-plan files
None.

### Follow-ups
- VS15/VS16 are refused everywhere (emoji such as `❤️` get `plain_text_link`). Left unchanged; a reversible decision issue could choose to strip them instead.

### Scope self-check
Only the three review items; behaviour otherwise unchanged. `work/backlog.md` untouched.
