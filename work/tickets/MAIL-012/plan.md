Status: READY (blocking questions Q80–Q82 have defaults; awaiting Ming)

# Plan — MAIL-012: 422 details never echo caller-chosen key names (spaceM#94)

## Scope summary
- Ticket goal: "A 422 never reflects a caller-chosen key name, so a credential or address a caller puts in a key name
  cannot come back in a response (R1)."
- Ticket scope:
  - "`extra_forbidden` errors on `/v1/preview` and `/v1/messages` (top level and inside `data`) report a fixed location
    instead of the unknown key name (e.g. `field: "body"` / `"data"` with reason `extra_forbidden`)."
  - "The same for `compose` data validation details."
  - "Update expectations in `tests/test_calechip_types.py` and other tests that pin the old `loc`."
- `CLAUDE.md` R1: "Never log, echo or put in an error `details` a recipient address, `data`, a link or token …".
  R7: "One error shape: `{"error": {"code", "message", "details"}}`" (unchanged by this ticket).
- `docs/spec-v1.md` §6.1 l.185: `422 validation_error` covers "… unknown fields"; `invalid_data` for data errors.
  Codes and shapes stay; only the location value of `extra_forbidden` details changes.
- `work/decisions.md` D5: "Containers (`list`, `dict`, `tuple`) are refused in v1." This is why `extra_forbidden` is
  the only error type whose `loc` can carry a caller string today (both consults, verified:
  `app/registry/model.py:272-277`, `tests/test_registry.py:171`).
- Origin: MAIL-004 plan Q50 (deferred here because MAIL-007b owned the test files; 007b has merged).

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | A request whose unknown key name is a sentinel gets 422 with the sentinel absent from body and headers, on both endpoints, top level and nested. | `tests/test_key_names_not_echoed.py › test_unknown_key_not_echoed[...]`: a matrix of 2 endpoints × 4 locations (body top level, `data` top level, `data.device` nested (simap), `data.event` nested (calechip)). Each case asserts status 422, the sentinel is absent from `r.text`, from every header name and value, and from `caplog.text`, and asserts the exact detail (see API contract). |
| 2 | Known-field errors keep their field path. | `test_key_names_not_echoed.py › test_known_field_path_kept` (missing `data.device.name` keeps `data.device.name`/`missing`; an unknown key next to it adds `data.device`/`extra_forbidden`). The existing tests that stay unchanged also cover it: `test_simap_device_assign.py › test_required_fields_422`, `test_calechip_types.py › test_location_non_string_422`, `test_messages_api.py › test_missing_key_422` / `test_bad_key_422` (`["header","Idempotency-Key"]` unchanged). |
| 3 | spaceM#94 closed with the PR link. | Orchestrator step after merge (comment with the PR link, then close). The reviewer checks that the PR body says `Closes spaceM#94` (cross-repo, so it is closed manually). |
| — | No regressions, checks green. | `make check`. |

## Ming verification after merge
None. Optional: spaceM#94 is closed with the PR link (AC3, done by the orchestrator).

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/core/errors.py` | Add a pure `safe_loc(error_type, loc) -> tuple[str \| int, ...]`: it drops the last segment when `error_type == "extra_forbidden"`. In `_validation_error_handler` (l.204-221), build each detail from `safe_loc` and dedupe identical `(type, loc, msg)` entries, keeping first-seen order. Do not touch `ErrorBody` (l.164-184; MAIL-013 hotspot). | AC1 top level. This handler is the single chokepoint for every `RequestValidationError` (`read_json_body`, FastAPI-native header/path errors, future routes). | **Yes** (`app/**`) |
| `app/render/compose.py` | l.41-46: build `field` from `safe_loc(e["type"], e["loc"])` (`"data"` + segments), and dedupe identical `{field, reason}` entries, keeping order. | AC1 nested. `InvalidDataError` details are pre-built, so the handler cannot fix them. | **Yes** (`app/**`) |
| `docs/spec-v1.md` | §6.1 l.185, the 422 row: add one sentence: "For an unknown field the detail names the containing object (`body`, `data`, `data.event`), never the key, one entry per object (R1)." Edit no other line of §6.1 (MAIL-013 hotspot). | Contract change is documented. | No |
| `tests/test_key_names_not_echoed.py` | **New.** The sentinel matrix (AC1), known-path / mixed case (AC2), and the dedupe case over HTTP. | AC1, AC2 | No |
| `tests/test_errors.py` | Unit tests for `safe_loc`. | Pure logic first | No |
| `tests/test_compose.py` | Compose dedupe and order unit test. | Dedupe | No |
| `tests/test_body.py` | l.246-254: the `extra` case asserts the exact `[{"type":"extra_forbidden","loc":["body"],"msg":"Extra inputs are not permitted"}]`. Add a two-unknown-keys case that gives one entry. | Pinned the old `loc` loosely | No |
| `tests/test_preview_api.py` | l.172-179: `["body","evil"]` → `["body"]`; assert `"evil"` is not in `r.text`. | Pinned old `loc` | No |
| `tests/test_calechip_types.py` | l.161-168, l.255-258: expect `("data","extra_forbidden")` / `("data.event","extra_forbidden")`. | Pinned old `field` | No |
| `tests/test_calechip_invitations.py` | l.188-191 and l.194-198: expect `("data","extra_forbidden")`. For `test_member_guest_token_422`, also assert at model level that `model_validate` raises `extra_forbidden` at `loc ("guest_token",)`, so the test keeps its intent. | Pinned old `field` | No |
| `tests/test_simap_device_assign.py` | l.154-159: expected fields become `data.device` / `data`. | Pinned old `field` | No |

Not changed: `app/api/body.py` (the handler is the guarantee; its `("body", *loc)` prefix stays), `tests/test_identity.py:224`
(it asserts the reason only), `app/registry/model.py`, `work/decisions.md`.

## Data model / migration
None.

## API contract
No new endpoint, status code, error code or envelope key. Only the location of `extra_forbidden` details changes:

| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| POST | `/v1/preview`, `/v1/messages` | unknown top-level key(s) | `validation_error`, details contain `{"type":"extra_forbidden","loc":["body"],"msg":"Extra inputs are not permitted"}` once (was `["body","<key>"]` per key) | 422 | unchanged |
| POST | `/v1/preview`, `/v1/messages` | unknown key(s) in `data` / in a nested object | `invalid_data`, details contain `{"field":"data","reason":"extra_forbidden"}` or `{"field":"data.event"…}` / `"data.device"` once per container (was `data.<key>` per key) | 422 | unchanged |

All other details (missing, wrong type, length, `plain_text_link`, header `Idempotency-Key`, `to`) keep their full path.

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `test_errors.py › test_safe_loc_extra_forbidden_drops_key` | `("body","k")` → `("body",)`; `("event","k")` → `("event",)`; `("k",)` → `()` |
| `test_errors.py › test_safe_loc_other_types_unchanged` | `("body","to")` / `value_error`, `("header","Idempotency-Key")` / `missing`, `("device","name")` / `missing` unchanged |
| `test_errors.py › test_safe_loc_empty_and_int_segments` | `()` stays `()`; an int segment before the key is kept (`(…,0,"k")` → `(…,0)`), so the helper stays correct if lists are ever allowed |
| `test_compose.py › test_extra_keys_one_detail_per_container` | two unknown top-level keys → exactly `[{"field":"data","reason":"extra_forbidden"}]`; order preserved for mixed errors |
| `test_body.py › test_malformed_json_422_validation_error_loc_body` (updated) + `› test_extra_keys_deduped` | exact top-level detail; two unknown keys → one entry |
| `test_key_names_not_echoed.py › test_unknown_key_not_echoed[endpoint × location]` | AC1 (8 cases). Sentinel: `f"leak.{uuid4().hex}@example.com"`. `/v1/messages` cases send a valid `to` and `Idempotency-Key`, plus `X-Mail-App` (D4 stub). Nested: production registry (`build_registry()`): `SIMAP_DEVICE_ASSIGN` (`data.device`), `CALECHIP_*` event type (`data.event`). Asserts the exact expected detail and absence from body, headers and `caplog` |
| `test_key_names_not_echoed.py › test_many_unknown_keys_one_entry` | 10 sentinel keys → one entry per container, no sentinel in the response (no key leak, no count) |
| `test_key_names_not_echoed.py › test_known_field_path_kept` | AC2: missing `data.device.name` plus an unknown key under `device` → `[{data.device.name, missing}, {data.device, extra_forbidden}]` in pydantic order |
| Updated expectations in `test_preview_api.py`, `test_calechip_types.py`, `test_calechip_invitations.py`, `test_simap_device_assign.py` | Rows above |

## Approach
1. `app/core/errors.py`: add `safe_loc` next to the handler, typed for `mypy --strict`, with a docstring that names R1,
   spaceM#94 and the D5 dependency ("only `extra_forbidden` puts a caller key in `loc` while D5 refuses containers").
   In the handler, map `e → {"type", "loc": list(safe_loc(type, loc)), "msg"}` and dedupe by
   `(type, tuple(loc), msg)` with a seen-set. Keep `jsonable_encoder`.
2. `app/render/compose.py`: import `safe_loc`, build `field` from it, dedupe `(field, reason)` the same way.
   `msg`/`input`/`ctx` stay dropped.
3. Unit tests first (`test_errors.py`, `test_compose.py`), then update the pinned tests, then the new HTTP matrix file.
4. Spec §6.1 one sentence; `make check`.
5. PR body: mention the contract change (location + entry count for `extra_forbidden`), `Closes spaceM#94`, and the
   reasoning that no caller parses `loc` (in-repo callers are tests only; R8: no tickets in other repos).

Rules: R1 (the core of the ticket, now also covering key names); R7 (shapes unchanged); R8 (no other repo touched).
Domain focus "never echo `data`" is met by the matrix asserting body, headers and logs.

## Specialist input used
- **Adopted (both consults agree):** one helper that reports the parent for `extra_forbidden`; applied in the central
  handler and in compose; dedupe; keep the `{type, loc, msg}` / `{field, reason}` shapes; sentinel matrix on both
  endpoints at top level and nested; update the pinned tests; spec note in §6.1 only, no `decisions.md` entry.
- **Adopted (security-architect):** the helper sits in `app/core/errors.py` and is called by the handler rather than in
  `body.py` (chokepoint for future routes); `caplog` in the matrix; model-level assertion to keep the intent of
  `test_member_guest_token_422`.
- **Rejected (security-architect, rec. 2): identifier-regex fallback** (`^[a-z_][a-z0-9_]{0,63}$`). As written it would
  truncate the legitimate `["header","Idempotency-Key"]` loc (uppercase, hyphen, pinned by `test_messages_api.py`), and
  pydantic union tags. The class it guards (dict keys in `loc`) is already closed by D5 at registry build
  (`model.py:272-277`, tested at `test_registry.py:171`). The docstring records the D5 dependency instead.
- **Rejected (security-architect rec. 5, api-platform rec. 2): new registry guard test / registry check.** D5 already
  refuses `dict`/`list`/`tuple` and has a test. No debt issue needed.
- **Not in this ticket (security-architect rec. 3): fixed `msg` for `json_invalid`.** It carries a position, never a key
  name or snippet (consult probe), and it is already pinned by the sentinel test at `test_preview_api.py:~160-169`.
  Pinning it is outside the ticket scope (rule: no added scope). The orchestrator files a `debt` issue
  (`project:mail-service`) to pin `json_invalid` / `value_error` `msg` to fixed text against a pydantic-core drift.
- **Not in this ticket (security-architect rec. 4): extra value-sentinel tests.** Values are already covered:
  `test_messages_api.py › test_to_variants_422_no_echo`, `test_errors.py › test_validation_error_hides_input`, and the
  malformed-JSON sentinel test.

## Assumptions
- MAIL-007b has merged, so `test_calechip_types.py` / `test_calechip_invitations.py` are free (orchestrator, 2026-12-07).
- **Hotspot with MAIL-013** (same batch, ordered after this ticket): both touch `app/core/errors.py` and `docs/spec-v1.md`
  §6.1. This plan edits only the validation handler region of `errors.py` (~l.204-221, plus the new helper next to it)
  and only the 422 row (l.185) of §6.1. MAIL-013 should expect a small rebase.
- No external caller parses `loc`/`field` to find the stray key. The callers are early adopters; the spec never
  documented detail contents as stable. If one does, that is a ticket in its repo (R8).
- Size: about 150–250 changed lines, mostly tests. No split needed.
- High path (`app/**`): plan approval and Ming's merge or a D19 instruction apply (ticket Gate already says so).

## Blocking questions
- **Q80 — Location for a nested unknown key: parent container or flat `data`?** The ticket example names
  `"body"` / `"data"`. Both consults propose the server-defined parent (`data.event`, `data.device`). It is still free
  of caller text and tells the integrator which object to fix. **Default: parent container** (`body`, `data`,
  `data.<object>`).
- **Q81 — Dedupe: one `extra_forbidden` entry per container?** Without dedupe, N unknown keys give N identical entries,
  which leaks the count and is noise. The trade-off is that the detail count changes for multi-key requests (noted in
  the PR). **Default: yes, dedupe; other entries keep pydantic's order.**
- **Q82 — Pin the `json_invalid` message to the fixed text "Invalid JSON" here, or file it as debt?** It is not a key
  name and today carries only a position, but its text comes from pydantic-core/jiter and could change on an upgrade.
  **Default: debt issue, not in this ticket** (keeps the S scope; the existing sentinel test already catches a snippet
  leak).

## Split proposal
None.
