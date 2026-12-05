Status: READY

READY on the stated defaults. Gate `plan-approval` applies (High path `app/**`). The questions for Ming are in
`## Questions for Ming`. None of them blocks: each has a default, and this plan follows the defaults. If Ming
answers Q1, Q2 or Q9 differently, the plan changes as written under that question.

**Implementation starts only after MAIL-008 merges.** See `## Assumptions` A1.

# Plan — MAIL-007a: calechip event mails (5 types), calechip layout, dates, TS-reference golden harness

The ticket is split (Q2, default). This plan covers **MAIL-007a**. MAIL-007b (the two invitation types and the
guest token) is described under `## Follow-up ticket MAIL-007b` so the orchestrator can create it on `main`.

## Scope summary
- Ticket goal: "calechip's event and invitation mails render from mail-service exactly as they do today, ready
  for calechip to switch."
- Ticket scope: "Types: `CALECHIP_EVENT_CREATED`, `_EVENT_INVITED`, `_ATTENDANCE_APPROVED`, `_ATTENDANCE_REJECTED`,
  `_ATTENDANCE_REMOVED`, `_INVITATION_GUEST`, `_INVITATION_MEMBER`" · "Data models mirroring
  `parseEventEmailRequest` / `parseInvitationEmailRequest` (snake_case), incl. `org_code` shape and `guest_token`" ·
  "`calechip` layout; links built from calechip's app URL and `org_code`" · "Golden snapshots generated from today's
  `renderEventEmail` / `renderInvitationEmail` output for fixed inputs".
- Ticket technical note: "run calechip's `template.ts` once with Deno/Node to produce expected HTML; commit only the
  outputs".
- Spec §5 rows (l.110-114), the 5 types in this slice: "`CALECHIP_EVENT_CREATED` | `calechip` | normal |
  `recipient_name`, `actor_name`, `org_code?`, `event{id,name,start_date,end_date,location?}` | `renderEventEmail`".
  The other 4 rows say "same | same".
- Spec §5 (l.150): "Layouts: … `calechip.html.j2`. Every type has a golden test (fixed input → stored snapshot)."
- Spec M13: "templates keep their current language (English)".
- D3: "`MAIL_APP_ORIGINS` … JSON map app key → allowed link origins. Empty = every link rejected (fail closed)."
- D5: "Every data leaf must be an allowed type: `PlainText` (required `max_length`, single-line, NFKC, rejects URLs,
  schemes, `www.`, e-mail addresses, domain-like tokens incl. dotted product names such as `Node.js` …), … `date`,
  … nested `MailData`, and `X | None` of these."
- CLAUDE.md R1 (no leaks), R3 (one registry entry and a golden test per type), R4 (escape everything).
- Source of truth for today's output: calechip `supabase/functions/send-event-email/template.ts` at commit
  `47bbdd0b72714d59843e2589c412fb940a36f95d` (`parseEventEmailRequest` l.123-155, `formatEventDates` l.159-177,
  `formatEventWeekdays` l.192-199, `wordsFor` l.202-246, `BADGE_TONE` l.257-263, `renderEventEmail` l.290-310,
  `renderLayout` l.333-469).

## Acceptance criteria → verification
Criteria 1–4 are the ticket ACs restricted to the 5 event types. The invitation half of AC1/AC2 and all of AC3
(guest token) move to MAIL-007b.

| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | Each of the 5 event types renders subject, HTML and text that match today's `renderEventEmail` output for the same input. The allowed diffs are listed in the PR. | `tests/test_calechip_parity.py › test_matches_ts_reference[<case>]` for every case in `tests/golden/calechip_ts/cases.json`. Subject and text must be byte-equal. HTML must be equal after `normalise_html` (the two rules in `## Allowed diffs`). The PR body has the allowed-diff list copied from this plan. |
| 2 | Data that `template.ts` rejects gets a 422 here (event types). | `tests/test_calechip_parity.py › test_ts_rejects_we_reject[<case>]`: every `invalid` case that the TS harness recorded as rejected (`parseEventEmailRequest` returned null) raises `InvalidDataError` (status 422). Also the named schema tests in `tests/test_calechip_types.py` (see `## Tests to write`). |
| 3 | Dates render as they do today (`formatEventDates`, weekday line). | `tests/test_calechip_format.py › test_dates_match_ts_table` compares all pairs in `tests/golden/calechip_ts/dates.json`, generated from the exported TS functions. The named vectors are in `test_format_dates_branches` / `test_weekdays`. Every parity case also contains the date chip. |
| 4 | Links are built from calechip's app URL and `org_code` (ticket scope). | `tests/test_calechip_format.py › test_event_links_*`. `tests/test_calechip_types.py › test_no_origin_is_503` and `test_app_url_never_from_data`. Parity cases `created_no_org` / `created_org_null` render root links. |
| 5 | R3: each of the 5 types is one registry entry with a golden test, and it registers under the default-deny walker. | `tests/test_calechip_types.py › test_registered_in_all_types` (`build_registry()` with the real `ALL_TYPES` holds all 5 types, app `calechip`, priority `normal`, layout `calechip`, `link_fields == ()`). `test_golden_<type>` (5 Python goldens). `tests/test_startup.py` stays green. |
| 6 | The identifier leaf type is default-deny. An identifier without an anchored ASCII pattern and a `max_length` is refused at registration. | `tests/test_identifier.py` (see `## Tests to write`). |
| 7 | R1: a 422 for a calechip type carries field paths only, never a value. | `tests/test_calechip_types.py › test_422_details_have_no_values` uses a sentinel in every field and checks `str(exc.details)` and the caplog text. |
| 8 | The existing behaviour stays green: example fixtures, `/v1/types`, preview, template guard. | `make check` passes. `docker build .` passes. |

## Ming verification after merge
- Look at each of the 5 types in a real mail client: run the app locally with `MAIL_TRANSPORT=mailpit`, call
  `/v1/preview` or send to Mailpit, and open the Mailpit UI. Compare each with a mail calechip sends today. This is
  the ticket's "Manual: preview each type". The reviewer can call `/v1/preview` locally, but how the mail looks in
  a mail client is Ming's call.
- Before calechip switches (P6a), not before this merge: confirm calechip's production `APP_URL` is a bare origin
  (no path), as Q1 assumes. Also run the read-only measurement from Q3 against calechip production data.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/mail/identifier.py` | **new**, leaf module (stdlib + pydantic only). `_IdentifierMarker` class and `IDENTIFIER = _IdentifierMarker()` instance, `is_identifier(metadata) -> bool`. Docstring: an identifier is an ASCII token checked by an anchored pattern. It gets no NFKC and no strip, so a near-miss is refused, not repaired. | `org_code` and `event.id` are not free text. `PlainText` would NFKC and strip them (security consult F4/R-c). Q9 | **Yes** |
| `app/registry/model.py` | (a) walker (`_leaf_paths`, l.103-122): a new branch `inner is str and is_identifier(metadata)` that accepts the field only if the metadata has a `StringConstraints` with an ASCII `pattern` starting `^` and ending `$`, a `max_length` from 1 to 256, and no `strip_whitespace`/`to_lower`/`to_upper`, and the field does not also carry the PlainText marker. Otherwise `RegistryError("{name}: identifier field {path} needs an anchored ASCII pattern and max_length")`. (b) `MailType` (l.43-52): a new optional field `context: Callable[[Any, str], Mapping[str, str]] \| None = None` ("values computed from the validated data and the app URL, given to templates as `_computed`"). No other changes. | Q9. Links and dates are built in Python (security R-b; planner rule 6, pure logic first) | **Yes** |
| `app/render/links.py` | Add `app_url(origins: Sequence[str]) -> str \| None`: returns the first entry if `parse_origin` accepts it, with any trailing `/` stripped, otherwise None. | Q1 default: the app URL is the first calechip origin | **Yes** |
| `app/render/compose.py` | After the link check (l.41-43): if `mail_type.context` is set, `url = app_url(origins.get(mail_type.app, ()))`. If `url is None`, raise `ServiceUnavailableError("Mail type is not configured")` (existing class, `app/core/errors.py` l.77-79, 503 `service_unavailable`, no details). Else pass `extra={"_computed": mail_type.context(model, url)}` to `renderer.render`. | Fail closed (D3) without a permanent 422 to calechip (security F7). Q1 | **Yes** |
| `app/render/env.py` | `Renderer.render(..., extra: Mapping[str, object] \| None = None)`: merge `extra` into the HTML and text contexts, not the subject, next to MAIL-008's `_subject`. Assert that no `extra` key collides with a data key or `_subject` (data keys cannot start with `_`). | carries `_computed` to templates | **Yes** (MAIL-008 hotspot) |
| `app/registry/calechip.py` | **new**. Identifier aliases `OrgCode`, `EventId`. Models `EventInfo(MailData)` and `CalechipEventData(MailData)`. The 5 `MailType`s and `TYPES`. See `## Data model`. | ticket scope, spec §5 | **Yes** |
| `app/registry/calechip_format.py` | **new**, pure functions and no Jinja: `format_event_dates(start, end)`, `format_event_weekdays(start, end)`, `event_links(org_code, event_id, app_url)`, `event_context(data, app_url) -> dict[str, str]`. Port of TS l.159-177, l.192-199, l.112-114, l.292-302. | AC3, AC4; rule 6 | **Yes** |
| `app/registry/__init__.py` | **Two lines only.** Add `from app.registry import calechip as _calechip` with the other imports, and add `*_calechip.TYPES` to the `ALL_TYPES` tuple (l.8). Do not reflow. | wire into startup | **Yes** (hotspot: 008, 009) |
| `templates/_layouts/calechip.html.j2` | **replace the placeholder.** The document shell from TS l.396-405 and l.464-468: doctype, `<html lang="en">`, head with `<title>{{ _subject }}</title>` (autoescaped, from MAIL-008), the Google Fonts `<link>`, the body and the outer page table, and `{% include _content_template %}` in place of the card. | spec §5 layout; parity | No (Medium) |
| `templates/calechip/_card.html.j2` | **new.** Macros: `card(...)` (header with logo, name, caption and badge; headline, greeting and intro; detail panel; button; opt-out slot; footer strip), plus `panel_row` and `footer_link`. The badge tones are a dict literal from TS l.257-263. The constants (colours, `FONT`, `CAPTION`, `MMLABS_URL`) are literal text. The opt-out sentence is a **caller block** (`{% call %}`), so 007b's guest footer needs no macro change. | layout parity, TS l.333-469 | No |
| `templates/calechip/_text.txt.j2` | **new.** One macro `text(...)` that emits TS `textLines` (l.341-358), joined by `\n`, with no trailing newline. | text parity | No |
| `templates/calechip/{event_created,event_invited,attendance_approved,attendance_rejected,attendance_removed}.html.j2` | **new**, 5 thin files. Each imports `_card` and calls `card(...)` with that type's words from `wordsFor` (badge, tone key, headline, intro, button label). The greeting is `"Hi " ~ recipient_name ~ ","`. The caller block holds the member opt-out sentence with the Profile link. | per-type words | No |
| `templates/calechip/{…same 5…}.txt.j2` | **new**, 5 thin files that call `text(...)`. **No trailing newline in the file** (`keep_trailing_newline=True`, `env.py` l.21). | text parity | No |
| `tests/fixtures/example_type.py` | One line (l.32): `CALECHIP_EXAMPLE_NOTICE` uses `layout="mmlabs"`. Six tests use this fixture for app-scoping checks, and it cannot supply `_computed`. | Q7 | No |
| `tests/golden/CALECHIP_EXAMPLE_NOTICE.html` | regenerate (`UPDATE_GOLDEN=1`) after the layout swap | follows from the line above | No |
| `tests/test_identifier.py` | **new**: walker rules for identifiers | AC6 | No |
| `tests/test_render_context.py` | **new**: `app_url()`, the compose `context` hook, the 503 path, the `extra` merge, all with a fake test type | AC4, engine | No |
| `tests/test_calechip_format.py` | **new**: dates, weekdays, links | AC3, AC4 | No |
| `tests/test_calechip_types.py` | **new**: registration, schema and 422 tests, D5 negative fixtures, R1, Python goldens | AC2, AC5, AC7 | No |
| `tests/test_calechip_parity.py` | **new**: TS-reference harness (reads `tests/golden/calechip_ts/`) | AC1, AC2 | No |
| `tests/golden/calechip_ts/cases.json`, `dates.json`, `verdicts.json`, `SOURCE.txt`, `<case>.{subject.txt,html,txt}` | **new, generated once** by the scratch generator (Approach step 6). Only the outputs and the input JSON are committed. | ticket technical note | No |
| `tests/golden/CALECHIP_EVENT_CREATED.*`, `…_EVENT_INVITED.*`, `…_ATTENDANCE_APPROVED.*`, `…_ATTENDANCE_REJECTED.*`, `…_ATTENDANCE_REMOVED.*` (`.subject.txt`, `.html`, `.txt`) | **new**, 15 files from `assert_golden` (baseline case per type) | R3 | No |

Not touched: `tests/conftest.py`, whose `ORIGINS` already has the one `calechip` line (l.74). Also not touched:
`app/core/config.py`, `.env.example` (no new config key under Q1's default), `app/mail/text.py`,
`app/mail/types.py`, `app/render/message.py`, `templates/_layouts/mmlabs.html.j2`, and `app/modules/**`.

## Data model / migration
No database. Pydantic models in `app/registry/calechip.py`. Every model subclasses `MailData` (`extra="forbid"`,
`hide_input_in_errors=True`).

```python
OrgCode = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]([a-z0-9-]{0,30}[a-z0-9])?$", max_length=32), IDENTIFIER]
EventId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", max_length=36), IDENTIFIER]

class EventInfo(MailData):
    id: EventId
    name: PlainText = Field(min_length=1, max_length=500)                # Q4
    start_date: date
    end_date: date
    location: PlainText | None = Field(default=None, max_length=500)     # spec §5 `location?`; "" or blank = no row

    @model_validator(mode="after")                                       # Q10
    def _end_not_before_start(self) -> Self:
        if self.end_date < self.start_date:
            raise PydanticCustomError("end_before_start", "end_date must not be before start_date")
        return self

class CalechipEventData(MailData):
    recipient_name: PlainText = Field(min_length=1, max_length=200)      # Q4
    actor_name: PlainText = Field(min_length=1, max_length=200)
    org_code: OrgCode | None = None
    event: EventInfo
```

- The `OrgCode` pattern is TS `ORG_CODE_SHAPE` (l.41), unchanged. It implies 1–32 characters. Calechip's
  reserved words are not mirrored (security Q4: the database constraint is the control).
- The 5 `MailType`s: `app="calechip"`, `layout="calechip"`, `priority=Priority.NORMAL`, `link_fields=()`,
  `context=event_context`, `template="calechip/<kind>"`. The subjects come from `wordsFor` (TS l.209-244):
  - `{{ actor_name }} announced {{ event.name }}`
  - `{{ actor_name }} invited you to {{ event.name }}`
  - `Your request to join {{ event.name }} was approved`
  - `Your request to join {{ event.name }} was declined`
  - `You were removed from {{ event.name }}`
- `event_context(data, url)` returns:
  - `logo_url = f"{url}/logo.png?v=2"`
  - `product_url = url`
  - `button_url = f"{base}/events/{quote(id, safe='')}"`
  - `profile_url = f"{base}/profile"`
  - `dates`
  - `weekdays`

  `base` is `f"{url}/{quote(org_code, safe='')}"` when `org_code` is set, else `url`. For validated input `quote` is
  a no-op, so links are byte-equal to TS `encodeURIComponent`. It is kept as defence in depth. Jinja `|urlencode` is
  never used: it keeps `/` and escapes `!*'()` (both consults).
- `format_event_dates` and `format_event_weekdays` use explicit tuples (`MONTHS`, `WEEKDAYS`, `WEEKDAYS_LONG`
  indexed by `(d.weekday() + 1) % 7`, so Sunday = 0 as in TS). They never use `strftime` (it depends on locale)
  and never zero-pad. The separator is an en dash U+2013: unspaced within one month, spaced across months or years.
  The TS fallback branches (unparseable dates) are unreachable after validation and are not ported.

Request mapping for calechip's P6a ticket (record it in the PR body):
- `notificationId` becomes the `Idempotency-Key` header.
- `kind` becomes the type name `CALECHIP_<KIND>`.
- `to` moves to the top level.
- `recipientName` → `recipient_name`, `actorName` → `actor_name`, `orgCode` → `org_code`.
- `event.startDate` / `event.endDate` → `event.start_date` / `event.end_date`.

## API contract
No endpoint or shape change.

| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| GET | `/v1/types` | — | now lists the 5 `CALECHIP_*` event types for caller `calechip`, with their JSON schemas | 200 | caller app |
| POST | `/v1/preview` | `{type: CALECHIP_<EVENT>, data}` | `{subject, html, text}` | 200; 422 `invalid_data`; 403 `type_not_allowed`; **503 `service_unavailable`** when no usable `MAIL_APP_ORIGINS["calechip"]` origin exists (an existing code and envelope, not new) | caller app (D4 stub in local/test) |

`POST /v1/messages` does not exist yet (MAIL-004). It will call the same `compose`, so the same codes apply.

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `test_identifier.py › test_identifier_accepted` | a fake model with `OrgCode`, `EventId` and `X \| None` of them registers |
| `› test_identifier_without_pattern_refused` / `_unanchored_pattern_refused` / `_non_ascii_pattern_refused` / `_without_max_length_refused` / `_max_length_over_256_refused` / `_with_strip_whitespace_refused` / `_with_plain_text_marker_refused` | default-deny (AC6, security risk 2) |
| `› test_plain_str_still_refused` | an unmarked `str` with a pattern is still refused (D5 unchanged) |
| `› test_identifier_no_normalisation` | `" acme"`, `"acme\n"`, `"ＡＣＭＥ"` (fullwidth), `"ACME"` are refused, not repaired |
| `test_render_context.py › test_app_url_first_origin` / `_strips_slash` / `_none_when_empty` / `_none_when_malformed` | `app_url()` |
| `› test_context_hook_gets_validated_model_and_url` | the hook receives the model and `https://calechip.example.test`, and the template sees `_computed` |
| `› test_no_origin_is_503_after_validation` | empty origins → `ServiceUnavailableError` (503, no details). Bad data with empty origins is still 422 (validation runs first) |
| `› test_types_without_context_unchanged` | the example types render as before, with no `_computed` |
| `test_calechip_format.py › test_format_dates_branches` | `2026-10-12` → `12 Oct 2026`; `2026-10-12..14` → `12–14 Oct 2026`; `2026-10-30..2026-11-02` → `30 Oct – 2 Nov 2026`; `2026-12-30..2027-01-02` → `30 Dec 2026 – 2 Jan 2027` |
| `› test_weekdays` | `2026-10-12` → `Monday`; `2026-12-06` → `Sunday`; `2026-10-12..14` → `Mon – Wed`; `2026-12-30..2027-01-02` → `Wed – Sat`; `2028-02-29` |
| `› test_dates_match_ts_table` | every pair in `calechip_ts/dates.json` (≈ 40 pairs across all branches, leap years, every weekday) equals TS `formatEventDates` / `formatEventWeekdays` (AC3) |
| `› test_event_links_with_org` / `_without_org` | `{url}/acme-test/events/<id>` and `{url}/acme-test/profile`; root links when `org_code` is None |
| `› test_event_links_encode_segments` | `event_links` called directly with `"a/b?c"` encodes to `a%2Fb%3Fc` (defence in depth; validation never lets this through) |
| `test_calechip_types.py › test_registered_in_all_types` | AC5 |
| `› test_golden_<type>` ×5 | R3 Python goldens, baseline input |
| `› test_missing_required_422[<path>]` | missing `recipient_name`, `actor_name`, `event`, `event.id`, `event.name`, `event.start_date`, `event.end_date` |
| `› test_blank_names_422[<path>]` | `"   "` in `recipient_name`, `actor_name`, `event.name` (TS `nonEmpty`) |
| `› test_bad_dates_422[<value>]` | `2026-02-30`, `2026/12/01`, `""`, `"12-10-2026"`, `None` |
| `› test_end_before_start_422` | reason `end_before_start`, field `data.event` |
| `› test_bad_org_code_422[<value>]` | `""`, `"Acme"`, `"-acme"`, `"acme-"`, `"a/b"`, `"../x"`, `"acme.test"`, 33 chars, `123` |
| `› test_bad_event_id_422[<value>]` | `""`, `"42"`, uppercase UUID, UUID + `"\n"`, `"../x"` (stricter than TS: allowed diff) |
| `› test_location_non_string_422` | `123`, `{}` |
| `› test_extra_keys_422[<key>]` | `app_url`, `base_url`, `kind`, `notification_id`, `to`, `event.description` → `extra_forbidden` (security R-a) |
| `› test_plain_text_rejections_422[<field>-<value>]` | **D5 negative fixtures** (the Q3 compatibility gap, visible in tests): location `TP.HCM`, `Q.1, TP.HCM`, `P.Bến Nghé`, `meet.google.com/abc-defg`, `https://zoom.us/j/1`; event name `Node.js meetup`; actor name `a@b.vn`; a name with `\n`. Reason `plain_text_link` |
| `› test_plain_text_accepted[<value>]` | `Dr. Smith`, `Q&A`, `Phòng 3.1`, `Quận 1, Hồ Chí Minh`, `Tầng 5, 123 Lê Lợi, Q.1`, `St. Louis`, `Nguyễn Thị Ánh` render |
| `› test_location_blank_or_absent_no_row` | `None`, `""`, `"   "`, key absent → no `Where` row in HTML, no location line in text |
| `› test_422_details_have_no_values` | AC7, sentinel in every field, details and caplog (DEBUG) contain no sentinel |
| `› test_app_url_never_from_data` | `app_url`/`base_url` in data → 422. Rendered links use the configured origin only |
| `› test_subject_not_html_escaped_html_title_escaped` | subject keeps `<b>x</b> & "q"`. HTML `<title>` has `&lt;b&gt;x&lt;/b&gt; &amp; &#34;q&#34;` (R4) |
| `test_calechip_parity.py › test_matches_ts_reference[<case>]` | AC1 (cases below) |
| `› test_ts_rejects_we_reject[<case>]` | AC2: every `invalid` case marked `rejected` in `verdicts.json` → 422 |
| `› test_normalise_html_rules` | the normaliser only maps `&#34;`→`&quot;` and drops newline-containing whitespace between `>` and `<`. A space-only gap or a changed character still fails |
| `› test_ts_reference_is_synthetic` | `cases.json` holds no address outside `example.test`, and every UUID is `00000000-0000-4000-8000-…` (security R-g) |

Parity cases (`cases.json`, all synthetic: app URL `https://calechip.example.test`, org `acme-test`, UUIDs
`00000000-0000-4000-8000-00000000000N`):
- `<kind>_baseline` ×5: single day, `org_code` set, location set, Vietnamese names.
- On `EVENT_CREATED`:
  - `range_same_month`
  - `range_cross_month`
  - `range_cross_year`
  - `no_org` (key absent)
  - `org_null`
  - `location_null`
  - `location_blank` (`"   "`)
  - `escaping` (`<b>x</b> & "q" 'a'` in both names and the event name)
  - `sunday_single`
- `invalid` cases, sent to both sides: blank name, `2026-02-30`, end before start, `org_code` `"Acme"` / `"a/b"`, missing `event`, `location: 123`.

## Approach
1. **Rebase on `main` after MAIL-008 merges.** Read MAIL-008's final `env.py`/`compose.py`/`types.py` and use its
   `_subject` context variable as-is (A1). Do not add a second `_subject`.
2. `app/mail/identifier.py` and the walker branch in `model.py`. Write `tests/test_identifier.py` first and see it
   fail, then implement.
3. `app_url()` in `links.py`, the `extra` parameter in `env.py`, the `context` hook in `compose.py`, and
   `MailType.context`. Then `tests/test_render_context.py`.
4. `app/registry/calechip_format.py` with `tests/test_calechip_format.py`. The named vectors come first; the
   `dates.json` comparison comes after step 6.
5. `app/registry/calechip.py`. Wire it with the two lines in `app/registry/__init__.py`. Run
   `uv run python -c "from app.registry import build_registry; build_registry()"` and expect no `RegistryError`.
6. **TS reference (generate once, commit outputs only).**
   - Write `cases.json` by hand.
   - Write the generator in the session scratchpad, **not in the repo**. It does
     `await import("/home/user/mmlabs-online/calechip/supabase/functions/send-event-email/template.ts")`. It imports
     only `template.ts` and **never `index.ts`** (index needs SMTP settings and secrets).
   - For each valid case the generator:
     - maps snake_case to the TS camelCase request (adding `notificationId`, `kind`, `to: "recipient@example.test"`, and `location: null` when the key is absent);
     - asserts `parseEventEmailRequest` is non-null;
     - calls `renderEventEmail(req, "https://calechip.example.test")`;
     - writes `<case>.subject.txt`, `.html` and `.txt` exactly, with no added newline.
   - For each `invalid` case it records `rejected`/`accepted` in `verdicts.json`.
   - It writes `dates.json` from `formatEventDates`/`formatEventWeekdays` over a fixed pair list.
   - It writes `SOURCE.txt` with the calechip SHA `47bbdd0b72714d59843e2589c412fb940a36f95d`, the file path, the
     Node version (`/opt/node22/bin/node --version`) and the date.
   - Command: `/opt/node22/bin/node <scratch>/gen.mjs <repo>/tests/golden/calechip_ts`.
   - Paste the generator source verbatim into `work/tickets/MAIL-007/impl-log.md`, so the outputs can be regenerated
     without a code file in the repo.
7. Templates: the layout, `_card.html.j2`, `_text.txt.j2`, and the 10 per-type files.
   - Aim for byte equality: write the HTML so that tag boundaries either touch or break only at a newline (the
     normaliser drops those).
   - Never use `|safe`/`Markup` (`tests/test_template_guard.py`).
   - The entities `&#128338;`, `&#128205;`, `&#9993;`, `&#8226;`, `&#8250;` stay literal template text.
   - The Contact footer item stays a `<span>` with no href, as TS does today (TS l.380-383, TODO(verify) there).
8. `tests/test_calechip_parity.py`, then `tests/test_calechip_types.py`. Run
   `UPDATE_GOLDEN=1 uv run pytest tests/test_calechip_types.py tests/test_golden.py` once (5 new goldens and the
   regenerated `CALECHIP_EXAMPLE_NOTICE.html`), read every golden file, then run `make check` without the flag.
9. The PR body holds the `## Allowed diffs` list, the request mapping, and a note that `/v1/preview` can now return
   503 for calechip when origins are unset.

CLAUDE.md rules:
- R1: no value goes in details or logs. Tested.
- R3: one entry and a golden test per type.
- R4: autoescape. Links use only the configured origin. No `|safe`.
- R6: no new config under Q1's default.
- R8: the calechip-side changes (P6a body mapping, 4xx monitoring) go to calechip tickets, not here.

## Allowed diffs (to copy into the PR)
1. **HTML `"` is `&#34;`** (markupsafe), where TS writes `&quot;`. The two are equal in meaning. The normaliser rule maps it.
2. **Line breaks between tags** in the HTML, where the templates are written multi-line: whitespace that contains a newline and sits between `>` and `<`. This is the second normaliser rule. Spaces without a newline are not allowed.
3. **Subject whitespace is collapsed** (`env.py` l.50) when a name has inner runs of spaces. TS keeps them.
4. **Input normalisation** by `PlainText`: NFKC (decomposed Vietnamese becomes composed) and strip (leading and trailing spaces removed) on names, the event name and the location.
5. **Stricter than TS:**
   - `PlainText` refuses links, domains such as `TP.HCM`, e-mail addresses, control characters and newlines (D5).
   - Length caps: names 200, event name and location 500 (Q4).
   - `event.id` must be a lowercase UUID (Q5).
   - Unknown keys are refused (`extra="forbid"`).
6. **Looser than TS:**
   - The `location` key may be absent (spec §5 `location?`). TS requires the key with a string or null value.
   - `date` in lax mode also accepts a unix int and `YYYY-MM-DDT00:00:00` (Q8).
7. **Error mode:** with no calechip origin configured, the answer is 503 `service_unavailable`. TS's Edge Function had its own `APP_URL` env.

## Specialist input used
- **api-platform-engineer.** Adopted:
  - Node type-stripping import of `template.ts` (verified again: `/opt/node22/bin/node` renders it with no flags).
  - The model shapes and the `location` truthiness rule.
  - `min_length=1` for TS `nonEmpty`.
  - The `org_code` regex.
  - The UUID constraint on `event.id`.
  - An after-mode model validator for the date order.
  - The thin per-type templates with shared macros.
  - Both TS-reference and Python goldens, with a documented normaliser.
  - The allowed-diff list and the fixture breakage.
  - The 007a/007b split.

  Rejected:
  - Building URLs in Jinja with `|urlencode` (the security consult's R-b is safer and easier to test).
  - `PlainText` plus pattern for identifiers, since NFKC and strip repair near-misses (Q9).
  - A Jinja date macro (dates go in pure Python, planner rule 6, compared with a TS-generated table).
  - Deleting `CALECHIP_EXAMPLE_NOTICE` (six tests use it; Q7).
  - Its error-type candidates for empty origins (422 `link_not_allowed` would be a permanent failure for calechip; 503 is used).
- **security-architect.** Adopted:
  - F3/R-b: build URLs in Python with `quote(safe="")`, under a context key that data cannot supply, plus a test that `app_url` in data gets 422.
  - F4/R-c: a narrow identifier leaf type, pattern required, no NFKC and no strip, with refusal tests.
  - F6/R-g/R-h: negative fixtures for `TP.HCM` and meeting links; synthetic fixtures with the calechip SHA recorded; D5 not loosened; a measurement before P6a (Q3).
  - R-d: `min_length=1`; after model validator; per-kind field sets.
  - R-f: `<title>` from autoescaped data and never `Markup`; the guest footer written directly (007b).
  - R-e: token hygiene tests (in 007b).

  Rejected or changed:
  - A new `CALECHIP_APP_URL` setting (Q1 default reuses the origins list, so the two cannot drift; the setting is the alternative).
  - `location` required but nullable (spec §5 says `location?`, and the spec wins).
  - `uuid.UUID` added to the walker's scalars (one identifier mechanism covers all three fields; Q5).
  - `strict=True` on dates (it breaks python-mode `model_validate` of ISO strings, as MAIL-009 also verified).

## Assumptions
- **A1. Builds on MAIL-008's plan: `_subject` in the context.**
  - MAIL-008 owns the shared engine changes: `_subject` in the template context, and per-layout inline assets in `RenderedMail`/`build_email`.
  - MAIL-007 uses `_subject` in the calechip layout's `<title>` and plans no second `_subject` change.
  - The calechip layout has **no inline assets**. The logo stays a remote `{url}/logo.png?v=2` image as today, so it gets no entry in MAIL-008's per-layout asset map.
  - Aligned with `/home/user/wt-MAIL-008/work/tickets/MAIL-008/plan.md` (READY), which renders the subject first and passes `_subject=<line>` into the HTML and text contexts of every type (`env.py`).
  - That plan also adds `RenderedMail.inline`, `app/render/assets.py` (`LAYOUT_INLINE`, keyed by layout) and the related part in `build_email`. MAIL-007 adds no calechip entry there.
  - It states "Do not add `_app_url` (MAIL-007 owns it)". MAIL-007 does not add `_app_url` either: templates get `_computed` from the `MailType.context` hook.
  - It keeps `CALECHIP_EXAMPLE_NOTICE.*` unchanged. MAIL-007 then moves that fixture to the `mmlabs` layout (Q7) and regenerates its HTML golden on top of MAIL-008's layout.
  - If what lands differs from that plan, the implementer uses what landed and records it in impl-log.
- **A2. Hotspots in batch 2026-12-05-1.**
  - `app/render/env.py` and `app/render/compose.py` are changed by MAIL-008 too (`_subject`, inline assets). MAIL-007 is implemented after MAIL-008 merges, so the only work is reading the merged code.
  - `app/registry/__init__.py` (MAIL-008, MAIL-009): one import and one tuple entry each. Resolve by keeping every entry.
  - `app/registry/model.py`: the walker branch and `MailType.context`. MAIL-009 does not touch it; MAIL-008 might, for the IDENTITY link type.
  - `tests/golden/CALECHIP_EXAMPLE_NOTICE.html` is regenerated against the merged `mmlabs` layout.
- **A3.** A model-level `@model_validator(mode="after")` that only compares two validated dates is within D5. The walker inspects field validators only (`model.py` l.84-88), and D5 lists allowed leaf types, not model checks. Q10 asks Ming to confirm.
- **A4.** The Contact footer link keeps no href, as TS does today (api consult Q9). The Google Fonts `<link>` and `lang="en"` are ported unchanged for parity (spec M13).
- **A5.** The first entry of `MAIL_APP_ORIGINS["calechip"]` is calechip's canonical app URL (Q1). This adds no config key, so no decisions.md entry is needed. MAIL-006, if it replaces the origins source (D3), must keep a "canonical first origin". Note it in that ticket.
- **A6.** Dates follow MAIL-009's Q4 outcome. If Ming picks MAIL-009 Q4 option B (`StrictAwareDatetime` with a walker change), a matching strict `date` is a follow-up, not part of this ticket.
- **A7.** `event.description` is never rendered (TS never renders it) and is refused as an extra key.

## Questions for Ming
Batched. Each has a default; the plan follows the defaults.

1. **Where the calechip app URL comes from.** It is used for links, the logo and the footer.
   - **Default:** reuse the first entry of `MAIL_APP_ORIGINS["calechip"]`, with no new key. Links can never leave the allowed origins, and the URL and the allowlist cannot drift apart. Missing → 503.
   - **Alternative:** a new `CALECHIP_APP_URL` setting that must also be in `MAIL_APP_ORIGINS["calechip"]` and is required in production once calechip types are registered (security consult). This adds a key to `config.py`, `.env.example`, `tests/conftest.py CONFIG_KEYS` and a decisions.md entry, about 40 more lines.
   - Either way, please confirm before P6a that calechip's production `APP_URL` has no path, since an origin cannot carry one.
   - Why it matters: every link in all 7 mails depends on it.
2. **Split the ticket?**
   - **Default:** yes.
     - **007a** (this plan): the engine hook, identifiers, layout, dates, the 5 event types and the harness.
     - **007b**: the 2 invitation types, the guest token and the token-leak tests.
   - Why: 007a alone is about 750–900 hand-written lines plus generated goldens. The guest token (a shared key to the whole event, security F1) deserves its own review.
   - **Alternative:** one PR with two commits in that order.
3. **Calechip text that `PlainText` (D5) refuses.** Examples are Vietnamese address abbreviations (`TP.HCM`, `P.Bến Nghé`, `H.Củ Chi`), online meeting links in the location, and names like `Node.js meetup`. Today these mails are sent; after the switch they get a permanent 422, and since calechip posts fire-and-forget the mail is silently lost.
   - **Default:** keep D5 as it is in MAIL-007 (fail closed). The negative fixtures above make the gap visible in tests.
   - Before P6a, Ming runs a read-only count on calechip production of event names, locations and display names that fail `PlainText` or the Q4 lengths. We add a Ming-todo item.
   - If there are hits, a `decision` issue proposes the next step. Options: calechip nulls a location that would be refused before posting, or a separate `LocationText` type that allows dotted abbreviations but no scheme, `www.` or `/`.
   - This is reversible. Why it matters: silent mail loss after the switch (security F6/F7).
4. **Length caps** (calechip has none today).
   - **Default:** person names 200; event name and location 500 (under the walker's 2000 cap).
   - Revisit with the Q3 count.
5. **`event.id` strictness.**
   - **Default:** lowercase UUID identifier. Calechip ids are `uuid`, and Postgres sends lowercase text.
   - Alternatives: `uuid.UUID` as a new walker scalar (it also accepts braces, no hyphens and `urn:` forms, and re-formats the value), or any non-empty identifier (TS parity).
6. **Golden policy.**
   - **Default:** commit the TS outputs (`tests/golden/calechip_ts/`) with a parity test, using a normaliser with exactly two rules (`&#34;`→`&quot;`; newline whitespace between tags). Also commit one Python golden per type as the regression guard (R3).
   - **Alternative:** TS outputs only, with templates written byte-exact (no normaliser rule 2).
7. **`CALECHIP_EXAMPLE_NOTICE` test fixture.** It renders through the calechip layout, which now needs computed links.
   - **Default:** keep the fixture and switch it to the `mmlabs` layout. Six tests use it to check app scoping.
   - **Alternative:** delete it and rewrite those tests against the real calechip types.
8. **Lax dates.** Pydantic's `date` also accepts a unix int and `YYYY-MM-DDT00:00:00`, which TS refuses.
   - **Default:** accept as a listed diff (calechip sends `YYYY-MM-DD`). Follow MAIL-009 Q4 if Ming picks a strict type there.
9. **A new allowed leaf type, `Identifier`.** This adds to D5's list, so it needs a new decision entry (D9) that names D5.
   - It is an ASCII token checked by a required anchored pattern and a `max_length`, with no NFKC and no strip. It is used for `org_code`, `event.id` and (007b) `guest_token`.
   - **Default:** yes. Record it as D9.
   - **Alternative:** `PlainText` with a `pattern`, which needs no D5 change. But NFKC and strip then silently repair near-misses (`" acme"`, a fullwidth `ａ`, a token with a trailing space) that TS refuses.
10. **Date-order check.**
    - **Default:** yes. An after-mode model validator on `EventInfo` (`end_date >= start_date`, fixed message, no value) is acceptable under D5.
    - **Alternative:** drop the check and list it as a diff. That breaks AC2 for one case.

## Blocking questions
None.

## Split proposal
- **MAIL-007a (this plan):**
  - engine: the identifier leaf type, the `MailType.context` hook, `app_url()`, `extra` in `Renderer.render`;
  - the calechip layout, card and text macros;
  - the pure date and link functions;
  - the 5 event types;
  - the TS-reference harness.

  Predicted size: about 300 lines in `app/`, 250 in `templates/`, and 350 to 450 in `tests/`, plus about 60
  generated golden and JSON files. That is over the ~400-line guide, but splitting the engine from its first
  consumer would leave the High-path change without a reviewable use.
- **MAIL-007b:** see below. About 250 hand-written lines plus goldens.

## Follow-up ticket MAIL-007b
**Title:** Port calechip invitation mails (`CALECHIP_INVITATION_GUEST`, `CALECHIP_INVITATION_MEMBER`) with the
guest token. **Depends on:** MAIL-007a. **Areas:** api, security. **Gate:** plan-approval (`app/**`).

**Scope**
- `CalechipInvitationMemberData` has `inviter_name`, `recipient_name`, `org_code: OrgCode | None`, and `event`.
- `CalechipInvitationGuestData` has `inviter_name`, `event`, and `guest_token: GuestToken = Field(repr=False)`.
- `GuestToken = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$", max_length=64), IDENTIFIER]`. It uses the 007a identifier type.
- The member mail is word for word `event_invited` with `actor_name = inviter_name` (TS l.546-559). It reuses 007a's event context and the `event_invited` words.
- The guest mail:
  - greeting `Hi there,`;
  - the outsider intro and button `View & register`;
  - the `event_invited` subject, headline, badge and tone;
  - button URL `{url}/guest/{quote(token, safe='')}` built in Python (`guest_context`);
  - no profile link;
  - footer `You got this email because {{ inviter_name }} invited you to an event on CaleChip.`, written directly into the caller block, never pre-built markup (security F8/R-f).
- Templates `templates/calechip/invitation_{guest,member}.{html,txt}.j2`; parity cases added to `cases.json` with the generator re-run (same calechip SHA); 6 Python goldens.

**Acceptance criteria**
- [ ] Both types match today's `renderInvitationEmail` subject, text and HTML for the same input under the 007a allowed-diff rules. The parity cases are: member with org, member without org, guest baseline, guest escaping (`inviter_name` with `<b>&"'`).
- [ ] Data `parseInvitationEmailRequest` rejects gets a 422:
  - a token that is uppercase, 63 or 65 characters long, or has a trailing `\n` or space;
  - a guest request with `org_code` or `recipient_name` (any value, including null; extra key);
  - a member request with `guest_token`;
  - blank `inviter_name` or `recipient_name`.
- [ ] The `invitation_guest` link carries the guest token, and the token never appears in logs. Tests (security R-e):
  - `caplog` at DEBUG for all loggers across:
    - compose;
    - `/v1/preview` 200;
    - a 422 with a bad token;
    - a forced exception inside render (monkeypatched);
    - the console transport send path.

    The token string must not appear in any log record or in any error `details`.
  - `repr()` of the data model and of `RenderedMail` does not contain the token.
  - The token is in the HTML and text bodies and **not** in the subject.
- [ ] Allowed diffs added to the PR list: `org_code: null` / `recipient_name: null` refused on guest; `guest_token: null` refused on member. TS accepts those nulls, and calechip builds a fresh body at P6a.
- [ ] Note for MAIL-004 in the PR: the idempotency store keeps a body hash, never the body (security F2 gap 3).
