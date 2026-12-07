

## security-architect consult: MAIL-012 (read-only; nothing edited)

I checked the code and ran an in-process probe (httpx ASGITransport, `make_settings()`, script in the scratchpad). I used the sentinel `SENTINELx@leak.example` as key names and as values, on both endpoints.

### Findings

**Open: the caller-chosen key name is echoed (the spaceM#94 class). Severity Low.**
The response only goes back to the same caller. The real harm is that callers, proxies and alerting often log 4xx bodies, so a credential or address put in a key name gets copied into their logs.

1. **Top level, both endpoints (path A).** `app/api/body.py:83-87` re-raises `RequestValidationError` with `loc=("body", *e["loc"])`. `app/core/errors.py:216` emits `loc` unchanged.
   - Probe: `{"…", "<S>": "v"}` gives a 422 `validation_error` with `loc: ["body","<S>"]` on `/v1/preview` and `/v1/messages`. LEAK.
2. **Inside `data`, top level and nested, both endpoints (path B).** `app/render/compose.py:149-152` builds `field = "data." + ".".join(loc)`.
   - Probe: `data.<S>` and `data.event.<S>` give 422 `invalid_data`. LEAK on both endpoints.
   - Nested models are reached only through declared fields, so the parent prefix is always server-defined. Only the last segment is caller-chosen.
3. Today `extra_forbidden` is the only error type whose `loc` carries a caller string:
   - The registry walker refuses containers, so there are no `[key]` or index segments (D5; `app/registry/model.py:272-277`).
   - The envelope `data` is a bare `dict[str, Any]` (`app/api/schemas.py:9`), so its keys are never validated there.
   - This holds only while D5 holds. If a `dict` or `list` field is ever allowed, `loc` would carry caller keys under other error types.

**Already closed (verified):**
- **Values via `input`/`ctx`/`url`.**
  - Path A drops them twice: `body.py:86` and `errors.py:214-216`.
  - Path B: `compose.py:151` drops them and emits only `type` as the reason, never `msg`.
  - All three models set `hide_input_in_errors=True`: `model.py:46`, `messages/schemas.py:14`, `preview/router.py:18`.
  - Probe: a sentinel as the value of `type`, `to`, `data` (non-object) or `event.start_date` produced no leak.
- **`msg` (path A only).**
  - Path A emits pydantic's rendered `msg`. Current texts are fixed: `"Extra inputs are not permitted"`, `"String should have at most 64 characters"`, `"Value error, invalid recipient"` (`recipient.py:34-38`, raised outside the except so there is no chained context).
  - The header `pattern` message quotes the server's regex, not the input.
  - Custom registry errors use fixed `PydanticCustomError` texts (`calechip.py:41,58`; `identity.py:35`). They reach only path B, which drops `msg` anyway.
  - Literal/Enum `msg` would list only the server's allowed values, and Literal/Enum exist only in `MailData` (path B, `msg` dropped).
  - **Latent risk:** a future envelope `field_validator`, or a `ValueError(f"...{v}")`, would be echoed through `msg`.
- **JSON decode errors.** `msg` is like `"Invalid JSON: invalid escape at line 1 column 26"`: a position, never a snippet. The probe tried a bad token, a bad escape inside a key, invalid UTF-8 and a non-object body. The text comes from pydantic-core/jiter, so a library upgrade could change it.
- **Unknown or other-app `type`:** fixed `UnknownTypeError` / `TypeNotAllowedError` messages (`compose.py:34-37`).
- **Headers.**
  - No 422 sets headers.
  - `X-Request-ID` is always server-generated (`request_id.py:24`).
  - The 401 body and `WWW-Authenticate` header are fixed (`caller.py:19-21`).
  - The `/messages/{id}` path parameter goes to a fixed 404 when it fails `_ID.fullmatch` (`messages/router.py:~180`).
- **Logs.**
  - Neither validation path logs anything.
  - Both raises use `from None` (`body.py:88`, `compose.py:153`).
  - The unhandled-error log has class names and frames only (`errors.py:281-291`).
  - `_SafeFormatter` strips `exc_info` (`main.py:38-50`), consistent with D2/D7/D11.
  - The only record holding a caller key is the in-memory `RequestValidationError`, which is never logged.

### Recommendations

1. **Contract (closed, minimal), tied to AC1/AC2 and R1.**
   - Any `extra_forbidden` error reports the **parent** location, never the key:
     - Path A: `loc: ["body"]`, `type: extra_forbidden`, `msg: "Extra inputs are not permitted"`.
     - Path B: `field: "data"`, or the server-defined parent such as `"data.event"`, with `reason: extra_forbidden`.
   - The parent path is still server-controlled and more useful than plain `"data"`. It meets "known-field errors keep their path".
   - **Dedupe** identical `(loc/field, type)` pairs, so N unknown keys give one entry. Keep pydantic's order otherwise.
   - Keep R7 and the current detail shapes: `{type, loc, msg}` for `validation_error`, `{field, reason}` for `invalid_data`.
2. **Where to sanitise: one helper, applied at both producers.**
   - Add a pure helper, e.g. `app/core/errors.py: safe_loc(type, loc) -> tuple`, that drops the last segment when `type == "extra_forbidden"`.
   - Call it in `_validation_error_handler` (`errors.py:216`). That is the central chokepoint for every `RequestValidationError`: `body.py`, FastAPI-native header/path errors, and any future route with a body parameter.
   - Also call it in `compose.py:150`. `InvalidDataError` details are pre-built, so the handler cannot fix them.
   - Leave `body.py:85` as it is, or also apply the helper there. The handler is the guarantee.
   - Central-only is not enough (path B). Per-call-site-only is fragile (future routes).
   - Defence in depth (cheap): the helper also truncates at the first segment that is a `str` not matching `^[a-z_][a-z0-9_]{0,63}$`. Field names are snake_case, so this catches a future container or alias leak without enumerating error types.
3. **Pin the closed `msg` (optional, small).** In the handler, replace `msg` for `json_invalid` with the fixed `"Invalid JSON"`. This removes the dependence on jiter wording. Also replace `value_error` / `assertion_error` text with fixed text, or keep `"Value error, invalid recipient"` via an allowlist. See open question 2.
4. **Tests (AC1/AC2), all in Low-tier `tests/`.**
   - **Sentinel matrix.** Use a sentinel that is an address and token-like, e.g. `"leak.<uuid4hex>@example.com"`. Combine:
     - endpoint: `/v1/preview` and `/v1/messages` (with a valid `to` and `Idempotency-Key`);
     - location: top level, `data` top level, `data.event` nested (calechip), `data.device` nested (simap).
   - For each case, assert:
     - status 422;
     - the sentinel is absent from `r.text` and from every header value;
     - the sentinel is absent from the captured `caplog` / stdout handler;
     - the exact expected detail (`["body"]` / `"data"` / `"data.event"` + `extra_forbidden`).
   - **Multiple unknown keys** give exactly one entry per parent.
   - **Mixed case:** an unknown key next to a missing known field keeps `data.event.id missing` and adds `data.event extra_forbidden`.
   - **Value sentinels:** also put the sentinel in values (`type`, `to`, a PlainText field, a date, a Literal/Enum field, the `Idempotency-Key` header with a bad character, and a malformed JSON body containing it). This keeps the "already closed" paths closed.
   - **Unit test of `safe_loc`**, including the regex fallback (an int segment and a non-identifier string).
   - **Update the pinned expectations:**
     - `tests/test_calechip_types.py:162,167,257`
     - `tests/test_calechip_invitations.py:190,197`
     - `tests/test_simap_device_assign.py:159`
     - `tests/test_identity.py:224` (check its shape)
     - `tests/test_preview_api.py:179` (`["body","evil"]` becomes `["body"]`)
   - `tests/test_calechip_invitations.py:197` (`guest_token` refused on the member type) loses its specificity. Keep the intent by asserting at model level (`model_validate` raises `extra_forbidden` with that `loc`). Server-side tests may still see the key; only the HTTP surface must not.
5. **Registry guard (D5 dependency).** Add a test that walks every registered `MailData`, forces an error on each field, and asserts that every non-`extra_forbidden` `loc` segment is a declared field name. If D5 is ever relaxed to allow containers, this test fails instead of silently leaking.

### Risks

- **Debuggability for callers.** "unknown key under `data.event`" without its name is harder to fix. Mitigation: the `/v1/types` schema already lists the allowed fields. Say so in the spec/usage doc's error section.
- **API contract change.** `loc`/`field` values change for `extra_forbidden`. The callers (calechip, simap, org-admin-api) are early adopters. Check whether any caller parses `loc` (likely none). This is documentation, not a ticket in their repos, unless they parse it (R8).
- **Partial fix.** Patching only `compose.py` or only the handler leaves the other path open. The probe proves both paths are live.
- **Library drift.** A pydantic-core upgrade could change `msg` text or add `loc` shapes. The value-sentinel tests and recommendation 3 cover this.
- `app/**` is High tier, so plan approval and Ming's merge apply (already in the ticket's Gate).

### Open questions (each with a proposed default)

1. **Parent path or a flat `"data"` / `"body"` for nested unknown keys?** Default: **parent path** (`data.event`), which is server-defined, more useful, and still meets AC1.
2. **Replace `msg` for `json_invalid`/`value_error` with fixed text now, or only add tests?** Default: **fixed text for `json_invalid` ("Invalid JSON", position dropped)**. Keep the other `msg` values and lock them with value-sentinel tests. This is reversible.
3. **Add the identifier-regex fallback in `safe_loc` beyond the `extra_forbidden` rule?** Default: **yes**. It is a few lines and guards against D5 drift.
4. **Dedupe repeated `extra_forbidden` entries per parent?** Default: **yes**.
5. **Document the change in the spec's error section and notify the callers?** Default: **one line in the spec usage/error section**, with no tickets in other repos unless a caller parses `loc`.

Files: `/home/user/wt-MAIL-012/app/core/errors.py`, `/home/user/wt-MAIL-012/app/api/body.py`, `/home/user/wt-MAIL-012/app/render/compose.py`, `/home/user/wt-MAIL-012/app/registry/model.py`, `/home/user/wt-MAIL-012/app/modules/preview/router.py`, `/home/user/wt-MAIL-012/app/modules/messages/schemas.py`. Probe script: `/tmp/claude-0/s/800010598047/scratchpad/probe2.py`.
