# Consult: security-architect — MAIL-007b

# Consult: security-architect, MAIL-007b (guest token), 2026-12-05

This was a read-only consult. I edited, committed and pushed nothing, and opened no `.env*` file and nothing under `~/.config`. The one thing I ran was a pydantic probe in the scratchpad (`/tmp/claude-0/s/800010598047/scratchpad/sa7b/probe.py`). It imported the worktree code and used the `/home/user/mail-service/.venv` interpreter, because the worktree has no `.venv`.

## Findings

**F1. What the token is (upstream facts), and why it matters.**
- calechip makes it from two v4 UUIDs with the dashes removed: 64 lowercase hex characters, about 244 random bits (`calechip/supabase/migrations/20261009120000_evt06_guest_link.sql:33-43`). The DB `CHECK` is `^[0-9a-f]{64}$`, and TS checks the same thing (`template.ts:503,512`).
- There is **one token per event**, shared by every guest, and it **never expires**. It stops working only when the creator closes the link (the row is deleted) or the event is deleted. Re-opening creates a new token.
- Anyone holding it gets the event details, the **display names of everyone attending** (`evt06:88-99`) and guest registration. A leak therefore exposes the event and its attendees' names, not one invitee. Severity is High if a log store ever collects tokens.
- calechip's guest page already sets `<meta name="referrer" content="no-referrer">` (`src/routes/GuestEvent.tsx:103`). Opening it (GET) has no side effects, so link scanners that prefetch it only read.

**F2. The planned pattern `^[0-9a-f]{64}$` is correct and as tight as it should be.**
- It matches the DB `CHECK` and TS exactly. Its alphabet has no URL-significant character, so this pattern resolves the Attempt-3 "pattern tightness" follow-up (#96).
- Making it stricter, for example to the UUIDv4 nibble layout, would break the day calechip switches to `gen_random_bytes`. Don't.
- The probe confirmed the type registers with the walker (`model.py:90-110`) and refuses each bad value:

  | Value | Error |
  |---|---|
  | uppercase | `string_pattern_mismatch` |
  | 63 characters | `string_pattern_mismatch` |
  | 65 characters | `string_too_long` |
  | `+"\n"`, `+" "`, `" "+` | `string_too_long` |
  | fullwidth digit | `string_pattern_mismatch` |
  | `null` | `string_type` |

  None of the error strings contains the token.
- Test note: a trailing `\n` or space on a valid token is caught by `max_length` **before** the pattern or the marker runs. To prove the regex `$` and the marker also refuse it, the AC test needs a 63-character token plus `\n`.

**F3. Bypass found (the AfterValidator-after-IDENTIFIER item in #96) still open, and confirmed on the token type.**
- `Annotated[str, StringConstraints(^[0-9a-f]{64}$, 64), IDENTIFIER, AfterValidator(lambda v: v + "/../x")]` **registers** and returns `…eef/../x`.
- The walker refuses only before, plain and wrap validators (`model.py:122-126`, `:135-140`). An after-mode `@field_validator` on the field gets through the same way.
- `quote(safe='')` would still turn `/` into `%2F`, so the link host and path stay pinned. That makes this a defence-in-depth gap, not an exploit.

**F4. Where the token can leak today. Most of it is already covered by merged code.**

| Surface | Status | Evidence |
|---|---|---|
| compose 422 `details` | Covered: `loc` + `type` only | `app/render/compose.py:34-42` |
| `/v1/preview` outer 422 | Covered: `data` is `dict[str, Any]`, and the handler keeps type/loc/msg | `app/modules/preview/router.py`, `app/core/errors.py:151-163` |
| pydantic error `str()` | Covered | `MailData` sets `hide_input_in_errors` (`model.py:43`); the probe agrees |
| Unhandled exceptions (500) | Covered: file:line:function only | `errors.py:226-236` |
| Exceptions re-raised after the response started | Partial | uvicorn logs them with the message. The D11 `_SafeFormatter` exists only on `ticket/MAIL-003c` (`wt-MAIL-003c/app/main.py:35-45`), not on main |
| `RenderedMail` repr | Covered | `app/mail/types.py:27-30` |
| `OutboundMail` repr | Covered: `message` is `repr=False` | `app/delivery/mail.py:38-41`. `asdict` would leak it (the file's comment says so) |
| Console transport | Covered: id and type only | `app/delivery/transports.py:162-165` |
| Dispatcher logs, status store, Message-ID | Covered | `_log` gets no body; `StatusRecord` holds id/type/app; `make_msgid(domain=…)` is random (`dispatcher.py:96`) |
| Subject | Open risk | The subject renders with the full `model_dump()` (`app/render/env.py:113-115`), so a subject edit like `{{ guest_token }}` would put it in a header |
| Template bodies | Open risk | `guest_token` is in the HTML/text context as a raw variable, so any template can print it anywhere, for example in a pre-header or an `alt` |
| Data model repr | Planned (`Field(repr=False)`) | The probe confirms `repr`/`str` hide it |
| Preview 200 | Acceptable | The token goes back only inside the body, to the caller who sent it, with `Cache-Control: no-store`; preview is not mounted in production |
| Golden/parity fixtures | Gitleaks risk | The token `0123456789abcdef`×4 (consult R-g) has about 4.0 bits/char of Shannon entropy. Next to a `token` key it probably trips gitleaks `generic-api-key` (threshold 3.5) in the pre-commit hook |
| CI diff on golden failure | Acceptable | Synthetic data only |
| MAIL-004 idempotency store / retry queue | Future | Bodies held in memory until sent. Covered by the AC5 note (hash, never body) |
| Transport | Covered | STARTTLS at TLS 1.2 minimum (`transports.py:53-55,120`); https-only origins outside local/test (`app/core/config.py:94`) |

**F5. Building the link is sound.**
- `app_url()` builds the URL from the parsed canonical key, never from the raw string (`app/render/links.py:58-73`).
- `quote(token, safe='')` equals `encodeURIComponent` for hex (TS `:582`), and the host can't be influenced by data.
- Reusing `event_context` for guests would be wrong. It calls `event_links()`, which emits a member `button_url` and a `profile_url` (`app/registry/calechip.py:65-74`, `calechip_format.py:59-69`). `guest_context` must be its own function.

**F6. Template injection through `inviter_name` is not possible.**
- Subjects and templates are code; data is never template source.
- The footer in the caller block is autoescaped in HTML (`templates/calechip/_card.html.j2:82`). `test_template_guard.py` already bans `|safe`, `Markup` and `autoescape false`.
- `inviter_name` is a `Name` (PlainText plus not-blank), so a URL can't be planted in the headline, the subject or the text footer either. This is F11-style phishing hygiene, and it already holds.

**F7. Gap in AC2 (parity in the looser direction).**
- TS **requires** `recipientName: null` to be present on guest requests, and `guestToken: null` to be present on member requests (`template.ts:511,515`). A missing key is `undefined !== null`, so TS rejects it.
- mail-service with `extra="forbid"` **accepts** a guest request with no `recipient_name` and a member request with no `guest_token`, because that is the normal shape here.
- So AC2's "data TS rejects gets a 422" is false for those two inputs. AC4's allowed-diff list only covers the stricter direction.

**F8. Extra keys are handled correctly.**
- The probe gives `extra_forbidden` for `org_code` and `recipient_name` (both null) on guest.
- The error `loc` names only known field names (the general key-echo issue is #94).
- A guest request can never carry `org_code`, so `/{org}/guest/` can't happen.

## Recommendations (mapped to ACs)

- **R1 (AC3, scope).** Declare `guest_token: GuestToken = Field(repr=False, exclude=True)`.
  - The probe confirms `exclude=True` drops the token from `model_dump`/`model_dump_json`. Templates and the subject then cannot see it at all; `guest_context` reads `data.guest_token` directly.
  - The only path from token to output becomes `_computed.button_url`. A template that names `guest_token` fails loudly (`StrictUndefined`).
  - Trade-off: a future fingerprint built from `model_dump` would not include the token. Note in the PR that MAIL-004 hashes the raw request body.
- **R2 (AC3).** Add a test that the strings `guest_token` and `guest/` appear nowhere in `templates/**`. Add a registry check or test that the `CALECHIP_INVITATION_GUEST` subject source does not contain `_computed` or `guest_token`. These sit beside the runtime "not in subject" assertion.
- **R3 (scope, `guest_context`).** Write `guest_context(data, url)` as its own function. It returns exactly `logo_url`, `product_url`, `button_url = f"{url}/guest/{quote(data.guest_token, safe='')}"`, `dates` and `weekdays`, and **no `profile_url`**. Test that the key set is exactly that, and that the guest HTML and text contain no `/profile` and no `/events/`.
- **R4 (D10, F3). Close the #96 hole in this ticket**, which already touches `app/**`.
  - In `_check_identifier`, refuse any `AfterValidator` in an Identifier field's metadata, and any `field_validator` (any mode) aimed at an Identifier field.
  - Neither `OrgCode`/`EventId` nor `GuestToken` uses one, so nothing breaks.
  - Add a walker test with the probe's `AfterValidator(lambda v: v + "/../x")`.
  - If kept out of scope, add instead a test that pins the `GuestToken` metadata to exactly `(StringConstraints, IDENTIFIER)`.
- **R5 (AC3, leak tests). Make them strict enough to fail.**
  - Generate the leak-test token at runtime (`secrets.token_hex(32)`).
  - Assert it is in neither `caplog.text` nor any `r.getMessage()`, `r.args`, `r.exc_text`, or `str(r.exc_info[1])`. Also assert it is not in the response body or headers of the 422 and the 500.
  - In the forced-render-exception case, raise `RuntimeError(token)` so the test proves the sink drops the message, not just that nothing produced one.
  - In the bad-token 422 case, check both the bad value and the valid token it was derived from.
  - Add `str(exc)` and `exc.details` of `InvalidDataError` to the checks.
- **R6 (AC2).** Add the 63-character `+"\n"` and `+" "` vectors (F2 test note). Also add `null` and a non-string token (`123`) for guest.
- **R7 (AC2/AC4, F7).** Add both looser-direction diffs to the allowed-diff list: "guest without a `recipient_name` key accepted; member without a `guest_token` key accepted (TS requires them present as null)". Make sure the parity generator's `invalid` cases either leave these out or mark them as allowed. Otherwise `test_we_reject_what_ts_rejects` will fail, or worse, get "fixed" with a `model_validator` that requires the keys.
- **R8 (fixtures).** In committed goldens and `cases.json`, use a low-entropy sentinel that is still unique, such as `deadbeef`×8 (about 2.2 bits/char), so gitleaks stays quiet without an allowlist. If you keep `0123456789abcdef`×4, run the gitleaks hook on the fixture commit first. Don't bypass the hook.
- **R9 (AC5).** Extend the MAIL-004 note:
  - The idempotency store keeps a body hash, never the body.
  - Queued and retrying `OutboundMail`s hold the token in memory only; any persistence of the queue must be treated as secret storage.
  - The status and `GET /v1/messages/{id}` responses must not echo data.
  - Extend this ticket's leak test to the enqueue path once that path exists.
- **R10 (ordering).** If 007b merges before MAIL-003c, the uvicorn re-raise path logs exception messages. Nothing in 007b puts the token in an exception message (R5 proves it), so this is not a blocker. Mention it in the PR.

## Risks

1. **Silent loss after P6a.** calechip posts fire-and-forget. If its P6a body still sends `org_code: null`, `recipient_name: null` (guest) or `guest_token: null` (member), every invitation gets a permanent 422 and is never sent. Mitigation: the calechip P6a ticket must include a contract test against mail-service's schema (R8 cross-repo note).
2. **Wide blast radius.** One shared, non-expiring token per event exposes attendee names. Any future mail-service sink (log aggregator, error tracker per D8, MAIL-004 store) is a high-value target. That is why R1, R2 and R4 move the guarantee from convention into structure.
3. **The Identifier walker still trusts after-validators** until R4 lands. `quote(safe='')` limits the effect to the path.
4. **Gitleaks friction on the fixtures** could tempt someone to use `--no-verify` (R8).
5. **Out of scope, calechip side:**
   - The token is in the URL path, so it reaches calechip's CDN and access logs and the mail provider's link scanners.
   - It has no expiry or rotation.
   - These belong in a calechip ticket if Ming wants rotation.

## Open questions (each with a proposed default)

1. **`exclude=True` on `guest_token` (R1)?** Default: **yes**. It is reversible and test-only visible.
2. **Fix the AfterValidator and field_validator hole for Identifier fields in 007b (R4), or leave it in #96?** Default: **fix it in 007b**. It is small, in an already-High path, and directly guards this ticket's credential. If Ming says no, use the metadata-pinning test instead.
3. **Accept the looser-direction diffs (F7/R7) rather than requiring null keys?** Default: **accept and list them**. Requiring the keys would push the TS quirk into the new snake_case contract for no security gain.
4. **Fixture token value (R8)?** Default: `deadbeef`×8 in committed files, and a random `token_hex(32)` in the leak tests.
5. **Tighten `GuestToken` beyond `^[0-9a-f]{64}$`?** Default: **no**. Keep exact parity with the DB `CHECK` and TS.
6. **Raise token expiry or rotation with calechip?** Default: open a `debt` issue (`project:calechip`) noting there is no expiry and that attendee names are exposed. No change in mail-service.
