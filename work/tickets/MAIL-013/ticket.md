# MAIL-013: 409 idempotency_conflict returns the original message id

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P3 |
| Size | XS |
| Areas | api |
| Gate | plan-approval |
| Depends on | MAIL-004 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-06 |
| Claimed by | claude@2026-12-07T02:18:44Z |
| PR | [#29](https://github.com/mmlabs-online/mail-service/pull/29) |

## Goal
A caller that lost the first `202` can still learn the outcome after a `409`.

## Scope reference
MAIL-004 appsec 🟢2 (`work/tickets/MAIL-004/security-review.md`); Ming 2026-12-06: deferred to a later ticket (default).

## Scope
- `IdempotencyConflict` carries the stored `message_id`; the 409 body returns it in `details` (e.g. `{"id": "msg_…"}`); spec §6.1/§9 and `ErrorBody.details` description updated.
- The key is scoped to the authenticated app, so the id is only returned to its owner.

## Acceptance criteria
- [ ] 409 returns the original id; GET with that id works for the owner.
- [ ] Another app reusing the same key text never sees the first app's id.

## Notes / answers from Ming
- Merge approved (2026-12-07, Ming)
- Plan approved (2026-12-07, batch 2026-12-07-1); Q76–Q77 defaults.

## Handoff
- 2026-12-06 — claude — BACKLOG; created from MAIL-004 appsec 🟢2. API change, so a plan-approval gate.
- 2026-12-07 — claude — PLANNING (batch 2026-12-07-1); claimed.
- 2026-12-07 — claude — plan approved. Waits for MAIL-012 to merge (shared lines in errors.py and spec §6.1).
- 2026-12-07 — claude — IN_PROGRESS; MAIL-012 merged, main merged into the branch; implementer dispatched.
- 2026-12-07 — claude — REVIEW; 1 code commit + impl-log (1285 passed). Draft PR #29; reviewer + appsec attempt 1 running.
- 2026-12-07 — claude — DONE; reviewer PASS, appsec PASS; 🟢 follow-ups applied. PR #29 ready; High tier, Ming merges or instructs (D19).
- 2026-12-07 — claude — MERGED (PR #29, squash by claude under D19, ec315f8).
