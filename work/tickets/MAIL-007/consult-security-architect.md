# Consult — security-architect (MAIL-007, 2026-12-05)

MAIL-007 consult from security-architect (read-only). I edited, committed and pushed nothing. I did not open any `.env*` file or anything under `~/.config`.

## Findings

**F1. The guest token is a shared key to the whole event, not a per-person token (High if it leaks).**
- `email_invitation()` copies `event_guest_link.token`, which is one token per event (`calechip/supabase/migrations/20261112090000_mir19e_email_org_code.sql:152-168`).
- Anyone who has it can open the event's guest page and register.
- template.ts checks it against `^[0-9a-f]{64}$` (`template.ts:502,512`) and builds the link as `${appUrl}/guest/${encodeURIComponent(token)}` (`:582`).
- So a leak exposes the whole event, not one invitee.

**F2. Where the token could leak in mail-service today:**
- Errors are already safe. `compose()` puts only `loc` and `type` in `details` (`app/render/compose.py:34-40`). `MailData` sets `hide_input_in_errors` (`app/registry/model.py:38`).
- Crash logs are already safe. `_log_unhandled` logs frames as file/line/function only (`app/core/errors.py:219-236`). `RenderedMail` hides subject, html and text from its repr (`app/mail/types.py:17-19`). The console transport logs id and type only (`app/delivery/transports.py:165`).
- Gap 1: a pydantic model's repr includes every field. A future `logger.debug(model)`, or an f-string that includes the model, would print the token.
- Gap 2: the golden test failure prints the full HTML diff into CI logs (`tests/golden_helper.py:25` relies on pytest's assert rewriting). Synthetic fixtures make this harmless.
- Gap 3: MAIL-004's idempotency store has not been written yet. If it keeps request bodies, tokens sit in memory for 24 h.

**F3. Links are built from a URL in calechip's server config, and there is nowhere to put that URL yet.**
- calechip builds every link from its server setting `APP_URL` (`index.ts:113`), never from the request:
  - logo: `${appUrl}/logo.png?v=2`
  - event button: `${appUrl}[/${orgCode}]/events/${encodeURIComponent(id)}`
  - profile link: `${appUrl}[/${orgCode}]/profile`
  - guest link: `${appUrl}/guest/${token}`
- mail-service has no calechip app URL setting (`app/core/config.py`).
- The renderer passes only the validated data to templates (`app/render/env.py:44`).
- So the port needs a way to inject a value from config. That is a change under `app/**`, a High path.
- These links are built by the server, so they never pass through `check_links` (`app/render/links.py`). That check only covers caller-supplied URL fields.

**F4. Data shapes the default-deny walker refuses.**
- The walker (`app/registry/model.py:74-127`) refuses a plain `str` and refuses `uuid.UUID`.
- `org_code`, `guest_token` and `event.id` are not free text, so they should not be `PlainText`. `PlainText` applies NFKC and trims whitespace (`app/mail/text.py:96-102`), which would quietly change identifiers.
- No allowed type fits them today.

**F5. `org_code` checks.**
- template.ts checks `^[a-z0-9]([a-z0-9-]{0,30}[a-z0-9])?$` (`template.ts:41`).
- That regex allows a 1-character code. The database also requires length 2–32 and refuses about 50 reserved words, including `guest`, `events` and `profile` (`calechip/.../20261027120000_mir11_composite_foreign_keys.sql:44-60`).
- The regex alone is enough to block path traversal, `/`, `@`, `:`, `?` and `#`, so a code cannot change the host.
- A reserved code such as `guest` would produce `/guest/events/<id>`. The database prevents this today. It is Low risk.

**F6. Calechip's free text against `PlainText` (D5): there is a real compatibility risk.**
- Fields that reach the mail: `event.name`, `event.location`, `recipientName`, `actorName`/`inviterName`. These come from display names, which calechip does not limit in length (`solo_profile_self_update.sql:158-160`).
- `event.description` is never rendered by template.ts. Do not add it.
- calechip has no length limit, no single-line rule and no URL rule on event name or location. The table has only `btrim(name) <> ''` (`20260929120000_evt01_event.sql:64-73`).
- The UI uses `<input type="text">` with no maxLength (`src/routes/EventEditor.tsx:565-571`).
- The `PlainText` domain regex (`app/mail/text.py:44`) will reject common Vietnamese address abbreviations: `TP.HCM`, `Tp.HCM`, `P.Bến Nghé`, `H.Củ Chi`. Mixed forms such as `Q.1, TP.HCM` also fail because of `TP.HCM`.
- It will also reject online locations (`meet.google.com/…`, `https://zoom.us/j/…`) and names like `Node.js meetup`.
- `PlainText` without `min_length` turns `"   "` into `""` and accepts it. template.ts rejects it (`nonEmpty`, `template.ts:101`). That breaks the acceptance criterion "data that template.ts rejects is rejected here with 422".
- NFKC and strip also mean decomposed Vietnamese input and leading or trailing spaces render with different bytes than today. These are allowed diffs, not security issues.
- I have no production data, so how often this happens is unknown.

**F7. Fail-closed consequence.**
- calechip posts with `pg_net`, fire-and-forget (spec §9).
- A 422 means the notification is silently never sent, where today it is sent.
- calechip gains retries, but a 422 is permanent.

**F8. HTML escaping parity.**
- template.ts escapes every user value with `& < > " '` (`template.ts:176-183`).
- The only raw insertions are constants: `PRODUCT_NAME`, `CAPTION`, the `&#128338;`/`&#128205;`/`&#9993;`/`&#8226;` entities, and the badge colours.
- There is also `footerHtml` (`:303-305`, `:583`), a string that was escaped first and then passed into the layout as markup. For guests it contains `inviterName`. It is safe in template.ts, but it is the one pattern that must not be copied as `Markup`/`|safe`. `tests/test_template_guard.py` already bans both.
- Jinja/markupsafe escapes `"` as `&#34;`, not `&quot;`. Any name containing a double quote will differ byte for byte from today.
- Jinja's `|urlencode` keeps `/` (safe="/"), unlike `encodeURIComponent`.

**F9. Subjects with user data.**
- `Renderer.render` collapses whitespace in the subject (`app/render/env.py:49`).
- `PlainText` refuses Cc, Zl and Zp characters (`app/mail/text.py:20`).
- `build_email` uses `EmailMessage(policy=SMTP)`, which refuses CR/LF (`app/render/message.py`).
- That is three layers against header injection. Subjects are not escaped, which matches template.ts.
- Nothing else in the headers comes from data. The Idempotency-Key is calechip's notification or invitation id, not the token (spec §9).

**F10. Which app may send `CALECHIP_*`.**
- Already enforced in two places: the registry ties the prefix to the app (`app/registry/model.py:139-145`, `app/mail/apps.py`), and `compose` refuses another caller's type with `TypeNotAllowedError` (`compose.py:29-30`).
- Preview is mounted only in local/test/staging (`app/api/v1.py`), and staging returns 401 until MAIL-006 (D4).
- Preview sets `Cache-Control: no-store`. It returns the token only inside the rendered body, and only to the caller who sent it.

**F11. Remaining abuse case.**
- A leaked calechip credential lets someone send "X invited you to Y" mail from the shared mmlabs Gmail (M3) to any address.
- The links stay on calechip's own site, and `PlainText` blocks URLs in names. Per-app rate limits (spec §6.1) are the remaining control.

## Recommendations

**R-a. App URL in config (AC "links built from calechip's app URL"; R4, R6).**
- Add a `CALECHIP_APP_URL` setting.
- Validate it with `parse_origin`: scheme, host and port only, https outside local/test.
- Require it to be one of `MAIL_APP_ORIGINS["calechip"]`.
- Make it part of the production start gate when CALECHIP types are registered.
- Pass it into templates under a context key data can never supply. Pydantic forbids field names starting with `_`, so a key like `_app_url` cannot collide with data.
- Never accept an `app_url`/`base_url` in data. Add a test that sending one returns 422 `extra_forbidden`.

**R-b. Build the URLs in Python, not Jinja.**
- Add a per-type `links(data, app_url) -> dict` that returns `button_url`, `profile_url`, `logo_url` and `product_url`.
- Encode every segment with `urllib.parse.quote(seg, safe="")`, which is equivalent to `encodeURIComponent` for these inputs.
- Do not use Jinja `|urlencode`.
- The segments are already strictly validated (R-c), so encoding them changes nothing, which keeps parity.

**R-c. New narrow leaf types in `app/mail/` for the walker (D5 says default-deny).**
- Add a marker type, for example `Identifier(pattern)`. It requires an ASCII full-match pattern, does no NFKC and no strip, and is accepted by `_leaf_paths` only with a pattern.
- `GuestToken`: `^[0-9a-f]{64}$`, with `Field(repr=False)`.
- `OrgCode`: the calechip regex plus length 2–32. Mirror the reserved words only if Ming wants it (Q4).
- `event.id`: either a `uuid.UUID` added to `_SCALARS`, whose canonical lowercase output matches what Postgres sends, or the identifier marker with a UUID pattern.
- Test that a trailing `\n`, uppercase hex, 63 or 65 characters, and leading or trailing spaces are all refused.
- Pydantic's Rust regex engine treats `$` as end of text. If anything ever uses Python's `re`, use `fullmatch`.

**R-d. Data models (AC "422 parity").**
- Every required `PlainText` gets `min_length=1`.
- `location: PlainText | None` with no default: required but nullable, as template.ts requires. Allow `""` and render it as no row (`{% if event.location %}`).
- Dates as `date` with `strict=True`.
- An after model validator for `end_date >= start_date`. The walker allows this; it bans only plain and wrap validators.
- `INVITATION_GUEST` has no `org_code` and no `recipient_name`. `INVITATION_MEMBER` has no `guest_token`. `extra="forbid"` enforces both. Write down the camelCase to snake_case mapping and the dropping of the other kind's null fields for calechip's P6a ticket.

**R-e. Token hygiene (AC "the token never appears in logs").**
- Add a test that sets every logger to DEBUG (`caplog`) and runs: a valid guest preview, an invalid-token 422, a forced unhandled exception during render, and the console transport. Assert the token string appears in no log record and in no error `details`.
- Assert `repr()` of the data model and of `RenderedMail` does not contain the token.
- Assert the token is in the html and text bodies and not in the subject.
- Note for MAIL-004: the idempotency store keeps a body hash, never the body.

**R-f. Templates.**
- Port the layout as Jinja with autoescape. Write `inviter_name` straight into the guest footer, not a pre-built HTML string.
- Keep the entities as literal template text.
- Fill the HTML `<title>` from the data with autoescape, not from a pre-rendered subject marked safe.
- `&#34;` vs `&quot;` goes in the PR's allowed-diff list. Do not work around it with `Markup`.

**R-g. Golden fixtures: synthetic data only.**
- App URL `https://calechip.example.test`.
- Org code e.g. `acme-test`.
- UUIDs `00000000-0000-4000-8000-00000000000N`.
- Token `0123456789abcdef` repeated 4 times.
- Invented Vietnamese names with diacritics, plus one escaping case (`<b>x</b> & "q" 'a'`).
- Commit the input JSON next to the outputs and record the calechip commit SHA the snapshots came from.
- Generate snapshots by importing only `template.ts`, which imports nothing. Never run `index.ts`: it needs SMTP settings and secrets.
- Add negative fixtures for each `PlainText` rejection class, including `TP.HCM`, so the compatibility gap is visible in tests rather than discovered in production.

**R-h. Compatibility (F6/F7) as a gate.**
- Make P6a (the calechip switch) depend on a read-only measurement against calechip production data. This is Ming's step.
- Count recent event name and location values, and display names, that fail `PlainText` or the chosen `max_length`.
- Until then, keep `PlainText` (fail closed, as D5 decided). Do not invent a looser type inside MAIL-007, because that would change D5.
- calechip should watch `net._http_response` for 4xx responses after the switch. That belongs in a calechip ticket (R8).

## Risks

1. Silent loss of calechip mail after the switch, for locations like `TP.HCM`, online meeting links, or very long names (F6/F7). Likelihood medium; impact: some notifications never sent. Mitigations: R-h, and Q1 below.
2. The new config injection and identifier types touch the walker and renderer in `app/**`, a High path. A loose `Identifier` (e.g. no pattern required) would reopen the hole D5 closed. The registry must refuse identifier fields without a pattern, and that needs its own test.
3. If `CALECHIP_APP_URL` and the calechip entry in `MAIL_APP_ORIGINS` drift apart, the startup check catches it. Without that check, a mistyped setting would send real users' links to the wrong host with no test noticing.
4. Golden outputs will differ from today in allowed ways: `&#34;`, NFKC/NFC, trimmed names, possibly `lang` and Google Fonts. A reviewer could accept a real escaping difference as "allowed" by mistake. List every allowed diff explicitly and keep the escaping fixture.
5. Token leakage outside mail-service is unchanged by this ticket. The token sits in the URL path, so it reaches calechip's access logs and Referer headers, and it travels in the pg_net body. Out of scope; noted for calechip.

## Open questions (each has a proposed default)

1. **Calechip free text that `PlainText` rejects** (`TP.HCM`, meeting links): fail closed, add a dedicated `LocationText` type, or have calechip null out a location that would be rejected before posting?
   - Default: keep fail closed in MAIL-007 (D5). Make Ming's production measurement a P6a gate. If it finds hits, open a `decision` issue proposing that calechip nulls the location (the name stays strict).
   - Reversible.
2. **`max_length` for unbounded calechip fields:**
   - Default: `event.name` and `location` 500, person names 200. Revisit with the Q1 measurement.
3. **Where the app URL comes from:**
   - Default: a new `CALECHIP_APP_URL` setting that must also appear in `MAIL_APP_ORIGINS["calechip"]`. Required in production when CALECHIP types are registered. Becomes a decisions.md entry, since it is a new config key not in spec §8 (like D1).
4. **Mirror calechip's reserved org codes?**
   - Default: no. Check shape plus length 2–32 only, because the database constraint is the real control and a copied list would drift. Add a fixture for `guest` that documents this.
5. **`event.id` type:**
   - Default: `uuid.UUID` added to the walker's scalar types, with output in canonical lowercase. It is stricter than template.ts's "non-empty string", but calechip only ever sends UUIDs.
6. **Escaping and markup diffs** (`&#34;` vs `&quot;`, NFKC, trimming, the Google Fonts `<link>`, `lang="en"`):
   - Default: accept them as listed allowed diffs. Keep the Fonts link and logo URL as they are for parity. Never use `Markup` to match bytes.
