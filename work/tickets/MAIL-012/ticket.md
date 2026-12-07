# MAIL-012: 422 details never echo caller-chosen key names (spaceM#94)

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P2 |
| Size | S |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | MAIL-004 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-06 |
| Claimed by | claude@2026-12-07T02:18:44Z |
| PR | [#27](https://github.com/mmlabs-online/mail-service/pull/27) |

## Goal
A 422 never reflects a caller-chosen key name, so a credential or address a caller puts in a key name cannot come back in a response (R1).

## Scope reference
spaceM#94; MAIL-004 plan Q50 (deferred to this ticket); MAIL-007b appsec 🟢4; MAIL-004a and MAIL-004 appsec 💭1.

## Scope
- `extra_forbidden` errors on `/v1/preview` and `/v1/messages` (top level and inside `data`) report a fixed location instead of the unknown key name (e.g. `field: "body"` / `"data"` with reason `extra_forbidden`).
- The same for `compose` data validation details.
- Update expectations in `tests/test_calechip_types.py` and other tests that pin the old `loc`.

## Acceptance criteria
- [ ] A request whose unknown key name is a sentinel gets 422 with the sentinel absent from body and headers, on both endpoints, top level and nested.
- [ ] Known-field errors keep their field path.
- [ ] spaceM#94 closed with the PR link.

## Notes / answers from Ming
- Plan approved (2026-12-07, batch 2026-12-07-1); Q80–Q82 defaults.

## Handoff
- 2026-12-06 — claude — BACKLOG; created from MAIL-004 Q50 (Ming: defaults). Touches High paths (`app/**`).
- 2026-12-07 — claude — PLANNING (batch 2026-12-07-1); claimed.
- 2026-12-07 — claude — plan approved. Implementer dispatched.
- 2026-12-07 — claude — REVIEW; 2 code commits + impl-log (1280 passed). Draft PR #27; reviewer + appsec attempt 1 running.
- 2026-12-07 — claude — DONE; reviewer PASS, appsec PASS; tests-only follow-up for the review 🟡. PR #27 ready; High tier, Ming merges or instructs (D19). Close spaceM#94 after merge.
- 2026-12-07 — claude — MERGED (PR #27, by Ming, 715a1fa); spaceM#94 closed (AC3).
