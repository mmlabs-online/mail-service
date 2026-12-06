Status: APPROVED (2026-12-06, Ming: Q60–Q62 defaults)

# Plan — MAIL-007c: Identifier hardening and test gaps left from MAIL-007b

## Scope summary
Sources quoted (the ticket's own "Scope reference"):

- ticket.md, Goal: "pin the untested rules and stop an `Identifier` value (such as the guest token) from being rewritten after validation."
- `work/tickets/MAIL-007b/review.md`:
  - Issue 1: "parametrise the test over mode as well … `(("v",), "before")` … No code change." (mutant R5).
  - Issue 2: `test_name_caps_422`, 200 passes, 201 gives `string_too_long` for guest `inviter_name`, member `inviter_name` and `recipient_name` (mutant R18).
  - Nit 1: "Pass `GUEST_DATA`/`MEMBER_DATA` directly and say in the docstring that the fixtures deliberately omit `recipient_name`/`guest_token`."
  - Nit 2: "the error text … could name the offending class (class name only, never a value)".
  - Follow-up 1:
    - (a) "have `_leaf_paths` report whether a nested subtree holds identifiers, and refuse parent field validators that target those fields";
    - (b) "cannot be closed statically under D10/Q26 … A runtime re-check of identifier constraints after `model_validate` in `compose` would cover it."
- `work/tickets/MAIL-007b/security-review.md`:
  - 🟢1: "match exact types: `if not all(type(m) in _IDENTIFIER_METADATA for m in metadata)`", with the `EvilMaxLen` / `EvilMarker` cases added to the tests.
  - 🟢2: a sink re-check of the token, and "Optionally have the walker also refuse … `model_validator(mode="wrap")`, a `model_post_init` override, and After/Wrap validators on fields typed as a `MailData` subclass."
  - 🟢3: "have the walker refuse `computed_field`s and `model_serializer`/`field_serializer` decorators on `MailData` models (check `model.__pydantic_decorators__.computed_fields`, `.model_serializers` and `.field_serializers`)."
- ticket.md, Scope, sink check: "`guest_context` re-checks the token … or a generic runtime re-check of identifier constraints after `model_validate` in `compose`. The plan picks one."
- `work/decisions.md`:
  - D10: "The registry walker refuses an `Identifier` without a pattern … An after-mode `model_validator` that only compares fields (e.g. `end_date >= start_date`) is allowed under D5 (Q26)."
  - D5: "registry default-deny".
  - D11: the app log carries `exc_type` only, never a message. The runtime refusal below relies on this.

**The plan's pick (Q60, default):** option (b), a generic runtime re-check of every identifier leaf in `compose`, plus static walker refusals for every bypass that *can* be decided statically. Why (b) rather than (a) a sink check in `guest_context` only:
- `org_code` and `event.id` also feed URL paths (`event_links`, `app/registry/calechip_format.py:59-69`). Option (a) protects only `guest_token`.
- Option (b) mirrors the existing post-validation sink in compose, `check_links` (`compose.py:43`).
- Option (b) covers the after-`model_validator` copy, `object.__setattr__`, `model_post_init`, wrap model validators and parent-field rewrites with one mechanism, including any hook nobody has thought of yet.

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | Mutants R5 and R18 from the MAIL-007b review are killed. | Replay R5 (`d.info.mode == "after" and (...)` at `model.py:178-182`) and R18 (guest `inviter_name` `max_length` 200→1000, `calechip.py:77`) from `/tmp/claude-0/s/800010598047/scratchpad/mutrun/muts.py`. Killers: `test_identifier_field_validator_refused[before]` and `test_name_caps_422[guest-inviter_name]`. |
| 2a | Bypass: `MaxLen` subclass / `_IdentifierMarker` subclass (also a `StringConstraints` subclass) → refused at build. | `test_identifier.py::test_identifier_with_transforming_metadata_refused[evil_maxlen, evil_marker, evil_string_constraints]`. The match includes the class name (`EvilMaxLen` …). |
| 2b | Bypass: a parent `field_validator` (after, before or `"*"`) on a nested `MailData` field whose subtree holds an identifier → refused at build. | `test_parent_field_validator_on_identifier_subtree_refused[after, before, star, optional_nested]`. Control: `test_parent_field_validator_without_identifier_allowed`. |
| 2c | Bypass: `AfterValidator` (or any metadata) on a parent field typed as a `MailData` subclass with identifiers → refused at build. | `test_parent_metadata_on_identifier_subtree_refused`. |
| 2d | Bypass: an after `model_validator` returning a copy, or using `object.__setattr__` (top level or nested) → caught at the sink (compose), with a fixed-text error. | `test_compose_identifier_recheck_refuses[copy_top, setattr_top, copy_nested_event_id, setattr_nested, none_required, str_subclass]`. `test_compose_recheck_never_leaks` covers the 500 body, headers and logs. |
| 2e | Bypass: `model_post_init` override and `model_validator(mode="wrap")` → refused at build (and would also be caught by the sink). | `test_registry.py::test_model_hooks_refused[post_init, private_attr, wrap_validator, nested_post_init]`. |
| 2f | Bypass: `computed_field` / `model_serializer` / `field_serializer` re-exposing an excluded field → refused at build. | `test_registry.py::test_serializer_hooks_refused[computed_field, model_serializer, field_serializer, nested_computed_field]`. |
| 3 | Every type in `ALL_TYPES` still registers. No change to rendered output or goldens. | `test_identifier.py::test_all_types_register` (11/11, including `EventInfo`'s after `model_validator`). `test_after_model_validator_comparing_allowed` (D10). `make check` is green with the existing goldens and parity unchanged, and `git diff main --stat -- tests/golden templates` is empty. |
| 4 | Nit 1, Nit 2 | Nit 1: `test_looser_than_ts_documented` passes `GUEST_DATA`/`MEMBER_DATA` directly and the docstring says why. Nit 2: refusal messages name the class (see 2a). |
| 5 | spaceM#96 updated with the PR link. | Orchestrator, after the PR exists. Comment on spaceM#96 with the PR link, the residuals (see Assumptions, "Debt"), and the correction to 007b plan A4 (review Nit 3). |
| 6 | `make check` green (ruff, format, `mypy --strict`, pytest). | `make check` exit 0. |

## Ming verification after merge
None. Nothing in this ticket is observable outside tests. Rendered output is unchanged.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/registry/model.py` | See the list after this table. | Ticket Scope "Walker" bullets; 🟢1–🟢3; Follow-up 1a/1b | **High** (`app/**`) |
| `app/render/compose.py` | **One inserted line** between l.42 (`raise InvalidDataError(details) from None`) and l.43 (`bad = check_links(...)`): `registry.recheck_identifiers(type_name, model)`. | Follow-up 1b sink | **High** (`app/**`) |
| `tests/test_identifier.py` | Extend `test_identifier_field_validator_refused` (mode param). Add the subclass cases to `test_identifier_with_transforming_metadata_refused` and update its `match`. Add the nested, all-types and compose re-check tests (see Tests). | AC 1–3 | no (tests) |
| `tests/test_registry.py` | Model-hook and serializer refusal tests (general walker rules, not identifier-specific). | AC 2e, 2f | no |
| `tests/test_calechip_invitations.py` | Add `test_name_caps_422` (review Issue 2, verbatim). Rewrite `test_looser_than_ts_documented` at l.235-238 (Nit 1). | AC 1, 4 | no |

Changes in `app/registry/model.py`:
1. **Exact-type metadata.** In `_check_identifier`, l.119: `type(m) in _IDENTIFIER_METADATA`. Make `_IDENTIFIER_METADATA` (l.90-95) a `frozenset`. The message names the first offending class: `... must not carry a validator or other metadata ({type(m).__name__})`.
2. **Walk result.** `_leaf_paths` returns a small result (`urls: set[str]`, `identifiers: tuple[_IdentifierLeaf, ...]`) instead of `set[str]`. `_IdentifierLeaf` is a frozen dataclass with `path: tuple[str, ...]`, `optional: bool` and a `TypeAdapter` built from the merged identifier `metadata`, with `ConfigDict(hide_input_in_errors=True)`.
3. **Nested identifier subtree.** In the `MailData` branch (l.168-171):
   - if the child result has identifiers, add `field_name` to `identifiers`, so the existing check at l.178-182 refuses parent field validators naming it or `"*"`;
   - refuse any `metadata` on that field, with the message `field {path} holds an identifier and must not carry a validator or other metadata ({class})`.
4. **Model hooks, on every model in the walk** (default; Q61):
   - refuse `model.__pydantic_post_init__ is not None` (an override or private attributes);
   - refuse any `__pydantic_decorators__.model_validators` entry with `info.mode == "wrap"`;
   - refuse non-empty `computed_fields`, `model_serializers` and `field_serializers`;
   - each message names `model.__name__` and the hook kind;
   - `before` and `after` model validators stay allowed (D10).
5. **Registration.** `Registry.register` walks once, passes `urls` to `_check_links(mail_type, urls)`, and stores `identifiers` in `_Entry`.
6. **New method** `Registry.recheck_identifiers(name, model)`. For each leaf, it walks `getattr` along `path`:
   - a `None` intermediate means skip;
   - for a `None` leaf: OK only if `optional`;
   - otherwise the value must satisfy `type(value) is str`, and `adapter.validate_python(value, strict=True)` must not raise;
   - a missing attribute also fails;
   - any failure raises `RegistryError(f"{name}: identifier field {'.'.join(path)} changed after validation") from None`. Type name and path come from code; never the value (R1).

## Data model / migration
None.

## API contract
None. A data model that rewrites an identifier after validation now gets a **500** (`internal_error`, the existing unhandled path) instead of rendering. No registered type does this, so no caller sees a change.

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_identifier.py › test_identifier_field_validator_refused[after, star, before]` | Review Issue 1, verbatim parametrisation `(("v",),"after"), (("*",),"after"), (("v",),"before")`. Kills R5. |
| `tests/test_calechip_invitations.py › test_name_caps_422[guest-inviter_name, member-inviter_name, member-recipient_name]` | Review Issue 2, verbatim. Kills R18. |
| `tests/test_calechip_invitations.py › test_looser_than_ts_documented` | Nit 1: pass `GUEST_DATA`/`MEMBER_DATA` directly; the docstring says the fixtures deliberately omit `recipient_name`/`guest_token`. P18 must still kill it. |
| `tests/test_identifier.py › test_identifier_with_transforming_metadata_refused[after_validator, custom, evil_maxlen, evil_marker, evil_string_constraints]` | 🟢1. Cases copied from `/tmp/claude-0/s/800010598047/scratchpad/probes/walker.py` (`EvilMaxLen(annotated_types.MaxLen)`, `EvilMarker(_IdentifierMarker)` used *instead of* `IDENTIFIER`, frozen-dataclass `EvilSC(StringConstraints)`). Match `must not carry a validator or other metadata \(<ClassName>\)`. |
| `tests/test_identifier.py › test_identifier_metadata_from_field_still_accepted` | Control for exact types: `Field(max_length=8, min_length=1)` on an identifier yields exact `MinLen`/`MaxLen`, which register (probe row 6). Existing `test_identifier_max_length_from_field` covers part of this; extend it with `min_length`. |
| `tests/test_identifier.py › test_parent_field_validator_on_identifier_subtree_refused[after, before, star, optional_nested]` | Follow-up 1a. Parent `field_validator("inner", mode=…)` returning `v.model_copy(update={"code": "../EVIL/x"})` (probe7b case 3). Also `inner: Inner \| None`. Match `field validator on an identifier`. |
| `tests/test_identifier.py › test_parent_field_validator_without_identifier_allowed` | Over-refusal control: a parent validator on a nested model with only PlainText registers. Also kills mutant M4. |
| `tests/test_identifier.py › test_parent_metadata_on_identifier_subtree_refused[after_validator, before_validator]` | 🟢2 row 4: `inner: Annotated[Inner, AfterValidator(lambda m: m.model_copy(update=…))]`. The BeforeValidator variant is already refused by l.149-154 with a different message; keep it as a regression case. |
| `tests/test_identifier.py › test_after_model_validator_comparing_allowed` | D10/Q26: a comparing after `model_validator` on a model with an identifier still registers (probe7b case 2). |
| `tests/test_identifier.py › test_all_types_register` | `build_registry()` registers every `ALL_TYPES` name (11/11). |
| `tests/test_identifier.py › test_compose_identifier_recheck_refuses[copy_top, setattr_top, copy_nested_event_id, setattr_nested, none_required, str_subclass]` | Follow-up 1b sink. See the list after this table. |
| `tests/test_identifier.py › test_compose_recheck_passes_unchanged` | A subclass with a comparing after validator renders byte-identical to `CALECHIP_INVITATION_GUEST` (no output change). |
| `tests/test_identifier.py › test_recheck_never_leaks` (async) | Runtime `token_hex(32)`; an evil type registered via `create_app(..., registry=)`; POST `/v1/preview` gives 500. The token is not in the body or headers, and `_assert_absent`-style checks on caplog at DEBUG show no token and no `/guest/`. The `RegistryError` message holds no token (`str(exc)` check in the sync test). |
| `tests/test_registry.py › test_model_hooks_refused[post_init, private_attr, wrap_validator, nested_post_init]` | 🟢2 rows 2–3 (probe `M3`, `M4`). The nested case puts the hook on the inner model to prove the walk applies per model. |
| `tests/test_registry.py › test_serializer_hooks_refused[computed_field, model_serializer, field_serializer, nested_computed_field]` | 🟢3 (probe `S1`, `S2`, plus a `field_serializer`). |
| `tests/test_registry.py › test_before_model_validator_allowed` | Control: `model_validator(mode="before")` still registers (harmless, appsec 🟢2 note; constraints run afterwards). |

How the compose re-check cases are built:
- Each case registers a subclass type `CALECHIP_X` via `build_registry([MailType(...)])` with the real renderer:
  - the guest-based cases subclass `CalechipInvitationGuestData`, with `template="calechip/invitation_guest"` and `context=guest_context`;
  - the nested cases subclass `EventInfo` and use a data model with `event: EvilEvent`, the member template and `event_context`.
- Each case asserts that `RegistryError` matches `identifier field (guest_token|event.id|org_code) changed after validation` and that the value is not in `str(exc)`.
- Verified in scratch: the `copy_top` subclass registers today and renders `/guest/..%2FEVIL`.
- `str_subclass`: an after validator sets a `str` subclass with the same 64-hex content. `strict` validation accepts it, so only the `type(value) is str` check catches it.

## Approach
Commit sequence: one PR, 3 commits, about 250–330 changed lines, mostly tests.

1. **`MAIL-007c: pin before-mode and name-cap rules`** (tests only): Issue 1, Issue 2, Nit 1. `make check` stays green; verify R5/R18 are now killed.
2. **`MAIL-007c: walker refuses identifier bypasses and model hooks`**: `model.py` items 1–4 (exact types with the class name in messages, nested identifier subtree, model hooks, serializers), with their tests in `test_identifier.py` and `test_registry.py`, plus `test_all_types_register`.
3. **`MAIL-007c: re-check identifier leaves after validation in compose`**: `model.py` items 2, 5 and 6 (walk result, `_Entry.identifiers`, `recheck_identifiers`), the one line in `compose.py`, and the compose re-check and leak tests.

Rules:
- **R1.** The refusal text holds only the type name, path and class names, never a value. `TypeAdapter` uses `hide_input_in_errors=True`, and the `ValidationError` is suppressed with `from None`. The unhandled path logs `exc_type` only (D11). `test_recheck_never_leaks` proves it.
- **R3.** No registry entry changes.
- **R4.** The links are still built only in `guest_context`/`event_links`. The re-check runs **before** `mail_type.context(...)` is called, so a rewritten identifier never reaches a URL builder.
- **R8.** No other repo is touched.

Implementation notes:
- **mypy:** build the adapter type as `Annotated[(str, *metadata)]`. If mypy refuses it, a single targeted `# type: ignore[...]` with a comment is acceptable. Log it in impl-log.
- **Order of checks in `_check_identifier`:** keep the existing "anchored ASCII pattern" check first (the 007b adaptation 3 order), so the existing messages and tests are unchanged.

## Specialist input used
No consult files for this ticket. Used directly:
- the MAIL-007b reviewer findings: Issues 1–2, Nits 1–2, Follow-up 1a/1b, and the probe table;
- the appsec findings 🟢1–🟢3: fixes adopted as written, except the 🟢2 sink, which is generalised from `guest_context` to compose (Q60);
- the probe scripts `/tmp/claude-0/s/800010598047/scratchpad/probe7b/probe.py` and `.../probes/walker.py`, which give the exact cases for the tests.

## Assumptions
- **Hotspot, MAIL-004a (IN_PROGRESS):**
  - It edits `app/render/compose.py` near l.47-51 (the 503 `Retry-After` and the `mail_type_unconfigured` log line).
  - This plan inserts exactly one line between l.42 and l.43, with l.43-46 unchanged between the two edits, so a rebase should be clean.
  - No other overlap: this plan does not touch `app/core/errors.py`, `app/api/body.py` or `app/modules/preview/router.py`.
  - Whichever ticket merges second rebases.
- **MAIL-004 (PLANNING) will call `compose` for enqueue.** It inherits the re-check automatically. No action needed there.
- `test_guest_context_quotes_token` (`tests/test_calechip_invitations.py:286-291`) is untouched under option (b). Under (a)/(c) it would need rewriting; see Q60.
- **Valid-shaped rewrites stay possible.** The re-check enforces the **shape** of an identifier, not where it came from: an after validator that swaps the token for another valid 64-hex value is not caught. It cannot escape the path segment. This is recorded as a residual, not fixed (see Q60 option d).
- **Debt (orchestrator files one workspace `debt` issue, `project:mail-service`, linked from spaceM#96):**
  - (1) An after-mode `model_validator` can still rewrite non-identifier leaves (PlainText) after their checks. Autoescape (R4) still applies.
  - (2) Plain Python overrides on a `MailData` subclass (`model_dump`, `__getattr__`, `__repr__`) cannot be refused by a decorator-based walker.
  - (3) The valid-shaped rewrite above.
  - (4) Correct 007b plan A4 (review Nit 3).

### Questions for the approval round (non-blocking; the plan uses the defaults)
60. **Where to catch a post-validation identifier rewrite?** Why: D10 allows comparing after-mode model validators, so the walker cannot refuse a rewrite statically.
   - (a) A sink check in `guest_context` only. Guards the guest token alone; `org_code`/`event.id` stay unguarded. `test_guest_context_quotes_token` must be rewritten, and the quote mutants P4a/P4b become equivalent.
   - (b) A generic re-check of every identifier leaf in compose. **Default.** Covers all identifiers and all hooks; one line in compose.
   - (c) Both (b) and (a). About 5 more lines; the guest token gets a local invariant even if `guest_context` is reused outside compose; the same test churn as (a).
   - (d) (b) plus a provenance check (the validated identifier equals the caller's raw value). Also catches valid-shaped swaps, but needs alias refusal on identifier fields and default handling. Larger; not recommended for an S ticket.
61. **Scope of the static hook refusals** (wrap `model_validator`, `model_post_init`/private attributes, `computed_field`, `model_serializer`, `field_serializer`). Why: 🟢2 suggests "any model that has identifier fields", 🟢3 says "on `MailData` models".
   - **Default: every `MailData` model in the walk** (default-deny as in D5; no registered type uses any of them; it also stops a wrap or post-init hook from rewriting PlainText after its checks).
   - Alternative: only models whose subtree holds an identifier.
62. **Parent-field refusal (validator or metadata on a nested `MailData` field).**
   - **Default: only when the nested subtree holds an identifier** (the scope as written, Follow-up 1a).
   - Alternative: on every nested `MailData` field. Stricter, and none exist today, but it goes beyond the ticket.

## Blocking questions
None.

## Split proposal
None. Size S: 3 commits, about 70 lines of app code and about 200–260 lines of tests.

## Mutation list for the reviewer
Run one at a time against a throwaway copy (as in 007b). Each must be KILLED.

| # | Mutation | Expected killer |
|---|---|---|
| M1 | `type(m) in _IDENTIFIER_METADATA` → `isinstance(m, tuple(_IDENTIFIER_METADATA))` | `…transforming_metadata_refused[evil_maxlen, evil_marker, evil_string_constraints]` |
| M2 | Drop the class name from the metadata refusal message | same tests (the `match` includes the class) |
| M3 | Do not add a nested field with an identifier subtree to `identifiers` | `test_parent_field_validator_on_identifier_subtree_refused[*]` |
| M4 | Add every nested `MailData` field to `identifiers` (ignore the subtree) | `test_parent_field_validator_without_identifier_allowed` |
| M5 | Drop the metadata refusal on an identifier-subtree field | `test_parent_metadata_on_identifier_subtree_refused[after_validator]` |
| M6 | Drop the `computed_fields` check | `test_serializer_hooks_refused[computed_field, nested_computed_field]` |
| M7 | Drop the `model_serializers` check | `…[model_serializer]` |
| M8 | Drop the `field_serializers` check | `…[field_serializer]` |
| M9 | Drop the wrap `model_validator` check | `test_model_hooks_refused[wrap_validator]` |
| M10 | Refuse every `model_validator` mode (after included) | `test_all_types_register` (`EventInfo`), `test_after_model_validator_comparing_allowed`, startup |
| M11 | Refuse `before` model validators too | `test_before_model_validator_allowed` |
| M12 | Drop the `__pydantic_post_init__` check | `test_model_hooks_refused[post_init, private_attr, nested_post_init]` |
| M13 | Apply the hook checks only to the top-level model | `…[nested_post_init]`, `…[nested_computed_field]` |
| M14 | Remove the `registry.recheck_identifiers(...)` line from compose | `test_compose_identifier_recheck_refuses[*]` |
| M15 | Re-check only top-level paths (skip nested) | `…[copy_nested_event_id, setattr_nested]` |
| M16 | Treat every `None` leaf as OK (ignore `optional`) | `…[none_required]` |
| M17 | Drop the `type(value) is str` check | `…[str_subclass]` |
| M18 | Put the value into the refusal message | `test_recheck_never_leaks`, `str(exc)` assertion |
| M19 | Run the re-check after `mail_type.context(...)` (the link is built first) | `…[copy_top]`, with a context spy asserting it is never called; the implementer adds the spy to one case |
| R5 | (007b) Field-validator check only for `mode == "after"` | `test_identifier_field_validator_refused[before]` |
| R18 | (007b) Guest `inviter_name` `max_length` 200 → 1000 | `test_name_caps_422[guest-inviter_name]` |
| R18b/c | Member `inviter_name` / `recipient_name` cap → 1000 | `test_name_caps_422[member-*]` |
| P18 | (007b) `model_validator(before)` requires a `recipient_name` key | `test_looser_than_ts_documented` (still killed after Nit 1) |
