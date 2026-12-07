## Attempt 1 — 2026-12-06 (MAIL-007c)

### Adaptations
1. `app/render/compose.py` changed on main after the plan (MAIL-004a: `Retry-After` header and `mail_type_unconfigured` log on the 503 path). The plan's line numbers (l.42/l.43) no longer apply. The one inserted line (`registry.recheck_identifiers(type_name, model)` plus a comment) sits by meaning: right after the `model_validate` / `InvalidDataError` block, before `check_links` and `mail_type.context(...)`. The 503 block is untouched.
2. Commit 2 returns `tuple[set[str], bool]` from `_leaf_paths` (urls, subtree holds an identifier); commit 3 replaces it with the `_Walk` dataclass (urls, identifier leaves). This follows the plan's split of plan items 2 and 3 across commits 2 and 3.
3. Leaf paths carry a per-segment "may be None" flag (`tuple[tuple[str, bool], ...]`) instead of the plan's single `optional` plus "None intermediate means skip". A None value is accepted only where that segment is Optional, so a required nested model rewritten to None is also refused. Stricter than the plan, same message.
4. No `# type: ignore` was needed for `Annotated[(str, *metadata)]`; mypy --strict accepts it.
5. `test_parent_metadata_on_identifier_subtree_refused[before_validator]` is matched by the existing "before, plain or wrap" message (as the plan said, different message).
6. `test_all_types_register` asserts `len(ALL_TYPES) == 11` and that each type is registered as itself.

### Files touched
| File | Required because |
|---|---|
| `app/registry/model.py` | Walker: exact-type metadata with class name, nested identifier subtree refusal, model hook refusals, identifier leaves, `Registry.recheck_identifiers` (High path, in plan) |
| `app/render/compose.py` | One call to `recheck_identifiers` (High path, in plan) |
| `tests/test_identifier.py` | Mode param (R5), subclass metadata cases, nested/parent cases, all-types, compose re-check and leak tests |
| `tests/test_registry.py` | Model hook and serializer refusal tests, before-validator control |
| `tests/test_calechip_invitations.py` | `test_name_caps_422` (R18), Nit 1 |

### Tests added / changed
- `test_identifier.py`: `test_identifier_field_validator_refused[after,star,before]`; `test_identifier_with_transforming_metadata_refused[after_validator,custom,evil_maxlen,evil_marker,evil_string_constraints]`; `test_identifier_metadata_from_field_still_accepted`; `test_parent_field_validator_on_identifier_subtree_refused[after,before,star,optional_nested]`; `test_parent_field_validator_without_identifier_allowed`; `test_parent_metadata_on_identifier_subtree_refused[after_validator,before_validator]`; `test_after_model_validator_comparing_allowed`; `test_all_types_register`; `test_compose_identifier_recheck_refuses[copy_top,setattr_top,none_required,str_subclass,copy_nested_event_id,setattr_nested]` (each with a context spy, so M19 is covered); `test_compose_recheck_passes_unchanged`; `test_compose_recheck_optional_none_allowed`; `test_recheck_never_leaks`.
- `test_registry.py`: `test_model_hooks_refused[post_init,private_attr,wrap_validator,nested_post_init]`; `test_serializer_hooks_refused[computed_field,model_serializer,field_serializer,nested_computed_field]`; `test_before_model_validator_allowed`.
- `test_calechip_invitations.py`: `test_name_caps_422[3]`; `test_looser_than_ts_documented` rewritten.

### Mutations run
All by hand, one at a time, file restored after each; every one KILLED. (Commit 1 was run before the walker work, so R5/R18 were checked against the pre-change code.)

| # | Result | Killer |
|---|---|---|
| R5 | KILLED | `test_identifier_field_validator_refused[before]` |
| R18, R18b, R18c | KILLED | `test_name_caps_422[guest-inviter_name / member-inviter_name / member-recipient_name]` |
| P18 | KILLED | `test_looser_than_ts_documented` (+37 others) |
| M1 | KILLED | `…transforming_metadata_refused[evil_maxlen]` |
| M2 | KILLED | `…transforming_metadata_refused[after_validator]` |
| M3 | KILLED | `test_parent_field_validator_on_identifier_subtree_refused[after]` |
| M4 | KILLED | `test_parent_field_validator_without_identifier_allowed` |
| M5 | KILLED | `test_parent_metadata_on_identifier_subtree_refused[after_validator]` |
| M6, M7, M8 | KILLED | `test_serializer_hooks_refused[computed_field / model_serializer / field_serializer]` |
| M9 | KILLED | `test_model_hooks_refused[wrap_validator]` |
| M10 (refuse after, and refuse every mode) | KILLED | collection fails at registration (startup) |
| M11 | KILLED | `test_before_model_validator_allowed` |
| M12 | KILLED | `test_model_hooks_refused[post_init]` |
| M13 | KILLED | `test_model_hooks_refused[nested_post_init]` |
| M14 | KILLED | 7 tests, `test_compose_identifier_recheck_refuses[*]` |
| M15 | KILLED | `…[copy_nested_event_id, setattr_nested]` |
| M16 | KILLED | `…[none_required]` |
| M17 | KILLED | `…[str_subclass]` |
| M18 (value in message) | KILLED | `…[copy_top, setattr_top, str_subclass, copy_nested_event_id, …]` |
| M19 (re-check after context) | KILLED | `…[copy_top, setattr_top, none_required, …]` (context spy) |

### Checks (actual output summary)
- `make check` before each commit and at the end: ruff "All checks passed!", format "105 files already formatted", mypy "Success: no issues found in 43 source files", pytest `1035 passed, 1 xfailed`, exit 0.
- `git diff main --stat -- tests/golden templates` is empty.
- build: `docker build` not run (no Docker daemon; Dockerfile and dependency files not touched).

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- Orchestrator: comment on spaceM#96 with the PR link, file the `debt` issue for the residuals in plan Assumptions (after-validator rewrite of PlainText leaves; plain-Python overrides such as `model_dump`/`__getattr__`; valid-shaped identifier swaps; correct 007b plan A4).

### Scope self-check
- Could the diff be smaller? No. App code is about +110 / -25 lines in `model.py` plus 2 in `compose.py`; the rest is tests.
- Diff size: app +~130 / -~25; tests +~440 / -~10.

## Attempt 1 follow-up — 2026-12-06

Review follow-ups after both reviews PASSED (appsec 🟢A, 🟢B, 🟢C; reviewer Nits 1 and 2).

### What changed
- `app/registry/model.py`
  - 🟢A `_check_overrides` (called from `_check_hooks`, after the existing hook checks so their messages are unchanged): for every class in the MRO outside `MailData.__mro__`, any own attribute that `pydantic.BaseModel` also has is refused, unless it is in `_OWN_OK` or is a `__pydantic_*__` dunder. Message: `<TYPE>: data model <Class> overrides <name>`. `__getattribute__` and `__getattr__` are covered by the same `hasattr(BaseModel, key)` test (no separate clause needed; a mutant for it survived because it was dead code, so it was removed).
  - 🟢B `recheck_identifiers` first refuses `type(model) is not <registered data class>` (`<TYPE>: data model changed after validation`). Identifier path steps now carry the exact nested class, and each nested value is checked with `type(value) is cls` (same `identifier field event.id changed after validation` message).
  - 🟢C the `extra`/`hide_input_in_errors` check is replaced by `dict(model.model_config) == dict(MailData.model_config)`; message `<TYPE>: data model <where> must not change model_config`.
- Tests: `tests/test_registry.py` (config cases, override cases top and nested), `tests/test_identifier.py` (`none_required_nested`, `foreign_nested`, `test_recheck_refuses_foreign_object`, `upper`, and a parametrised `test_recheck_never_leaks` over `copy_top`, `str_subclass` (rejected value is the caller's real token) and `upper` (token.upper())).
- Adjusted expected message in `test_model_config_checked_top_level` / `_nested` to `must not change model_config` (the old `must keep extra='forbid'` text is gone by design).

### Allowlist (`_OWN_OK`)
Empirically, across the 11 registered types the own BaseModel-named attributes are only: `__abstractmethods__`, `__annotations__`, `__doc__`, `__hash__`, `__module__`, `__pydantic_*__`, `_abc_impl`, `model_config`. `_OWN_OK` also holds the appsec names (`model_fields`, `model_computed_fields`, `__qualname__`, `__class_vars__`, `__private_attributes__`, `__signature__`, `__parameters__`, `__orig_bases__`, `__firstlineno__`, `__static_attributes__`, `__dict__`, `__weakref__`) that pydantic/Python set on generic or newer-Python models. All 11 types still register.

### Mutants (each applied alone, targeted tests)
| Mutation | Result |
|---|---|
| `_check_overrides` call removed | killed (10 failed, `test_plain_python_overrides_refused[*]`) |
| exact `type(model)` check removed | killed (`test_recheck_refuses_foreign_object`) |
| nested exact-class check removed | killed (`test_compose_identifier_recheck_refuses[foreign_nested]`) |
| `model_config` check removed | killed (8 failed) |
| `model_config` check reduced to `extra` only | killed (3 failed: strip, coerce, not_frozen) |
| X2: None intermediate treated as OK | killed (`none_required_nested`, also `none_required`) |

### Checks
`make check` (UV_FROZEN=1): ruff "All checks passed!", "105 files already formatted", mypy "Success: no issues found in 43 source files", pytest 1055 passed, 1 xfailed.

## Attempt 2 — 2026-12-06 (orchestrator; delta review REWORK 🟡1)
- `_OWN_OK`: the `__pydantic_*__` prefix allowance is replaced by the exact list of data dunders pydantic 2.14 sets on model classes; its class hooks (`__pydantic_on_complete__`, `__pydantic_init_subclass__`) are refused. `__dict__` / `__weakref__` are allowed only as `types.GetSetDescriptorType` (Python's own slots on a plain mixin).
- Tests: `test_plain_python_overrides_refused[dict_property|on_complete|init_subclass-top|nested]`.
- Mutants: prefix rule restored → 4 failed; slot-descriptor check loosened → 2 failed.
- Side effects (accepted, default-deny): parametrised generic data models are refused (`__class_getitem__`); a no-op `__pydantic_init_subclass__` is refused; a pydantic upgrade that adds a new data dunder fails registration loudly at startup and in tests.
- Residuals for the debt issue: post-hoc module-level assignment to `__pydantic_serializer__` / `__pydantic_decorators__` after the class statement (monkeypatching; no namespace check can see it); valid-shaped identifier swap (Q60); `redefine_no_exclude` (no service template reads the token; R4).
- `make check`: 1061 passed, 1 xfailed.
