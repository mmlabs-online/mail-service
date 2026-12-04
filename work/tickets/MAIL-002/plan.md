Status: READY

# Plan — MAIL-002: Mail type registry, Jinja2 renderer, /v1/types and /v1/preview

> Planned 2026-12-04 by planner (claude), batch 2026-12-04-1, first planning. **The split is accepted by default** (see
> Split proposal and question 1 under Assumptions). This plan covers **slice 1**: the registry, renderer, link check,
> `EmailMessage` builder and golden tests, which together form the contract MAIL-003/004/007/008/009 rely on.
> Slice 2 (MAIL-002b: `/v1` router, `GET /v1/types`, `POST /v1/preview`, auth stub) is specified below so it can be
> planned in minutes or folded back in.

## Scope summary
- Ticket goal: "Define how a mail type is declared (data model, templates, link fields, priority, owner app) and render
  it safely, so templates can be added one PR at a time."
- Ticket scope (slice 1 parts):
  - "`MailType` + `register()`; registry keyed by type name; name ↔ owner app key (`<PREFIX>_*`)"
  - "Jinja2 environment with autoescape, HTML + plain-text template per type, layouts `templates/_layouts/{mmlabs,calechip}.html.j2`"
  - "Subject rendering; `EmailMessage` built with UTF-8 headers (refuses CR/LF)"
  - "Link-field check: link fields must start with an allowed origin of the owner app (origins from config until MAIL-006 provides them)"
  - "Golden-test helper (fixed input → snapshot under `tests/golden/`); one example type used by tests only"
- Spec §5: "Naming: `<PREFIX>_<EVENT>`, upper snake case. The prefix maps to exactly one app key in org-admin-api; a
  caller can only send its own prefix." Table: `IDENTITY_*` → `admin`, `CALECHIP_*` → `calechip`, `SIMAP_*` → `simap`.
  "Each type is one Python definition, so schema, template and policy are reviewed together" (`MailType(name, app,
  data, template, layout, subject, link_fields, priority)`). "Every type has a golden test (fixed input → stored snapshot)."
- Spec §4: "Render at enqueue: bad data or a template bug fails the request with 422/500 instead of failing silently later."
- Spec §6: "`details` never contains submitted values, only field paths." §6.1: "`403 type_not_allowed` | type belongs to
  another app"; "`422 unknown_type` / `invalid_data` / `link_not_allowed` | validation".
- Spec §3 R5: "Link fields declared per type and checked against the app's allowed origins. Free text is always escaped
  (Jinja2 autoescape)."
- CLAUDE.md R3: "Every type is one registry entry (Pydantic data model + templates + link fields + priority) with a golden
  render test." R4: "Jinja2 autoescape; link fields only to the caller app's origins; headers built with `EmailMessage`
  (refuses CR/LF)." R1 (no data/link in errors or logs), R6 (config from env, names in `.env.example`), R7 (one error shape).
- Domain focus (`loop.config.md`): "Every value in a template is escaped (Jinja2 autoescape); link fields only to the
  caller app's origins." "Vietnamese names/diacritics in data render correctly (UTF-8 headers and bodies); dates with
  explicit timezone."
- `work/decisions.md`: no entries yet.

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | Registering two types with the same name, or a name whose prefix maps to no app, fails at startup | `tests/test_registry.py` › `test_duplicate_name_rejected`, `test_unknown_prefix_rejected`, `test_create_app_fails_on_bad_registry` (`create_app()` raises `RegistryError`) |
| 2 | Invalid data returns 422 `invalid_data` with field paths only, never values | `tests/test_compose.py` › `test_invalid_data_details_paths_only` (sentinel value absent from body; details exactly `[{"field","reason"}]`), `test_invalid_data_via_http_envelope` (test-only route, 422 envelope) |
| 3 | HTML in a data field is escaped in the HTML part; Vietnamese diacritics render correctly in subject and body | `tests/test_render.py` › `test_html_in_data_escaped_in_html_part`, `test_subject_and_text_not_html_escaped`; `tests/test_message.py` › `test_vietnamese_subject_and_body_roundtrip` (parse `as_bytes()` back, compare) |
| 4 | A link outside the app's allowed origins returns 422 `link_not_allowed` | `tests/test_links.py` table (lookalike host, `@` userinfo, other port, other scheme, empty origins) + `tests/test_compose.py` › `test_link_not_allowed_details_no_url` |
| 5 | `/v1/preview` returns subject, HTML and text; 404 when `APP_ENV=production` | **Slice 2 (MAIL-002b).** Slice 1 provides `compose()` returning `RenderedMail(subject, html, text)`, checked by `test_compose_returns_rendered_mail` |
| 6 | Golden test fails when the rendered output of the example type changes | `tests/test_golden.py` › `test_golden_example_mmlabs`, `test_golden_example_calechip`; reviewer edits one character in `tests/fixtures/templates/example/notice.html.j2` and runs `uv run pytest tests/test_golden.py` → fails; `test_golden_missing_snapshot_fails` |
| 7 | `EmailMessage` built with UTF-8 headers, refuses CR/LF (ticket scope bullet 3) | `tests/test_message.py` › `test_to_with_crlf_raises`, `test_to_with_two_addresses_raises`, `test_subject_crlf_from_data_collapsed` (no injected `Bcc` header) |
| 8 | Image contains the templates (Dockerfile copies only `app/` today) | `docker build .` check; `tests/test_render.py` › `test_templates_dir_has_layouts` |
| — | All checks | `make check` and `docker build .` green |

## Ming verification after merge
None for slice 1 (no endpoint yet). Ticket "Manual: preview the example type in a browser" moves to slice 2 and is
verifiable locally by the reviewer there (`make dev`, `POST /v1/preview`), so it needs no Ming step.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/mail/__init__.py` | Create, empty | Package for the shared contract | **High** |
| `app/mail/types.py` | Create. `Priority(StrEnum)` (`HIGH="high"`, `NORMAL="normal"`) and frozen `RenderedMail` (see Assumptions › Contract). Stdlib imports only | Cross-ticket contract (MAIL-003/004) | **High** |
| `app/mail/apps.py` | Create. `APP_PREFIXES: Final[Mapping[str, str]] = {"IDENTITY": "admin", "CALECHIP": "calechip", "SIMAP": "simap"}` and `APP_KEYS = frozenset(APP_PREFIXES.values())` | Spec §5 table; prefix ≠ app key (`IDENTITY`→`admin`). Leaf module so `config.py` can import it without importing Jinja | **High** |
| `app/registry/__init__.py` | Create. `ALL_TYPES: tuple[MailType, ...] = ()` (per-app modules add theirs in MAIL-007/008/009) and `build_registry(types=None, renderer=None) -> Registry` (reads `ALL_TYPES` at call time) | Scope bullet 1; "fails at startup" | **High** |
| `app/registry/model.py` | Create. `MailData` base, `MailType`, `Registry`, `RegistryError` (see Approach 2) | Scope bullet 1, R3 | **High** |
| `app/render/__init__.py` | Create, empty | Package | **High** |
| `app/render/env.py` | Create. `TEMPLATES_DIR`, `Renderer` (two Jinja environments, template check, render) | Scope bullets 2–3, R4 | **High** |
| `app/render/links.py` | Create. `check_links(model, link_fields, origins) -> list[str]` (failing field paths) and `parse_origin()` shared with config validation | Scope bullet 4, R4, spec §3 R5 | **High** |
| `app/render/compose.py` | Create. `compose(registry, *, caller_app, type_name, data, origins) -> RenderedMail` | The validate→render pipeline MAIL-004 and preview call (architect finding 6) | **High** |
| `app/render/message.py` | Create. `build_email(rendered, *, to) -> EmailMessage` | Scope bullet 3, R4; single owner of `EmailMessage` building | **High** |
| `app/core/errors.py` | Modify. After line 52 add `UnknownTypeError` (422 `unknown_type`), `InvalidDataError` (422 `invalid_data`), `LinkNotAllowedError` (422 `link_not_allowed`), `TypeNotAllowedError` (403 `type_not_allowed`). Lines 85-97: add the four codes to the `ErrorBody.code` description and "invalid_data, link_not_allowed" to the list-shaped `details` text | Spec §6.1 codes; R7 | **High** |
| `app/core/config.py` | Modify. After line 29 add `mail_app_origins: dict[str, list[str]] = Field(default_factory=dict)` (env `MAIL_APP_ORIGINS`, JSON). New `@model_validator(mode="after") _origins_gate` (see Approach 5) | Scope bullet 4 "origins from config until MAIL-006" | **High** |
| `app/main.py` | Modify. `create_app(settings=None, registry=None)`; `app.state.registry = registry or build_registry()` after line 108 | AC1 "fails at startup"; one registry per app instance (not a module global) | **High** |
| `pyproject.toml` | Modify line 6-12: add `"jinja2>=3.1"` | Jinja2 not a dependency yet (architect finding 1) | **High** |
| `uv.lock` | Regenerate with `uv lock` (never hand-edit) | Lockfile for the new dependency | **High** |
| `Dockerfile` | Modify after line 9: `COPY templates ./templates` | Root `templates/` would be missing from the image (architect finding 1) | **High** |
| `.env.example` | Append the name line `MAIL_APP_ORIGINS=` with `printf 'MAIL_APP_ORIGINS=\n' >> .env.example` — **do not open or read the file** (guardrail); `tests/test_env_example.py` verifies it | R6; `test_env_example_covers_every_setting` fails otherwise | No |
| `templates/_layouts/mmlabs.html.j2` | Create. Minimal UTF-8 HTML shell (`<meta charset="utf-8">`, "mmlabs" header, `{% include _content_template %}`, one-line "do not reply" footer). Real look comes with MAIL-008 | Scope bullet 2 | No (Medium) |
| `templates/_layouts/calechip.html.j2` | Create. Same shell with "calechip" header. Real look comes with MAIL-007 | Scope bullet 2 | No (Medium) |
| `tests/conftest.py` | Modify lines 10-25: add `"MAIL_APP_ORIGINS"` to `CONFIG_KEYS`. Add fixtures `test_renderer` (search paths `TEMPLATES_DIR` + `tests/fixtures/templates`) and `example_registry` | Clean env; shared fixtures | No |
| `tests/fixtures/__init__.py` | Create, empty | Package | No |
| `tests/fixtures/example_type.py` | Create. `ExampleData(MailData)` and two test-only types `SIMAP_EXAMPLE_NOTICE` (layout `mmlabs`) and `CALECHIP_EXAMPLE_NOTICE` (layout `calechip`), same data/templates | "one example type used by tests only"; both layouts covered | No |
| `tests/fixtures/templates/example/notice.html.j2`, `notice.txt.j2` | Create. Uses every field, `{% if org_name %}` branch, `<a href="{{ link }}">` | Example templates (never in `templates/`, so never in the image) | No |
| `tests/golden_helper.py` | Create. `assert_golden(name, rendered)`; `UPDATE_GOLDEN=1` rewrites; missing snapshot fails | Scope bullet 6 | No |
| `tests/golden/SIMAP_EXAMPLE_NOTICE.{subject.txt,html,txt}`, `tests/golden/CALECHIP_EXAMPLE_NOTICE.{subject.txt,html,txt}` | Create via `UPDATE_GOLDEN=1 uv run pytest tests/test_golden.py`, then review the content by eye | AC6 | No |
| `tests/test_registry.py`, `tests/test_render.py`, `tests/test_links.py`, `tests/test_compose.py`, `tests/test_message.py`, `tests/test_golden.py` | Create (see Tests) | AC1–AC4, AC6, AC7 | No |
| `tests/test_config.py` | Modify: add the `MAIL_APP_ORIGINS` cases (append at end) | Approach 5 | No |

Estimated size: ~380 lines in `app/` + templates, ~420 test lines.

## Data model / migration
None (M11: no database). In-memory objects only:
- `MailData(BaseModel)`: `model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)`. Every type's data model subclasses it.
- `MailType` (`@dataclass(frozen=True, slots=True)`): `name: str`, `app: str`, `data: type[MailData]`, `template: str` (e.g. `"simap/device_assign"` → `.html.j2` + `.txt.j2`), `layout: Literal["mmlabs", "calechip"]`, `subject: str` (Jinja source, from code only), `link_fields: tuple[str, ...] = ()` (dotted paths), `priority: Priority = Priority.NORMAL`.
- `Registry`: private `dict[str, _Entry]` where `_Entry` holds the `MailType`, the compiled subject template and the cached JSON Schema (`data.model_json_schema(mode="validation")`, used by `/v1/types` in slice 2).

## API contract
None in slice 1 (no route). The error codes it introduces, used by MAIL-002b and MAIL-004:

| Error class (`app/core/errors.py`) | Status | `code` | `details` |
|---|---|---|---|
| `UnknownTypeError` | 422 | `unknown_type` | `null` |
| `TypeNotAllowedError` | 403 | `type_not_allowed` | `null` |
| `InvalidDataError` | 422 | `invalid_data` | `[{"field": "data.device.name", "reason": "string_too_long"}]`: `reason` = pydantic error `type`; never `msg`, `input`, `ctx` or `url` |
| `LinkNotAllowedError` | 422 | `link_not_allowed` | `[{"field": "data.link", "reason": "origin_not_allowed"}]`: no URL, no origin list |

Messages are fixed strings ("Unknown mail type", "Type not allowed for this app", "Invalid data", "Link not allowed").
No message names the type, a field or a value.

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_registry.py` › `test_duplicate_name_rejected` | AC1 |
| `tests/test_registry.py` › `test_unknown_prefix_rejected` (`FOO_BAR`) | AC1 |
| `tests/test_registry.py` › `test_bad_name_format_rejected` (parametrized: `simap_x`, `SIMAP`, `SIMAP__X`, `SIMAP_x`) | name regex |
| `tests/test_registry.py` › `test_app_must_match_prefix` (`SIMAP_X` with `app="calechip"`) | R2 at registration |
| `tests/test_registry.py` › `test_link_field_must_exist_and_be_url`, `test_url_field_must_be_listed`, `test_url_inside_list_rejected` | link-field declaration |
| `tests/test_registry.py` › `test_missing_template_rejected`, `test_bad_subject_syntax_rejected` | templates checked at startup |
| `tests/test_registry.py` › `test_data_must_subclass_maildata` | `extra="forbid"` guaranteed |
| `tests/test_registry.py` › `test_create_app_fails_on_bad_registry` (monkeypatch `app.registry.ALL_TYPES` with a duplicate, `create_app()` raises `RegistryError`) | AC1 "at startup" |
| `tests/test_registry.py` › `test_for_app_sorted_and_filtered`, `test_schema_cached_forbids_extra` (`additionalProperties: false`) | registry queries for slice 2 |
| `tests/test_render.py` › `test_html_in_data_escaped_in_html_part` (`<script>alert(1)</script> & "q"` → `&lt;script&gt;`; no `<script>` in HTML) | AC3 |
| `tests/test_render.py` › `test_subject_and_text_not_html_escaped` (`&` stays `&` in the subject and text) | architect finding 4 |
| `tests/test_render.py` › `test_vietnamese_diacritics_render` (`Nguyễn Thị Ánh`, `Đặng`) | AC3 |
| `tests/test_render.py` › `test_optional_none_branch_renders` (`org_name=None`) | StrictUndefined + optional fields |
| `tests/test_render.py` › `test_context_has_no_settings` (template referencing `settings` raises `UndefinedError`) | context = data only |
| `tests/test_render.py` › `test_templates_dir_has_layouts` | AC8 |
| `tests/test_links.py` › `test_check_links` (parametrized table: allowed exact origin ✓; default port explicit `:443` ✓; `https://calechip.mmlabs.online.evil.com` ✗; `https://calechip.mmlabs.online@evil.com` ✗; `https://u:p@calechip.mmlabs.online` ✗; `http://` for an https origin ✗; other port ✗; other app's origin ✗; no origins configured ✗; `None` optional link skipped ✓; nested `event.link` ✓/✗) | AC4 |
| `tests/test_compose.py` › `test_unknown_type_422` | `unknown_type` |
| `tests/test_compose.py` › `test_foreign_type_403` (`CALECHIP_EXAMPLE_NOTICE` from caller `simap`) | spec §6.1, R2 |
| `tests/test_compose.py` › `test_invalid_data_details_paths_only` (sentinel in a too-long field, in a wrong-type nested field and in an extra key's value; naive datetime) | AC2, R1 |
| `tests/test_compose.py` › `test_invalid_data_via_http_envelope` (test-only route that calls `compose`, like `tests/test_errors.py:21-38`) | AC2 through the R7 envelope |
| `tests/test_compose.py` › `test_link_not_allowed_details_no_url` (sentinel host absent from details/message) | AC4, R1 |
| `tests/test_compose.py` › `test_compose_returns_rendered_mail` (type, app, priority, subject, html, text) | contract; AC5 groundwork |
| `tests/test_compose.py` › `test_rendered_mail_repr_hides_content` (sentinel absent from `repr()`) | R1 |
| `tests/test_message.py` › `test_build_email_parts` (multipart/alternative: text/plain then text/html, both `charset=utf-8`; `To` and `Subject` set; **no `From`**) | AC7, contract |
| `tests/test_message.py` › `test_vietnamese_subject_and_body_roundtrip` (`email.message_from_bytes(msg.as_bytes(), policy=default)` gives the same subject and bodies) | AC3 |
| `tests/test_message.py` › `test_subject_crlf_from_data_collapsed` (data `"x\r\nBcc: evil@example.com"` → one-line subject, no `Bcc` header) | AC7, R4 |
| `tests/test_message.py` › `test_to_with_crlf_raises`, `test_to_with_two_addresses_raises` | AC7, R4 |
| `tests/test_golden.py` › `test_golden_example_mmlabs`, `test_golden_example_calechip` (fixed input: Vietnamese name, `<script>&"` note, aware datetime `+07:00`, link) | AC6 |
| `tests/test_golden.py` › `test_golden_missing_snapshot_fails` (helper on a temp dir without the file raises `AssertionError` when `UPDATE_GOLDEN` is unset) | AC6 |
| `tests/test_config.py` › `test_app_origins_parsed`, `test_app_origins_unknown_app_rejected`, `test_app_origins_bad_origin_rejected` (path, query, userinfo, no host), `test_app_origins_http_only_local_test`, `test_app_origins_error_hides_values` (sentinel origin absent from the error) | Approach 5, R1/R6 |

## Approach
1. **Dependency and image.** `uv add jinja2` (updates `pyproject.toml` + `uv.lock`). `Dockerfile`: `COPY templates ./templates`
   (`.dockerignore` does not exclude `templates/`). `TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"`
   resolves to `/app/templates` in the image and to the repo folder locally.
2. **Registry (`app/registry/model.py`, AC1, R2, R3).** `Registry(renderer)`. `register(t)` raises `RegistryError(f"{t.name}: <rule>")`
   (type names and rule names only, no data) when:
   name not matching `^[A-Z][A-Z0-9]*(_[A-Z0-9]+)+$`; duplicate name; prefix (text before the first `_`) not in
   `APP_PREFIXES`; `t.app != APP_PREFIXES[prefix]`; `t.data` not a `MailData` subclass; a `link_fields` path that does not
   resolve through nested `MailData`/`BaseModel` fields to `HttpUrl` or `HttpUrl | None`; an `HttpUrl` field (at any
   depth) not listed in `link_fields`; an `HttpUrl` inside a list/dict/tuple (v1 supports dotted paths only, architect
   risk 4); a template that is missing or has a syntax error (`renderer.check(t)` loads both files); a subject that does
   not compile. `get(name) -> MailType | None`, `for_app(app) -> list[MailType]` (sorted by name), `schema(name)`.
   `build_registry()` registers `ALL_TYPES` (empty in this ticket) in a fresh `Registry(Renderer([TEMPLATES_DIR]))`;
   `create_app` calls it, so a bad registry stops the process at import (`app = create_app()` in `app/main.py:115`).
   Spec §5 sketches a module-level `register(MailType(...))`; this plan uses a registry instance and per-app
   `TYPES` tuples collected in `ALL_TYPES` (architect: "Registry instance, not a module global"), so tests get an
   isolated registry. MAIL-007/008/009 follow the pattern: `app/registry/<app>.py` exports `TYPES`, imported in
   `app/registry/__init__.py`.
3. **Renderer (`app/render/env.py`, AC3, R4).** Two `jinja2.Environment`s on one `FileSystemLoader(search_paths)`,
   both `undefined=StrictUndefined`, `keep_trailing_newline=True`:
   `html_env` with `autoescape=True` (HTML part and layouts), `text_env` with `autoescape=False` (text part and subject;
   `# noqa: S701` with the reason "plain text and a mail header, not HTML"). The context is
   `data.model_dump(mode="python")` plus `_content_template` (pydantic fields cannot start with `_`, so no collision);
   never settings or other globals. HTML = `html_env.get_template(f"_layouts/{layout}.html.j2")` rendered with
   `_content_template=f"{template}.html.j2"` (the layout `include`s it, so the type template does not name its layout).
   Text = `text_env.get_template(f"{template}.txt.j2")` (no text layout in v1). Subject = the compiled
   `text_env.from_string(t.subject)` (source is code, never data; data is never passed to `from_string`), then
   `" ".join(subject.split())` so CR/LF/tab from data can never reach a header as a line break (architect finding 4:
   otherwise `EmailMessage` raises and the request becomes a 500). No date filter in this ticket: dates are typed
   `AwareDatetime` in data models (naive → `invalid_data`); the display format comes with the first real type that
   shows a date (MAIL-007 must match calechip's `formatEventDates`).
4. **Link check (`app/render/links.py`, AC4).** For each path in `link_fields`, walk the validated model; `None` is
   skipped. `parts = urlsplit(str(url))`; reject when `parts.username or parts.password`; key =
   `(scheme, hostname.lower(), port or default_port(scheme))`; allowed when the key equals the key of one of the owner
   app's origins. No `startswith` (architect finding 3). Empty or missing origins for the app → every link rejected
   (fail closed). Returns the failing field paths; `compose` turns them into `LinkNotAllowedError`.
5. **Config (`app/core/config.py`).** `mail_app_origins: dict[str, list[str]]` from JSON env `MAIL_APP_ORIGINS`, e.g.
   `{"calechip": ["https://calechip.mmlabs.online"]}`. `_origins_gate` raises with messages that name
   `MAIL_APP_ORIGINS` only, never a value, when: a key is not in `APP_KEYS`; an origin is not exactly
   `scheme://host[:port]` (no path other than empty, no query, fragment or userinfo); the scheme is `http` outside
   `local`/`test` (https only in staging/production). Not added to `_production_gate` (empty = fail closed; see
   question 2). Malformed JSON already gives a `SettingsError` that names the field only (MAIL-001 security review).
6. **Compose (`app/render/compose.py`).** Order: `registry.get` → `UnknownTypeError`; `t.app != caller_app` →
   `TypeNotAllowedError` (spec §6.1 says 403 for a type of another app; the api consult's anti-enumeration default
   (question 5) is rejected because the spec wins and type names are public in the spec); `t.data.model_validate(data)`,
   catching `ValidationError` → `InvalidDataError(details=[{"field": ".".join(["data", *map(str, e["loc"])]), "reason": e["type"]} for e in exc.errors(include_url=False, include_input=False, include_context=False)])`,
   raised `from None` so no chained exception carries input; `check_links` → `LinkNotAllowedError`; render →
   `RenderedMail`. A template error (e.g. `UndefinedError`) is not caught: it is a bug and becomes the R1-safe 500
   (spec §4 "422/500").
7. **Message (`app/render/message.py`, AC7).** `build_email(rendered, *, to)`: `msg = EmailMessage(policy=email.policy.SMTP)`;
   `msg["To"] = to` (policy raises `ValueError` on CR/LF); then `if len(msg["To"].addresses) != 1: raise ValueError("exactly one recipient")`
   (message without the address); `msg["Subject"] = rendered.subject`; `msg.set_content(rendered.text, charset="utf-8", cte="quoted-printable")`;
   `msg.add_alternative(rendered.html, subtype="html", charset="utf-8", cte="quoted-printable")`. No `From`,
   `Date` or `Message-ID` (see Contract). Never logs.
8. **Errors (`app/core/errors.py`).** The four classes subclass `UnprocessableError` / `PermissionDeniedError` and only
   override `code` (and fixed messages), so the existing `_app_error_handler` renders them (R7).
9. **Golden (`tests/golden_helper.py`, AC6).** Snapshots of `subject`/`html`/`text`, not MIME bytes (random
   boundaries). Read/write as UTF-8, exact comparison. `UPDATE_GOLDEN=1` writes and passes; otherwise a missing file
   fails with "run UPDATE_GOLDEN=1 …". Fixed input: `recipient_name="Nguyễn Thị Ánh"`,
   `note='<script>alert(1)</script> & "quoted"'`, `link="https://simap.example.test/devices/23"` (with origins for
   `simap`/`calechip` passed to `compose`), `starts_at=2026-12-04T09:00:00+07:00`, `org_name=None` for one of the two.
10. Run `make check` and `docker build .`.

Rules: R1 (no value in errors, `repr=False`, `hide_input_in_errors`, `from None`), R2 (prefix↔app at registration and
in `compose`), R3 (one entry per type + golden), R4 (autoescape, origin check, `EmailMessage`), R6 (new key in
`.env.example`, gate messages name keys only), R7 (envelope via existing handler), R8 (only files listed).

## Specialist input used
software-architect (`consult-software-architect.md`):
- Adopted: findings 1–4 and 6; layout `app/mail/types.py` + `app/registry/` + `app/render/{env,links,compose,message}.py`;
  registry instance in `create_app`; registration checks; `invalid_data` from `loc`/`type`; whitespace collapse in
  subject; exact scheme+host+port origin match, userinfo rejected, fail closed; golden on subject/html/text with
  `UPDATE_GOLDEN`; jinja2 + Dockerfile change; test types in a test-only registry with a second search path.
- Changed: `APP_PREFIXES` lives in `app/mail/apps.py` (leaf, importable by `config.py`) instead of `app/registry/apps.py`.
  Registry errors are `app/core/errors.py` classes, not `app/registry/errors.py` (one place for error codes).
  Subject: no 200-char cap (data fields already carry `max_length`; a cap is not in scope sources).
- Deferred: finding 5 (per-app base URL for links built from ids) to MAIL-007, which is the first type that needs it.
  Q3 (date filter, `Asia/Ho_Chi_Minh`) to the first type that shows a date. Q4 (text layout) rejected for v1.
  `app/api/caller.py` stub and the routers to slice 2.
- Open questions: Q1 stub identity → slice 2 default `X-Mail-App` (see Split proposal). Q2 origins in the production
  gate → no, fail closed (question 2 below).

api-platform-engineer (`consult-api-platform-engineer.md`):
- Adopted: finding 2/R4 error codes as `UnprocessableError` subclasses, `reason` = pydantic `type`, `field` prefixed
  `data.`, link error carries no URL or origin list; R8 `extra="forbid"` on all data models (its Q2); sentinel tests
  for `invalid_data`; R2/R3/R7 recorded for slice 2.
- Rejected: R1 `api_prefix` setting (MAIL-001 plan already rejected a configurable prefix: "a configurable prefix would
  make the public contract a config value"); slice 2 hard-codes `/v1`. Q5 `unknown_type` for foreign types: spec §6.1
  and MAIL-004's AC require 403 `type_not_allowed`. R5 env map of stub keys: adds a secret-like config key outside
  spec §8 for a stub that MAIL-006 deletes; slice 2 uses the architect's header stub, which 401s in production.
- Deferred: R6 `body.py` port and `MAX_BODY_BYTES` stay with MAIL-004, as MAIL-001's plan assigned them (preview is
  not mounted in production); Q4 no per-type `version`.

## Assumptions
- **Contract MAIL-002 produces (for MAIL-003, MAIL-004, MAIL-007/008/009; the MAIL-003 plan should be checked against it):**
  1. `app/mail/types.py` is owned by MAIL-002 and imports only the stdlib:
     ```python
     class Priority(StrEnum):
         HIGH = "high"
         NORMAL = "normal"

     @dataclass(frozen=True, slots=True)
     class RenderedMail:
         type: str                     # e.g. "SIMAP_DEVICE_ASSIGN"
         app: str                      # owner app key, e.g. "simap"
         priority: Priority
         subject: str = field(repr=False)   # one line, already whitespace-collapsed
         html: str = field(repr=False)
         text: str = field(repr=False)
     ```
     The string values `"high"` / `"normal"` are frozen.
  2. `app/render/compose.py`: `compose(registry, *, caller_app: str, type_name: str, data: Mapping[str, Any], origins: Mapping[str, Sequence[str]]) -> RenderedMail`.
     It raises `UnknownTypeError` (422), `TypeNotAllowedError` (403), `InvalidDataError` (422) or `LinkNotAllowedError`
     (422) from `app/core/errors.py`. The registry is `request.app.state.registry`. The origins come from
     `settings.mail_app_origins` until MAIL-006.
  3. `app/render/message.py`: `build_email(rendered: RenderedMail, *, to: str) -> EmailMessage` is the **only** place
     an `EmailMessage` is built. It sets `To`, `Subject` and a `multipart/alternative` (text/plain, then text/html, UTF-8,
     quoted-printable), with `policy=SMTP`. It raises `ValueError` (no address in the message) on CR/LF or not exactly one
     address. It sets **no `From`, `Date` or `Message-ID`**. Any inline logo or related part (MAIL-008 port of
     org-admin-api) is added here too, never in a transport.
  4. **MAIL-003** owns `app/delivery/` and `OutboundMail(id, type, app, priority: Literal["high", "normal"], to, message: EmailMessage)`
     as its architect consult proposes. It imports nothing from `app.mail`, `app.registry` or `app.render`, so the two
     tickets do not depend on each other. Its transport sets `From` from `MAIL_FROM` when absent (and may add `Date`/`Message-ID`),
     and changes nothing else in the message.
  5. **MAIL-004** is the glue: `rendered = compose(...)` → `msg = build_email(rendered, to=to)` →
     `OutboundMail(id=…, type=rendered.type, app=rendered.app, priority=_PRIORITY[rendered.priority], to=to, message=msg)`
     with `_PRIORITY: dict[Priority, Literal["high", "normal"]] = {Priority.HIGH: "high", Priority.NORMAL: "normal"}`
     (keeps `mypy --strict` exact without making MAIL-003 import MAIL-002). It validates `to` (422) before
     `build_email`, so the `ValueError` there is only a backstop.
  6. Endpoint modules follow the existing `app/modules/<name>/router.py` pattern (`app/modules/health/`). MAIL-004's
     ticket note `app/api/v1/messages.py` should read `app/modules/messages/router.py`, included by the slice-2
     `app/api/v1.py`. This is non-binding for MAIL-004's planner but avoids two layouts.
- **Hotspots** (files other open tickets also edit; expect a rebase for whichever lands second):
  - `app/core/config.py`: MAIL-003 adds the local/test gmail gate (and possibly `MAILPIT_*` keys).
  - `tests/conftest.py`, `CONFIG_KEYS`: MAIL-003 adds keys and an autouse no-SMTP fixture.
  - `.env.example`: MAIL-003 may append keys. Append only; never reorder.
  - `app/main.py`: MAIL-003 adds a lifespan in `create_app`.
  - `pyproject.toml`/`uv.lock`: possible in MAIL-003. Regenerate the lock on rebase, do not merge it by hand.
  - `Dockerfile`: MAIL-010 pins base images by digest (different lines).
- `MAIL_APP_ORIGINS` is a new config key not listed in spec §8. The ticket authorises it ("origins from config until
  MAIL-006"). The orchestrator should record it in `work/decisions.md` if Ming accepts question 2. The deployment
  entry (P5) must set it, or every link-carrying type answers `link_not_allowed`.
- The image now contains `templates/` (Medium-tier files) under `/app/templates`, read-only for `appuser`.
- **Questions for Ming (non-blocking; this plan proceeds with the defaults):**
  1. Split MAIL-002 into this slice and MAIL-002b (`/v1` router, `/v1/types`, `/v1/preview`, auth stub)? Why: the
     whole ticket is about 530 app lines plus about 600 test lines, well over the ~400-line guide for one review
     cycle, in a High-tier PR. **Default: yes, split.** MAIL-004 then depends on MAIL-002b, because it needs the
     caller stub and the `/v1` router.
  2. `MAIL_APP_ORIGINS` (JSON map app key → list of origins) as the interim origin source, not required by the
     production gate (empty = every link rejected)? Why: a new key outside spec §8 (R6), and production would start
     with links failing. **Default: yes, fail closed. MAIL-006 replaces the source. Record as D1 in `work/decisions.md`.**

## Blocking questions
None.

## Split proposal
- **Slice 1 (this plan, MAIL-002):** registry, renderer, layouts, link check, compose, `build_email`, error codes,
  `MAIL_APP_ORIGINS`, golden helper + example types. ACs 1, 2, 3, 4, 6 (+ 7, 8). This is the contract MAIL-003/004/007/008/009 use.
- **Slice 2 (new ticket MAIL-002b, created by the orchestrator: P1, Size S, Areas api/security, Gate plan-approval,
  Depends on MAIL-002; MAIL-004 then depends on MAIL-002b).** Ticket AC5, `GET /v1/types`, the auth stub and the manual
  browser preview. Decisions already taken here:
  - `app/api/v1.py`: `build_v1_router(settings) -> APIRouter(prefix="/v1")` (hard-coded prefix). It includes
    `app/modules/types/router.py`, and `app/modules/preview/router.py` **only when `app_env != "production"`**. In
    production the route is absent and the existing envelope gives 404 `not_found`; it is also absent from OpenAPI.
    `create_app` includes it.
  - `app/api/caller.py`: `get_caller()` dependency → `Caller(app_key)`. Stub: header `X-Mail-App: <app key>` accepted
    only when `app_env != "production"` and the value is in `APP_KEYS`. Missing/unknown → 401 `unauthorized`, same
    body each time. In production → 401 for every request. MAIL-006 replaces the body of `get_caller` only.
  - `GET /v1/types` → `{"types": [{"name", "priority", "link_fields", "schema"}]}` for the caller's app, sorted by name,
    with `schema` from the registry cache. No template paths, no subject source. One schema snapshot test.
  - `POST /v1/preview` with body `{type: str (max 64), data: dict[str, Any]}` (`extra="forbid"`; a malformed body gives
    `validation_error`, bad data gives `invalid_data` from `compose`) → `{subject, html, text}` plus
    `Cache-Control: no-store`. It never accepts `to`, sends nothing and logs no data.
  - Tests: preview OK, preview 404 with `APP_ENV=production` (also absent from `/openapi.json` with docs forced on),
    401 without or with an unknown header, 403 foreign type, types filtered by app.
  - Files: `app/api/__init__.py`, `app/api/v1.py`, `app/api/caller.py`, `app/modules/types/{__init__,router}.py`,
    `app/modules/preview/{__init__,router}.py`, `app/main.py`, `tests/test_types_api.py`, `tests/test_preview_api.py`
    (about 150 app + 180 test lines).
  - Known gap carried over: no request-body size cap until MAIL-004 ports `body.py`. This is acceptable because preview
    is not mounted in production and staging is not public before MAIL-006 (spec §10: "P3 (auth) blocks any public deployment").
- If Ming answers "no split" to question 1: add the slice-2 files and tests above to this plan unchanged. Nothing in
  slice 1 changes.
