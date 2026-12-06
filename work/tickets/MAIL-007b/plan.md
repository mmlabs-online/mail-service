Status: APPROVED (Ming, 2026-12-05, batch 2026-12-05-1: Q35–Q40 defaults)

READY on the stated defaults. Gate `plan-approval` applies (High path `app/**`). The questions are in
`## Questions for Ming` (Q35–Q40). None blocks: each has a default and this plan follows it. If Ming answers
Q35 or Q36 differently, the change is written under that question.

# Plan — MAIL-007b: calechip invitation mails (`CALECHIP_INVITATION_GUEST`, `CALECHIP_INVITATION_MEMBER`) with the guest token

## Scope summary
- Ticket goal: "calechip's guest and member invitation mails render from mail-service as they do today; the guest
  token never leaks."
- Ticket scope (quoted, from the MAIL-007 split, `work/tickets/MAIL-007/plan.md` "Follow-up ticket MAIL-007b"):
  - "`CalechipInvitationMemberData` has `inviter_name`, `recipient_name`, `org_code: OrgCode | None`, and `event`."
  - "`CalechipInvitationGuestData` has `inviter_name`, `event`, and `guest_token: GuestToken = Field(repr=False)`."
    (Q35 adds `exclude=True`.)
  - "`GuestToken = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$", max_length=64), IDENTIFIER]`."
  - "The member mail is word for word `event_invited` with `actor_name = inviter_name` (TS l.546-559)."
  - "The guest mail: greeting `Hi there,`; the outsider intro and button `View & register`; the `event_invited`
    subject, headline, badge and tone; button URL `{url}/guest/{quote(token, safe='')}` built in Python
    (`guest_context`); no profile link; footer `You got this email because {{ inviter_name }} invited you to an event
    on CaleChip.`, written directly into the caller block, never pre-built markup (security F8/R-f)."
  - "Templates `templates/calechip/invitation_{guest,member}.{html,txt}.j2`; parity cases added to `cases.json` with
    the generator re-run (same calechip SHA); 6 Python goldens."
- Decisions: D5 (default-deny leaf types), D10 ("`guest_token` use[s] a new leaf type `Identifier` … The registry
  walker refuses an `Identifier` without a pattern"), D11 (exception logging, lands with MAIL-003c), D9 not
  relevant (identity only). CLAUDE.md R1 (no leaks, "a link or token"), R3 (one entry + golden per type), R4.
- Upstream source of truth: calechip `47bbdd0b72714d59843e2589c412fb940a36f95d` (same SHA as
  `tests/golden/calechip_ts/SOURCE.txt`; the checkout is at that SHA and `send-event-email/` is clean),
  `supabase/functions/send-event-email/template.ts`: `GUEST_TOKEN` l.503, `parseInvitationEmailRequest` l.506-541,
  guest words l.543-549, `renderInvitationEmail` l.554-588 (`wordsFor` event_invited l.217-224).

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | Both types match today's `renderInvitationEmail` subject, text and HTML for the same input, under the 007a allowed-diff rules. Cases: member with org, member without org, guest baseline, guest escaping. | `tests/test_calechip_parity.py › test_matches_ts_reference[invitation_member_org | invitation_member_org_null | invitation_guest_baseline | invitation_guest_escaping]` (subject and text byte-equal, HTML equal after the existing 2-rule `normalise_html`). The 16 existing event cases stay byte-identical after the generator re-run (`git diff --stat tests/golden/calechip_ts` shows only added files plus `cases.json`, `verdicts.json`, `SOURCE.txt`). Plus `tests/test_calechip_invitations.py › test_member_is_event_invited_word_for_word`. |
| 2 | Data `parseInvitationEmailRequest` rejects gets a 422: bad token (uppercase, 63, 65, trailing `\n` or space), guest with `org_code`/`recipient_name` (any value incl. null), member with `guest_token`, blank `inviter_name`/`recipient_name`. **Exception (consult F7, Q37):** a guest without a `recipient_name` key and a member without a `guest_token` key are accepted here, TS rejects them; listed as allowed diffs. | `test_calechip_parity.py › test_we_reject_what_ts_rejects[<invitation invalid cases>]` (every case 422; `verdicts.json` records TS's verdict, the `accepted` ones are the stricter-direction diffs). Named tests in `test_calechip_invitations.py`: `test_bad_guest_token_422`, `test_guest_extra_keys_422`, `test_member_guest_token_422`, `test_blank_names_422`, `test_missing_required_422`. `test_looser_than_ts_documented` pins the F7 direction. |
| 3 | The guest link carries the token; the token never appears in logs (caplog at DEBUG, all loggers: compose, `/v1/preview` 200, a 422 with a bad token, a forced render exception, the console transport send path) nor in any error `details`; `repr()` of the data model and `RenderedMail` hides it; it is in the HTML and text bodies and not in the subject. | `test_calechip_invitations.py › test_guest_button_url`, `test_token_in_bodies_not_subject`, `test_token_not_in_repr`, `test_token_excluded_from_dump`, `test_no_leak_compose`, `test_no_leak_preview_200`, `test_no_leak_bad_token_422`, `test_no_leak_render_exception`, `test_no_leak_console_transport`, `test_templates_never_name_token`, `test_guest_subject_source_clean`, `test_guest_context_keys_exact`, `test_guest_has_no_member_links`. Strictness per consult R5 (see `## Tests to write`). |
| 4 | Allowed diffs added to the PR list, both directions (consult F7/R7). | The PR body contains items 9–11 of `## Allowed diffs (to add to the PR)` on top of 007a's list. Reviewer checks the PR body. |
| 5 | Note for MAIL-004 in the PR: idempotency store keeps a body hash, never the body (extended by consult R9). | The PR body has the `## PR notes` text. Reviewer checks the PR body. |
| 6 | (consult R4, Q36) An `Identifier` field cannot carry an after-validator, a foreign metadata object or a field validator (closes the spaceM#96 hole). | `tests/test_identifier.py › test_identifier_with_transforming_metadata_refused`, `test_identifier_field_validator_refused`, `test_field_validator_on_plain_text_still_allowed`, `test_guest_token_metadata_pinned`. |
| 7 | R3 and existing behaviour: both types are one registry entry each with a golden; startup, `/v1/types`, preview, template guard stay green. | `test_calechip_invitations.py › test_registered`, `test_golden[CALECHIP_INVITATION_GUEST|_MEMBER]`; `make check` green. |

## Ming verification after merge
- Open both types in a real mail client via Mailpit (`MAIL_TRANSPORT=mailpit`, `/v1/preview` or a send) and
  compare with an invitation calechip sends today (guest: "Hi there,", `View & register`, no Profile link).
- calechip P6a contract (for the calechip ticket, not this repo; R8):
  1. The new body must **omit** `org_code` and `recipient_name` on `CALECHIP_INVITATION_GUEST` and `guest_token` on
     `CALECHIP_INVITATION_MEMBER`. Sending them, even as `null`, is a permanent 422, and calechip posts
     fire-and-forget, so the invitation would be silently lost (consult risk 1).
  2. The calechip ticket should include a contract test against mail-service's `/v1/types` schema.
  3. Mapping: `invitationId` → `Idempotency-Key`; `kind` → type `CALECHIP_INVITATION_GUEST|MEMBER`; `to` top level;
     `inviterName`/`recipientName`/`guestToken`/`orgCode` → snake_case; event fields as in 007a.
  4. The token travels in the URL path to calechip's CDN/access logs and mail link scanners and never expires
     (consult F1, risk 5): calechip-side decision, see Q40.
- Unchanged from 007a: before P6a, confirm calechip production `APP_URL` is a bare origin and run the Q3
  measurement.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/registry/calechip.py` | (a) `GuestToken` alias next to `OrgCode`/`EventId` (l.19-31). (b) `CalechipInvitationMemberData(MailData)`: `inviter_name: Name = Field(min_length=1, max_length=200)`, `recipient_name: Name` (same), `org_code: OrgCode \| None = None`, `event: EventInfo`. (c) `CalechipInvitationGuestData(MailData)`: `inviter_name: Name` (same), `event: EventInfo`, `guest_token: GuestToken = Field(repr=False, exclude=True)`. (d) `event_context` (l.65): widen the `data` annotation to `CalechipEventData \| CalechipInvitationMemberData` (body unchanged). (e) new `guest_context(data: CalechipInvitationGuestData, url: str) -> dict[str, str]` returning exactly `logo_url`, `product_url`, `button_url = f"{url}/guest/{quote(data.guest_token, safe='')}"`, `dates`, `weekdays`; no `profile_url`. (f) two `MailType`s appended to `TYPES` (l.92-106), both app `calechip`, layout `calechip`, `link_fields=()`, priority NORMAL, subject `"{{ inviter_name }} invited you to {{ event.name }}"`, `context=event_context` (member) / `guest_context` (guest), templates `calechip/invitation_member` / `calechip/invitation_guest`. `_type()` takes `kind`/`data`/`context` or the two entries are written out; implementer's choice, no reflow of the five existing entries. Module docstring: drop "The invitation mails are MAIL-007b." | ticket scope; consult R1, R3 | **Yes** |
| `app/registry/model.py` | (Q36) In `_leaf_paths`/`_check_identifier` (l.90-144): an identifier field's metadata may hold only `StringConstraints`, `annotated_types.MaxLen`, `annotated_types.MinLen` and the `IDENTIFIER` marker; anything else (`AfterValidator`, any object with its own `__get_pydantic_core_schema__`) → `RegistryError("{name}: identifier field {path} must not carry a validator or other metadata")`. After the field loop: any field validator (any mode) whose `info.fields` contains an identifier field name or `"*"` while the model has an identifier field → same error naming the model. Collect identifier names during the loop. About +15 lines. | consult F3/R4, D10 ("refuses"), spaceM#96 | **Yes** |
| `templates/calechip/invitation_member.html.j2` | **new**, 3 lines: copy of `event_invited.html.j2` with `actor_name` → `inviter_name`. | AC1 | No |
| `templates/calechip/invitation_member.txt.j2` | **new**, 3 lines, same substitution of `event_invited.txt.j2`. No trailing newline. | AC1 | No |
| `templates/calechip/invitation_guest.html.j2` | **new**: `call card("event_invited", "Invitation", inviter_name ~ " invited you to " ~ event.name ~ ".", "Hi there,", "You're invited — no account needed. Open the event to see the details and who's coming, and register there.", "View & register", event, _computed)`; caller block is the literal footer sentence with `{{ inviter_name }}` (autoescaped), no macro, no `member_optout`. | AC1, security F8/R-f | No |
| `templates/calechip/invitation_guest.txt.j2` | **new**: `call text("Hi there,", …same words…, event, _computed)`; caller block is the one footer line (TS `footerText: [footer]`). No trailing newline. | AC1 | No |
| `tests/test_calechip_invitations.py` | **new**: registration, schema 422s, `guest_context`, member = event_invited, leak tests, static template checks, 2 Python goldens. | AC1–AC3, AC7 | No |
| `tests/test_identifier.py` | add the R4 walker tests (after l.151). | AC6 | No |
| `tests/test_calechip_types.py` | two assertions only: `test_registered_in_all_types` (l.77, l.87) and `test_types_and_preview_api` (l.295) compare against `NAMES + INVITATION_NAMES` (define the 2 names next to `NAMES`). Otherwise they fail once 7 calechip types exist. | follows from registering 2 types | No |
| `tests/test_calechip_parity.py` | `test_ts_reference_is_synthetic` (l.81-90): every run of 60+ hex characters in `cases.json` and in `calechip_ts/*` is made of the sentinel `deadbeef` repeated (case-insensitive, truncated or extended by a character, so the uppercase/63/65 invalid cases pass). | consult R8 | No |
| `tests/golden/calechip_ts/cases.json` | add 4 valid and 16 invalid invitation cases (`kind` `invitation_guest`/`invitation_member`, so `CALECHIP_{kind.upper()}` resolves). Generated by the extended `mkcases.py`. | AC1, AC2 | No |
| `tests/golden/calechip_ts/verdicts.json`, `SOURCE.txt` | regenerated / edited: `SOURCE.txt` adds `renderInvitationEmail, parseInvitationEmailRequest` to the function list and the regeneration date; SHA unchanged. | AC1 | No |
| `tests/golden/calechip_ts/invitation_{member_org,member_org_null,guest_baseline,guest_escaping}.{subject.txt,html,txt}` | **new, generated** (12 files). | AC1 | No |
| `tests/golden/CALECHIP_INVITATION_{GUEST,MEMBER}.{subject.txt,html,txt}` | **new** (6 files, `UPDATE_GOLDEN=1` once, then read). | R3 | No |
| `work/tickets/MAIL-007b/impl-log.md` | paste the extended `gen.mjs` / `mkcases.py` verbatim. | regeneration without code in the repo | No |

Not touched (hotspots / out of scope): `app/core/config.py`, `app/main.py`, `app/delivery/*` (MAIL-003c, PR #19),
`app/render/*`, `app/registry/__init__.py` (calechip `TYPES` is already spread into `ALL_TYPES`, l.11),
`templates/calechip/_card.html.j2`, `_text.txt.j2`, the layout, `app/mail/identifier.py`, `.env.example`, docs.

## Data model / migration
No database. In `app/registry/calechip.py`:

```python
GuestToken = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$", max_length=64), IDENTIFIER]

class CalechipInvitationMemberData(MailData):
    inviter_name: Name = Field(min_length=1, max_length=200)
    recipient_name: Name = Field(min_length=1, max_length=200)
    org_code: OrgCode | None = None
    event: EventInfo

class CalechipInvitationGuestData(MailData):
    inviter_name: Name = Field(min_length=1, max_length=200)
    event: EventInfo
    # Shared, non-expiring key to the event and its attendee names (consult F1). Not in repr, not in
    # model_dump: templates and the subject cannot see it; only guest_context reads it.
    guest_token: GuestToken = Field(repr=False, exclude=True)
```

Probe (planner, scratchpad): the field's metadata is exactly `[StringConstraints, _IdentifierMarker]`;
`repr()` hides it; `model_dump()` drops it; `model_json_schema(mode="validation")` still lists `guest_token` with
`pattern`, `maxLength` and `x-identifier`, so `/v1/types` documents it.

## API contract
No endpoint change. Two new type names on `/v1/types` (calechip only) and `/v1/preview`:

| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| POST | `/v1/preview` | `{"type": "CALECHIP_INVITATION_GUEST" \| "CALECHIP_INVITATION_MEMBER", "data": {...}}` | `{subject, html, text}` | 200, 401, 403, 422 `invalid_data`, 503 (no calechip origin) | caller app `calechip` |

## Tests to write
Fixtures: committed data uses `GUEST = "deadbeef" * 8` (Q38); leak tests use `secrets.token_hex(32)` per test.
Helper `_assert_absent(caplog, *needles)`: for each record, the needle is in none of `r.getMessage()`,
`repr(r.args)`, `r.exc_text`, `str(r.exc_info[1])` (if any), nor in `caplog.text`. All leak tests run with
`caplog.at_level(logging.DEBUG)` on the root logger.

| Test (file › name) | Covers |
|---|---|
| `test_calechip_invitations.py › test_registered` | both types in `ALL_TYPES`/`for_app("calechip")`, app, layout, priority, `link_fields == ()`, context set (AC7) |
| `› test_golden[CALECHIP_INVITATION_GUEST|CALECHIP_INVITATION_MEMBER]` | R3 goldens |
| `› test_bad_guest_token_422[...]` | uppercase, 63, 65, 64+`\n`, 64+` `, ` `+64, **63+`\n`, 63+` `** (reach the pattern/marker, consult F2), fullwidth digit, `""`, `None`, `123` → field `data.guest_token`, reasons as in consult F2 table (AC2, R6) |
| `› test_guest_extra_keys_422[...]` | `org_code: None`, `org_code: "acme-test"`, `recipient_name: None`, `recipient_name: "X"`, `kind`, `to`, `invitation_id`, `app_url` → `extra_forbidden` (AC2) |
| `› test_member_guest_token_422[None, GUEST]` | `extra_forbidden` (AC2) |
| `› test_blank_names_422[...]` | guest `inviter_name` `""`/`"   "`; member `inviter_name`, `recipient_name` `"   "` (AC2) |
| `› test_missing_required_422[...]` | guest `guest_token`, `inviter_name`, `event`; member `inviter_name`, `recipient_name`, `event` → `missing` |
| `› test_member_org_code` | `null` and absent render root links; `"Acme"` → 422 |
| `› test_looser_than_ts_documented` | guest without `recipient_name`, member without `guest_token` render (allowed diff 10; fails if someone adds a key-required validator, consult R7) |
| `› test_member_is_event_invited_word_for_word` | member data vs `CALECHIP_EVENT_INVITED` with `actor_name = inviter_name`: subject, html, text equal (with and without org) |
| `› test_guest_context_keys_exact` | `guest_context(model, url).keys() == {logo_url, product_url, button_url, dates, weekdays}` (R3) |
| `› test_guest_button_url` | `href="https://calechip.example.test/guest/<token>"` in HTML, `View & register: https://…/guest/<token>` in text; with origins `["https://first.example.test"]` the link uses it |
| `› test_guest_context_quotes_token` | `guest_context` on `model_construct(guest_token="a/b?c", …)` → `/guest/a%2Fb%3Fc` (defence in depth) |
| `› test_guest_has_no_member_links` | guest HTML and text contain no `/profile`, no `/events/`, no `Profile` (R3) |
| `› test_guest_footer_escaped` | `inviter_name='<b>&"\''`: HTML footer `&lt;b&gt;&amp;&#34;&#39;`, no `<b>`; text footer raw |
| `› test_token_in_bodies_not_subject` | token in `html` and `text`, not in `subject` (AC3) |
| `› test_token_not_in_repr` | token not in `repr`/`str` of the guest model, of `RenderedMail`, of `OutboundMail` built from it (AC3) |
| `› test_token_excluded_from_dump` | not in `model_dump()`/`model_dump_json()` (Q35/R1) |
| `› test_no_leak_compose` | compose a guest mail; `_assert_absent(token)`; no record contains the guest URL either |
| `› test_no_leak_preview_200` | `/v1/preview` 200: logs clean; token only inside `html`/`text` of the body, not in `subject` or any response header |
| `› test_no_leak_bad_token_422` | bad = `token.upper()` and `token + "\n"`, via compose and via `/v1/preview`: neither bad nor original token in logs, response body, headers, `exc.details`, `str(exc)` (R5) |
| `› test_no_leak_render_exception` | monkeypatch `Renderer.render` to `raise RuntimeError(token)`; `/v1/preview` → 500; token not in logs, body, headers (proves the sink drops the message, R5) |
| `› test_no_leak_console_transport` | `build_email(rendered, to="r@example.test")` → `OutboundMail` → `await ConsoleTransport().send(...)`; logs clean |
| `› test_templates_never_name_token` | the strings `guest_token` and `guest/` appear in no file under `templates/**` (R2) |
| `› test_guest_subject_source_clean` | `CALECHIP_INVITATION_GUEST.subject` contains neither `_computed` nor `guest_token` (R2) |
| `test_identifier.py › test_identifier_with_transforming_metadata_refused[after_validator, custom_schema_object]` | `Annotated[str, StringConstraints(^[0-9a-f]{64}$, 64), IDENTIFIER, AfterValidator(lambda v: v + "/../x")]` and an object with `__get_pydantic_core_schema__` → `RegistryError` (AC6) |
| `› test_identifier_field_validator_refused[after, star]` | `@field_validator("v", mode="after")` and `@field_validator("*", mode="after")` on a model with an identifier field → `RegistryError` |
| `› test_field_validator_on_plain_text_still_allowed` | an after-mode field validator on a `PlainText` field still registers (fix is not over-broad) |
| `› test_guest_token_metadata_pinned` | `CalechipInvitationGuestData.model_fields["guest_token"].metadata` types are exactly `(StringConstraints, _IdentifierMarker)`, pattern `^[0-9a-f]{64}$`, `max_length` 64 (the R4 fallback, kept anyway) |
| `test_calechip_parity.py › test_matches_ts_reference[invitation_*]` (4) | AC1 |
| `› test_we_reject_what_ts_rejects[invitation_*]` (16) | AC2; cases: `guest_token_uppercase`, `_63`, `_65`, `_trailing_newline`, `_trailing_space`, `_63_newline`, `_null`, `guest_missing_token`, `guest_org_code_set`, `guest_org_code_null`*, `guest_recipient_name_set`, `guest_recipient_name_null`*, `guest_blank_inviter`, `member_guest_token_set`, `member_guest_token_null`*, `member_blank_recipient` (* = TS `accepted`, stricter-direction diff) |
| `› test_ts_reference_is_synthetic` (extended) | every long hex run in the fixtures is built from the sentinel (R8) |

## Mutations the reviewer will run
Each must make at least one listed test fail (then revert):
1. Drop `exclude=True` → `test_token_excluded_from_dump`.
2. Drop `repr=False` → `test_token_not_in_repr`.
3. `guest_context` adds `"profile_url"` → `test_guest_context_keys_exact`.
4. `guest_context` without `quote(...)` → `test_guest_context_quotes_token`; path `/guests/` → parity + `test_guest_button_url`.
5. Pattern `^[0-9a-fA-F]{64}$` → `test_bad_guest_token_422[uppercase]`, parity `guest_token_uppercase`, `test_guest_token_metadata_pinned`.
6. Pattern without `^`/`$` → startup `RegistryError` (every test).
7. Remove the metadata allowlist in `_check_identifier` → `test_identifier_with_transforming_metadata_refused`.
8. Remove the field-validator check → `test_identifier_field_validator_refused`.
9. Allowlist check applied to every field instead of identifier fields → `test_field_validator_on_plain_text_still_allowed` / startup (PlainText `Name` carries `AfterValidator`).
10. Guest subject `… {{ guest_token }}` → `UndefinedError` in every guest test + `test_guest_subject_source_clean`.
11. `{{ guest_token }}` added to `invitation_guest.html.j2` → `UndefinedError` + `test_templates_never_name_token`.
12. `logging.getLogger(__name__).debug("computed=%s", extra)` in `compose` → `test_no_leak_compose`.
13. `include_input=True` in compose's 422 details → `test_no_leak_bad_token_422`.
14. `str(exc)` added to `_log_unhandled` → `test_no_leak_render_exception`.
15. `ConsoleTransport` logs `mail.message["Subject"]` plus body → `test_no_leak_console_transport`.
16. Guest footer moved into a Python-built string passed with `|safe` → `test_template_guard`; wording change → parity.
17. Guest model gains `recipient_name: Name | None = None` → `test_guest_extra_keys_422`.
18. A `model_validator` requiring `recipient_name`/`guest_token` keys present → `test_looser_than_ts_documented` (and the baseline cases).
19. Member template uses `"Hi there,"` / guest uses `member_optout` → parity, `test_guest_has_no_member_links`, `test_member_is_event_invited_word_for_word`.
Equivalent mutant (not expected to fail): `max_length=64` → `128` (the anchored 64-char pattern still refuses); noted, not a gap.

## Allowed diffs (to add to the PR)
Items 1–8 are 007a's list (copy from PR #18). Add:
9. **Stricter than TS:** `CALECHIP_INVITATION_GUEST` refuses `org_code` and `recipient_name` with any value,
   including `null`; `CALECHIP_INVITATION_MEMBER` refuses `guest_token`, including `null`. TS accepts those nulls.
   `kind`, `invitation_id` and `to` are not data keys (envelope / `Idempotency-Key`).
10. **Looser than TS (consult F7):** a guest request without a `recipient_name` key and a member request without a
    `guest_token` key are accepted. TS requires both keys present as `null`. calechip builds a fresh body at P6a.
11. `guest_token` is never repaired (`Identifier`, D10): same set as TS `^[0-9a-f]{64}$`; refusals now come with
    reasons `string_pattern_mismatch` / `string_too_long` / `string_type`.

## PR notes
- **MAIL-004 (consult R9):** the idempotency store keeps a body hash, never the body. Queued and retrying
  `OutboundMail`s hold the guest token in memory only; any persistence of the queue is secret storage. Status and
  `GET /v1/messages/{id}` must not echo data. Extend `test_no_leak_*` to the enqueue path when it exists. A
  fingerprint built from `model_dump` would miss the token (`exclude=True`): hash the raw request body.
- **Ordering with MAIL-003c (consult R10):** if 007b merges first, uvicorn logs the message of an exception
  re-raised after the response started (D11 `_SafeFormatter` lands with #19). 007b never puts the token in an
  exception message (`test_no_leak_render_exception`), so not a blocker.
- Request mapping for calechip P6a (see `## Ming verification after merge`).

## Approach
Commits (all on `ticket/MAIL-007b`, small, pushed promptly by the orchestrator):
1. **C1 `fix: refuse validators and foreign metadata on Identifier fields (D10, spaceM#96)`** — `app/registry/model.py`,
   `tests/test_identifier.py` (R4 tests minus `test_guest_token_metadata_pinned`). Write the tests first, see them
   fail, implement. `make check`.
2. **C2 `feat: calechip invitation mail types with guest token`** — `app/registry/calechip.py`, the 4 templates,
   `tests/test_calechip_invitations.py`, `tests/test_calechip_types.py` (2 assertions),
   `test_guest_token_metadata_pinned`, 6 Python goldens. Run
   `UPDATE_GOLDEN=1 /home/user/mail-service/.venv/bin/python -m pytest tests/test_calechip_invitations.py -k golden`
   once, read each golden (token is the sentinel; no `/profile` in guest), then `make check` without the flag.
3. **C3 `test: TS parity cases for the calechip invitation mails`** — extend the scratch generator from
   `work/tickets/MAIL-007/impl-log.md` (in the session scratchpad, never in the repo; imports only `template.ts`,
   never `index.ts`):
   - `mkcases.py`: add the 4 valid and 16 invalid invitation cases (UUIDs `…000000000040`+; token sentinel).
   - `gen.mjs`: dispatch on `kind.startsWith("invitation_")` to `parseInvitationEmailRequest` /
     `renderInvitationEmail` with a `toInvitationRequest` mapping: `invitationId`, `kind`, `to`, `inviterName`;
     `recipientName` = data value if the key is present, else `null` for guest; `guestToken` = data value if present,
     else `null` for member; `orgCode` only if present; event as today. **Self-check:** for each valid invitation
     case, also parse the request with the defaulted `null` key deleted and `throw` unless TS rejects it (proves
     allowed diff 10 against the source).
   - Verify first: `git -C /home/user/mmlabs-online/calechip rev-parse HEAD` is `47bbdd0…` and
     `git status --porcelain supabase/functions/send-event-email` is empty.
   - Run `/opt/node22/bin/node <scratch>/gen.mjs tests/golden/calechip_ts`; the 48 existing output files must be
     byte-identical (`git status` shows only new files plus `cases.json`, `verdicts.json`); edit `SOURCE.txt`.
   - Extend `test_ts_reference_is_synthetic`. Paste both scripts into `impl-log.md`. The commit goes through the
     normal gitleaks pre-commit hook; never `--no-verify` (consult R8).
4. PR body: `## Allowed diffs` (1–11), `## PR notes`, Ming verification list.

Rules: R1 (leak tests, `repr=False`, `exclude=True`), R3 (entry + golden each), R4 (URL built in Python with
`quote(safe='')`, footer autoescaped, no `|safe`), R8 (calechip P6a items go to a calechip ticket). D10 is
tightened (more refusals), not widened, so no new decision entry is needed; Q36 asks Ming to confirm.

Size: about 85 lines in `app/`, 12 in `templates/`, 330 in tests (hand-written, ~430 total, ~75 % tests) plus
18 generated golden files and the `cases.json`/`verdicts.json` additions. Within one cycle (ticket size S).

## Specialist input used
`consult-security-architect.md` (2026-12-05). Adopted:
- R1 `exclude=True` (Q35). R2 static template/subject checks. R3 separate `guest_context`, exact key set.
- R4 close the #96 hole, implemented as an allowlist of identifier metadata types (stricter than "refuse
  `AfterValidator`": also catches any custom-schema object), plus the field-validator check (Q36); the metadata
  pinning test is kept as well.
- R5 strict leak tests (runtime token, `RuntimeError(token)`, records' args/exc_text, response headers, both bad and
  original token). R6 63+`\n`/63+space, `null`, `123`. R7 both diff directions, generator self-check instead of
  `invalid` entries (Q37). R8 `deadbeef`×8 sentinel and runtime `token_hex` (Q38). R9/R10 PR notes.
- F2 keep the pattern as is (Q39). Open question 6 → Q40.
Not adopted: nothing rejected. Model-level `wrap`/`before` `model_validator`s on a model with identifiers are not
covered by R4 (a frozen model plus field constraints make it low value); left as a note under Assumptions A4.

## Assumptions
- **A1. Hotspots.** MAIL-003c (PR #19, DONE) edits `app/core/config.py`, `app/main.py`, `app/delivery/*`; this plan
  edits none of them. The leak tests import `create_app`, `make_settings`, `OutboundMail`, `ConsoleTransport` and
  `build_email`; if #19 merges first and changes those signatures, the implementer rebases and adapts the test
  calls only (record in impl-log).
- **A2.** `app/registry/__init__.py` needs no change: `ALL_TYPES` already spreads `_calechip.TYPES`.
- **A3.** "Member without org" parity uses `org_code: null` (what calechip's `email_invitation()` most likely
  sends); key-absent is already covered by 007a's `created_no_org` through the same `event_context`.
- **A4.** R4 covers field-level metadata and field validators. A `before`/`wrap` `model_validator` could still
  rewrite raw input, but the result is re-validated against the identifier constraints; not in scope.
- **A5.** spaceM#96: after merge the orchestrator comments on / closes it with the PR link (pattern tightness
  resolved per consult F2, after-validator hole closed by C1). If Ming answers Q36 "no", #96 stays open.
- **A6.** Preview 200 returns the token inside the body to the caller that sent it (`Cache-Control: no-store`,
  preview not mounted in production, D4); accepted per consult F4.

## Questions for Ming
Batched; each has a default and the plan follows it.

35. **Hide `guest_token` from `model_dump` (`exclude=True`, consult R1)?** Why: templates and the subject then
    cannot print the token at all; the only path to output is the Python-built button URL. Trade-off: a future
    fingerprint from `model_dump` would miss it (PR note tells MAIL-004 to hash the raw body).
    **Default: yes.** If no: `repr=False` only, and the static template test (R2) is the only guard.
36. **Close the spaceM#96 hole here (consult R4)?** Why: the walker lets an `AfterValidator` (or any custom-schema
    object) and after-mode field validators transform an `Identifier`; this ticket's identifier is a credential and
    already touches High `app/**`. Change is ~15 lines in `model.py`, refusals only (D10 gets stricter, no new
    decision entry). **Default: yes, fix in 007b (C1) and close #96 on merge.** If no: drop C1, keep
    `test_guest_token_metadata_pinned`, #96 stays open.
37. **Accept the looser-direction diffs (consult F7/R7)?** Why: TS requires `recipientName: null` on guest and
    `guestToken: null` on member; requiring those keys would carry a TS quirk into the new snake_case contract.
    **Default: accept and list them (allowed diff 10).**
38. **Fixture token value (consult R8)?** Why: `0123456789abcdef`×4 likely trips gitleaks `generic-api-key`.
    **Default: `deadbeef`×8 in committed fixtures and goldens; `secrets.token_hex(32)` at runtime in leak tests.**
39. **Tighten `GuestToken` beyond `^[0-9a-f]{64}$` (e.g. UUIDv4 nibble layout)?** Why: exact parity with calechip's
    DB `CHECK` and TS; stricter would break when calechip switches to `gen_random_bytes`. **Default: no.**
40. **calechip guest token has no expiry or rotation and exposes attendee names (consult F1, risk 5).** Why: outside
    mail-service, but a leak anywhere (CDN logs, link scanners) is long-lived. **Default: open a workspace `debt`
    issue labelled `project:calechip` describing it; no mail-service change.**

## Blocking questions
None.

## Split proposal
None.
