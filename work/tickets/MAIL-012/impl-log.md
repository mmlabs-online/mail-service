## Attempt 1 — 2026-12-07

### Files touched
| File | Required because |
|---|---|
| `app/core/errors.py` | `safe_loc` helper; validation handler uses it and dedupes (AC1 top level) |
| `app/render/compose.py` | `field` built from `safe_loc`, deduped (AC1 nested) |
| `docs/spec-v1.md` | one sentence in the §6.1 422 row |
| `tests/test_key_names_not_echoed.py` (new) | sentinel matrix (AC1), many-keys, known path kept (AC2) |
| `tests/test_errors.py`, `tests/test_compose.py`, `tests/test_body.py` | helper unit tests, compose dedupe, exact top-level detail, two-key dedupe |
| `tests/test_preview_api.py`, `tests/test_calechip_types.py`, `tests/test_calechip_invitations.py`, `tests/test_simap_device_assign.py` | pinned the old `loc`/`field` |

### Tests added / changed
- test_errors.py: test_safe_loc_extra_forbidden_drops_key, test_safe_loc_other_types_unchanged, test_safe_loc_empty_and_int_segments
- test_compose.py: test_extra_keys_one_detail_per_container
- test_body.py: test_malformed_json_422_validation_error_loc_body (exact detail), test_extra_keys_deduped
- test_key_names_not_echoed.py: test_unknown_key_not_echoed (8), test_many_unknown_keys_one_entry (8), test_known_field_path_kept (2) = 18; each asserts the sentinel is absent from body, every header name/value and caplog (DEBUG), on both endpoints, top level and nested
- Updated expectations: test_preview_api, test_calechip_types, test_calechip_invitations (also model-level `extra_forbidden` at `("guest_token",)`), test_simap_device_assign

### Checks (actual output summary)
- `make check` exit=0 before each commit; final: 1280 passed, 1 xfailed; 23 new tests (3 + 1 + 1 + 18)
- build: not run (no Dockerfile change)

### Mutations (each reverted; all fail a test)
- Handler without `safe_loc`: test_body (loc body) fails; matrix 4 failures
- Compose without `safe_loc`: test_calechip_invitations extra-key tests fail; matrix 14 failures
- Handler without dedupe: test_body.py::test_extra_keys_deduped fails
- Compose without dedupe: test_compose.py::test_extra_keys_one_detail_per_container fails

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- Q82: pin `json_invalid`/`value_error` `msg` to fixed text is debt spaceM#107 (not in this ticket).
- Plan said "Never push" in the role file; the orchestrator asked to push the branch, done.

### Scope self-check
- Could the diff be smaller? No; app change is ~30 lines, rest is tests and one spec sentence.
- Deviations from plan: none. Commits were two (code + updated pinned tests together, because `make check` must be green per commit; then matrix + spec).

## Follow-up after review 1 (tests and docstring only, no behaviour change)
- Tests: `test_compose.py::test_extra_keys_one_detail_per_container` now asserts the exact ordered list; added `test_compose.py::test_dedupe_keeps_distinct_reasons_for_one_field`, `test_body.py::test_mixed_errors_exact_order_and_dedupe`, `test_body.py::test_handler_dedupes_on_full_key_not_loc`. `safe_loc` docstring now explains why `data: dict[str, Any]` is safe.
- Mutations (scratch copy, removed afterwards), each now killed:
  - M7 handler dedupe by `loc` only: `test_body.py::test_handler_dedupes_on_full_key_not_loc`
  - M8 compose dedupe by `field` only: `test_compose.py::test_dedupe_keeps_distinct_reasons_for_one_field`
  - M9 handler reverses details: `test_body.py::test_mixed_errors_exact_order_and_dedupe` (and the dedupe test)
- `make check` exit=0: 1283 passed, 1 xfailed (3 new tests).
