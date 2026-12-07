# MAIL-007c: Identifier hardening and test gaps left from MAIL-007b

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P2 |
| Size | S |
| Areas | security |
| Gate | plan-approval |
| Depends on | MAIL-007b |
| Needs Ming | — |
| Attempts | 1 |
| Created | 2026-12-05 |
| Claimed by | claude@2026-12-06T01:46:55Z |
| PR | https://github.com/mmlabs-online/mail-service/pull/24 |

## Goal
Close the review findings MAIL-007b merged with: pin the untested rules and stop an `Identifier` value (such as the guest token) from being rewritten after validation.

## Scope reference
`work/tickets/MAIL-007b/review.md` (Attempt 1, Issues 1–2, Nits, Follow-up 1) and `security-review.md` (🟢1–🟢3); spaceM#96 item 3.

## Scope
- Tests (reviewer 🟡):
  - `test_identifier_field_validator_refused` also covers `mode="before"` (kills mutant R5).
  - `test_name_caps_422`: 200 passes, 201 gives `string_too_long` for guest `inviter_name`, member `inviter_name` and `recipient_name` (kills R18).
- Walker (`app/registry/model.py`):
  - metadata allowlist matches exact types (`type(m) in _IDENTIFIER_METADATA`), not `isinstance` (appsec 🟢1); tests with a `MaxLen` subclass and an `_IdentifierMarker` subclass;
  - refuse a parent field validator on a nested `MailData` field whose subtree holds an identifier (review Follow-up 1a);
  - refuse `computed_field`, `model_serializer` and `field_serializer` on `MailData` models (appsec 🟢3);
  - the refusal message names the offending class (class name only, never a value) (review Nit 2).
- Sink check (appsec 🟢2, review Follow-up 1b): `guest_context` re-checks the token against `[0-9a-f]{64}` before building the link and raises a fixed-text error; or a generic runtime re-check of identifier constraints after `model_validate` in `compose`. The plan picks one.
- Nit: `test_looser_than_ts_documented` passes the fixtures directly instead of `_without(...)` with no keys.

## Acceptance criteria
- [x] Mutants R5 and R18 from the MAIL-007b review are killed.
- [x] Each bypass from the two probes is either refused at registry build or caught at the sink, with a test per case: `MaxLen`/marker subclass, parent field validator rewriting a nested identifier, after `model_validator` returning a copy, `model_post_init` override, `computed_field`/`model_serializer` re-exposing an excluded field.
- [x] Every type in `ALL_TYPES` still registers; no change to rendered output or goldens.
- [x] spaceM#96 updated with the PR link.

## Notes / answers from Ming
- 2026-12-06 — Q60 (b) generic identifier re-check in compose; Q61 hook refusals on every `MailData`; Q62 nested-field refusal only when the subtree holds an identifier (all defaults).

## Handoff
- 2026-12-05 — claude — BACKLOG; created from MAIL-007b's review findings (PR #20 merged before the reviewer verdict). Touches High paths (`app/**`).
- 2026-12-06 — claude — PLANNING; claimed (proposed to Ming 2026-12-05, no objection). Planner dispatched.
- 2026-12-06 — claude — Plan approved by Ming (Q60–Q62 defaults). IMPLEMENT.
- 2026-12-06 — claude — IMPLEMENT done (3 commits, `make check` 1035 passed, 1 xfailed); impl-log Attempt 1. REVIEW.
- 2026-12-06 — claude — Attempt 1: reviewer PASS, appsec PASS (🟢A–C). Follow-ups c093358; delta review Attempt 2 REWORK (🟡: `_OWN_OK` prefix rule / `__dict__`), fixed 871ff7e; Attempt 3 PASS. 1061 passed. Residuals → debt spaceM#104. DONE; PR ready for Ming.
- 2026-12-07 — claude — PR #24 merged by Ming.
