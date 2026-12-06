

## Attempt 1

# Security review (appsec-engineer): MAIL-007c, `ticket/MAIL-007c` @ `53b86bd`, draft PR mmlabs-online/mail-service#24

## Verdict: **PASS** (no 🔴, no 🟡)

The PR closes the three gaps from my MAIL-007b review: 🟢1, 🟢2 and 🟢3.
- Every rewrite that breaks an identifier's shape is now caught, either at build time or by the runtime re-check. This held for every bypass I tried, including ones that are new in this review.
- The re-check runs on the only render path, and it runs before the link is built.
- When it fails, the response is a fixed-text 500. The value is not in the body, the headers or the log.
- I found no over-refusal of the registered types.

Some residuals remain, and each one needs deliberate, unusual developer code. Two of them can be closed statically for a few lines, which contradicts the plan's debt item (2) (🟢A, 🟢B below).

Scope:
- Reviewed `git diff origin/main...HEAD` after `git fetch` (`app/registry/model.py`, `app/render/compose.py`, tests, ticket files).
- Read the ticket, plan and impl-log, MAIL-007b `security-review.md`, D5/D10/D11, and the project CLAUDE.md R1–R8.
- All probes ran in a throwaway copy, `/tmp/claude-0/s/800010598047/scratchpad/as7c` (made with `git archive HEAD`, venv symlinked). Full pytest there: **1035 passed, 1 xfailed**.
- Probe scripts are in `/tmp/claude-0/s/800010598047/scratchpad/probes7c2/` (`bypass.py`, `leak.py`, `reexpose.py`, `fixproto.py`, `overrefuse.py`).
- The worktree is untouched (`git status` clean). I read no `.env*` or `~/.config` and did not dump the environment.

## What I probed and the results

### Static refusals at build time (correct)
- `property` shadowing a field, on the subclass or on a mixin placed first in the MRO
- `NewType`, `TypeAliasType` (with or without an `AfterValidator` inside) and an alias wrapping the nested model. These are refused as "not an allowed type", which is safe.
- A union or discriminated union of nested models
- `Annotated[Optional[EventInfo], AfterValidator]`, `Optional[Annotated[EventInfo, AfterValidator]]`, and a `PlainSerializer` on a nested field that holds an identifier
- `extra="allow"` and `extra="ignore"`
- A `model_post_init` from a plain mixin, and a wrap model validator inherited from a non-MailData `BaseModel` mixin
- `Gen[str]`, a generic model used as an identifier field
- `RootModel` cannot be combined with `MailData` at all: pydantic itself refuses `extra`.

### Caught by `recheck_identifiers` (500)
- A default identifier value that is never validated
- A `default_factory` that returns `EventInfo.model_construct(id="../EVIL/x")`
- A class-level `__get_pydantic_core_schema__` that wraps the model schema (a hidden wrap validator)
- An override of `model_validate` that returns `model_construct(...)`
- `frozen=False` with plain assignment, and `revalidate_instances="always"`
- An `AfterValidator` with an info argument on a `PlainText` field that mutates `info.data["guest_token"]` (a static gap the walker cannot see)
- Deleting the identifier attribute
- `Optional[EvilEventInfo]` where the nested model's after validator rewrites `event.id`
- Setting the token to an uppercase value or to `token + "/../x"`

### Rendered (residuals)
| Probe | Result |
|---|---|
| A `__getattribute__` that checks its caller, or counts calls (subclass or plain mixin) | Renders `/guest/..%2FEVIL%2Fx`. This is a time-of-check/time-of-use gap: the re-check and `guest_context` read the attribute separately. → 🟢A |
| A class `__get_pydantic_core_schema__` with a custom `serialization`, a `model_dump` override, or redefining `guest_token` without `exclude=True` | Puts the token back into the template context. The token count went from 1 to 4 in HTML and 1 to 3 in text, and the subject contained it. → 🟢A |
| An after `model_validator` that returns a foreign object with a valid-looking `guest_token` attribute and its own `model_dump` | Renders; the foreign object controls the template context. → 🟢B |
| `model_config` with `str_strip_whitespace=True` (`"  <tok> "` accepted; `org_code=" acme-test\n"` accepted) or `coerce_numbers_to_str=True` (`org_code=12345` accepted) | Renders. This defeats D10's "no stripping, no normalisation" rule, though the result is still a correctly shaped identifier. → 🟢C |
| A rewrite to another valid-shaped value, by any route (core-schema wrap, `model_validate` override, `info.data`, after validator, `org_code` swapped to another valid org) | Renders. Known residual, plan Q60(d). `quote(safe='')` keeps any such value inside its path segment. |

### Failure path (R1, D11)
- I ran a real `create_app` with `/v1/preview` and a fresh `token_hex(32)`. A hook rewrote the token to `token+"/../x"` in one run and to `token.upper()` in another.
- The response was `500 {"error":{"code":"internal_error","message":"Internal Server Error","details":null}}`. No header contained the token.
- I attached a root handler at DEBUG using the app's `_SafeFormatter`, with the `app` logger and its handlers also at DEBUG. It produced one line, `unhandled_exception … exc_type=RegistryError chain=RegistryError frames=…model.py:307 in recheck_identifiers`, with no token.
- The `RegistryError` string, repr and args hold no value, and both `__context__` and `__cause__` are `None`. The `ValidationError` is caught and dropped inside `_valid_identifier`, and the adapter has `hide_input_in_errors=True`.

### Whether the re-check can be skipped
- `compose` is the only place that calls `mail_type.context(...)` or `renderer.render(...)` (checked with grep across `app/`), and the preview router calls `compose`.
- There is no messages route yet, and the dispatcher only sends already-composed mail. MAIL-004 will inherit the re-check through `compose`.
- The re-check sits at `compose.py:48`, before `check_links`, `context` and `render`.

### Over-refusal
- `build_registry()` registers all 11 types.
- These all register: `Annotated[EventInfo, Field(description=…)]`, `Field(title=…)` on a nested field, an identifier with `Field(description, examples, alias)`, a parametrised `Gen[GuestToken]`, and a comparing after validator (`test_compose_recheck_passes_unchanged`).
- The only over-refusal I found is `Annotated[EventInfo, Field(strict=True)]`, refused because of its `Strict` metadata. It is harmless (💭).

## Findings

### 🟢A Plain-Python overrides can re-expose or switch an identifier after the re-check. The plan says these cannot be refused statically; they can.
- **Where:** `app/registry/model.py:147-160` (`_check_hooks`), which only inspects pydantic decorators.
- **Evidence:** the first two "Rendered" rows above. Each needs deliberate code: a `__getattribute__`, a `model_dump` override, or a class-level `__get_pydantic_core_schema__`.
- **Fix:** add this to `_check_hooks`. Pydantic adds `__hash__` itself for frozen models, which is why it is allowed. The fix also refuses non-MailData mixins that define these names. I checked it: no `ALL_TYPES` model is refused, and it catches the `__getattribute__` subclass and mixin, `__get_pydantic_core_schema__`, `model_dump` and `model_validate` probes.
  ```python
  _OWN_OK = {"model_config", "__hash__", "__module__", "__qualname__", "__doc__", "__annotations__",
             "__class_vars__", "__private_attributes__", "__signature__", "__abstractmethods__",
             "__parameters__", "__orig_bases__", "model_fields", "model_computed_fields",
             "__firstlineno__", "__static_attributes__", "__dict__", "__weakref__"}
  for cls in model.__mro__:
      if cls in MailData.__mro__:
          continue
      for key in vars(cls):
          if key in _OWN_OK or (key.startswith("__pydantic_") and key.endswith("__")):
              continue
          if hasattr(BaseModel, key) or key in ("__getattribute__", "__getattr__"):
              raise RegistryError(f"{name}: data model {model.__name__} overrides {key}")
  ```
  Add tests for the `getattribute_caller_aware`, `mixin_plain_getattribute`, `class_core_schema_serializer` and `model_dump_override` cases (from `bypass.py` and `reexpose.py`).
- If this is left out of scope, correct debt item (2) to say a namespace check would close it.

### 🟢B The re-check accepts any object returned by an after validator
- **Where:** `app/registry/model.py:285` (`recheck_identifiers`).
- **Evidence:** probe `after_returns_foreign_object` renders.
- **Fix:** add one line at the top of `recheck_identifiers`:
  ```python
  if type(model) is not self._entries[name].mail_type.data:
      raise RegistryError(f"{name}: data model changed after validation")
  ```
  Recursing into nested model fields with the same check would also cover `event` being swapped for another object.

### 🟢C `model_config` can switch on string normalisation for identifiers (D10)
- **Where:** `app/registry/model.py:168-172`. Only `extra` and `hide_input_in_errors` are checked.
- **Evidence:** the `normalise_*` probes: `str_strip_whitespace` accepts `"  <tok> "` and `" acme-test\n"`, and `coerce_numbers_to_str` accepts `org_code=12345`.
- **Impact:** a near-miss value is repaired instead of refused. No escape is possible, because the stored value still matches the pattern.
- **Fix:** every registered model's config is exactly `{extra: forbid, frozen: True, hide_input_in_errors: True}`, so require that:
  ```python
  if dict(model.model_config) != dict(MailData.model_config):
      raise RegistryError(f"{name}: data model {where} must not change model_config")
  ```
  This replaces the current `extra`/`hide_input` check, and it also pins `frozen=True`.

### 💭 Notes
- **Valid-shaped swap.** Accepted residual (Q60). Keep it in the debt issue.
- **The `info.data` route.** An info-taking `AfterValidator` on a `PlainText` field, or a field validator on a later field, can mutate a sibling identifier without naming it. The walker cannot see this, and only the re-check stops it. Today that is enough for shape, but name it in debt item (1) so nobody relies on the walker alone.
- **`Field(strict=True)` on a nested field holding an identifier.** It is refused although it is harmless. Acceptable under default-deny.

## Follow-ups (out of scope unless taken into this PR)
- Debt issue (`project:mail-service`, linked from spaceM#96): list 🟢A–🟢C if they are not fixed here, along with the valid-shape swap and the `info.data` note. Correct the statement that plain-Python overrides "cannot be refused".
