Status: READY

# Plan — MAIL-008: Port the 3 identity mail types from org-admin-api with golden tests

Batch `2026-12-05-1`, ticket 1 of 3. **MAIL-008 owns the shared engine changes** used later by MAIL-007 (calechip)
and MAIL-009 (simap). Those pieces are built generically, not just for identity mail (see "Shared engine pieces").

## Scope summary
Ticket `work/tickets/MAIL-008/ticket.md`:
> - Types `IDENTITY_VERIFY_EMAIL`, `IDENTITY_PASSWORD_RESET`, `IDENTITY_ORG_INVITATION`, priority high, owner app `admin`
> - `mmlabs` layout with the inline logo (CID), constant subjects (no user data in headers)
> - Link check as `_checked_link` (http(s) origin with `#token=`)
>
> Technical notes: Generate snapshots by calling org-admin-api's builders with fixed links

`docs/spec-v1.md` §5:
> | `IDENTITY_VERIFY_EMAIL` | `admin` | high | `link` | `verification_message` |
> | `IDENTITY_PASSWORD_RESET` | `admin` | high | `link` | `reset_message` |
> | `IDENTITY_ORG_INVITATION` | `admin` | high | `link`, `app_name`, `org_name?` | `invitation_message` |
>
> Layouts: `templates/_layouts/mmlabs.html.j2` (identity look) and `calechip.html.j2`. Every type has
> a golden test (fixed input → stored snapshot).

§2: "verify email, password reset, org invitation (English, mmlabs look, inline logo)". §10 P4: "3 identity
(golden tests against today's output)". §3 R5: "Link fields declared per type and checked against the app's
allowed origins." CLAUDE.md R1 (no leaks), R3 (one registry entry + golden test), R4 (escape everything; link
fields only to the caller app's origins; headers via `EmailMessage`).
`work/decisions.md` D3 (`MAIL_APP_ORIGINS`, empty = fail closed), D5 (free text is `PlainText` with
`max_length`; `HttpUrl` only in `link_fields`).

Source being ported (read-only), org-admin-api @ `eee8c47`:
`app/modules/email/messages.py:12-264` (copy, theme, `_checked_link` at 60-63, builders at 170-264),
`app/modules/email/sender.py:112` (`add_related`, cid `<logo-text@mmlabs.online>`),
`app/modules/email/assets/logo-text.png` (sha256 `8fe73f9b7f68f0b896bb2af4629cf15aa162b408da9dd7a3d191a2b693f17405`),
ADR-0007 §1–§3 (link format `{origin}/verify-email#token=<token>`; fixed paths on every app; tokens are
`secrets.token_urlsafe(32)` = 43 base64url chars).

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | Each type matches org-admin-api's current subject, text and HTML for the same input | `tests/test_identity.py::test_upstream_parity[*]` (4 cases from `tests/golden/upstream/cases.json`): subject and text byte-identical; HTML byte-identical after the documented entity canonicalisation only (see "Acceptable diffs"). `tests/golden/upstream/SOURCE` names org-admin-api commit + sha256 of `messages.py`. Reviewer may re-run `python3 -I -B tests/tools/gen_identity_golden.py --source /home/user/mmlabs-online/org-admin-api` and see `git status` clean. |
| 2 | A link without `#token=` or with a non-http(s) scheme → 422 | `test_identity.py::test_bad_link_422[*]` (shape failures → `invalid_data`, reason `token_link_invalid`), `::test_non_http_scheme_422[*]` (→ `invalid_data`, reason `url_scheme`), `::test_foreign_origin_422` (→ `link_not_allowed`), `::test_valid_link_200` via `/v1/preview`. |
| 3 | Subjects are constants; no data value appears in any header | `test_identity.py::test_subjects_are_constants` (subject == upstream constant; `jinja2.meta.find_undeclared_variables` of each subject is empty), `::test_no_data_in_any_header` (walks every MIME part's headers of `build_email(...)`). |
| 4 | The logo is attached once as an inline part | `test_message.py::test_inline_logo_attached_once`, `::test_inline_part_only_when_cid_referenced`, `::test_build_twice_one_part_each`; `test_identity.py::test_logo_asset_pinned` (sha256). |

## Ming verification after merge
None for this ticket (no mail can be sent until MAIL-004/MAIL-006). The look of the logo in a real mail client is
checked when org-admin-api switches (P6c) on staging.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/mail/types.py` (12-19) | add `InlinePart(cid, maintype, subtype, data: bytes repr=False)`; `RenderedMail.inline: tuple[InlinePart, ...] = field(default=(), repr=False)` | AC4; shared contract (MAIL-007 can add a calechip part later) | **High** |
| `app/render/assets.py` (new, ~40) | per-layout inline assets: `LAYOUT_INLINE = {"mmlabs": (logo,)}` loaded once at import; fail on missing/empty/>64 KiB/not PNG; `inline_parts(layout, html)` returns parts whose `cid:<cid>` occurs in html | AC4; generic per-layout mechanism | **High** |
| `app/render/compose.py` (44-54) | `inline=inline_parts(mail_type.layout, html)` on `RenderedMail` | AC4 | **High** |
| `app/render/env.py` (40-51) | render subject first, pass `_subject=<line>` into the HTML and text contexts | `<title>` (identity now, MAIL-007 too) | **High** |
| `app/render/message.py` (31-34) | after `add_alternative`, `html_part.add_related(p.data, maintype, subtype, cid=f"<{p.cid}>")` for each `rendered.inline`; docstring updated | AC4 (same MIME tree as org-admin `sender.py:112`) | **High** |
| `app/registry/identity.py` (new, ~90) | data models, `_checked_link` validator, 3 `MailType`s, `TYPES` | ticket scope | **High** |
| `app/registry/__init__.py` (5-8) | exactly one import (`from app.registry import identity`) + one tuple entry (`ALL_TYPES = (*identity.TYPES,)`) | register types | **High** |
| `templates/_layouts/mmlabs.html.j2` | rewrite as the USR-44 shell (see Approach step 3) | spec §5 "mmlabs (identity look)" | no (Medium) |
| `templates/_layouts/assets/logo-text.png` (new, binary) | copy of the org-admin asset, byte-identical | AC4; ships with `COPY templates` (Dockerfile:11) | no (Medium) |
| `templates/identity/_card.html.j2` (new) | macros: icon band, copy block, button, note, ignore line, fallback-link rows (from `messages.py:66-96,131-154`) | shared by the 3 identity templates | no |
| `templates/identity/verify_email.{html,txt}.j2` (new) | content + text part | type | no |
| `templates/identity/password_reset.{html,txt}.j2` (new) | content + text part | type | no |
| `templates/identity/org_invitation.{html,txt}.j2` (new) | content + text part | type | no |
| `tests/conftest.py` (72-75) | exactly one line in `ORIGINS`: `"admin": ["https://admin.example.test"],` | tests | no |
| `tests/golden_helper.py` | add `assert_upstream_parity(name, rendered)` (ignores `UPDATE_GOLDEN`, fails on missing file, canonicalises only `&#x27;`→`&#39;` and `&quot;`→`&#34;` in the upstream HTML) | AC1 without letting mail-service overwrite upstream snapshots | no |
| `tests/tools/gen_identity_golden.py` (new, ~70) | golden generation tool (see Tests) | ticket technical note | no |
| `tests/golden/upstream/*` (new, generated) | `IDENTITY_VERIFY_EMAIL`, `IDENTITY_PASSWORD_RESET`, `IDENTITY_ORG_INVITATION`, `IDENTITY_ORG_INVITATION.no_org` × `{subject.txt,html,txt}`; `cases.json`; `SOURCE` | AC1 | no |
| `tests/golden/SIMAP_EXAMPLE_NOTICE.html` | regenerated (`UPDATE_GOLDEN=1`) for the new mmlabs layout | layout change | no |
| `tests/test_identity.py` (new) | type, link, header, leak, auth, `/v1/types`, parity tests | ACs 1–3 | no |
| `tests/test_message.py` | inline-part tests | AC4 | no |

Nothing else. `tests/golden/CALECHIP_EXAMPLE_NOTICE.*` must stay unchanged (the calechip layout ignores `_subject`).

## Data model / migration
None (no database, M11). Pydantic data models in `app/registry/identity.py`:

```python
_TOKEN_FRAGMENT = re.compile(r"token=[A-Za-z0-9_-]{43}")      # Q1

def _checked_link(url: HttpUrl, path: str) -> HttpUrl: ...    # name kept from messages.py:60 (greppable)

def _token_link(path: str) -> Any:   # Annotated[HttpUrl, AfterValidator(partial(_checked_link, path=path)), Field(description=...)]

class VerifyEmailData(MailData):     link: _token_link("/verify-email")
class PasswordResetData(MailData):   link: _token_link("/reset-password")
class OrgInvitationData(MailData):
    link: _token_link("/accept-invitation")
    app_name: PlainText = Field(min_length=1, max_length=100)
    org_name: PlainText | None = Field(default=None, min_length=1, max_length=100)
```

`_checked_link` rule (on `s = str(url)`, after `HttpUrl` already enforced http/https, host, ≤ 2083 chars):
`base, sep, fragment = s.partition("#")`; reject unless `sep` and `_TOKEN_FRAGMENT.fullmatch(fragment)`,
`"?" not in base`, and `urlsplit(base)` has `path == <type path>` and no username/password. On failure raise
`PydanticCustomError("token_link_invalid", "<fixed text, no value>")` (R1, same pattern as `PlainText`
`app/mail/text.py:49-50`). The registry walker accepts this: `Annotated[HttpUrl, AfterValidator]` keeps
`info.annotation is HttpUrl` (`app/registry/model.py:92-104`), so `link` must be in `link_fields` (it is).
The origin check (`app/render/links.py:38-61`) stays as the second layer, unchanged.

`MailType`s: `template="identity/verify_email"|"identity/password_reset"|"identity/org_invitation"`,
`layout="mmlabs"`, `link_fields=("link",)`, `priority=Priority.HIGH`, `app="admin"`, `subject` = the literal
upstream constant (`messages.py:28-30`; `"You're invited to an organization"` has no `{{ }}`).

## API contract
No new endpoint and no change to the error shape. Visible effect for caller `admin`:

| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| GET | `/v1/types` | — | 3 entries sorted by name: `IDENTITY_ORG_INVITATION`, `IDENTITY_PASSWORD_RESET`, `IDENTITY_VERIFY_EMAIL`; `priority: "high"`, `link_fields: ["link"]`, schema `additionalProperties: false`, `link` `format: uri` with a description stating the fixed path and `#token=` rule; `app_name`/`org_name` `x-plain-text`, `maxLength: 100`; `org_name` not required | 200, 401 | caller app `admin` (D4 stub in local/test) |
| POST | `/v1/preview` | `{type: IDENTITY_*, data}` | `{subject, html, text}` | 200; 403 `type_not_allowed` (caller ≠ `admin`); 422 `invalid_data` `{field:"data.link", reason:"token_link_invalid" \| "url_scheme" \| "missing"}`; 422 `link_not_allowed` `{field:"data.link", reason:"origin_not_allowed"}` | same |

`POST /v1/messages` does not exist yet (MAIL-004); it will reuse `compose`, so the same contract applies.

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_identity.py › test_registry_has_identity_types` | `build_registry()` (real `ALL_TYPES`, real templates) registers the 3 types; app `admin`, priority high, layout `mmlabs`, `link_fields == ("link",)` |
| `› test_upstream_parity[verify, reset, invitation, invitation_no_org]` | AC1: render each `cases.json` case via `compose` (origins = conftest `ORIGINS`) and `assert_upstream_parity` |
| `› test_subjects_are_constants` | AC3: subject == upstream constant; no undeclared variables in the subject source |
| `› test_no_data_in_any_header` | AC3: invitation with PlainText-valid sentinels (`app_name="Sentinel App Qx7"`, `org_name="Sentinel Org Zk9"`) + sentinel token; for every part in `build_email(r, to="a@example.com").walk()`, no header value contains the token, link, host, app or org name; `To` is the address only |
| `› test_bad_link_422[...]` | AC2 / Q1, each → 422 `invalid_data` `token_link_invalid`: no fragment; `#token=` empty; 42 and 44 char token; token with `.` or `%`; `#a#token=…`; `#token=…&next=x`; `?next=/x#token=…`; `?#token=…`; wrong path (verify link on reset type); trailing slash; bare origin; `/./verify-email` is accepted only because `HttpUrl` normalises it (assert accepted, documents behaviour); userinfo `https://u:p@…` |
| `› test_non_http_scheme_422[javascript, ftp, mailto, data]` | AC2: 422 `invalid_data` reason `url_scheme` |
| `› test_foreign_origin_422` | valid shape, unregistered origin → 422 `link_not_allowed` |
| `› test_valid_link_200` | `/v1/preview` as `X-Mail-App: admin` → 200, `Cache-Control: no-store` |
| `› test_token_never_leaks_on_422` | body of each 422 above and `caplog` text contain neither the token nor the link (sentinel token) — R1 |
| `› test_other_app_gets_403[3 types]` | `X-Mail-App: simap` → 403 `type_not_allowed` (R2) |
| `› test_invitation_field_rules[...]` | `app_name` `""`/101 chars/`Foo.js` → 422 (`string_too_short`/`string_too_long`/`plain_text_link`); `org_name` `""` → 422; `org_name` null/omitted → OK and no org text in html/text; extra key → `extra_forbidden`; missing `link` → `missing` |
| `› test_types_admin_contract` | `/v1/types` for `admin` as in the API contract table (targeted assertions, not a full JSON snapshot) |
| `› test_logo_asset_pinned` | `templates/_layouts/assets/logo-text.png` sha256 == `8fe73f9b…7405`; equals `SOURCE`'s recorded logo sha |
| `tests/test_message.py › test_inline_logo_attached_once` | AC4: `alternative[text/plain, related[text/html, image/png]]`; exactly one `image/png` and one part with `Content-ID` in the whole tree; `Content-ID == "<logo-text@mmlabs.online>"`; disposition `inline`; `get_filename() is None`; bytes == file; html contains `cid:logo-text@mmlabs.online` exactly once |
| `› test_inline_part_only_when_cid_referenced` | calechip example (no cid) → `RenderedMail.inline == ()` and plain `alternative[text, html]` (existing `test_build_email_parts` stays as is) |
| `› test_build_twice_one_part_each` | two `build_email` calls on one `RenderedMail` → one image part each |
| `› test_inline_loader_rejects_bad_asset` | loader in `app/render/assets.py` raises on missing, empty, > 64 KiB and non-PNG files (tmp_path) |
| `tests/test_golden.py` (unchanged code) | `SIMAP_EXAMPLE_NOTICE.html` regenerated; `CALECHIP_*` must not change |
| `tests/test_template_guard.py` (unchanged) | already covers `templates/identity/**` (no `|safe`, `Markup`) |

**Golden generation tool** `tests/tools/gen_identity_golden.py` (stdlib only, not collected by pytest, not run in CI):
- Run: `python3 -I -B tests/tools/gen_identity_golden.py --source /home/user/mmlabs-online/org-admin-api`
  (`-B`: no `__pycache__` is written into org-admin-api; the other repo is only read).
- Loads `<source>/app/modules/email/messages.py` with `importlib.util.spec_from_file_location` under a private
  module name (registered in `sys.modules` before `exec_module`); never imports org-admin's `app` package.
- Fixed cases (single source of truth, written to `tests/golden/upstream/cases.json`, which the test reads):
  token `"test-token-not-real-" + "0" * 23` (43 base64url chars, low entropy for gitleaks); links
  `https://admin.example.test/verify-email#token=…`, `/reset-password#token=…`, `/accept-invitation#token=…`
  (already canonical for `HttpUrl`).
  1. verify; 2. reset; 3. invitation `app_name="Stoktok & <Co>"`, `org_name="Công ty Ánh Dương"` (escaping +
  Vietnamese diacritics, NFKC-stable, no `'`/`"`); 4. invitation `app_name="Calechip"`, `org_name=None`.
- Writes each part with `newline=""` / UTF-8 bytes exactly as returned (upstream HTML has no final newline).
- Writes `SOURCE`: org-admin-api commit (`git -C <source> rev-parse HEAD`), sha256 of `messages.py`, sha256 of
  `assets/logo-text.png`.
- `UPDATE_GOLDEN=1` never touches `tests/golden/upstream/` (guarded in `assert_upstream_parity`).

## Approach
1. **Asset**: `cp /home/user/mmlabs-online/org-admin-api/app/modules/email/assets/logo-text.png templates/_layouts/assets/`; check sha256.
2. **Engine (High paths)**, in this order, each with its tests:
   - `app/mail/types.py`: `InlinePart` (frozen, slots, `data` `repr=False`), `RenderedMail.inline` default `()`.
   - `app/render/assets.py`: `ASSETS_DIR = TEMPLATES_DIR / "_layouts" / "assets"`; `load_inline(path, cid, subtype)`
     with the checks; `LAYOUT_INLINE: Final[Mapping[str, tuple[InlinePart, ...]]] = {"mmlabs": (logo,)}` (only the
     mmlabs logo now; a calechip entry is one more line for MAIL-007); `inline_parts(layout, html)`. Import-time
     load means a missing asset stops startup (`app.main` → routers → `compose`).
   - `app/render/env.py::render`: compute `line` first, then render HTML with `**context, _subject=line,
     _content_template=…` and text with `**context, _subject=line`. Field names cannot start with `_` in
     pydantic, so `_subject` cannot collide with data. Do **not** add `_app_url` (MAIL-007 owns it).
   - `compose.py`: `inline=inline_parts(mail_type.layout, html)`.
   - `message.py`: if `rendered.inline`: `html_part = msg.get_body(preferencelist=("html",))` (raise
     `RuntimeError` if None, as `sender.py`), then `add_related` per part. No filename, no remote images.
3. **mmlabs layout** (`templates/_layouts/mmlabs.html.j2`), byte-for-byte the shell of `messages.py:106-167`:
   - first lines: `{%- set _mail = namespace(preheader="") -%}` and
     `{%- set _body %}{% include _content_template %}{% endset -%}` (content is rendered first so it can set the
     preheader; the include mechanism the renderer uses is unchanged, so MAIL-009 and the fixture type keep working;
     verified with Jinja 3.1.6 in a scratch run: namespace assignment from an included template works and the
     captured block is autoescape-safe, no `|safe` needed);
   - `lang="en"`, `<title>{{ _subject }}</title>`, style block, body, then
     `{% if _mail.preheader %}<div style="display:none;…">{{ _mail.preheader }}</div>{% endif %}`
     (upstream always has one; types without a preheader omit it);
   - logo row `<img src="cid:logo-text@mmlabs.online" width="150" alt="mmlabs" …>` (exactly once), the white
     card frame `<tr><td class="card" …>` + `{{ _body }}` + `</td></tr>`, footer (mmlabs / tagline /
     mmlabs.online); "Do not reply" line removed (not in upstream). File ends without a final newline.
   - The `_mail.preheader` convention and `_subject` are generic: any layout may use them (MAIL-007 may).
4. **Identity templates**: `templates/identity/_card.html.j2` macros port `_button`, `_copy_block`, `_note`, the
   icon band (`messages.py:131-137`) and fallback-link rows (`146-154`) with theme constants (mint / sky /
   gold-light, `messages.py:55-57`; icons written as the same literal entities). Each content template:
   sets `_mail.preheader` (invitation: expression `"You're invited to join an organization on " ~ app_name ~ "."`,
   autoescaped), opens `<table role="presentation" …>`, emits the rows, closes `</table>` with **no final
   newline** (the layout continues with `</td></tr>` on the same line). Copy strings are the upstream constants
   verbatim (`messages.py:170-264`); `app_name`/`org_name` only via `{{ }}` (autoescape). Text templates
   reproduce `text = (...)` exactly, ending `mmlabs\n`; invitation:
   `organization{% if org_name %} "{{ org_name }}"{% endif %} on {{ app_name }}.`
5. **Types**: `app/registry/identity.py` as in "Data model"; `app/registry/__init__.py` one import + one tuple entry.
6. **Tests + goldens**: one line in `tests/conftest.py`; run the generator; add `assert_upstream_parity`; write
   tests; `UPDATE_GOLDEN=1 uv run pytest tests/test_golden.py -q` to refresh `SIMAP_EXAMPLE_NOTICE.html` only,
   then confirm with `git diff --stat tests/golden/` that only that file and the new upstream files changed.
7. `make check` and `docker build .` green.

Rules applied: R1 (fixed-text custom error; tokens only in sentinel test data; no new logging), R2 (prefix →
`admin`; 403 test), R3 (one registry entry per type + golden), R4 (autoescape only, template guard, link origin
check kept, constant subjects, `EmailMessage(policy=SMTP)`), R5 (no transport touched; tests use `compose` /
`build_email` only), R8 (org-admin-api only read; follow-ups as debt issues). D5: every leaf is `PlainText` with
`max_length` or `HttpUrl` in `link_fields`. spaceM §3: no secret, no `.env*` read.

### Shared engine pieces (for MAIL-007 / MAIL-009)
- `_subject` in the HTML and text context of every type (MAIL-007 needs it for `<title>`).
- `InlinePart` + `RenderedMail.inline` + `build_email` multipart/related + `LAYOUT_INLINE` keyed by layout:
  generic; only the mmlabs logo is registered now; a part is attached only when the HTML references its cid.
- Optional `_mail.preheader` slot pattern in a layout.
- Not added: calechip `_app_url` (MAIL-007 adds it).

## Acceptable diffs (versus org-admin-api output)
1. HTML entity spelling of the same character: upstream `html.escape` writes `'` → `&#x27;`, `"` → `&quot;`;
   markupsafe writes `&#39;`, `&#34;`. In the fixtures this occurs only in the invitation `<title>` and preheader
   (`You're`). `assert_upstream_parity` canonicalises exactly these two pairs; nothing else is normalised (Q3).
2. Link canonicalisation by `HttpUrl` (lowercase host, default port dropped, `/` added to a bare origin,
   percent-encoding of space/`"`/non-ASCII; IDN → punycode). Fixtures use canonical links; real links
   (`{origin}{fixed path}#token={base64url}`) are already canonical.
3. `PlainText` NFKC + strip on `app_name`/`org_name`; fixtures are NFKC and stripped.
4. Stricter input (422 where upstream rendered): non-fixed path, any query, malformed/empty token, `org_name: ""`,
   names failing `PlainText` (e.g. dotted app names), names > 100 chars, links > 2083 chars.
5. MIME envelope: no `From`/`Date`/`Message-ID` from `build_email` (transport sets them; display name `mmlabs` is a
   transport concern); explicit `charset=utf-8`, quoted-printable bodies. MIME tree is the same as upstream.
6. Fixture snapshot `tests/golden/SIMAP_EXAMPLE_NOTICE.html` changes (new mmlabs layout).
Anything else (whitespace, attribute order, missing newline) is a port bug.

## Specialist input used
api-platform-engineer (`consult-api-platform-engineer.md`):
- Adopted: models in `app/registry/identity.py` exporting `TYPES`; `AfterValidator` on `HttpUrl` with a fixed
  `PydanticCustomError`; keep the name `_checked_link`; `app_name` 1..100, `org_name` null-or-1..100 (Open Q3/Q4);
  macros instead of `extends`; `_subject` in context (rec. 2); `RenderedMail.inline`, attach only when the cid is
  referenced (rec. 3); upstream snapshots in `tests/golden/upstream/` + `SOURCE`, never rewritten by
  `UPDATE_GOLDEN` (rec. 4); acceptable-diff list (rec. 5); `/v1/types` contract and error-contract tests (rec. 6);
  header and leak tests (rec. 7); logo under `templates/_layouts/assets/`.
- Changed: link rule is the security consult's strict form (Q1), not "fragment starts with `token=`".
  Reason name `token_link_invalid` (covers path/query failures too, which `link_token_missing` would misname).
  Preheader handled with a `namespace` set by the content template, so the layout keeps the upstream position
  (consult left this open). Parity: canonicalise two entity pairs instead of hand-writing `&#x27;` (the `<title>`
  from `_subject` cannot be byte-identical without that).
- Rejected: full JSON snapshot of `/v1/types` (targeted assertions are enough, smaller); optional live parity test
  behind `ORG_ADMIN_API_PATH` (the generator + `git status` covers it; less code).
security-architect (`consult-security-architect.md`):
- Adopted: F2/rec. 1 strict link (fixed path, empty query, no userinfo, `token=[A-Za-z0-9_-]{43}`) — Q1; F6 fixed
  error text; rec. 3 logo as a layout property, loaded once, fail if missing, size cap, constant CID, no filename;
  rec. 4 header walk test; rec. 5 data model; rec. 6 fixtures (reserved origin, low-entropy 43-char token,
  escaping case, `None` org case, commit recorded, no CI dependency on org-admin-api); rec. 7 priority from
  registry only + 403 test, `app/api/caller.py` untouched; F1 → proposed D9 (Q2).
- Changed: constant subject enforced by a test (`jinja2.meta`) rather than a registry flag: MAIL-007/009 subjects
  carry data, and a new `MailType` field would be a shared-contract change for one prefix. Logo path
  `templates/_layouts/assets/` instead of `templates/_assets/` (assets sit next to the layout they belong to);
  attach via a per-layout map, not `layout == "mmlabs"` inside `build_email` (MAIL-007 genericity).
- Deferred to debt issues (rec. 8, F5, F7, F9): see Assumptions.

## Assumptions
- **Hotspots** (batch `2026-12-05-1`, all PLANNING): `app/registry/__init__.py` (`ALL_TYPES`) and
  `tests/conftest.py` (`ORIGINS`) are edited by MAIL-007/008/009; this plan keeps its edit to one import + one tuple
  entry and one `admin` line so rebases are trivial. MAIL-007 builds on this branch's renderer changes
  (`env.py`, `types.py`, `assets.py`, `message.py`) after MAIL-008 merges. **MAIL-009 also uses the `mmlabs` layout
  but does not edit it: whichever of MAIL-008 / MAIL-009 merges second regenerates the affected goldens**
  (`UPDATE_GOLDEN=1`, `SIMAP_*` only). MAIL-009's content renders inside the card `<td>`.
- MAIL-003b (DONE, PR #15) does not touch `RenderedMail`, `compose` or `build_email`; `OutboundMail` carries the
  `EmailMessage` built by `build_email`, so the inline part reaches every transport (`_prepare_headers` only sets
  headers).
- `/v1/preview` echoing the caller's own token is unchanged (local/test only under D4) — Q7.
- `MAIL_APP_ORIGINS["admin"]` in deployment must hold every identity-serving app origin (F1) — Q2/D9; no code.
- Debt issues for the orchestrator to open in the workspace repo (label `debt`, `project:mail-service`; this
  planner edits only `plan.md`):
  1. P6c (org-admin-api): `PlainText` is stricter than `safe_org_name` and app names are unfiltered (dotted names
     → 422 → "permanent" → silent loss); align, or retry once with `org_name=None` when the 422 names `data.org_name`.
  2. P6c: `Idempotency-Key` must be random, never derived from the token.
  3. MAIL-006 / P5: identity origin set = all active apps' registered origins (D9); P5 deployment entry must set
     `MAIL_APP_ORIGINS["admin"]`, else all identity mail fails closed (D3).
  4. MAIL-006: preview returns tokens to the `admin` key once staging preview works (F7) — revisit.
  5. Later: per-app volume guard for high-priority types once real keys exist (F9).

## Blocking questions
None. Questions for Ming (batch approval round; each has a default the implementer uses if not answered):

1. **Link strictness.** Default: strict — path fixed per type (`/verify-email`, `/reset-password`,
   `/accept-invitation`), no query, no userinfo, fragment exactly `token=[A-Za-z0-9_-]{43}`; failures →
   422 `invalid_data` reason `token_link_invalid`; origin check stays `link_not_allowed`. Why: in mail-service the
   whole link comes from the caller, so path/query are otherwise unchecked (an open-redirect page on any allowed
   origin becomes an "official" reset link). Cost: if org-admin-api ever changes token length or paths,
   mail-service needs a release first. Alternatives: (b) fragment starts with `token=`, non-empty (api consult);
   (c) exact port of `_checked_link` (substring `#token=`).
2. **Origin set for `IDENTITY_*` links (security F1).** Default: config only, no code; Ming records D9:
   > **D9 — Identity link origins (2026-12-05, Ming, batch 2026-12-05-1).** `IDENTITY_*` links point at the app
   > the user came from (ADR-0007 §2), so `MAIL_APP_ORIGINS["admin"]` holds the union of the registered origins of
   > every app that serves `/verify-email`, `/reset-password` and `/accept-invitation`, maintained by the deployer
   > until MAIL-006 sources it from org-admin-api as "all active apps' origins". No wildcard and no
   > allow-any-origin mode. Until set, identity mail fails closed (D3).

   Alternative: code — for `admin` types, check against the union of all keys in `MAIL_APP_ORIGINS` (no duplicated
   config, but a special case in `compose`, High).
3. **Parity definition (AC1).** Default: subject and text byte-identical; HTML byte-identical after
   canonicalising only `&#x27;`→`&#39;` and `&quot;`→`&#34;`; upstream snapshots in `tests/golden/upstream/` with
   `SOURCE` (commit + hashes), generated by the committed tool, never by `UPDATE_GOLDEN`, not run in CI.
   Alternative: strict bytes — needs a per-type `<title>` override slot in the layout and hand-written entities.
4. **Logo location and attachment.** Default: `templates/_layouts/assets/logo-text.png`, loaded once at import
   into a per-layout map in `app/render/assets.py`, attached in `build_email` as `multipart/related` only when
   the HTML references `cid:logo-text@mmlabs.online`. Alternative: hardcode `layout == "mmlabs"` in
   `build_email` (simpler, breaks once calechip needs an image).
5. **Change the shared `mmlabs` layout** (`lang="en"`, logo, white card, mmlabs footer, "Do not reply" removed)
   rather than adding a separate identity layout. Default: change `mmlabs` (spec §5 "mmlabs (identity look)");
   MAIL-009 renders inside the card and regenerates its goldens if it merges second.
6. **Field limits.** Default: `app_name` PlainText 1..100; `org_name` PlainText 1..100 or `null` (`""` → 422).
   Dotted app names (e.g. `Foo.js`) will 422 — tracked as debt 1 for P6c.
7. **Preview echoes identity tokens** (security F7). Default: leave as is (local/test only under D4); no spec
   edit now; debt 4 revisits at MAIL-006.
8. **One PR above the ~400-line guide.** Default: one PR (see Split proposal). Alternative: split as proposed.

## Split proposal
Predicted size: ~150 lines `app/**` (High), ~170 lines templates (mostly ported markup), ~300 lines tests + tool,
plus ~350 lines of generated snapshots and one binary — about 620 hand-written changed lines, above the ~400
guide. Recommendation: **do not split** (Q8 default). The engine pieces cannot be golden-verified without a
consumer, MAIL-007 waits on them, and half the size is ported copy that the parity test checks mechanically.
If Ming prefers a split: **slice A** = steps 1–3 + `IDENTITY_VERIFY_EMAIL` (engine, layout, logo, link rule, one
type, generator for all 4 cases); **slice B** = `IDENTITY_PASSWORD_RESET` + `IDENTITY_ORG_INVITATION` (templates,
2 `MailType`s, field-rule tests). This plan covers both; the implementer stops after slice A if told to.
