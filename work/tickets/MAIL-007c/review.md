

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




## Attempt 2 — 2026-12-06 (delta)

Verdict: REWORK

Reviewed as `reviewer` and `appsec-engineer`. Scope: `git diff 814718f..origin/ticket/MAIL-007c` (c093358 only). Probes ran in a throwaway copy, `/tmp/claude-0/s/800010598047/scratchpad/rv7c-a2/` (from `git archive`, venv symlinked). I did not edit, commit or push anything in the worktree.

The follow-up closes 🟢B and 🟢C completely. It closes 🟢A for every probe I had before. However, the new allowlist leaves two easy class-body routes that put the excluded `guest_token` back into the template context, which is the exact path 🟢A was meant to close. The fix is about 10 lines and I tested it, so I am asking for one more round rather than passing it.

### Checks (run myself in the throwaway copy)
- `ruff check .`: "All checks passed!"
- `ruff format --check .`: "105 files already formatted"
- `mypy app`: "Success: no issues found in 43 source files"
- `pytest -q -p no:cacheprovider`: 1055 passed, 1 xfailed

This matches the impl-log.

### (1) Earlier 🟢A/B/C probes: all closed
Re-ran `probes7c2/bypass.py`, `reexpose.py`, `leak.py`, `overrefuse.py` and `rv7c-probe/probe.py`:
- **🟢A:**
  - These are now refused at build with `overrides <key>`: `getattribute_caller_aware`, `getattribute_stateful`, `mixin_plain_getattribute`, `class_core_schema_{wrap_evil,wrap_validshape,serializer_reexpose}`, `model_dump_override_reexpose`, `model_validate_override_{evil,validshape}`.
  - `redefine_no_exclude` still renders, but the output is unchanged (token count html 1 / text 1, not in the subject). `guest_token` lands in `model_dump()`, but no template reads it. Only the CoreSer-style key swap re-exposed the token, and that is now refused. 💭 only.
- **🟢B:**
  - `after_returns_foreign_object` is now caught: "data model changed after validation".
  - The nested foreign/None cases are caught: `foreign_nested`, `none_required_nested` and P5.
- **🟢C:** all 10 `config_*` / `normalise_*` probes are refused with "must not change model_config".
- **R1 leak (`leak.py`):** a real app `/preview` returns `500 internal_error, details null`. The token is not in headers, logs, or the exception str/repr/args.

### (2) Can `_OWN_OK` itself be abused? Yes, two ways
Probe scripts: `/tmp/claude-0/s/800010598047/scratchpad/rv7c-a2-probes/ownok.py` and `ownok2.py`.

| Override on a subclass | Result at c093358 |
|---|---|
| `__dict__ = property(get, set)` in the class body. The setter passes through to `BaseModel.__dict__['__dict__']`; the getter returns a copy with `inviter_name = guest_token`. | **RENDERED**: token html 4 / text 3 / in the subject. Attribute reads (re-check, `guest_context`) use the real instance dict, but pydantic-core's serializer reads `__dict__` through the property. |
| `@classmethod __pydantic_on_complete__(cls)` in the class body, replacing `cls.__pydantic_serializer__` (or clearing `cls.__pydantic_decorators__` to hide a `model_serializer`) | **RENDERED**: token html 4 / text 3 / in the subject. The hook runs after pydantic finishes building the class, and the `__pydantic_*__` prefix rule allows it. |
| `__pydantic_init_subclass__` on a parent class doing the same to the registered subclass | **RENDERED**: same counts. Same prefix-rule gap. |
| `model_fields` / `model_computed_fields` in the body | Pydantic refuses to create the class (non-annotated attribute). |
| `__private_attributes__ = {}` hiding a `PrivateAttr` | Still refused, because `__pydantic_post_init__` is still set. |
| `__class_vars__`, `__signature__`, `__parameters__`, `__orig_bases__`, `__abstractmethods__`, `__weakref__` in the body | No effect on output. |
| `__pydantic_validator__` replaced after the class is built | An invalid value is caught by the exact-type re-check. A valid-shaped swap is the known Q60 residual. |
| `__pydantic_serializer__` / `__pydantic_decorators__` assigned at module level after the class is built | Renders (html 4 / text 3). This is post-hoc monkeypatching of the class: a namespace check cannot tell it apart from pydantic's own assignment. 💭 residual. |

### (3) Over-refusal
- `build_registry()` registers all 11 `ALL_TYPES`.
- Golden and template files are unchanged in the diff, and the golden tests pass.
- A plain mixin (`class M: pass`) still registers.
- New since attempt 1: a parametrised generic `Gen[...]` is refused (`overrides __class_getitem__`). No registered type uses generics, so this is acceptable under default-deny. 💭.

### (5) Changed messages in `test_model_config_checked_*`: justified
- The inputs (`_AllowExtra`, `_ShowInput`) and the location (`<root>` / `event`) are the same.
- Only the text changed, because the old `extra`/`hide_input` check was replaced by the stricter whole-config equality.
- `test_model_config_must_equal_mail_data` adds the strip / coerce / not_frozen / extra_allow cases.

### (6) Mutants: spot-checked 3, all die
- Nested exact-class check removed: 1 failed (`foreign_nested`).
- `model_config` check reduced to `extra` only: 5 failed. The impl-log says 3; the extra 2 are the `_ShowInput` cases. Still killed.
- X2 (a None intermediate counts as OK): 2 failed (`none_required`, `none_required_nested`).

## Findings

### 🟡 1 The `_OWN_OK` allowlist re-opens the 🟢A re-expose path (`__dict__` property; `__pydantic_on_complete__` / `__pydantic_init_subclass__` hooks)
- **Where:** `app/registry/model.py:148-155` (`_OWN_OK` holds `"__dict__", "__weakref__"`) and `:168` (the blanket `key.startswith("__pydantic_") and key.endswith("__")` allowance).
- **Expected:** a class-body override that changes what `model_dump` (and so the template context) sees is refused, as the docstring at `:159-163` claims.
- **Actual:** the three probes in the table above render the token in the HTML body, the text body and the subject.
- **Exact fix (tested):**
  - Replace the prefix rule with the exact data dunders pydantic sets. Empirically these are the only own `__pydantic_*` keys across all 11 types and their nested models on pydantic 2.14.4.
  - Allow `__dict__` / `__weakref__` only when they are Python's own slot descriptors.

  ```python
  import types  # top of file

  _OWN_OK = frozenset(
      {
          "model_config", "model_fields", "model_computed_fields", "__hash__", "__module__",
          "__qualname__", "__doc__", "__annotations__", "__class_vars__", "__private_attributes__",
          "__signature__", "__abstractmethods__", "_abc_impl", "__parameters__", "__orig_bases__",
          "__firstlineno__", "__static_attributes__",
          # Data pydantic itself sets on every model class; its hooks (`__pydantic_on_complete__`,
          # `__pydantic_init_subclass__`) are deliberately not here.
          "__pydantic_complete__", "__pydantic_computed_fields__", "__pydantic_core_schema__",
          "__pydantic_custom_init__", "__pydantic_decorators__", "__pydantic_extra_info__",
          "__pydantic_fields__", "__pydantic_generic_metadata__", "__pydantic_parent_namespace__",
          "__pydantic_post_init__", "__pydantic_serializer__", "__pydantic_setattr_handlers__",
          "__pydantic_validator__",
      }
  )  # fmt: skip
  ...
          for key in vars(cls):
              if key in _OWN_OK:
                  continue
              if key in ("__dict__", "__weakref__") and isinstance(
                  vars(cls)[key], types.GetSetDescriptorType
              ):
                  continue  # Python's own slot on a plain mixin, not a property
              if hasattr(BaseModel, key):
                  raise RegistryError(f"{name}: data model {model.__name__} overrides {key}")
  ```
- **Result with the fix applied in my copy:**
  - Checks: ruff clean, mypy clean, pytest 1055 passed / 1 xfailed.
  - All 11 types register, and a plain mixin still registers.
  - The three probes are refused (`overrides __dict__`, `overrides __pydantic_on_complete__`, `overrides __pydantic_init_subclass__`).
  - Every earlier bypass result is unchanged.
  - The only new refusal is a no-op `__pydantic_init_subclass__` (probe `pydantic_init_subclass_noop`), which is acceptable under default-deny.
  - On a pydantic upgrade that adds a new data dunder, registration fails loudly at startup and in the tests. That is the safe direction.
- **Tests:** add three cases to `test_plain_python_overrides_refused` (`tests/test_registry.py`), each `top` and `nested`:
  - a `__dict__` property: `(_DictProp, "__dict__")`
  - a `__pydantic_on_complete__` classmethod: `(_OnComplete, "__pydantic_on_complete__")`
  - a subclass of a parent that defines `__pydantic_init_subclass__`: `(_InitSubChild, "__pydantic_init_subclass__")`

  Bodies can be no-ops, like the existing `_CoreSchema`. Update the `_OWN_OK` paragraph in the impl-log to say the `__pydantic_*__` allowance is now an exact list.

### 💭 Notes (non-blocking)
- **Post-hoc class mutation.** A module-level assignment to `__pydantic_serializer__` or `__pydantic_decorators__` after the class statement re-exposes the token. This is equivalent to monkeypatching `compose`, and no namespace check can see it. Add it, with the Q60 valid-shape swap, to the existing debt issue (`project:mail-service`, linked from spaceM#96).
- **`redefine_no_exclude`.** It puts `guest_token` into `model_dump()`, but no service-owned template references it, so the output is unchanged. Covered by template ownership (R4). Note it in the same debt issue.
- **Generics.** Parametrised generic data models are now refused (`__class_getitem__`). Harmless. Mention it in the impl-log so nobody is surprised.

### Scope / rules
- The changed files are `app/registry/model.py`, the two test files and `impl-log.md`. All are in the plan or are the follow-up the reviews asked for.
- No R1 regression: the re-check messages hold the type name and field path only.
- `model.py` is a High path. Ming's PR review / D19 rule still applies.




## Attempt 3 — 2026-12-06 (delta)

Verdict: PASS

Reviewed as `reviewer` and `appsec-engineer`. Scope: `git diff c093358..origin/ticket/MAIL-007c` (871ff7e fix, 1292f8d impl-log and review). I probed in a fresh throwaway copy, `/tmp/claude-0/s/800010598047/scratchpad/rv7c-a3/` (from `git archive origin/ticket/MAIL-007c`, venv symlinked). I did not edit, commit or push anything in the worktree.

871ff7e closes 🟡1. It is the exact fix I proposed in Attempt 2, now covered by tests, and nothing regresses.

### Checks (run myself)
- `ruff check .`: "All checks passed!"
- `ruff format --check .`: "105 files already formatted"
- `mypy app`: "Success: no issues found in 43 source files"
- `pytest -q -p no:cacheprovider`: 1061 passed, 1 xfailed. That is the earlier 1055 plus the 6 new cases, and it matches the impl-log.

### 🟡1 re-verification
- **`app/registry/model.py:148-162`:** the `__pydantic_*__` prefix allowance is gone. In its place is the exact list of the 13 data dunders pydantic 2.14 sets on model classes. `import types` is present (line 4).
- **`app/registry/model.py:175-180`:** `__dict__` and `__weakref__` are allowed only when they are a `types.GetSetDescriptorType`, i.e. Python's own slot.
- **Probes `ownok.py` / `ownok2.py`:** every route that rendered in Attempt 2 is now refused at build time:
  - `dict_property`, `dict_property_passthrough`: "overrides __dict__"
  - `__pydantic_on_complete__` swapping the serializer, and `on_complete` hiding a `model_serializer`: "overrides __pydantic_on_complete__"
  - `init_subclass_swaps_serializer` (the parent hook): "overrides __pydantic_init_subclass__"
- **Tests:** `test_plain_python_overrides_refused[dict_property|on_complete|init_subclass]-[top|nested]` were added, and all 16 cases of that test pass.
- **Mutants (I re-ran both):**
  - Prefix rule restored: 4 failed.
  - `GetSetDescriptor` check dropped: 2 failed.
  - Both die, as the impl-log says.

### Earlier probes (re-run: `bypass.py`, `reexpose`-style `redef.py`, `overrefuse.py`, `leak.py`, `rv7c-probe/probe.py`)
- **Still refused or caught:** all the 🟢A/B/C refusals, plus the re-check catches (foreign object, nested None/foreign, setattr, attribute deleted).
- **Still rendering, as before:**
  - The accepted residuals: valid-shaped swap (Q60), `info.data` with no effect, and `redefine_no_exclude`. For that last one the output is unchanged: token count html 1 / text 1, not in the subject.
  - Module-level post-hoc assignment to `__pydantic_serializer__` / `__pydantic_decorators__`. This is a 💭 residual and is already listed in the impl-log for the debt issue.
- **No longer registers, by design:** the no-op `pydantic_init_subclass_noop`. This is accepted default-deny and recorded in the impl-log.
- **`overrefuse.py` `nested_optional_none`:** it still errors with `AttributeError`, the same as at c093358. The probe makes `event` Optional, which `guest_context` does not support. It is not caused by this delta.
- **R1 (`leak.py`):** both runs return 500 with `details: null`. The token appears in no header, no log line, and not in the exception's str, repr or args.

### Over-refusal
- `ALL_TYPES`: 11 registered out of 11.
- A plain mixin still registers.
- Goldens and templates are unchanged.

### Scope / rules
- The changed files are `app/registry/model.py`, `tests/test_registry.py`, `impl-log.md` and `review.md`. All are part of the requested follow-up.
- The impl-log "Attempt 2" entry matches what I observed: the changes, the mutant counts, the side effects and the residuals.

### 💭 Notes (non-blocking)
- **Debt issue (`project:mail-service`, spaceM#96):** make sure it lists the residuals the impl-log names:
  - post-hoc monkeypatching of `__pydantic_serializer__` / `__pydantic_decorators__`
  - Q60 valid-shaped swap
  - `redefine_no_exclude`
  - parametrised generics are now refused
- **High path:** `app/**` is High, so Ming's review or a D19 merge instruction is still required before merging PR #24.
