Status: READY

# Plan — MAIL-002b: /v1 router, GET /v1/types, POST /v1/preview and the caller auth stub

Includes the orchestrator's proposed scope addition: spaceM debt #86 (`PlainText` + registry leaf allowlist), as its
own AC (AC5) and its own commit. Every addition and decision Ming approves in the plan-approval round is listed under
**Blocking questions → approval questions** (numbered, each with a default). The plan is written against those
defaults; it needs no other input, so the status is READY.

## Scope summary
- Ticket goal: "Developers can list their app's mail types with JSON Schema and preview a rendered mail outside production."
- Ticket scope:
  - "`/v1` router wiring in `app/main.py`"
  - "`GET /v1/types`: the caller's own types, sorted, with `model_json_schema`"
  - "`POST /v1/preview` `{type, data}` → subject, html, text; not mounted in production (envelope 404)"
  - "Auth stub per the MAIL-002 plan (**local/test only; refused in production**); replaced by MAIL-006"
- Ticket ACs: "`/v1/types` lists only the caller app's types with a JSON Schema each"; "`/v1/preview` returns subject,
  HTML and text for valid data; 422 codes as in MAIL-002"; "`/v1/preview` and its OpenAPI entry are absent in production
  (404 envelope)"; "The stub never authenticates anyone in production".
- Spec §6.2: "`GET /v1/types` | The caller's own types with their JSON Schema." "`POST /v1/preview` | Render without
  sending (local and staging only; 404 in production)."
- Spec §6: "`details` never contains submitted values, only field paths." §6.1: "`401 unauthorized` | missing, unknown or
  revoked key"; "`403 type_not_allowed` | type belongs to another app"; "`422 unknown_type` / `invalid_data` /
  `link_not_allowed` | validation"; body field `"locale": "en", // optional; reserved, v1 ignores it`.
- Spec §3 R5: "Link fields declared per type and checked against the app's allowed origins. Free text is always escaped."
- MAIL-002 plan, Split proposal (slice 2): `build_v1_router(settings)`, `get_caller()` → `Caller(app_key)`, header
  `X-Mail-App`, `{"types": [{"name", "priority", "link_fields", "schema"}]}`, preview body
  `{type: str (max 64), data: dict[str, Any]}` with `extra="forbid"`, `Cache-Control: no-store`, the file list and tests.
  **Two points change here** (both consults, approval Q2–Q4): the stub works in `local`/`test` only (the Split proposal
  said "`app_env != "production"`", the ticket says "local/test only"; the ticket wins and becomes D4), and the field is
  `data_schema`, not `schema`.
- CLAUDE.md R1 (no data/links in errors or logs), R2 (callers send only their own types), R4 (escape; link fields only
  to the caller's origins), R7 (one error shape). `loop.config.md` Domain focus: "Every value in a template is escaped;
  link fields only to the caller app's origins"; "Vietnamese names/diacritics in data render correctly".
- `work/decisions.md`: D3 — "`MAIL_APP_ORIGINS` … Empty = every link rejected (fail closed)" (preview passes it unchanged).
- spaceM debt #86 (folded in, approval Q1): free-text data fields must not carry URLs / domains past the origin check;
  details per the two consults (API R10–R14, security R-g/R-h).

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | `GET /v1/types` lists only the caller app's types, sorted by name, each with `name`, `priority`, `link_fields`, `data_schema` (JSON Schema); no types → `200 {"types": []}` | `tests/test_types_api.py` › `test_types_lists_only_callers_types`, `test_types_empty_for_app_without_types`, `test_types_data_schema_pinned`, `test_types_does_not_mutate_registry_schema` |
| 2 | `POST /v1/preview` returns `{subject, html, text}` (JSON, `Cache-Control: no-store`) for valid data; 403 `type_not_allowed`, 422 `validation_error` / `unknown_type` / `invalid_data` / `link_not_allowed` as in MAIL-002; never echoes data | `tests/test_preview_api.py` › `test_preview_ok`, `test_preview_foreign_type_403`, `test_preview_unknown_type_422`, `test_preview_odd_type_name_is_unknown_type`, `test_preview_type_too_long_validation_error`, `test_preview_invalid_data_paths_only_no_sentinel`, `test_preview_off_origin_link_no_url`, `test_preview_rejects_to_accepts_locale`, `test_preview_logs_no_data` |
| 3 | `/v1/preview` is mounted only for `APP_ENV` in `local`, `test`, `staging` (positive allowlist); in production `POST` and `GET` give the 404 `not_found` envelope and `/openapi.json` (docs forced on) has no `/v1/preview` | `tests/test_preview_api.py` › `test_preview_absent_in_production`, `test_preview_absent_from_openapi_in_production`, `test_preview_mounted_in_staging` |
| 4 | The stub authenticates only in `local`/`test`. Staging and production return 401 for every request. Every 401 is the identical body `{"error":{"code":"unauthorized","message":"Unauthorized","details":null}}` with `WWW-Authenticate: Bearer`. 401 comes before body validation. The header is not in OpenAPI | `tests/test_caller.py` › `test_stub_401_variants_identical` (missing, unknown, `" simap"`, `"SIMAP"`), `test_stub_refused_in_staging_and_production` (with `X-Mail-App: admin`, missing, unknown → identical bodies), `test_unauthenticated_bad_body_is_401_not_422`, `test_stub_header_not_in_openapi`; `tests/test_startup.py` › `test_import_fails_gmail_when_app_env_unset` (interlock, approval Q9) |
| 5 | (#86) Free-text data fields reject URLs, e-mail addresses, domain names, IP addresses and control/format characters with `invalid_data`, `reason: "plain_text_link"`; the registry refuses any data leaf outside the allowlist and any `PlainText` without `max_length` | `tests/test_plain_text.py` › `test_plain_text_accepts` (table), `test_plain_text_rejects` (table), `test_plain_text_nfkc_and_strip`, `test_plain_text_schema_marker`; `tests/test_registry.py` › `test_leaf_allowlist_refuses` (table), `test_leaf_allowlist_accepts`, `test_plain_text_needs_max_length`, `test_recursive_model_refused`; `tests/test_preview_api.py` › `test_preview_plain_text_link_reason` (end to end) |
| — | Golden snapshots unchanged by the fixture migration | `git diff --stat tests/golden` empty; `uv run pytest tests/test_golden.py` green |
| — | All checks | `make check` and `docker build .` green |

## Ming verification after merge
None. Nothing is deployed (staging and production refuse the stub, D4), and no real type is registered until
MAIL-007/008/009. The parent plan's manual "preview the example type in a browser" step is dropped (API consult Q7):
outside tests there is no type to preview; the API tests cover it and MAIL-007 carries the manual check.

## Files to create / modify
Commit 1 = #86 (`feat: PlainText and registry leaf allowlist (debt #86)`). Commit 2 = router, stub, endpoints
(`feat: /v1 router, GET /v1/types, POST /v1/preview, caller auth stub`). Commit 3 = docs/decisions.

| File | Change | Required because | High path? |
|---|---|---|---|
| `app/mail/text.py` | **C1.** Create. `PlainText = Annotated[str, StringConstraints(strip_whitespace=True), AfterValidator(_check_plain_text), _PlainTextMarker()]`; `_PlainTextMarker` adds `"x-plain-text": true` and a fixed `description` via `__get_pydantic_json_schema__` (keeps `maxLength`; `WithJsonSchema` would drop it); `is_plain_text(annotation_or_metadata) -> bool`. Stdlib + pydantic only | AC5; a leaf module importable by registry and per-app modules | **High** |
| `app/registry/model.py` | **C1.** Replace `_contains_url` / `_url_paths` (lines 62–80) with one default-deny walker `_leaf_paths(model, prefix, name, seen) -> set[str]` (returns HttpUrl paths, raises `RegistryError` on any other leaf); `_check_links` (114–121) uses it; `_is_model` (58–59) becomes "subclass of `MailData`". `register()` order unchanged | AC5; closes the `list[Item]` / `AnyUrl` link hole (security Finding 3) | **High** |
| `tests/fixtures/example_type.py` | **C1.** `recipient_name`, `note`, `org_name` → `PlainText` (`org_name: PlainText \| None = Field(default=None, max_length=100)`) | Fixture must pass the new allowlist (API R14) | no |
| `tests/test_registry.py` | **C1.** `_WithNested.name: PlainText = Field(max_length=100)`; `test_url_inside_list_rejected` match `"allowed type"`; add allowlist tests | AC5 | no |
| `tests/test_message.py` | **C1.** Split `test_subject_crlf_from_data_collapsed` (line 44): CR/LF data is now refused by `PlainText`; keep the subject-collapse backstop via `ExampleData.model_construct(...)` → `registry.renderer.render(...)` → `build_email` | The old input no longer validates; the backstop must stay tested | no |
| `tests/test_plain_text.py` | **C1.** Create. Accept/reject tables, NFKC/strip, schema marker | AC5 | no |
| `app/api/__init__.py` | **C2.** Create, empty | Package (Split proposal) | **High** |
| `app/api/caller.py` | **C2.** Create. `@dataclass(frozen=True, slots=True) class Caller: app_key: str`; `async def get_caller(request: Request) -> Caller` (MAIL-006 replaces the body only) | AC4, R2 | **High** |
| `app/api/schemas.py` | **C2.** Create. Shared request field types `TypeName = Annotated[str, Field(max_length=64)]`, `Locale = Annotated[str, Field(max_length=16)]`, `MailDataIn = dict[str, Any]` — MAIL-004 reuses them | API R9: one definition for preview and messages | **High** |
| `app/api/v1.py` | **C2.** Create. `PREVIEW_ENVS = frozenset({"local", "test", "staging"})`; `build_v1_router(settings) -> APIRouter(prefix="/v1")` includes the types router always and the preview router only when `settings.app_env in PREVIEW_ENVS` | AC3, ticket scope bullet 1 | **High** |
| `app/modules/types/__init__.py` | **C2.** Create, empty | Package | **High** |
| `app/modules/types/router.py` | **C2.** Create. `GET /types`, response models `TypeInfo(name, priority: Priority, link_fields: list[str], data_schema: dict[str, Any])`, `TypesResponse(types: list[TypeInfo])` | AC1 | **High** |
| `app/modules/preview/__init__.py` | **C2.** Create, empty | Package | **High** |
| `app/modules/preview/router.py` | **C2.** Create. `PreviewRequest`, `PreviewResponse`, `POST /preview` | AC2 | **High** |
| `app/main.py` | **C2.** Two lines: `from app.api.v1 import build_v1_router` and `app.include_router(build_v1_router(settings))` after the health router (line 27). Nothing else | Ticket scope bullet 1; hotspot with MAIL-003b (see Assumptions) | **High** |
| `tests/test_caller.py` | **C2.** Create. Stub tests (AC4) | AC4 | no |
| `tests/test_types_api.py` | **C2.** Create | AC1 | no |
| `tests/test_preview_api.py` | **C2.** Create | AC2, AC3, AC5 end to end | no |
| `tests/test_startup.py` | **C2.** Add `test_import_fails_gmail_when_app_env_unset` | Interlock test (approval Q9, security R-d) | no |
| `work/decisions.md` | **C3.** Append D4 (stub local/test only) after Ming approves Q2; also D5 (PlainText rules: Q6–Q8) | Decision log; the Split proposal said otherwise | no |
| `docs/spec-v1.md` | **C3, only if Ming approves Q10.** §5 example (lines 126–136): `str` → `PlainText`, nested `Device(MailData)`, `assigned_at: AwareDatetime` | Spec wins on conflict; flagged per CLAUDE.md | no |

Not touched: `app/core/config.py`, `app/core/errors.py`, `tests/conftest.py`, `.env.example`, `Dockerfile` (keeps the
MAIL-003b overlap to `app/main.py` only). No new config key, no new dependency.

## Data model / migration
None (no database in v1). New data-model contract (AC5) — the registry allowlist for `MailData` fields:

| Leaf (direct field or `X \| None`) | Allowed when |
|---|---|
| `PlainText` | `max_length` set on the field (`annotated_types.MaxLen` in `FieldInfo.metadata`) |
| `HttpUrl` | path listed in `link_fields` (existing rule, messages unchanged) |
| `int`, `bool`, `Decimal`, `date`, `AwareDatetime` | always. Identity check (`is`), not `issubclass`: naive `datetime` (a `date` subclass) is refused — "dates with explicit timezone" (Domain focus) |
| `Literal[...]`, `Enum` subclass | always (values come from code) |
| nested `MailData` subclass | walked recursively; a model already on the current path → `RegistryError("<TYPE>: recursive data models are not supported (<path>)")` |

Everything else — `str`, `constr`, `float`, `datetime`, `AnyUrl`, `AnyHttpUrl`, `EmailStr`, `SecretStr`, `Any`, plain
`BaseModel`, `list`/`tuple`/`set`/`dict` (approval Q8), unions with more than one non-`None` member — raises
`RegistryError("<TYPE>: field <path> must be PlainText or an allowed type")`. A `PlainText` without `max_length` raises
`RegistryError("<TYPE>: PlainText field <path> needs max_length")`. Messages name type and path only, never data.

Detection (verified against the installed pydantic): for a direct field the marker is in `FieldInfo.metadata` and
`annotation is str`; for `PlainText | None` the annotation is `Optional[Annotated[str, …, marker]]` and `MaxLen` stays in
`FieldInfo.metadata`. `Field(max_length=…)` on the optional form is enforced (error type `too_long`).

## API contract
| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| GET | `/v1/types` | — | `200 {"types": [{"name": str, "priority": "high"\|"normal", "link_fields": [dotted path], "data_schema": {JSON Schema}}]}` sorted by name; `{"types": []}` when none | 200, 401 | stub caller (`local`/`test` only) |
| POST | `/v1/preview` (mounted in `local`, `test`, `staging` only) | `{"type": str ≤64, "data": object, "locale"?: str ≤16 (ignored)}`; `extra="forbid"` (so `to` → 422 `validation_error`) | `200 {"subject", "html", "text"}`, `Content-Type: application/json`, `Cache-Control: no-store` | 200, 401, 403 `type_not_allowed`, 422 `validation_error` / `unknown_type` / `invalid_data` (incl. `reason: "plain_text_link"`) / `link_not_allowed`; 404 `not_found` in production (route absent) | stub caller |

- **401** (both routes, every env): body `{"error":{"code":"unauthorized","message":"Unauthorized","details":null}}`,
  header `WWW-Authenticate: Bearer` (same shape MAIL-006 will keep). Raised as `UnauthorizedError("Unauthorized",
  headers={"WWW-Authenticate": "Bearer"})`.
- **Stub** (test-only header, removed by MAIL-006): `X-Mail-App: <app key>` read from `request.headers` (not FastAPI
  `Header()`, so it is not in OpenAPI and a missing header is 401, not 422). Accepted only when
  `request.app.state.settings.app_env in {"local", "test"}` **and** the raw value is in `APP_KEYS` (exact match: no strip,
  no case folding). The env check comes first; in staging/production the header is never read.
- Each route declares `responses=` with `ErrorEnvelope` for its error codes (pattern of `app/modules/health/router.py:17`).
- `data_schema` is the registry's cached schema, returned as `copy.deepcopy(...)`. Class names of `MailData` models become
  `title`/`$defs` in it: treat them as contract in `app/registry/<app>.py` (MAIL-007/008/009).
- New contract reason value: `plain_text_link` in `invalid_data.details[].reason`, also stated in the `x-plain-text`
  description of every `PlainText` property in `data_schema`.

## Tests to write
| Test (file › name) | Covers |
|---|---|
| **Commit 1** | |
| `tests/test_plain_text.py` › `test_plain_text_accepts` (parametrized) | Pass: `Nguyễn Thị Ánh`, `Đặng Nguyễn Thị Ánh`, `v1.2`, `9.00`, `3.5`, `…`, `J.R.R. Tolkien`, `e.g. this`, `St. Louis`, `U.S.A.`, `Note: hello`, `9:00`, `Data: x`, `a @ b`, `@handle`, `hxxp evil[.]com`, `<script>alert(1)</script> & "quoted"` (escaping is the template's job) |
| `tests/test_plain_text.py` › `test_plain_text_rejects` (parametrized, each → error type `plain_text_link`) | `https://evil.example/reset`, `hxxps://x` (`://`), `evil.example`, `EVIL.COM`, `www.evil`, `a@b`, `user@host.vn`, `evil．com` (fullwidth, NFKC), `evil。com` (U+3002), `evil​.com` (Cf), `‮abc` (RTLO), `x\r\nBcc: y`, `line1\nline2`, `a\tb`, `a b` (Zl), `192.168.1.1`, `mailto:x`, `javascript:alert(1)`, `Node.js`, `ASP.NET`, `meet.google.com/abc`, `ví-dụ.vn`, `xn--80ak6aa92e.com` |
| `tests/test_plain_text.py` › `test_plain_text_nfkc_and_strip` | `"  ＡＢＣ  "` → `"ABC"` (validated value is NFKC-normalised and stripped: what is checked is what renders) |
| `tests/test_plain_text.py` › `test_plain_text_error_has_no_value` | sentinel value with a link: `ValidationError.errors(include_input=False)` `msg` is the fixed message, no sentinel |
| `tests/test_plain_text.py` › `test_plain_text_schema_marker` | schema of a model with `PlainText = Field(max_length=5)` and `PlainText \| None` has `maxLength: 5` and `x-plain-text: true` |
| `tests/test_registry.py` › `test_leaf_allowlist_refuses` (parametrized) | `str`, `constr(max_length=5)`, `float`, naive `datetime`, `AnyUrl`, `AnyHttpUrl`, `EmailStr`, `SecretStr`, `Any`, plain `BaseModel` nested, `list[PlainText]`, `list[Item]` with an `HttpUrl` inside, `dict[str, int]`, `tuple[int, ...]`, `int \| PlainText` → `RegistryError` matching `"must be PlainText or an allowed type"` and the path (nested: `event.x`) |
| `tests/test_registry.py` › `test_leaf_allowlist_accepts` | one model with every allowed leaf (`int`, `bool`, `Decimal`, `date`, `AwareDatetime`, `Literal`, `StrEnum`, `PlainText`, `PlainText \| None`, nested `MailData \| None`, listed `HttpUrl \| None`) registers |
| `tests/test_registry.py` › `test_plain_text_needs_max_length` | direct and optional `PlainText` without `max_length` → `RegistryError("… needs max_length")` |
| `tests/test_registry.py` › `test_recursive_model_refused` | self-referencing `MailData` → `RegistryError`, no `RecursionError` |
| `tests/test_registry.py` › existing tests | still green; `test_url_inside_list_rejected` now matches `"allowed type"` |
| `tests/test_message.py` › `test_subject_crlf_from_data_rejected` | `compose` with `recipient_name="x\r\nBcc: evil@example.com"` → `InvalidDataError`, details `[{"field": "data.recipient_name", "reason": "plain_text_link"}]` |
| `tests/test_message.py` › `test_subject_crlf_backstop_collapsed` | `ExampleData.model_construct(...)` with the CR/LF name → `renderer.render` → `build_email`: no `\r`/`\n` in subject, `msg["Bcc"] is None` (backstop kept) |
| `tests/test_golden.py`, `test_render.py`, `test_compose.py` | unchanged and green (fixture values contain no links or edge whitespace) |
| **Commit 2** | |
| `tests/test_caller.py` › `test_stub_ok_in_test_env` | `X-Mail-App: simap` in `test` → 200 on `/v1/types` |
| `tests/test_caller.py` › `test_stub_401_variants_identical` | missing header, `nobody`, `" simap"`, `"SIMAP"` → 401, identical JSON bodies, `WWW-Authenticate == "Bearer"` |
| `tests/test_caller.py` › `test_stub_refused_in_staging_and_production` (parametrized env) | staging (`mail_transport="console"`) and production (full production settings) with `X-Mail-App: admin`, missing, unknown → 401, all three bodies identical |
| `tests/test_caller.py` › `test_unauthenticated_bad_body_is_401_not_422` | no header + well-formed JSON of the wrong shape (`{"type": 1}`) to `/v1/preview` → 401 |
| `tests/test_caller.py` › `test_stub_header_not_in_openapi` | `/openapi.json` text has no `x-mail-app` (case-insensitive) |
| `tests/test_types_api.py` › `test_types_lists_only_callers_types` | simap → `["SIMAP_EXAMPLE_NOTICE"]` only; calechip → its own; fields exactly `name, priority, link_fields, data_schema`; `priority == "normal"`; `link_fields == ["link"]` |
| `tests/test_types_api.py` › `test_types_empty_for_app_without_types` | `admin` → `200 {"types": []}` |
| `tests/test_types_api.py` › `test_types_data_schema_pinned` | `data_schema == registry.schema(...)`; `additionalProperties is False`; `title == "ExampleData"`; `recipient_name` has `maxLength: 100` and `x-plain-text: true`; `link` has `format: "uri"`; no key `template`/`subject` anywhere in the response |
| `tests/test_types_api.py` › `test_types_does_not_mutate_registry_schema` | a deep copy of the cached schema taken before two requests equals it after |
| `tests/test_preview_api.py` › `test_preview_ok` | simap + valid data → 200, keys exactly `subject, html, text`, subject equals `compose(...)` output (Vietnamese intact), `Cache-Control: no-store`, `application/json` |
| `tests/test_preview_api.py` › `test_preview_foreign_type_403` | simap previews `CALECHIP_EXAMPLE_NOTICE` → 403 `type_not_allowed` |
| `tests/test_preview_api.py` › `test_preview_unknown_type_422`, `test_preview_odd_type_name_is_unknown_type` | `SIMAP_NOPE` and `../x` → 422 `unknown_type` (no regex on `type`) |
| `tests/test_preview_api.py` › `test_preview_type_too_long_validation_error` | 65-char type → 422 `validation_error` |
| `tests/test_preview_api.py` › `test_preview_invalid_data_paths_only_no_sentinel` | sentinel in too-long field → 422 `invalid_data`, details paths only, sentinel absent from body |
| `tests/test_preview_api.py` › `test_preview_off_origin_link_no_url` | off-origin link → 422 `link_not_allowed`, URL absent from body (origins passed unchanged) |
| `tests/test_preview_api.py` › `test_preview_plain_text_link_reason` | `note: "see evil.example"` → 422 `invalid_data`, `[{"field": "data.note", "reason": "plain_text_link"}]` |
| `tests/test_preview_api.py` › `test_preview_rejects_to_accepts_locale` | `locale: "vi"` → 200; `to: "a@example.com"` → 422 `validation_error`, address absent from body; `locale` of 17 chars → 422 |
| `tests/test_preview_api.py` › `test_preview_logs_no_data` | `caplog` at DEBUG over a 200 and a 422 request: sentinel absent |
| `tests/test_preview_api.py` › `test_preview_absent_in_production` | production settings + `api_docs_enabled=True`: `POST` and `GET /v1/preview` → 404 `{"error":{"code":"not_found",…}}`; `/v1/types` still routed (401) |
| `tests/test_preview_api.py` › `test_preview_absent_from_openapi_in_production` | same app: `/v1/preview` not in `/openapi.json` `paths`; `/v1/types` is |
| `tests/test_preview_api.py` › `test_preview_mounted_in_staging` | staging app: `/v1/preview` in OpenAPI paths and `POST` → 401 (route exists, stub refuses) |
| `tests/test_startup.py` › `test_import_fails_gmail_when_app_env_unset` | subprocess: `APP_ENV` unset, `MAIL_TRANSPORT=gmail`, `SMTP_PASSWORD=<sentinel>` → non-zero exit, `MAIL_TRANSPORT` in stderr, sentinel absent |

Test apps: `create_app(make_settings(mail_app_origins=ORIGINS, …), registry=example_registry)`; production settings
built in the test file from `PRODUCTION_ENV` (lower-cased keys) plus `api_docs_enabled=True`. `tests/conftest.py` is
not edited.

## Approach
**Commit 1 — #86 (pure logic first, rule 6):**
1. `app/mail/text.py` — `_check_plain_text(value: str) -> str`, in this order:
   1. `value = unicodedata.normalize("NFKC", value).strip()`.
   2. Any character with category `Cc`, `Cf`, `Zl` or `Zp` → reject (single-line: CR, LF, TAB, U+2028/2029; zero-width;
      bidi controls). `Zl`/`Zp` are added to the consults' Cc/Cf so "single-line" holds (approval Q7).
   3. Check copy only: map U+3002 `。` to `.` (NFKC already maps `．` and `｡`→`。`), then `casefold()`.
   4. Reject when any matches: `://`; `www.`; `\w@\w`; a scheme from a fixed list followed by a non-space,
      `\b(?:https?|ftp|file|mailto|javascript|vbscript|data|tel|sms):\S`; a domain-shaped token
      `(?<!\w)(?:[\w-]+\.)+[^\W\d_]{2,24}(?!\w)` (last label 2–24 letters: rejects `Node.js`, passes `v1.2`, `J.R.R.`,
      `e.g.`); a dotted quad `(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?![\d.])`. Compile once at module level.
   5. Reject = `raise PydanticCustomError("plain_text_link", "Plain text only: links, e-mail addresses, domain names and control characters are not allowed")` — fixed message, never the value (security Finding 6b).
   6. Return the normalised value.
   The tables in `test_plain_text.py` are the spec; the implementer may adjust a regex only to make them pass, and
   records any change in impl-log.
2. `app/registry/model.py` — default-deny walker per **Data model** above; `_unwrap` (lines 49–55) is reused.
   `_check_links` keeps its two existing messages. The schema is still built with
   `model_json_schema(mode="validation")` and cached.
3. Migrate the fixtures and `test_registry.py`; rewrite the CR/LF test in `test_message.py`. Run
   `uv run pytest tests/test_golden.py` without `UPDATE_GOLDEN`: snapshots must not change (if one does, stop and record
   why in impl-log — expected only if a source literal is NFD).

**Commit 2 — endpoints:**
4. `app/api/caller.py` — `get_caller`: `settings = request.app.state.settings`; if `settings.app_env not in
   ("local", "test")` → 401; `key = request.headers.get("x-mail-app")`; if `key not in APP_KEYS` → 401; return
   `Caller(key)`. One module-level helper builds the 401 so all paths are byte-identical. Nothing is logged; the value is
   never echoed. Docstring: "Test-only stub, removed by MAIL-006 (D4)."
5. `app/modules/types/router.py` — `router = APIRouter(tags=["types"])`;
   `async def list_types(request, caller: Annotated[Caller, Depends(get_caller)]) -> TypesResponse` over
   `registry.for_app(caller.app_key)` with `copy.deepcopy(registry.schema(t.name))`. Explicit `response_model`.
6. `app/modules/preview/router.py` — `PreviewRequest(BaseModel)`: `model_config = ConfigDict(extra="forbid",
   hide_input_in_errors=True)`, `type: TypeName`, `data: MailDataIn`, `locale: Locale | None = None`.
   `async def preview(request, body, response, caller: Annotated[Caller, Depends(get_caller)]) -> PreviewResponse`:
   `compose(request.app.state.registry, caller_app=caller.app_key, type_name=body.type, data=body.data,
   origins=request.app.state.settings.mail_app_origins)`; set `response.headers["Cache-Control"] = "no-store"`; return
   subject/html/text. No `to`, no transport, no logging. `caller_app` only from `get_caller`, never from the body.
7. `app/api/v1.py` — `build_v1_router(settings)`; mount decision made once at build time (route absent, not a runtime
   404, so `GET` is also 404 and OpenAPI has no entry — security Finding 5).
8. `app/main.py` — the two-line include.
9. Tests per the table; `make check`; `docker build .`.

**Commit 3 — records:** D4 (+ D5 if Ming approves Q6–Q8) in `work/decisions.md`; spec §5 example if Q10 is approved.

CLAUDE.md rules: R1 — no data, link, header value or address in errors or logs (sentinel tests); R2 — `caller_app` from
the dependency only, 403 for foreign types (test); R4 — preview passes `mail_app_origins` unchanged, `PlainText` closes
the free-text link gap; R6 — no new config key; R7 — every error through `AppError`/envelope handlers; R8 — only files
above. `mypy --strict`: `Annotated` dependencies, typed response models.

## Specialist input used
api-platform-engineer (`consult-api-platform-engineer.md`):
- Adopted: R1 (stub local/test only, D4), R2 (positive mount allowlist), R3 (`request.headers`, frozen `Caller(app_key)`,
  final `get_caller` signature), R4 (identical 401 + `WWW-Authenticate: Bearer`, exact match), R5 (`data_schema`, explicit
  response model, `{"types": []}`, class names as contract), R6 (no regex on `type`, `Cache-Control: no-store`,
  `extra="forbid"`), R7 (401 before body), R8 (origins unchanged), R9 (shared field types in `app/api/schemas.py`; MAIL-004
  must keep 422→403 order and 401-before-body), R10–R14 (#86 own AC/commit, allowlist, `max_length` required,
  `plain_text_link`, NFKC + Cc/Cf, fixture migration), Q3 `locale`, Q4 fail closed, Q6 single-line, Q7 drop manual step.
- Adjusted: R12 schema marker via `__get_pydantic_json_schema__` instead of `WithJsonSchema` (which would drop
  `maxLength`); the description in the marker documents `plain_text_link` instead of editing `ErrorBody` in
  `app/core/errors.py` (keeps that file out of the diff).

security-architect (`consult-security-architect.md`):
- Adopted: R-a (allowlist env check before reading the header, settings from `app.state`), R-b, R-c, R-d (incl. the
  interlock test), R-e (no `app` / `to` field, JSON only, sentinel + caplog test), R-f (filter by `Caller` only, deep copy,
  no template paths), R-g (default-deny leaf allowlist; containers refused, Q8), R-h core (NFKC, Cc/Cf, single-line,
  `://`, `www.`, domain tokens, `plain_text_link`, fixed message), Q4 (debt issue for `APP_ENV`, Q9).
- Adjusted: R-a "in production attach a dependency that always raises" — one `get_caller` whose first check is the env
  allowlist is equivalent and is the single body MAIL-006 replaces. R-h generic scheme regex `\b[a-z][a-z0-9+.-]*:` —
  narrowed to a fixed scheme list followed by a non-space, because the generic form rejects `Note: hello` and `9:00`.
  R-h "`hxxps` should pass" — `hxxps://x` is still rejected by the `://` rule (fail closed); `hxxp evil[.]com` passes.
- Deferred: R-g identifier/token leaf type — no type needs it yet (`guest_token`, `org_code` pass `PlainText`); MAIL-007
  adds one if its data needs it. Finding 4 note (R4/R5 numbering drift in `tests/test_template_guard.py` docstring) —
  outside this plan; orchestrator to open a `debt` issue or fold into a later `/solo`.

## Assumptions
- **Hotspot with MAIL-003b** (planned in parallel; edits `app/main.py` lifespan and adds `transport`/`dispatcher` keyword
  arguments to `create_app`, and edits `app/core/config.py`). This plan's `app/main.py` change is limited to one import
  and one `app.include_router(build_v1_router(settings))` line after `app.include_router(health_router)`; it does not
  touch the `create_app` signature or `config.py`. Whichever lands second rebases; the conflict is at most adjacent lines.
  `tests/test_startup.py` may also be touched by MAIL-003b (append-only here).
- `app/registry/model.py` and `tests/fixtures/example_type.py` are slice-1 files; no other open ticket edits them
  (MAIL-007/008/009 are BACKLOG). The orchestrator changes their `Depends on` to MAIL-002b on `main` (approval Q1).
- One reason code `plain_text_link` covers every `PlainText` rejection, including control characters (as the orchestrator
  specified); the fixed message names all causes.
- `GET /v1/preview` in local/test/staging returns the 405 `method_not_allowed` envelope (route exists for POST only);
  in production 404 for every method.
- Unparseable JSON (not well-formed) to `/v1/preview` without auth returns 422 `validation_error` (`json_invalid`)
  because FastAPI decodes the body before resolving dependencies. It reveals nothing about types or the data contract;
  well-formed JSON of the wrong shape gets 401 (tested).
- `app.modules.types` does not shadow the stdlib `types` module (absolute imports; `app/registry/model.py` keeps
  `import types`).
- Preview is mounted in staging but unusable there until MAIL-006 (stub refuses) — consistent with spec §6.2 and §10
  ("P3 (auth) blocks any public deployment").
- Known gap carried over (ticket): no body-size cap until MAIL-004; preview is not mounted in production.
- After approval the orchestrator: opens the `debt` issue for Q9 (`APP_ENV` image default, `project:mail-service`, P5),
  closes spaceM #86 with the PR link, and updates the board dependencies.

## Blocking questions
None blocking. **Approval questions** for Ming's plan-approval round (the plan follows each default):
1. **Fold spaceM debt #86 into this ticket?** Why: both consults recommend it; it must land before the first real type,
   and the same allowlist closes the `list[Item]`/`AnyUrl` link hole. **Default: yes** — AC5, its own commit (commit 1);
   MAIL-007/008/009 then depend on MAIL-002b; #86 closed with the PR link.
2. **Where does the stub authenticate?** Why: the ticket says local/test, the parent Split proposal said "not production"
   (includes staging, which can send real mail to the allowlist once MAIL-004 lands). **Default: `local`/`test` only;
   staging and production get 401 for every request. Recorded as D4.**
3. **How is preview mounted?** Why: a denylist (`!= "production"`) would mount it for any future env value.
   **Default: positive allowlist `local`, `test`, `staging`.**
4. **Response field name in `/v1/types`?** Why: `schema` shadows `BaseModel.schema` and is vague. **Default: `data_schema`.**
5. **Does preview accept `locale`?** Why: a `/v1/messages` body minus `to` should preview unchanged. **Default: yes,
   optional, ≤16 chars, ignored; `to` stays rejected.**
6. **Are dotted product names (`Node.js`, `ASP.NET`) rejected by `PlainText`?** Why: a generic rule cannot tell them from
   domains; a TLD list is maintenance and its gaps let domains through. **Default: rejected (fail closed); revisit only
   if MAIL-007's real calechip samples fail.**
7. **Is `PlainText` single-line only?** Why: rejecting Cc (and Zl/Zp) blocks line breaks; no spec type needs them.
   **Default: single-line; a separate `PlainTextBlock` only when a real type needs it.**
8. **Containers (`list`/`dict`/`tuple`) in data models in v1?** Why: walking them needs per-item `max_length` and link
   paths with indices; refusing them closes the `list[Item]` link hole outright and no spec type needs one.
   **Default: refuse.** The first type that needs a list adds the walk, with tests.
9. **Image default `APP_ENV=production`?** Why: a forgotten deploy variable would then fail closed. **Default: not in
   this ticket** (touches MAIL-001/010 and the release smoke test); orchestrator opens a `debt` issue for P5; this ticket
   adds the interlock test `test_import_fails_gmail_when_app_env_unset`.
10. **Spec §5 example conflicts with the new rule** (`name: str`, `class Device(BaseModel)`, `assigned_at: datetime`
    would all be refused). Why: CLAUDE.md says the spec wins and conflicts are flagged. **Default: update the §5 example
    in this PR (commit 3, docs, Low) to `PlainText = Field(max_length=…)`, `class Device(MailData)`,
    `assigned_at: AwareDatetime`.**
11. **Size over the ~400-line guide** (see Split proposal). **Default: one PR, three commits** (reviewer and appsec read
    commit 1 and commit 2 separately).

## Split proposal
Estimated change: about 270 app lines (`text.py` ~55, `model.py` net ~+45, `api/` ~75, `types` ~45, `preview` ~50,
`main.py` 2) + about 380 test lines + ~20 docs lines ≈ **650 changed lines**, over the ~400 guide (the High-tier app part
alone is under it). Two options:
- **A (default, approval Q11): one PR, three commits** — commit 1 #86 (~100 app + ~170 test), commit 2 endpoints
  (~170 app + ~210 test), commit 3 records. Saves Ming one High-tier plan gate; both consults recommend it.
- **B: split.** MAIL-002b = commit 2 + its tests (types schema test then pins no `x-plain-text`); new **MAIL-002c** (P1,
  S, Areas api/security, Gate plan-approval, Depends on MAIL-002) = commit 1, and MAIL-007/008/009 depend on MAIL-002c.
  This plan's commit 1 section is then MAIL-002c's plan unchanged.
