# MAIL-009: SIMAP_DEVICE_ASSIGN mail type

| Field | Value |
|---|---|
| State | DONE |
| Priority | P2 |
| Size | S |
| Areas | api |
| Gate | plan-approval |
| Depends on | MAIL-002b |
| Needs Ming | — |
| Attempts | 1 |
| Created | 2026-12-04 |
| Claimed by | claude@2026-12-05T03:05:03Z |
| PR | https://github.com/mmlabs-online/mail-service/pull/16 |

## Goal
simap can tell a member that a device was assigned to them.

## Scope reference
docs/spec-v1.md §5 (`SIMAP_DEVICE_ASSIGN`, draft fields), decisions M9, M13.

## Scope
- Type `SIMAP_DEVICE_ASSIGN`, owner app `simap`, priority normal, `mmlabs` layout
- Data: `member_name`, `device{name, code?, type?}`, `assigned_by`, `assigned_at` (with timezone), `link?` (simap origin)
- Recipient = the assigned member (caller's choice; one `to`)

## Out of scope
- Unassign / return mails (later types if simap needs them)
- simap's own sending code (simap ticket, P6b)

## Acceptance criteria
- [ ] Valid data renders subject `A device was assigned to you: <device name>` plus HTML and text
- [ ] Optional fields absent → their rows are omitted, no empty labels
- [ ] `assigned_at` renders in the timezone given; missing timezone → 422
- [ ] Golden test covers full and minimal data

## Technical notes
- Fields are a draft until simap has a spec; confirm with Ming at PLAN if simap's spec exists by then

## Test plan
- Golden tests; schema tests

## Notes / answers from Ming
- Plan approved (2026-12-05, batch 2026-12-05-1). All batch questions take their defaults (Ming: "duyệt hết, mặc định"); see the batch file's Questions for this ticket's numbers. D9/D10 recorded on main.

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the spec §10 plan (spaceM debt issue #82). Gate `plan-approval`: touches High paths (`app/**`).
- 2026-12-05 — claude — PLANNING (batch 2026-12-05-1); claimed.
- 2026-12-05 — claude — IMPLEMENT done (attempt 1); State REVIEW. `make check` green (370 passed, 1 xfailed); docker build not run (no daemon). See impl-log.md. Second of MAIL-008/009 to merge must regenerate the mmlabs-layout goldens.
- 2026-12-05 — claude — DONE. Review attempt 2 PASS after 1 rework (appsec 🔴 RFC 2047 encoded-words in subject → PlainText rejects `=?`; 🟡 non-empty required fields). 383 passed, 1 xfail (spaceM#91). PR https://github.com/mmlabs-online/mail-service/pull/16 waits for Ming (High). Whichever of MAIL-008/MAIL-009 merges second regenerates the HTML goldens.
- 2026-12-05 — claude — merged main after PR #17 (MAIL-008); resolved `ALL_TYPES` (identity + simap); regenerated the 2 HTML goldens for the new mmlabs layout (logo, title, card); text and subject goldens unchanged.
