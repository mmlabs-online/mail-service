# MAIL-008: Port the 3 identity mail types from org-admin-api with golden tests

| Field | Value |
|---|---|
| State | DONE |
| Priority | P2 |
| Size | S |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | MAIL-002b |
| Needs Ming | — |
| Attempts | 1 |
| Created | 2026-12-04 |
| Claimed by | claude@2026-12-05T03:05:03Z |
| PR | https://github.com/mmlabs-online/mail-service/pull/17 |

## Goal
Verify, reset and invitation mails render from mail-service as org-admin-api renders them today (USR-44 style).

## Scope reference
docs/spec-v1.md §5 (IDENTITY_* rows), §9 Python; org-admin-api `app/modules/email/messages.py`, ADR-0007.

## Scope
- Types `IDENTITY_VERIFY_EMAIL`, `IDENTITY_PASSWORD_RESET`, `IDENTITY_ORG_INVITATION`, priority high, owner app `admin`
- `mmlabs` layout with the inline logo (CID), constant subjects (no user data in headers)
- Link check as `_checked_link` (http(s) origin with `#token=`)

## Out of scope
- Switching org-admin-api (P6c, org-admin-api ticket)
- ADM-052 bug-report mail (later type)

## Acceptance criteria
- [ ] Each type matches org-admin-api's current subject, text and HTML for the same input
- [ ] A link without `#token=` or with a non-http(s) scheme → 422
- [ ] Subjects are constants; no data value appears in any header
- [ ] The logo is attached once as an inline part

## Technical notes
- Generate snapshots by calling org-admin-api's builders with fixed links

## Test plan
- Golden tests; link validation tests

## Notes / answers from Ming
- Plan approved (2026-12-05, batch 2026-12-05-1). All batch questions take their defaults (Ming: "duyệt hết, mặc định"); see the batch file's Questions for this ticket's numbers. D9/D10 recorded on main.

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the spec §10 plan (spaceM debt issue #82). Gate `plan-approval`: touches High paths (`app/**`).
- 2026-12-05 — claude — PLANNING (batch 2026-12-05-1); claimed.
- 2026-12-05 — claude — REVIEW; implemented on `ticket/MAIL-008` (3 commits), `make check` green (422 tests), docker build not run (no daemon). See `impl-log.md`.
- 2026-12-05 — claude — DONE. Review attempt 2 PASS after 1 rework (parity-guard tests, token hidden from model repr, bypass regression cases). 468 passed; upstream parity byte-identical except two entity spellings. Shared engine (`_subject`, per-layout inline parts) ready for MAIL-007. Follow-ups: spaceM#92, #93, #95. PR https://github.com/mmlabs-online/mail-service/pull/17 waits for Ming (High); merge it before PR #16 (MAIL-009 goldens are regenerated after).
