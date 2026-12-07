## Attempt 1 — 2026-12-07
Verdict: PASS

Reviewer: reviewer (claude). Diff `origin/main...HEAD` at `fe15e3e` (code), plus the appsec review commit.

### Checks (run by reviewer)
- `make check` — exit 0: ruff check + `ruff format --check` clean, `mypy` "Success: no issues found in 51 source files",
  pytest "1280 passed, 1 xfailed in 30.42s" (matches impl-log).
- `docker build .` — not run locally (no Dockerfile/dependency change); CI `docker` check is `success` on head `fe15e3e`.
- CI on head `fe15e3e`: `check` success, `docker` success, `tier` success. PR #27 is a draft, mergeable.

### Mutations (each applied alone, full pytest run, reverted; tree clean afterwards)
| # | Mutation | Result |
|---|---|---|
| M1 | handler without `safe_loc` | killed — `test_body.py::test_malformed_json_422_validation_error_loc_body` |
| M2 | compose without `safe_loc` | killed — `test_calechip_invitations.py::test_guest_extra_keys_422` |
| M3 | handler without dedupe | killed — `test_body.py::test_extra_keys_deduped` |
| M4 | compose without dedupe | killed — `test_compose.py::test_extra_keys_one_detail_per_container` |
| M5 | `safe_loc` drops the last segment for every error type | killed — `test_body.py` (known paths lost) |
| M6 | `safe_loc` keeps only the first segment (`data.event` → `data`) | killed — `test_calechip_invitations.py` / matrix |
| M7 | handler dedupe keyed by `loc` only (merges distinct errors) | **survived** — see Issue 1 |
| M8 | compose dedupe keyed by `field` only (merges distinct reasons) | **survived** — see Issue 1 |
| M9 | handler reverses detail order | **survived** — see Issue 1 |
| M10 | compose reverses detail order | killed — `test_key_names_not_echoed.py::test_known_field_path_kept` |
| M11 | handler appends `input` to `msg` | killed — `test_errors.py::test_validation_error_hides_input` |

Ad hoc HTTP probe (not committed): top level `{"zz1", "type": 5, "zz2", "to": "a@b, c@d"}` →
`[body.type string_type, body.to value_error, body extra_forbidden]` (one extra entry, pydantic order); nested simap
data with unknown keys at `data` and `data.device` → `[data.device, data]` (one each, distinct containers kept); bad
`Idempotency-Key` plus an unknown body key → only the header error, `["header","Idempotency-Key"]` unchanged, the body
key never reaches the response (header is validated before the body is read).

### Acceptance criteria
- [x] AC1 — sentinel unknown key name → 422 with the sentinel absent from body and headers, both endpoints, top level
  and nested — evidence: `tests/test_key_names_not_echoed.py::test_unknown_key_not_echoed` (8 cells: `/v1/preview`,
  `/v1/messages` × `body`, `data`, `data.device`, `data.event`), each asserting status, error code, the exact detail list
  (`EXPECTED`, l.65-73), and absence from `r.text`, every header `name: value`, and DEBUG `caplog` (l.76-81);
  `test_many_unknown_keys_one_entry` (10 sentinels, 8 cells). Fix sits on both producers: `app/core/errors.py:207-238`
  (central `RequestValidationError` handler, the chokepoint for `read_json_body` and FastAPI-native params) and
  `app/render/compose.py:43-48`. No other producer puts a caller string in `loc`/`field`: request models use
  `dict[str, Any]` for `data` (no key-bearing errors), the only FastAPI-native param errors are `header`/`path` with
  server-defined names, other `InvalidDataError` details use fixed fields (`messages/router.py:99,125,162`) or registry
  link paths (`compose.py:54`).
- [x] AC2 — known-field errors keep their path — evidence: `test_key_names_not_echoed.py::test_known_field_path_kept`
  (`data.device.name`/`missing` then `data.device`/`extra_forbidden`, exact list, both endpoints);
  `test_errors.py::test_safe_loc_other_types_unchanged`; unchanged `test_messages_api.py` header-key tests and
  `test_simap_device_assign.py::test_required_fields_422` pass.
- [x] Spec — `docs/spec-v1.md:185`, only the 422 row changed, sentence matches the plan.
- [ ] AC3 — spaceM#94 closed with the PR link — orchestrator step after merge. **The PR body must say
  `Closes spaceM#94`** (current draft body does not yet; it is written after PASS) and state the contract change
  (location and entry count of `extra_forbidden` details).
- Pinned tests keep their intent: `test_member_guest_token_422` now also asserts at model level that
  `CalechipInvitationMemberData` refuses `guest_token` with `extra_forbidden` at `("guest_token",)`
  (`tests/test_calechip_invitations.py:195-203`); `test_preview_api.py:179-180` keeps the `body` prefix and adds
  `"evil" not in r.text`; `test_body.py:251-253` now pins the exact top-level detail.

Scope: every changed file is in the plan's file list; out-of-plan files: none. High path `app/**` was named in the plan
and plan approval is recorded (plan.md l.1, ticket Notes).

### Issues
#### Issue 1 — 🟡 should-fix — test strength (dedupe/order not pinned)
- **Where**: `tests/test_compose.py:100-109`; `tests/test_body.py:260-265`; no handler test with mixed errors.
- **Expected**: the plan (Tests to write, `test_compose.py` row) says "order preserved for mixed errors", and the plan
  approach says dedupe is on the full `(type, loc, msg)` / `(field, reason)` key. A test should fail if dedupe merged
  distinct errors at the same location or if the handler reordered details.
- **Actual**: `test_extra_keys_one_detail_per_container` checks the mixed case with `count(...) == 1` and `in`, not the
  exact ordered list; mutations M7, M8, M9 survive. The code itself is correct (read at `errors.py:222-229`,
  `compose.py:44-48`, and confirmed by the HTTP probe above); risk is a future refactor, not today's behaviour.
- **Fix instruction**: in `test_compose.py::test_extra_keys_one_detail_per_container` assert the exact ordered list for
  `bad` (pydantic order: the `string_type` entry for `data.recipient_name`, then one `data`/`extra_forbidden`); in
  `test_body.py` add a case with an unknown key plus a wrong-type known field (e.g. `{"name": 1, "x": 1, "y": 2}`) and
  assert the exact ordered `details` (`body.name` `string_type`, then one `["body"]` `extra_forbidden`). Not a blocker:
  can ride along with MAIL-013's rebase of the same files or a follow-up.

### Rules (CLAUDE.md)
No violations found. R1: key names no longer reach `loc`/`field`; `input`/`ctx`/`msg` handling unchanged (compose still
drops `msg`). R7: shapes `{type, loc, msg}` / `{field, reason}` unchanged. R8: no other repo touched.

### Blockers from review agents
None (`security-review.md` attempt 1: PASS, no 🔴, no 🟡).

### Nits (do not block)
- 💭 `app/core/errors.py:208-213` docstring: "While D5 refuses dict/list/tuple fields, this is the only error type whose
  `loc` can hold a caller string." D5 is about registry data models; the request models do have a `dict[str, Any]`
  field (`data`, `app/api/schemas.py:9`), which is safe only because `Any` values and JSON string keys produce no
  key-bearing errors. One clause would make the invariant complete for the next reader.
- 💭 `tests/test_key_names_not_echoed.py:13-14` imports fixtures from other test modules (`MEMBER_DATA`, `MINIMAL`);
  fine today, slightly couples the files.

### Follow-ups (out of scope)
- `json_invalid` / `value_error` `msg` pinned to fixed text: already debt spaceM#107 (open, `debt`, `project:mail-service`).
- Issue 1 if not fixed before merge: file as `debt` (`project:mail-service`).
