# MAIL-007b: Port the 2 calechip invitation mail types with the guest token

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P2 |
| Size | S |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | MAIL-007 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-05 |
| Claimed by | claude@2026-12-05T06:01:29Z |
| PR | https://github.com/mmlabs-online/mail-service/pull/20 |

## Goal
calechip's guest and member invitation mails render from mail-service as they do today; the guest token never leaks.

## Scope reference
MAIL-007 plan (`ticket/MAIL-007`: `work/tickets/MAIL-007/plan.md`, section "Follow-up ticket MAIL-007b"); calechip `template.ts` `renderInvitationEmail`, `parseInvitationEmailRequest`.

## Scope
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

## Acceptance criteria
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
- [ ] Note for MAIL-004 in the PR: the idempotency store keeps a body hash, never the body.

## Notes / answers from Ming
—

## Handoff
- 2026-12-05 — claude — BACKLOG; created from the MAIL-007 split proposal (batch 2026-12-05-1). Gate `plan-approval`: touches High paths (`app/**`).
- 2026-12-05 — claude — PLANNING (batch 2026-12-05-1, ticket 5); claimed.
- 2026-12-05 — claude — Plan approved by Ming (Q35–Q40 defaults; Q40 debt spaceM#99). Main merged (MAIL-003c in). IMPLEMENT.
- 2026-12-05 — claude — IMPLEMENT done (3 commits C1-C3, `make check` 956 passed); impl-log Attempt 1. REVIEW.
- 2026-12-05 — claude — Appsec Attempt 1: PASS (🟢1 isinstance metadata allowlist, 🟢2 model-level rewrite paths, 🟢3 serializer hooks). Reviewer Attempt 1: REWORK, 2 test-only 🟡 (R5 before-mode field-validator refusal untested; R18 200-char name caps untested); code correct, AC4/AC5 were PR-body items.
- 2026-12-05 — claude — PR #20 merged by Ming at 11:28 before the reviewer verdict arrived (not a D19 agent merge). PR body filled in after merge. Reviewer 🟡 and appsec 🟢 moved to MAIL-007c. Done here.
