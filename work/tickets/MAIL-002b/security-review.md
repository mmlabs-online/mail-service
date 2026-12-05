<!-- appsec-engineer output, saved verbatim by the orchestrator -->

# Security review — MAIL-002b (appsec-engineer)

## Attempt 1

Scope: `git diff origin/main...HEAD` on `ticket/MAIL-002b`. That covers `app/mail/text.py`, `app/registry/model.py`, `app/api/{caller,schemas,v1}.py`, `app/modules/{types,preview}/router.py`, `app/main.py` and the tests. I read the ticket, plan, impl-log, both consults, D4 and D5 in `work/decisions.md`, and `app/core/{config,errors}.py`, `app/render/{compose,env}.py` and `app/mail/apps.py` for context. I ran hostile-input probes with `.venv/bin/python -I` from `/tmp/claude-0/s/800010598047/scratchpad/appsec002b/` (`probe_text.py`, `probe_idna.py`, `probe_walker.py`, `probe_http.py`, `probe_deep.py`). I did not run `make check` or `docker build`, and I changed no repo files.

**Verdict: no 🔴 blockers. There are 4 🟡 should-fix findings; 1–3 should land in this PR, before MAIL-007/008/009 register real types.** What holds up under probing:
- **Stub (D4).** The env check runs before the header is read. In staging and production, the header `admin`/`simap`, a missing header and an unknown value all give a byte-identical 401 with `WWW-Authenticate: Bearer`. The match is exact: `" simap"`, `"SIMAP"` and `"simap\t"` all get 401. The header is not in OpenAPI. A wrong content-type or well-formed JSON of the wrong shape gets 401, not 422. With duplicate headers the first one wins, which is harmless for a stub.
- **Preview absent in production.** With production settings and `api_docs_enabled=True`, POST, GET and OPTIONS on `/v1/preview`, `/v1/preview/`, `/v1//preview` and `/V1/preview` all give the 404 `not_found` envelope, and `/openapi.json` lists only `/health/*` and `/v1/types`. Staging mounts preview, and the stub refuses every request there.
- **R5 still holds if `APP_ENV` is forgotten.** It defaults to `local`, which turns the stub on, but `_local_test_gmail_gate` blocks gmail, so no real mail can go out.
- **Error details stay value-free.** A sentinel in `type`, in `data` or in `to` never comes back in the body. `compose` drops `input`, `ctx` and `url`, and the request handler drops `input` and `ctx`. The `PlainText` error message is fixed text. Deeply nested JSON gives a clean 400.
- **The walker refuses what it should.** It refuses `str`, `constr`, `Any`, `Json[Any]`, naive `datetime`, an `HttpUrl` subclass, `list`, unions of several types, unparametrized or `str`-parametrized generic `MailData`, and type aliases (`type X = PlainText`). It catches recursion. `Optional[PlainText]` and `Annotated[Optional[PlainText], Field(max_length)]` are handled correctly.
- **`PlainText` rejects the expected inputs.** It rejects fullwidth, U+3002, U+FF61, U+FE52, U+2024 and U+FE12 dots, IDN and punycode domains, math-bold and enclosed look-alikes, fullwidth and small `@`, `℡:`, fullwidth `://`, Cf characters (ZWSP, soft hyphen, LRM, ALM, RLO, tag characters), Zl/Zp, NEL and VT.

### Findings

- 🟡 **app/mail/text.py:20,38-41: `PlainText` lets through a domain split by a default-ignorable combining mark, and IDNA maps it back to the real domain.** These values pass validation:
  - `evil͏.com` (CGJ)
  - `evil️.com` (VS16)
  - `evil᠋.com` (Mongolian FVS)
  - `evil.c️om`

  They are category Mn, not Cf, so the category check misses them, and they are not `\w`, so they break the domain regex. `"evil️.com".encode("idna")` gives `b"evil.com"` for every one of them (UTS 46 and nameprep both map them to nothing). End to end, `POST /v1/preview` with `note: "go to evil️.com"` returns 200 and the text appears in the subject and the body. A non-ignorable combining mark inside the TLD also passes (`evil.c̶om`). This is the same class as the zero-width case that D5 and the AC5 table reject.
  **Fix:** in `_check_plain_text`, after NFKC:
  1. Reject Default_Ignorable_Code_Point characters explicitly: U+034F, U+115F–1160, U+17B4–17B5, U+180B–180F, U+3164, U+FE00–FE0F, U+FFA0, U+1BCA0–1BCA3, U+1D173–1D17A, U+E0100–E01EF. The rest of that set is already Cf.
  2. Build the regex probe with Mn/Me removed: `probe = "".join(c for c in value if unicodedata.category(c) not in ("Mn", "Me")).replace("。", ".").casefold()`. Vietnamese is precomposed after NFKC, and only the probe changes, never the stored value.

  Add the four strings above and `evil.c̶om` to `test_plain_text_rejects`.

- 🟡 **app/registry/model.py:66-92: the walker never checks the `model_config` of the models it visits.** A `MailData` subclass, at the top level or nested, can set `ConfigDict(extra="allow")`. Registration passes, and the caller's extra keys are kept and returned by `model_dump()`. My probe got back `{'n': 1, 'evil': 'https://evil.example', '_x': 'y'}`. `Renderer.render` (`app/render/env.py:44-48`) passes that dump as `**context`, so the extra keys reach the template untouched by `PlainText` or the origin check. A key named `_content_template` also collides with the layout's `include` kwarg and causes a 500. The same subclass can also set `hide_input_in_errors=False`.
  **Fix:** at the top of `_leaf_paths`, raise `RegistryError(f"{name}: data model {prefix or '<root>'} must keep extra='forbid' and hide_input_in_errors")` unless `model.model_config.get("extra") == "forbid" and model.model_config.get("hide_input_in_errors") is True`. Add a test with a top-level and a nested subclass that sets `extra="allow"`.

- 🟡 **app/modules/preview/router.py:40 (`body: PreviewRequest`): malformed JSON from an unauthenticated caller gets 422, not 401.** AC4 says "401 comes before body validation", and security consult R-d asked for a test with a malformed body. FastAPI runs `request.json()` before it resolves dependencies, so `{not json` without a header returns 422 `validation_error` / `json_invalid` in `test` and `staging`. The test at `tests/test_caller.py:56-60` sends only well-formed JSON of the wrong shape, so it misses this. The same parse-before-auth order lets anyone make the server read and parse any body size before the 401. My probe sent a 30 MB body in staging and got 401 only after the parse. The impact today is small: preview is not mounted in production, and in staging the route is in OpenAPI anyway. MAIL-004 will copy this pattern for `/v1/messages` in production.
  **Fix (choose one):**
  - (a) Take no body parameter. Run `caller = Depends(get_caller)` first, then `body = PreviewRequest.model_validate_json(await request.body())`, and turn its `ValidationError` into the same `validation_error` envelope. Keep the OpenAPI request body through `openapi_extra`.
  - (b) If (a) is too much for this ticket: narrow the AC4 wording to "well-formed JSON", add a test that pins the current 422 for malformed JSON, and open a `debt` issue so MAIL-004/006 does authentication before parsing and adds a body-size cap.

- 🟡 **app/mail/text.py:37,63 (with `Field(max_length=…)`): `max_length` is checked before NFKC, so normalisation can grow the value about 18×, not "a few characters" as the impl-log says.** For example, `"ﷺ" * 5` passes `max_length=5` and is stored as 90 characters (`"ﷺ" * 3` becomes 54). That allows oversized subjects and layouts, and the contract stated in `data_schema` (`maxLength`) is not enforced on the rendered value.
  **Fix:** normalise in a `BeforeValidator` so pydantic's length check sees the normalised value: `PlainText = Annotated[str, BeforeValidator(_nfkc), StringConstraints(strip_whitespace=True), AfterValidator(_check_plain_text), _PlainTextMarker()]`, where `_nfkc = lambda v: unicodedata.normalize("NFKC", v) if isinstance(v, str) else v`. I checked that this gives `string_too_long` for the case above. Add the case to `test_plain_text.py`, and correct the impl-log deviation note.

- 💭 **app/registry/model.py:73-91: validators in the metadata can replace the leaf type's validation, and the walker cannot see them.** `Annotated[int, PlainValidator(lambda v: v)]` registers, and then accepts `"https://evil.example"`. The same goes for `date`, `Decimal` and `Enum` leaves. `PlainText` combined with `@field_validator(mode="plain")` or `mode="wrap"` also skips `_check_plain_text`; the stored value is `https://evil.example`. This needs a deliberate code change, not caller input, so it is a guardrail gap rather than an exploit.
  **Fix:** refuse a field whose metadata holds `BeforeValidator`, `PlainValidator` or `WrapValidator` (the marker and `PlainText`'s own `AfterValidator` are allowed), and refuse models whose `__pydantic_decorators__.field_validators` contain `mode in ("plain", "wrap")`. Or put this in the R3 reviewer checklist for MAIL-007/008/009.

- 💭 **app/mail/text.py:21: the scheme list is short.** `skype:`, `callto:`, `intent:` and `ws:` followed by a target pass validation. `sip:x@y` is caught only by the `@` rule. Some clients turn `skype:` and `callto:` into links.
  **Fix:** reject any `\b[a-z][a-z0-9+.-]{1,31}:(?=[^\s\d])`, which is the consult R-h form, and check the accept table still passes (`Note: hello` and `9:00` must have a space or digit after the colon). Or add `skype|callto|intent|ws|wss|sip|im|xmpp` to `_SCHEMES`.

- 💭 **app/registry/model.py:79-81: there is no upper bound on `max_length`.** `Field(max_length=10**9)` and `max_length=0` both register.
  **Fix:** also require `1 <= MaxLen.max_length <= 2000` (or another agreed cap), so per-type review can't ship an effectively unbounded field.

- 💭 **app/registry/model.py:79-81: `Annotated[PlainText, StringConstraints(max_length=10)]` is refused as "needs max_length".** This fails safe, but the message is misleading.
  **Fix:** also accept a `StringConstraints` whose `max_length` is not None, or document `Field(max_length=…)` as the only accepted form in the D5 note or the spec §5 example.

- 💭 **app/render/compose.py:37 (unchanged, now reachable through preview): an extra key's name is echoed in `details[].field`.** Example: `data.SENTINEL_KEY_evil.example`. It goes back only to the caller who sent it, and it was already accepted in the MAIL-001/002 reviews. I am restating it because preview is the first HTTP path that exposes it.

### Follow-ups (out of scope)
- **MAIL-004/MAIL-006:** authenticate before parsing the body and cap the request body size (Finding 3), because `/v1/messages` will be mounted in production. MAIL-006 should also refuse requests with more than one `Authorization` header, and keep the `app_key in APP_KEYS` check after introspection (R-b).
- **The image default `APP_ENV=local` is still a deploy-config risk** (consult Q4). If the deployment forgets it, the stub, preview and docs are public, but the transport stays console. Make sure the debt issue the orchestrator promised exists.
- **`EmailStr` cannot be imported:** `email-validator` is not installed, so building a model with `EmailStr` raises `ImportError`. Check that the `EmailStr` row in `test_leaf_allowlist_refuses` runs and is not skipped or swallowed.
- **`docker build .`** was not run (impl-log); CI must be green before PASS.
- **Close spaceM #86** only after Finding 1 (ignorable-mark bypass) is fixed or tracked as `debt`.
