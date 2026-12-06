

## Attempt 1 — 2026-12-06
Verdict: PASS

Reviewed `git diff origin/main...HEAD` at head `53b86bd` (branch `ticket/MAIL-007c`, draft PR #24). I made no edits, commits or pushes in `/home/user/wt-MAIL-007c`; the worktree is clean. Everything I changed was in throwaway copies under `/tmp/claude-0/s/800010598047/scratchpad/` (`rv7c-a1`, `rv7c-mut`, `rv7c-probe`). As instructed, I did not write `review.md`: this message is the review.

### Checks (run by reviewer)
- `make check` (run with `UV_FROZEN=1` in the copy `rv7c-a1`) exits 0: ruff "All checks passed!", "105 files already formatted", mypy "Success: no issues found in 43 source files", pytest **1035 passed, 1 xfailed**. This matches impl-log.
- I re-ran the same checks directly with `python -B -m pytest -p no:cacheprovider`: same result.
- Intermediate commits are green on their own:
  - `dd7df7c`: mypy, ruff and 1004 passed.
  - `f434ee3`: mypy, ruff and 1026 passed.
- `docker build .`: not run locally. PR #24 CI on head `53b86bd` shows `docker` success, `check` success, `tier` success, mergeable_state clean. No Dockerfile or dependency file changed.
- `git diff origin/main...HEAD --stat -- tests/golden templates tests/fixtures` is empty.

### Impl-log adaptations
1. **compose.py insertion point moved by meaning — accepted.** The diff is 2 lines (a comment plus `registry.recheck_identifiers(type_name, model)` at `app/render/compose.py:47-48`). It sits after the `model_validate`/`InvalidDataError` block and before `check_links` and `mail_type.context(...)` (l.63). The MAIL-004a 503/`Retry-After` block is untouched.
2. **Walk result shape changes between commits 2 and 3 — accepted.** Each commit passes on its own (see Checks). The final shape is `_Walk(urls, identifiers)` (`app/registry/model.py:72-75`), as planned.
3. **Stricter per-segment None handling — accepted.** It is strictly tighter than the plan's "a None intermediate means skip", and the error text is the same. It is **untested**, though: mutation X2 (plan semantics) survives. See Nit 1. Probe P5 (a required nested model set to None) confirms the behaviour.
4. **No `type: ignore` — confirmed.** `type: ignore` appears only in plan and impl-log prose; mypy --strict is clean.
5. **Context spy in every re-check case — confirmed.** `_evil_type(case, calls)` wraps `guest_context` and `event_context`, and every `test_compose_identifier_recheck_refuses[*]` case asserts `calls == []`. M19 is killed by 6 cases.

### Mutation table (my own runs; each applied alone to a fresh copy, full suite)
| # | Mutation | Result | Killer(s) |
|---|---|---|---|
| M1 | `isinstance` instead of exact type | KILLED | `…transforming_metadata_refused[evil_maxlen, evil_marker, evil_string_constraints]` |
| M2 | Class name dropped from the message | KILLED | all 5 `…transforming_metadata_refused[*]` |
| M3 | Nested identifier field not added to `identifiers` | KILLED | `test_parent_field_validator_on_identifier_subtree_refused[after, before, star, optional_nested]` |
| M4 | Every nested field added to `identifiers` | KILLED | `test_parent_field_validator_without_identifier_allowed` |
| M5 | Metadata refusal on the subtree field dropped | KILLED | `test_parent_metadata_on_identifier_subtree_refused[after_validator]` |
| M6 | `computed_fields` check dropped | KILLED | `test_serializer_hooks_refused[computed_field, nested_computed_field]` |
| M7 | `model_serializers` check dropped | KILLED | `…[model_serializer]` |
| M8 | `field_serializers` check dropped | KILLED | `…[field_serializer]` |
| M9 | Wrap model-validator check dropped | KILLED | `test_model_hooks_refused[wrap_validator]` |
| M10a / M10b | Refuse after (or every) model-validator mode | KILLED | collection fails: `EventInfo` is refused at `build_registry()` (startup) |
| M11 | Refuse before mode too | KILLED | `test_before_model_validator_allowed` |
| M12 | `__pydantic_post_init__` check dropped | KILLED | `test_model_hooks_refused[post_init, private_attr, nested_post_init]` |
| M13 | Hook checks on the top-level model only | KILLED | `…[nested_post_init]`, `…[nested_computed_field]` |
| M14 | Re-check call removed from compose | KILLED | 6× `test_compose_identifier_recheck_refuses[*]`, `test_recheck_never_leaks` |
| M15 | Only top-level paths re-checked | KILLED | `…[copy_nested_event_id, setattr_nested]` |
| M16 | Every None leaf treated as OK | KILLED | `…[none_required]` |
| M17 | `type(value) is str` check dropped | KILLED | `…[str_subclass]` |
| M18 | Value put into the error message | KILLED | 5 re-check cases (`str(exc)` assertions) |
| M19 | Re-check moved after `mail_type.context(...)` | KILLED | 6 re-check cases (spy) |
| X1 | Adapter built without metadata (`TypeAdapter(str)`) | KILLED | 4 re-check cases + `test_recheck_never_leaks` |
| X2 | None intermediate means skip (plan semantics) | **SURVIVED** | — (Nit 1; stricter-than-plan branch not tested) |
| X3 | Nested leaves not recorded | KILLED | `…[copy_nested_event_id, setattr_nested]` |
| X4 | `recheck_identifiers` returns early | KILLED | 7 tests |
| R5 | (007b) Field-validator check for `mode == "after"` only | KILLED | `test_identifier_field_validator_refused[before]`, `test_parent_field_validator_on_identifier_subtree_refused[before]` |
| R18 | (007b) Guest `inviter_name` cap 200 → 1000 | KILLED | `test_name_caps_422[guest-inviter_name]` |
| R18b / R18c | Member `inviter_name` / `recipient_name` cap → 1000 | KILLED | `test_name_caps_422[member-inviter_name]` / `[member-recipient_name]` |
| P18 | (007b) Before validator requires a `recipient_name` key | KILLED | 46 tests, including `test_looser_than_ts_documented` |

M18 also shows that the 500 path never carries the value. With the value forced into the `RegistryError` message, `test_recheck_never_leaks` still passed: the body is generic and the log has `exc_type` only (`app/core/errors.py:253-262`).

### Probe table
I re-ran the appsec `probes/walker.py` cases and the reviewer's `probe7b/probe.py` cases, plus extras, against this head. Script: `/tmp/claude-0/s/800010598047/scratchpad/rv7c-probe/probe.py`. Each case uses the full `build_registry`, then `model_validate` and `recheck_identifiers`.

| Case | Result |
|---|---|
| A1–A4b: AfterValidator on the identifier (any position, nested Annotated, Optional) | REFUSED at build `(AfterValidator)` |
| C1: custom core-schema object | REFUSED `(Rewriter)` |
| C2: `MaxLen` subclass | REFUSED `(EvilMaxLen)` |
| C3: `_IdentifierMarker` subclass | REFUSED `(EvilMarker)` |
| C4: `StringConstraints` subclass | REFUSED `(EvilSC)` |
| C5: custom `str` subclass type | REFUSED (not an allowed type) |
| V1–V5: field validators after, `*`, before, inherited, `check_fields=False` | REFUSED "field validator on an identifier" |
| M2: after `model_validator` using `object.__setattr__` | CAUGHT by re-check |
| M2b: after `model_validator` returning a copy | CAUGHT by re-check |
| M2c: rewrite via `__dict__` | CAUGHT by re-check |
| M2d: `model_construct` | CAUGHT by re-check |
| M3: wrap model validator | REFUSED |
| M4 / M4b: `model_post_init` / private attribute | REFUSED |
| P1: BeforeValidator on the parent nested field | REFUSED |
| P2: AfterValidator on the parent nested field | REFUSED "holds an identifier … (AfterValidator)" |
| P3: parent `field_validator` on the nested field | REFUSED |
| P7: nested `model_post_init` | REFUSED (`InnerHook`) |
| P4: after validator swaps an Optional nested model | CAUGHT by re-check |
| P5: required nested model set to None | CAUGHT by re-check |
| P6: nested attribute deleted | CAUGHT by re-check |
| S1 / S2 / S3: `computed_field` / `model_serializer` / `field_serializer` | REFUSED |
| F3b: invalid default (pydantic does not validate it) | CAUGHT by re-check (bonus) |
| M1 / M2e: rewrite to another **valid** 64-hex token | Passes. This is the documented residual (Q60 option d not chosen; plan Assumptions, Debt item 3). |

No message contains the value. Every bypass case from both probes is now refused at build or caught at the sink.

**Over-refusal check: none found.**
- All 11 `ALL_TYPES` register as themselves.
- These still register: an after `field_validator` on PlainText next to an identifier (OK1); a comparing after `model_validator` (OK2, and `EventInfo`); a before `field_validator` on PlainText (OK3); `Field(min_length, max_length)` on an identifier (OK4); `Field(description, examples, repr=False, exclude=True)` on an identifier (OK5); an Optional nested model with an Optional identifier left out (OK6); `Field(description, title)` on an identifier-subtree field (OK7).
- `Strict()` / `Field(strict=True)` on an identifier is refused. That is unchanged from 007b (Strict was never on the allowlist) and harmless.

### Acceptance criteria
- [x] **Mutants R5 and R18 are killed.** Evidence: Mutation table rows R5, R18, R18b and R18c.
- [x] **Each bypass is refused at build or caught at the sink, with a test per case:**
  - `MaxLen`/marker subclass: `test_identifier_with_transforming_metadata_refused[evil_maxlen, evil_marker, evil_string_constraints]`.
  - Parent field validator rewriting a nested identifier: `test_parent_field_validator_on_identifier_subtree_refused[*]`.
  - Parent metadata on the nested field: `test_parent_metadata_on_identifier_subtree_refused[*]`.
  - After `model_validator` returning a copy or using setattr: `test_compose_identifier_recheck_refuses[copy_top, setattr_top, copy_nested_event_id, setattr_nested, none_required, str_subclass]`.
  - `model_post_init` / wrap validator: `test_model_hooks_refused[*]` (`tests/test_registry.py`).
  - `computed_field` / `model_serializer` / `field_serializer`: `test_serializer_hooks_refused[*]`.
  - Probe table: every case passes.
- [x] **Every `ALL_TYPES` type registers; rendered output and goldens unchanged.**
  - `test_all_types_register` (11/11).
  - `test_compose_recheck_passes_unchanged` renders byte-identical to `CALECHIP_INVITATION_GUEST`.
  - The golden, template and fixture diff is empty, and the goldens pass in the 1035.
- [x] **Nit 1 and Nit 2 (plan AC 4).** `tests/test_calechip_invitations.py` `test_looser_than_ts_documented` passes the fixtures directly and still kills P18. Refusal messages name the class (`app/registry/model.py:135-141, 159-160, 221-225`).
- [x] **R1/D11 on the re-check path.**
  - The message is the type name plus the path only (`model.py` `recheck_identifiers`).
  - `ValidationError` is suppressed, and the adapter uses `hide_input_in_errors=True`.
  - `test_recheck_never_leaks`: a 500 with no token, `EVIL` or `/guest/` in the body, headers or DEBUG logs.
  - M18 confirms the 500 body and log never include the exception text.
- [x] **`make check` green.** Evidence: Checks.
- [ ] **spaceM#96 updated with the PR link.** Not verifiable by me. This is the orchestrator's step after the PR (plan AC 5), together with the `debt` issue for plan Assumptions items 1–4. It must be done before DONE.

Ming verification after merge: none (plan says nothing is observable outside tests).

### Scope
Every changed file is in the plan's file list: `app/registry/model.py`, `app/render/compose.py`, the three test files, and `work/tickets/MAIL-007c/*`. No out-of-plan files. The High paths (`app/**`) were named in the plan, and the plan was approved by Ming.

### Issues
None (no 🔴, no 🟡).

### Rules (CLAUDE.md)
No violations found.
- **R1:** the value never reaches a message, body or log (see above).
- **R3:** no registry entry changed.
- **R4:** the re-check runs before any URL builder.
- **R7:** the existing `internal_error` shape is used.
- **R8:** no other repo touched.

### Blockers from review agents
None. No security-review file exists for this attempt.

### Nits (do not block)
1. **The stricter-than-plan None branch (adaptation 3) has no test**, so mutation X2 survives.
   - Fix: add a `none_required_nested` case to `_rewrite_event` / `_CASES` in `tests/test_identifier.py` that does `object.__setattr__(self, "event", None)`.
   - Expected match: `identifier field event\.id changed after validation`.
2. **`test_recheck_never_leaks` is weaker than it looks.**
   - It uses `copy_top`, so the caller's token is already replaced by `../EVIL/x` before the re-check, which makes the `token not in …` assertions trivially true.
   - Fix: also run it with `str_subclass` (or a setattr that keeps the token's characters), so the rejected value is the token itself.
   - Not a gap in practice: M18 shows the 500 path drops the message anyway.
3. **`RegistryError` is now also raised at request time, from compose.** The name reads as a startup error. A dedicated subclass (for example `IdentifierRecheckError(RegistryError)`) would make the `exc_type` in the log self-explanatory. Cosmetic.

### Follow-ups (out of scope)
- **Orchestrator:**
  - Comment on spaceM#96 with the PR #24 link and the residuals.
  - File one workspace `debt` issue (`project:mail-service`) with plan Assumptions items 1–4:
    - an after-validator rewrite of PlainText leaves;
    - plain-Python overrides (`model_dump`, `__getattr__`, `__repr__`);
    - valid-shaped identifier swaps (confirmed by probes M1 and M2e);
    - the 007b plan A4 correction.
- **MAIL-004 (enqueue)** calls `compose`, so it inherits the re-check. Make sure the worker path treats this `RegistryError` as `internal` (D7 `exc_type` only) and never logs `str(exc)`.

**Files:**
- Worktree: `/home/user/wt-MAIL-007c`
- Code reviewed: `/home/user/wt-MAIL-007c/app/registry/model.py`, `/home/user/wt-MAIL-007c/app/render/compose.py`
- Mutation runner: `/tmp/claude-0/s/800010598047/scratchpad/rv7c-mut/run.py`
- Probe script: `/tmp/claude-0/s/800010598047/scratchpad/rv7c-probe/probe.py`
- Check log: `/tmp/claude-0/s/800010598047/scratchpad/rv7c-make.log`
