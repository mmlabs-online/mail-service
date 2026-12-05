<!-- Consult: api-platform-engineer — MAIL-002b (2026-12-04, read-only), saved verbatim -->

# Consult: api-platform-engineer, MAIL-002b

Read: the ticket, `CLAUDE.md`, `.claude/loop.config.md`, spec §0, §5, §6, §8 and §9, `work/decisions.md` (D1–D3), the MAIL-002 plan (Assumptions and Split proposal), MAIL-002 `security-review.md`, spaceM issue #86, and the code in `app/registry/`, `app/render/{compose,env}.py`, `app/core/{errors,config}.py`, `app/mail/apps.py`, `app/main.py` and `tests/fixtures/example_type.py`. I edited nothing.

## Findings

1. **The ticket and the parent Split proposal disagree on where the stub works.**
   - The ticket says "Auth stub … (**local/test only**; refused in production)".
   - The Split proposal says the header is accepted "only when `app_env != "production"`". That includes **staging**.
   - With the proposal's rule, anyone who can reach staging can claim any app with `X-Mail-App`. That covers `/v1/preview` now, and `POST /v1/messages` once MAIL-004 reuses `get_caller`. On staging with `MAIL_TRANSPORT=gmail`, that means real mail to the allowlisted recipients.
   - Spec §9 step 3 ("check the render with `POST /v1/preview` on staging") only needs real auth, which MAIL-006 brings. Until then staging is not public (spec §10: P3 blocks public deployment).

2. **Where preview is mounted is a denylist; the spec states an allowlist.**
   - The Split proposal mounts preview when `app_env != "production"`. Spec §6.2 says "local and staging only".
   - Today this makes no difference, because `app_env` is a `Literal` of four values. But a fifth value (for example `preprod`) would quietly mount preview and turn on the stub.

3. **The stub header would become part of the OpenAPI contract.**
   - If `get_caller` declares `X-Mail-App` as a FastAPI `Header()` parameter, every `/v1` operation advertises it in `/openapi.json`.
   - MAIL-006 then removes it, which shows up as a contract change in any spec diff or generated client.
   - `include_in_schema=False` (or reading `request.headers` directly) keeps the published contract equal to the final one.

4. **The 401 is missing `WWW-Authenticate`.**
   - HTTP requires it on a 401. MAIL-006 will use `Bearer` (spec §6.1).
   - Sending `WWW-Authenticate: Bearer` from the stub now means the 401 shape does not change in MAIL-006. `AppError` already supports `headers=`.

5. **A field named `schema` will clash with Pydantic.**
   - If the response model for `GET /v1/types` names a field `schema`, Pydantic v2 warns that it shadows `BaseModel.schema`.
   - The `pyproject.toml` pytest config has no `filterwarnings`, so this is noise now and an error if someone turns on `-W error` later. It also needs an alias to keep the wire name.

6. **Auth must run before body validation.**
   - FastAPI runs dependencies before it validates the body, so a 401 should come before a `validation_error`. Nothing tests this yet.
   - Without that order, an unauthenticated caller could probe the body contract or type names through 422 responses.

7. **Preview runs the link check. Keep it that way.**
   - `compose()` checks links against `settings.mail_app_origins`. Preview must not bypass that (for example by passing `origins={}` or a permissive map). Otherwise preview would become a way to test phishing renders.

8. **There is nothing to preview locally.**
   - `ALL_TYPES = ()` and the example types are test-only. A manual "preview in a browser" with `make dev` (moved here from MAIL-002) therefore has no type to render until MAIL-007/008/009 land.
   - `GET /v1/types` will return `{"types": []}` in every real environment for now. That is correct, but the tests must use `create_app(registry=…)` with the fixture types.

9. **`Registry.schema()` returns the cached, mutable dict.**
   - The handler must not change it. FastAPI's encoder does not, so this is only a note for the plan, not a code change.

10. **The 403 / 422 order is already right.**
    - `compose()` returns 422 `unknown_type` before 403 `type_not_allowed`, which reveals that a type exists. The security review rated this nil impact.
    - Preview inherits this behaviour, and MAIL-004 must match it.

11. **Folding in #86: assessment.** The API reasons for and against:
    - **For:** MAIL-002b is already High tier, P1 and plan-gated, so folding saves Ming one plan-approval gate. `/v1/types` is where `PlainText` becomes visible to integrators, so the schema is right from first publication. The board lists MAIL-007/008/009 as depending only on MAIL-002, so they are runnable today and #86 is not enforced anywhere.
    - **Against:** it is registry contract (slice-1 material), not API, and it grows the PR from about 150 + 180 lines to about 230 + 280. That is still within the ~400-line review guide.
    - **No contract reason forces either choice.** No real type is published yet, so adding `PlainText` later breaks nobody.
    - **My view:** fold it in, under the conditions in R10–R14.

12. **The `PlainText` design in #86 has gaps.**
    - **"Refuse bare `str`" is a blocklist.** These all get past it: `EmailStr` (auto-linked as mailto), `Any`, `dict[str, …]`, `list[str]` (needs container recursion), `constr`, `SecretStr`, and nested `BaseModel`s that are not `MailData` (today `_is_model` accepts any `BaseModel`).
    - **The custom validator does not show in the JSON Schema** that `/v1/types` publishes. Integrators only find the rule through 422s.
    - **"Domain-like tokens" will have false positives.** Examples: `Node.js`, `ASP.NET`, `v1.2`, `J.R.R.`, `9.00`. Autolinkers such as Gmail's mostly use known TLDs.
    - **Unicode tricks:** fullwidth `．` and ideographic `。` dots, and bidi or zero-width characters (U+202E, U+200B). These can hide a domain from the check or spoof text.

## Recommendations

### Endpoints and stub

- **R1 (AC4, CLAUDE.md R2):** `get_caller` accepts the stub only when `settings.app_env in ("local", "test")`. Staging and production get 401 for every request. Record this as D4 in `work/decisions.md`, since it differs from the Split proposal.
  - Test: the 401 envelope for `staging` and for `production`.
- **R2 (AC3, spec §6.2):** mount preview with an explicit allowlist, `app_env in ("local", "test", "staging")`, not `!= "production"`.
  - Test: absent from `/openapi.json` with `APP_ENV=production` and `API_DOCS_ENABLED=true`, and a `404 not_found` envelope (already in the Split proposal).
- **R3 (contract stability):**
  - Declare the stub header with `Header(alias="X-Mail-App", include_in_schema=False)`, or read it from `request.headers`.
  - Give `get_caller` the signature MAIL-006 will keep: `async def get_caller(request: Request) -> Caller`.
  - Make `Caller` a frozen dataclass with `app_key: str` only.
- **R4 (rule 5, R7):** every 401 is the same body, `{"error":{"code":"unauthorized","message":"Unauthorized","details":null}}`, with header `WWW-Authenticate: Bearer`. Match the header value exactly: no case folding and no stripping.
  - Tests: missing header, unknown value, a valid key with surrounding spaces, and production.
- **R5 (rule 2, AC1):** give `GET /v1/types` an explicit `response_model`: `{"types": [{"name", "priority", "link_fields", "data_schema"}]}`.
  - Use **`data_schema`**, not `schema` (Finding 5). It also says which object it describes.
  - `link_fields` are dotted paths; `priority` is `"high" | "normal"`.
  - An empty list is `200 {"types": []}`, never 404.
  - Add `responses={401: {"model": ErrorEnvelope}}`, following the pattern in `health/router.py`.
  - Keep the one schema snapshot test over the example type. Note in the plan that renaming a `MailData` class changes `title`/`$defs` in the published schema, so treat class names in `app/registry/<app>.py` as part of the contract.
- **R6 (AC2, rule 5):** `POST /v1/preview`:
  - Response: `200 {"subject","html","text"}` with `Cache-Control: no-store`.
  - Declare responses `401`, `403 type_not_allowed`, `422` (`validation_error`, `unknown_type`, `invalid_data`, `link_not_allowed`) with `ErrorEnvelope`.
  - Body model `PreviewRequest(type: str = Field(max_length=64), data: dict[str, Any])` with `extra="forbid"` and `hide_input_in_errors=True`.
  - No regex on `type`. A bad name must be `unknown_type`, the same as MAIL-004, not `validation_error`.
- **R7 (Finding 6):** add a test: no header plus a malformed body → **401**, not 422.
- **R8 (Finding 7, R4):** preview passes `settings.mail_app_origins` to `compose()` unchanged.
  - Test: an off-origin link gives `422 link_not_allowed` with no URL anywhere in the body.
- **R9 (consistency with MAIL-004):**
  - Define `type` and `data` once, for example in `app/modules/preview/schemas.py` or a shared `app/api/schemas.py`, so MAIL-004's `{type, to, locale, data}` reuses the same field definitions and limits.
  - State in the plan that MAIL-004 must keep the 422 → 403 order and the 401-before-body behaviour.

### #86, if folded in

- **R10 (scope):** add it as its own AC ("free-text data fields reject URLs and domain names; the registry refuses any field that is not an allowed type"). Put it in its own commit, so the reviewer and appsec review can read it apart from the router.
  - The orchestrator updates the board: MAIL-007/008/009 depend on **MAIL-002b**.
  - Close #86 with the PR link.
- **R11 (allowlist, not "refuse bare `str`"):** registration walks every field, including `X | None`, `list[...]` and nested models. Each leaf must be one of:
  - `PlainText`
  - `HttpUrl`, only as a declared link field (existing rule)
  - `int`, `bool` or `Decimal`
  - `datetime`/`AwareDatetime` or `date`
  - `Literal[...]` or an `Enum`
  - a nested **`MailData`** subclass, not a plain `BaseModel`

  Anything else raises `RegistryError("<TYPE>: field <path> must be PlainText or an allowed type")`. That message names the path only and never data. This catches `EmailStr`, `Any`, `dict` and `SecretStr` without listing them.
- **R12 (PlainText shape):**
  - Build it as `Annotated[str, StringConstraints(strip_whitespace=True), AfterValidator(_reject_links), _PlainTextMarker(), WithJsonSchema-or-json_schema_extra({"x-plain-text": True, "description": "Plain text; URLs, e-mail addresses and domain names are rejected"})]`.
  - Detect it in the walker through the marker in `FieldInfo.metadata` or the `Annotated` args.
  - **`max_length` is required.** Registration refuses a `PlainText` field without one, so it is enforced and not just a convention.
  - The validator raises `PydanticCustomError("plain_text_link", "…")`. `invalid_data.details[].reason` is then the stable code `plain_text_link`; `compose()` already drops `msg` and `ctx`.
  - Document `plain_text_link` as a reason value in the `ErrorBody` description or the plan, because it is part of the contract.
- **R13 (what `_reject_links` checks):** apply NFKC, then case-insensitive checks. Reject when any of these is found:
  - `://`
  - `www.`
  - `@` between word characters (e-mail addresses)
  - a token `label(.label)+` whose last label is 2–24 **letters**, after first mapping `。．｡` to `.`
  - a dotted-quad IP address

  Also reject control and format characters (Unicode categories `Cc` and `Cf`: CR/LF, U+200B, U+202E…).

  Add a table test of known-good inputs that must pass: Vietnamese names with diacritics, `v1.2`, `9.00`, `3.5`, `…`, `Node.js`.
  - `Node.js` and `ASP.NET` will be **rejected** by the TLD-shaped rule. Accept that false positive as fail-closed, or add a small list of known TLDs. See Q4.
- **R14 (fixtures):** migrate `tests/fixtures/example_type.py` and the `test_registry.py` models (`_WithNested.name: str`) to `PlainText`.
  - Golden snapshots should not change, because the fixture values have no URLs or edge whitespace. If one does change, the reviewer must see why.

## Risks

- **High: staging stub (Finding 1).** If R1 is not adopted, staging gets an unauthenticated send path once MAIL-004 lands. A later "temporary" staging exposure before MAIL-006 makes it real.
- **Medium: false positives (#86).** Real calechip event names or org names containing dotted product names (`Next.js Meetup`) will 422 after MAIL-007. Callers see `invalid_data` with `reason: plain_text_link` on that field, which can be debugged but is a behaviour change for calechip, whose Edge Function today renders anything. Port the real calechip data samples into MAIL-007's tests.
- **Medium: tightening later is a breaking change.** Changing the `PlainText` rule after consumers integrate is a contract change (the "tighten validation" column in the compatibility table). Getting it reasonably right before MAIL-007 is the reason to fold it in now.
- **Low: the stub becomes the de facto contract.** Local tooling or caller code written against `X-Mail-App` breaks at MAIL-006. Mitigation: R3, plus a line in the plan that the header is test-only and is removed in MAIL-006.
- **Low: hotspot with MAIL-003b.** Both MAIL-003b and MAIL-002b edit `app/main.py` (lifespan vs router include), which means a rebase for whichever lands second.
- **Low: preview response size.** Preview returns the full HTML with no body-size cap until MAIL-004. This is accepted in the ticket because preview is not mounted in production. With R1, staging is not reachable without auth either.

## Open questions

1. **May the stub authenticate in staging?** Why: the ticket says local/test, the Split proposal says everything except production, and staging can send real mail to the allowlist. **Default: local/test only (R1), recorded as D4. Staging preview waits for MAIL-006.**
2. **What is the field name for the JSON Schema in `GET /v1/types`?** Why: `schema` shadows a `BaseModel` attribute and is vague. **Default: `data_schema`.**
3. **Should preview accept the optional `locale` (reserved, ignored) so a `POST /v1/messages` body minus `to` works unchanged?** Why: if preview rejects `locale` with `validation_error`, developers who copy the messages body hit a needless difference. **Default: yes, accept optional `locale` (max 16 characters, ignored). Keep rejecting `to`.**
4. **For #86, are dotted product names (`Node.js`, `ASP.NET`) rejected?** Why: a generic TLD-shaped rule cannot tell them from domains. A list of known TLDs is more maintenance, and a gap in it lets a domain through. **Default: reject (fail closed). Revisit only if MAIL-007's real data samples fail.**
5. **Fold #86 into MAIL-002b, or make a separate XS ticket?** Why: folding saves one High-tier plan gate for Ming but widens the PR. **Default: fold it in as its own AC and commit (R10), and set MAIL-007/008/009 to depend on MAIL-002b.**
6. **Is a multi-line `PlainText` (newlines allowed) needed for fields like `note`?** Why: R13 rejects all control characters, which blocks line breaks. No spec type needs them today. **Default: single-line only. Add a separate `PlainTextBlock` type only when a real type needs it.**
7. **What happens to the manual "preview the example type in a browser" step?** Why: no type is registered outside tests until MAIL-007/008/009. **Default: drop it from this ticket. The API tests cover preview, and the manual check moves to MAIL-007's "Ming verification".**
