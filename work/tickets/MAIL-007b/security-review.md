## Attempt 1

# Security review (appsec-engineer): MAIL-007b, `ticket/MAIL-007b` @ `27867d3`, draft PR mmlabs-online/mail-service#20

## Verdict: **PASS** (no 🔴, no 🟡)

The guest token does not leak through any surface I could reach. The walker hardening closes the spaceM#96 item-3 hole it targets: an `AfterValidator` or a `field_validator` on an `Identifier` field. Three ways to rewrite the token after validation remain. All are defence-in-depth gaps that need deliberate developer code, and `quote(safe='')` limits each one to the path segment after `/guest/`. The findings below are 🟢 hardening only.

Scope: `git diff origin/main...HEAD` after `git fetch origin`, covering `app/registry/{calechip,model}.py`, 4 templates, tests, goldens and the ticket files. I read `ticket.md`, `plan.md`, `consult-security-architect.md`, D10 in `work/decisions.md`, and project `CLAUDE.md` R1–R8.

All probes ran in a throwaway copy (`git archive HEAD` → `/tmp/claude-0/s/800010598047/scratchpad/as7b`, with the venv symlinked). Probe scripts are in `/tmp/claude-0/s/800010598047/scratchpad/probes/{leak,walker,link}.py`. Each run used a fresh `secrets.token_hex(32)`. I made no edits, commits or pushes in the worktree (`git status` is clean). I did not touch `.env*` or `~/.config`, and I did not dump the environment.

In the copy: the full `pytest` run gives **956 passed, 1 xfailed**. The 4 touched test modules give 231 passed.

## What I probed and the results

### 1. Leak surfaces (runtime token, all loggers at DEBUG)
Setup: a root handler at DEBUG, and the `app` logger set to DEBUG explicitly after `create_app`.

| Surface | Token present? |
|---|---|
| `repr` / `str` / `f"{m!r}"` / `__repr_args__` / `__rich_repr__` / `model_copy` repr of the guest model | no |
| `model_dump()`, `mode="json"`, `round_trip=True`, `model_dump_json()` (also round_trip) | no (`exclude=True` holds) |
| `vars(model)`, `pickle.dumps(model)` | yes, as expected; no code path logs these |
| `RenderedMail` repr / str | no |
| `RenderedMail` subject | no |
| `RenderedMail` html and text | yes (only at the button URL, as intended) |
| `dataclasses.asdict(RenderedMail)` | yes. Known; the html/text fields hold it by design |
| Every header of the built `EmailMessage`, all MIME parts included | no |
| `OutboundMail` repr / str / `asdict` | no |
| Console transport send | logs `id` and `type` only |
| Pydantic `ValidationError` for uppercase, 64+`\n`, 63+`\n` and 65-character tokens | `str()` and `repr()` are clean (`hide_input_in_errors`). `.json()` and the default `.errors()` include the input, but both app call sites (`compose.py:40`, `preview/router.py:62`) pass `include_input=False, include_context=False, include_url=False`. |
| `/v1/preview` 200 | token only inside html/text; subject and headers clean; `Cache-Control: no-store` |
| 422 bodies and headers: `type`=token, `data`=token string, `locale`=token, `guest_token=[token]`, member with `guest_token`, malformed JSON containing the token, token in the query string | clean |
| 403 (wrong-app type), 404 (token in the path) | clean |
| 422 for an unknown key whose **name** is the token (top level or inside `data`) | the key name is echoed in `loc`. This is the existing spaceM#94 issue (🟢4 below). |
| 500 from a forced `RuntimeError(token)` | body, headers and log record clean (existing test `test_no_leak_render_exception`) |
| Captured log buffer | the only lines with the token came from **my probe's own httpx client**, which logged URLs I had deliberately built with the token in them. No service logger emitted it. |

### 2. Templates and subject
- No template names `guest_token` or `guest/`, and a test enforces this.
- The subject source holds only `inviter_name` and `event.name`, and the subject renders without `_computed`.
- `<title>` renders `_subject`, so it is token-free.
- The token appears only in `href="{{ c.button_url }}"` (HTML) and the `View & register: {{ c.button_url }}` line (text).

### 3. Link construction
| Origin entry | Guest link |
|---|---|
| `https://h` | `https://h/guest/<T>` |
| `https://h/` | `https://h/guest/<T>` |
| `https://CaleChip.Example.test:8443` | `https://calechip.example.test:8443/guest/<T>` (normalised) |
| `https://[::1]:8443` | correct |
| `https://h/app`, `https://u@h`, `?x`, `#f`, `javascript:`, empty | 503 (fail closed) |

The host comes only from `app_url()`. `quote(token, safe='')` is applied, and the `test_guest_context_quotes_token` test covers it.

### 4. Guest vs member key confusion
- A guest request with any of `org_code` (a value or null), `recipient_name`, `profile_url`, `button_url` or `_computed` gets 422 `extra_forbidden`.
- A member request with `guest_token` gets 422 `extra_forbidden`.
- So a `/{org}/guest/` link cannot be produced, and data cannot shadow `_computed`.

### 5. `inviter_name` injection (subject, headline, footer)
- These inputs get 422 `plain_text_link`: CRLF + `Bcc:`, RFC 2047 `=?`, a domain, a URL, an email address, RLO, ZWSP, U+2028, a fullwidth domain.
- 201 characters gets `string_too_long`.
- `{{ 7*7 }}` renders literally, because data is never template source.
- `<b>&"'` is escaped in HTML.
- No `Bcc` header is ever produced.

### 6. Walker bypasses for `Identifier`
**Refused (correct):**
- `AfterValidator` before or after the marker
- nested `Annotated[GuestToken, AfterValidator]`
- `Optional[Annotated[…]]` and `Annotated[Optional[GuestToken], AfterValidator]`
- an arbitrary object with `__get_pydantic_core_schema__`
- `Field(strict=True)` (foreign metadata)
- a custom `str` subclass type
- `field_validator` in after, before or `"*"` mode
- an inherited `field_validator`
- a parent-class `field_validator("guest_token", check_fields=False)`
- `BeforeValidator` on a parent field holding the nested model

**Registers and can rewrite the value:** see 🟢1 and 🟢2.

### 7. Fixtures and gitleaks
- Every 64-hex string in the diff is the `deadbeef`×8 sentinel or a case variant of it, and there are no high-entropy tokens.
- The only other long hex strings in the repo are existing sha256 values outside the diff.
- gitleaks is not installed here, so I did not run the hook itself.

## Findings

### 🟢1 The `Identifier` metadata allowlist uses `isinstance`, so subclasses get through
- **Where:** `app/registry/model.py:90-95` (`_IDENTIFIER_METADATA`) and `:119`.
- **Evidence:** both of these register, and the validated value becomes `token + "/../evil"`:
  - `class EvilMaxLen(annotated_types.MaxLen)` with its own `__get_pydantic_core_schema__`
  - `class EvilMarker(_IdentifierMarker)` overriding `__get_pydantic_core_schema__`

  A `StringConstraints` subclass also registers. In my probe it did not rewrite the value, but it is the same isinstance gap.
- **Risk:** low. It needs deliberate code, and `quote(safe='')` still keeps the host and the `/guest/` prefix fixed. But the guard's own comment promises it refuses "any object with its own core schema".
- **Fix:** match exact types:
  ```python
  if not all(type(m) in _IDENTIFIER_METADATA for m in metadata):
  ```
  Add the two subclass cases to `test_identifier.py::test_identifier_with_transforming_metadata_refused`.

### 🟢2 Model-level hooks can still rewrite an identifier after field validation
- **Evidence:** each of these registers.

  | Hook | Probe result |
  |---|---|
  | `model_validator(mode="after")` calling `object.__setattr__(self, "guest_token", …)` | registers; value rewritten |
  | `model_validator(mode="wrap")` | registers; value becomes `x/../y` (no longer matches the pattern) |
  | `model_post_init` override | registers; value rewritten |
  | `AfterValidator` on a **parent** field holding the nested model (`m.model_copy(update={"guest_token": "zz"})`) | registers; value replaced with `zz` (no longer matches the pattern) |

  A `model_validator(mode="before")` also registers, but harmlessly: the field constraints still run afterwards.
- **Why it is not 🟡:** D10 explicitly allows after-mode `model_validator`s that only compare fields, and the walker cannot tell a compare from a rewrite. `quote(safe='')` confines any rewrite to the path segment after `/guest/`.
- **Fix:**
  - Make the sink check its own invariant. In `app/registry/calechip.py:98-104`, have `guest_context` re-check the token before building the link:
    ```python
    _GUEST_TOKEN_RE = re.compile(r"[0-9a-f]{64}")
    ...
    if _GUEST_TOKEN_RE.fullmatch(data.guest_token) is None:
        raise ValueError("invalid guest token")  # fixed text, never the value (R1)
    ```
  - Optionally have the walker also refuse, on any model that has identifier fields, `model_validator(mode="wrap")`, a `model_post_init` override, and After/Wrap validators on fields typed as a `MailData` subclass.
  - If this is out of scope, record it as a residual on spaceM#96 (or as a new `debt` issue) rather than marking item 3 fully closed with no note.

### 🟢3 `exclude=True` can be undone by a serializer hook
- **Evidence:** both of these register and put the token back into `model_dump()`, which is the template and subject context:
  - a `@computed_field` that returns `self.guest_token`
  - a `@model_serializer(mode="wrap")` that re-adds it
- **Current mitigation:** `test_token_excluded_from_dump` and `test_token_in_bodies_not_subject` would catch this for `CalechipInvitationGuestData`.
- **Fix (optional):** have the walker refuse `computed_field`s and `model_serializer`/`field_serializer` decorators on `MailData` models (check `model.__pydantic_decorators__.computed_fields`, `.model_serializers` and `.field_serializers`). No change is needed for this PR.

### 🟢4 A 422 `loc` echoes unknown key names (existing issue spaceM#94)
- **Evidence:** `{"data": {…, "<token>": 1}}` returns a 422 body containing the token as the `loc` key name. It only happens if a caller puts the credential in a key name.
- **Fix:** none in this ticket; it is tracked in spaceM#94.

### 🟢5 Defanged links in `inviter_name` pass `PlainText`
- **Evidence:** `"Click here: evil[.]com"` reaches the subject and headline.
- This is a known limit of `PlainText`, and TS behaves the same. No action.

## Confirmed as correct (no action)
- The C1 walker check correctly scopes `field_validator` refusal to identifier field names and `"*"`, including inherited and `check_fields=False` validators.
- The `GuestToken` pattern `^[0-9a-f]{64}$` with `max_length=64` and the marker matches the DB `CHECK` and TS. `test_guest_token_metadata_pinned` pins it.
- The leak tests are strict enough to fail. They use a runtime `token_hex(32)`; check message, args, `exc_text`, the exception message and `caplog.text`; raise `RuntimeError(token)` in the 500 case; and check 422/500 bodies and headers.

## Follow-ups (out of scope)
- 🟢2 and 🟢3 residuals: record them on spaceM#96 or as a new `debt` issue (`project:mail-service`), unless they are fixed here.
- MAIL-004 (consult R9): the idempotency store must keep a body hash only. `RenderedMail` html/text and `OutboundMail.message` hold the token, so `asdict` and any persistence of the queue count as secret storage.
- calechip side (already debt spaceM#99): the token has no expiry or rotation, and it travels in the URL path to the CDN, access logs and link scanners.
