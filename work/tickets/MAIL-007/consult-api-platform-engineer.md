# Consult — api-platform-engineer (MAIL-007, 2026-12-05)

## Findings

**Environment and source (verified, read-only).** Node v22.23.5 is at `/opt/node22/bin/node`. Deno is not installed. `template.ts` imports nothing and uses only type annotations. I ran it in the scratchpad (`/tmp/claude-0/s/800010598047/scratchpad/gen/gen.mjs`) with a plain `await import("/home/user/mmlabs-online/calechip/supabase/functions/send-event-email/template.ts")`, with no flags and no install. Node's built-in TS type stripping handles it, and `renderEventEmail` and `parseEventEmailRequest` returned correct output. That script is not in the repo.

**Dates and timezone.** There is no timezone and no locale. `start_date` and `end_date` are plain `YYYY-MM-DD` strings, and no time of day exists.
- `formatEventDates` is hard-coded English: `MONTHS=["Jan",...]`, en dash U+2013, unspaced within one month, spaced across months or years.
- It has four branches: different year, different month, different day, single day.
- The weekday line (`formatEventWeekdays`) is the long name for a single day (`Monday`) and `Mon – Wed` for a range. It is computed from the date alone, with Sunday = 0.
- Python's `date.weekday()` has Monday = 0. Do not use `strftime("%A")` or `%b`, because they depend on the process locale.
- Reproduce this in Jinja with explicit tuples and `d.day` (no zero padding), `d.month`, `d.year`. Put them in a shared macro file, for example `templates/calechip/_dates.j2`. No engine change is needed for this.
- Once dates are validated, the TS fallback branches (unparseable date) are unreachable.

**Request shapes (TS to Pydantic).** Today the DB posts camelCase. The new body is snake_case under `data`, so calechip's DB functions must change (ticket P6a, out of scope here).
- These TS fields do not become `data` fields:
  - `notificationId` and `invitationId` become the `Idempotency-Key` header.
  - `kind` becomes the type name.
  - `to` is top-level.
- No container is needed. The TS shapes have no arrays, only the nested `event` object. Nested `MailData` is allowed under D5, so:
  - `EventInfo(MailData)`: `id`, `name`, `start_date: date`, `end_date: date`, `location: PlainText | None = None`.
  - `CalechipEventData`: `recipient_name`, `actor_name`, `org_code: PlainText | None = None`, `event: EventInfo`. All 5 event types share it.
  - `CalechipInvitationGuestData`: `inviter_name`, `event`, `guest_token`.
  - `CalechipInvitationMemberData`: `inviter_name`, `recipient_name`, `org_code | None`, `event`.
- Guest has no `org_code` or `recipient_name`, and member has no `guest_token`. `extra=forbid` therefore rejects a guest request carrying `org_code` (even null), as `parseInvitationEmailRequest` does for a string `orgCode`. It also rejects `guest_token: null` on member, and `recipient_name: null` on guest. The TS accepts those nulls, so these are small diffs. The new body is built fresh by calechip anyway.
- `org_code`:
  - TS shape: `/^[a-z0-9]([a-z0-9-]{0,30}[a-z0-9])?$/`. Absent and null both render root links.
  - Model it as `PlainText | None = Field(default=None, max_length=32, pattern=...)`. The walker checks only that `max_length` exists on `PlainText`; extra constraints such as `pattern` pass. `PlainText`'s `_LINKISH` cannot trip on this charset, since it has no dots.
- `guest_token`:
  - TS shape: `^[0-9a-f]{64}$`. Model it as `PlainText = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$", repr=False)`.
  - It is not an `HttpUrl`, so it is not a `link_fields` entry. The link is built in the template from the configured app origin plus the token.
- `event.id`: the migration (`20261012100000_evt08_...sql`) shows it is a `uuid`. TS accepts any non-empty string and applies `encodeURIComponent`.
  - Jinja's `|urlencode` is not the same function. It keeps `/` and escapes `!*'()`, which `encodeURIComponent` keeps.
  - So constrain `id` to a UUID-shaped pattern (`^[0-9A-Fa-f-]{36}$`, max 36). Then `|urlencode` is a no-op and the link is identical.
  - Do the same for the token and `org_code`, whose charsets are already safe.
- Non-empty rules: TS `nonEmpty` means `trim() !== ""`. Use `Field(min_length=1, max_length=...)` on names. `PlainText` strips whitespace before length constraints, so a blank string is rejected as in TS. Verify this with a test.
  - `location` differs: TS accepts `""` or whitespace and renders no Where row. The template must use `{% if event.location %}`, not `is not none`.
- `end_date >= start_date` needs a cross-field check:
  - Use an after-mode `@model_validator` on `EventInfo`. `_leaf_paths` inspects only `field_validators` of mode plain or wrap, plus Annotated before/plain/wrap validators.
  - D5's "refuses custom validators" targets field validators. A model-level after-check that only compares two dates seems in the spirit of D5, but it is a judgement call; see Open questions.
  - Alternative: drop the check, an accepted diff that violates "data `template.ts` rejects is rejected here".
- `date` field in lax mode: pydantic's lax `date` also accepts unix ints and `"2026-12-30T00:00:00"`. `Field(strict=True)` would refuse JSON strings in this python-dict validation path (`compose` calls `model_validate(data)` on the parsed dict). TS accepts only `^\d{4}-\d{2}-\d{2}$`, and an invalid calendar date such as `2026-02-30` is refused (pydantic also refuses it). The leniency is a small accepted diff, or tighten it. Add schema tests for `2026-02-30`, an int, and a datetime string.

**D5 and PlainText effects on content (accepted diffs).**
- Names, locations and event titles containing a URL, scheme, e-mail, `www.`, domain-shaped tokens (`St.Louis`, `Node.js`, `v2.final`, no space after the dot) or control characters (including newline) are now 422. Today they render. Ordinary names such as `Dr. Smith`, `Q&A`, `3.1` and Vietnamese diacritics pass; confirm in a test.
- NFKC normalisation and whitespace stripping change values that have leading or trailing spaces or compatibility characters.
- Subject whitespace is collapsed by `Renderer.render` (`" ".join(split())`), while TS keeps multiple spaces.

**Layout.** `/home/user/wt-MAIL-007/templates/_layouts/calechip.html.j2` is currently a placeholder (`lang="vi"`, an h1, `{% include _content_template %}`, "Do not reply"). It must be replaced by the real shell, which is `lang="en"` in TS. The test fixture `CALECHIP_EXAMPLE_NOTICE` (`tests/fixtures/example_type.py`, golden at `tests/golden/CALECHIP_EXAMPLE_NOTICE.*`) renders through this layout, so replacing the placeholder breaks that test.

**Renderer gaps (engine changes needed, `app/**` so High-path).** `Renderer.render` gives the HTML template only `data.model_dump()` plus `_content_template`.
1. The `<title>` is `escape(subject)`, so the subject must be computed first and passed into the HTML context (for example `_subject`).
2. Links and the logo need an app URL (`${appUrl}/${orgCode}/events/${id}`, `/profile`, `/guest/${token}`, `${appUrl}/logo.png?v=2`, and the `CaleChip: ${appUrl}` footer). Nothing provides it.
   - `compose()` already receives `origins` (`settings.mail_app_origins`, which is `MAIL_APP_ORIGINS` from D3, `scheme://host[:port]` with no path). It could pass `_app_url = origins[app][0]`, stripped of a trailing slash like `index.ts` does.
   - Empty means fail closed, matching D3.
   - Also note `compose` is called by the preview route with `settings.mail_app_origins`, so preview gets it for free.
3. HTML escaping differs. Markupsafe emits `&#34;` for `"` (TS emits `&quot;`) and `&#39;` for `'` (same as TS). `&`, `<`, `>` are identical. This is a semantically equal, byte-different diff.
4. Whitespace: TS HTML is one line with no whitespace between tags. A readable Jinja template will not match byte for byte unless every tag boundary is whitespace-controlled. `keep_trailing_newline=True` means each `.txt.j2` file must have no trailing newline, or text differs by one `\n`.

## Recommendations

1. **Registry module.** Create `app/registry/calechip.py` exporting `TYPES`, and add them to `ALL_TYPES` in `app/registry/__init__.py` (currently empty, so the first types go in here). All 7 types use `app="calechip"`, `layout="calechip"`, `priority=Priority.NORMAL` and `link_fields=()`. Add the `PlainText` import from `app.mail.text`.
2. **Subjects** (from `wordsFor`). Each is a Jinja string using `actor_name` and `event.name`:
   - `{actor} announced {event}`
   - `{actor} invited you to {event}`
   - `Your request to join {event} was approved`
   - `Your request to join {event} was declined`
   - `You were removed from {event}`
   - Guest invite: the `invited` words with `inviter_name`.
   - Member invite: `{inviter} invited you to {event}`.
3. **Template structure** (avoids Jinja `include` and `import` scope tricks).
   - Shared macros in `templates/calechip/_card.html.j2`: the card, header badge, panel rows, button, footer strip.
   - Shared date and weekday macros in `templates/calechip/_dates.j2`.
   - Shared text lines in `templates/calechip/_text.txt.j2`.
   - Per-type files `templates/calechip/<type>.{html,txt}.j2` are thin: they call the macro with per-type words, badge and tone, intro, button label, and footer.
   - `_layouts/calechip.html.j2` becomes the document wrapper (doctype, head with `<title>{{ _subject }}`, body).
   - Footer HTML: member footer links Profile to `{{ base }}/profile`. Guest footer is `You got this email because {{ inviter_name }} invited you to an event on CaleChip.` with no profile link, and the button is `{{ app }}/guest/{{ guest_token|urlencode }}`.
   - `base` is `app ~ "/" ~ org_code` if `org_code` else `app`. Both TS `memberBase` branches are covered; the logo and the footer product link stay rooted at the app URL.
4. **Engine change (minimal).** In `Renderer.render` and `compose`, pass `_subject` and `_app_url` into the HTML and text contexts. Strict undefined stays on. Add a test that a type rendered with empty origins fails closed (does not emit a link-less mail). Decide the error type; `LinkNotAllowedError` or a 500 are the candidates.
5. **Golden generation** (commit outputs only).
   - Write a throwaway script outside the repo. In a scratch dir, import `template.ts` and run `renderEventEmail` and `renderInvitationEmail` for a fixed list of inputs, with the app URL set to the test origin `https://calechip.example.test` (as in `tests/conftest.py` `ORIGINS`), and write `subject.txt`, `html` and `txt`.
   - Exact command: `node /path/to/gen.mjs` (Node 22.23 strips types itself; on older Node use `--experimental-strip-types`). Commit only the outputs, to `tests/golden/ts/<NAME>.{subject.txt,html,txt}` or similar.
   - Also commit Python goldens `tests/golden/CALECHIP_*.{subject.txt,html,txt}` via `assert_golden` and `UPDATE_GOLDEN=1`, in a new `tests/test_golden_calechip.py`. Alternatively use the TS outputs as the only goldens and compare after normalisation. I prefer both: the TS outputs prove parity, the Python outputs are the regression guard.
   - Input matrix per type:
     - a baseline (single day, org_code set, location set);
     - a range within one month, across months, across years;
     - null `org_code`;
     - null or whitespace `location`;
     - Vietnamese diacritics;
     - an `&`, `<`, `>`, `"` and `'` in names;
     - a guest invitation with a 64-hex token.
5b. **Parity test.** Compare the TS reference to the Python render after normalisation: map `&#34;` to `&quot;` (and compare after collapsing whitespace between `>` and `<`, if templates are not whitespace-controlled), and strip one trailing newline in text. Text and subject should otherwise be byte-exact.
6. **Allowed diffs to list in the PR:**
   - `&#34;` vs `&quot;`.
   - Inter-tag whitespace, if any.
   - Collapsed multiple spaces in the subject.
   - PlainText rejections and NFKC and strip of names.
   - Stricter `event.id` (UUID) and token and `org_code` patterns.
   - Rejected nulls on the opposite-kind fields (`guest_token: null` and so on).
   - Lax dates.
7. **Token never logged.**
   - `Field(repr=False)` on `guest_token` so the model repr and error repr never show it. `hide_input_in_errors=True` is already enforced by `MailData`.
   - `RenderedMail` already hides subject, html and text via `repr=False`. The HTML contains the token in the button link, so keep it out of logs.
   - Add a test with `caplog` at DEBUG covering compose, preview and a 422 on a bad token. It should find no occurrence of the token string. Error `details` are paths only.
   - `/v1/types` schema and `/v1/preview` responses are the caller's own data.
8. **Fixture fix.** Either switch the `CALECHIP_EXAMPLE_NOTICE` fixture to a layout-independent shape (give it `_app_url`/`_subject` compatible content) or delete it once real types exist. The decision is open; default below.
9. **Split.** One PR is workable but heavy:
   - 7 types, about 21 golden files of about 7 KB HTML each, per-type templates, plus an engine change on a High path.
   - The risk is concentrated in two places: the engine change and the guest token link.
   - Proposed split: **007a** is the engine context (`_subject`, `_app_url`), the calechip layout, date macros, `EventInfo`, `CalechipEventData`, the TS-reference harness, and the 5 event types (shared model and macros). **007b** is `INVITATION_GUEST` and `INVITATION_MEMBER` (member delegates to the `event_invited` words, so it costs little; guest adds the token path and log tests).
   - If Ming prefers one PR, keep it as two commits in that order for review.

## Risks

- **High-path engine change** (`app/render/*`) in a ticket that is a template port. Keep it to two context variables, with fail-closed behaviour when no origin is configured.
- **`MAIL_APP_ORIGINS[calechip][0]` as the app URL assumes calechip's real `APP_URL` has no path** (the TS appends `/${orgCode}/events/...`). I could not confirm the prod value from the repo. It is a deployment value, and I did not read env or config files. If it has a path, a separate config key is needed.
- **Byte parity is fragile.** Whitespace in templates and Jinja's `&#34;` can silently diverge. The parity test with a documented normaliser limits this, but any later template edit needs the TS outputs regenerated or the parity case updated.
- **PlainText false positives** on legitimate event names and locations (`St.Louis`, `v2.final`) produce 422 and a dropped notification from calechip, whose DB trigger has no retry today (spec §9 says retries are added with the switch). Calechip should log the 422s, and Ming should accept this as D5's cost.
- **Guest link in HTML:** the token is a credential for the guest page. It sits in the rendered HTML and text (queue), the preview response, and Gmail. This is the same exposure as today. The risk is only a logging regression, hence the test.
- **`@model_validator(mode="after")` on `EventInfo`** might later be tightened by the walker. Consider it carefully against D5's "refuses custom validators". A field-level `@field_validator(mode="before")` is NOT caught by the walker today (only plain/wrap and Annotated validators are checked), which is a registry gap in MAIL-002b, not for this ticket; worth a debt issue.
- **Fixture and golden breakage:** replacing the calechip layout changes `tests/golden/CALECHIP_EXAMPLE_NOTICE.*` and `tests/test_golden.py`.

## Open questions (each with a proposed default)

1. **App URL source.** Use `MAIL_APP_ORIGINS[calechip][0]` (trailing slash stripped), or a new setting? Default: reuse the origins list and document "first entry is the canonical app URL". If calechip's APP_URL has a path, add a new key.
2. **Cross-field `end_date >= start_date`.** Allow an after-mode `@model_validator` on `EventInfo`? Default: yes, comparison only, no value in the message. Fallback if D5 forbids it: drop the check and list it as an accepted diff.
3. **Split the ticket?** Default: split into 007a (engine, layout, dates, 5 event types) and 007b (2 invitation types), sequential PRs against main. Alternative: one PR with two commits.
4. **Golden policy.** Default: commit both the TS reference outputs (`tests/golden/ts/`) and the Python goldens, with a normalised parity test (`&#34;`, inter-tag whitespace, trailing newline). Alternative: only TS outputs, template whitespace-controlled to byte-exact.
5. **`event.id` strictness.** Default: UUID pattern (calechip ids are uuid); an accepted diff vs TS's "any non-empty string".
6. **Empty-origin behaviour.** Default: raise a config-style error (fail closed) rather than render a mail without links.
7. **`CALECHIP_EXAMPLE_NOTICE` fixture.** Default: delete the calechip example type and its golden once the real types exist, and cover layout via the real types; keep the `SIMAP_EXAMPLE_NOTICE` one.
8. **Date strictness.** Default: lax `date`, with schema tests for the odd forms, listed as accepted diff. Alternative: add a `pattern` check on a string field; not possible with `date`.
9. **`mail.mmlabs.online` footer link `Contact`** has no href (TODO(verify) in `template.ts`). Default: port as plain text, same as today.

Relevant paths: `/home/user/wt-MAIL-007/app/registry/model.py`, `/home/user/wt-MAIL-007/app/registry/__init__.py`, `/home/user/wt-MAIL-007/app/render/env.py`, `/home/user/wt-MAIL-007/app/render/compose.py`, `/home/user/wt-MAIL-007/app/mail/text.py`, `/home/user/wt-MAIL-007/templates/_layouts/calechip.html.j2`, `/home/user/wt-MAIL-007/tests/golden_helper.py`, `/home/user/wt-MAIL-007/tests/fixtures/example_type.py`, `/home/user/wt-MAIL-007/tests/test_golden.py`, `/home/user/wt-MAIL-007/docs/spec-v1.md` (§5 rows 110-116, §9 calechip block ~288-305), `/home/user/wt-MAIL-007/work/decisions.md` (D3, D5), `/home/user/mmlabs-online/calechip/supabase/functions/send-event-email/template.ts`, and `/home/user/mmlabs-online/calechip/tests/event-email.test.ts` plus `tests/event-invitation.test.ts` (reusable input fixtures).
