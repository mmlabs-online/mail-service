# MAIL-007: Port the 7 calechip mail types with golden tests

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P2 |
| Size | M |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | MAIL-002b |
| Needs Ming | — |
| Attempts | 2 |
| Created | 2026-12-04 |
| Claimed by | claude@2026-12-05T03:05:03Z |
| PR | https://github.com/mmlabs-online/mail-service/pull/18 |

## Goal
calechip's event and invitation mails render from mail-service exactly as they do today, ready for calechip to switch.

## Scope reference
docs/spec-v1.md §5 (CALECHIP_* rows), §9 calechip; calechip `supabase/functions/send-event-email/template.ts` (EVT-05, EVT-08, MIR-19-e).

## Scope
- Types: `CALECHIP_EVENT_CREATED`, `_EVENT_INVITED`, `_ATTENDANCE_APPROVED`, `_ATTENDANCE_REJECTED`, `_ATTENDANCE_REMOVED`, `_INVITATION_GUEST`, `_INVITATION_MEMBER`
- Data models mirroring `parseEventEmailRequest` / `parseInvitationEmailRequest` (snake_case), incl. `org_code` shape and `guest_token`
- `calechip` layout; links built from calechip's app URL and `org_code`
- Golden snapshots generated from today's `renderEventEmail` / `renderInvitationEmail` output for fixed inputs

## Out of scope
- Changing calechip's DB functions or removing its Edge Function (calechip ticket, P6a)

## Acceptance criteria
- [ ] Each of the 7 types renders subject, HTML and text matching today's output for the same input (allowed diffs listed in the PR)
- [ ] Data that `template.ts` rejects is rejected here with 422
- [ ] `invitation_guest` link carries the guest token; the token never appears in logs
- [ ] Dates render as today (`formatEventDates`, weekday line)

## Technical notes
- Snapshot generation: run calechip's `template.ts` once with Deno/Node to produce expected HTML; commit only the outputs

## Test plan
- Golden tests per type; schema tests for invalid data
- Manual: preview each type

## Notes / answers from Ming
- Merge approved (2026-12-05, Ming: "merge #18 đi", D19) — squash-merged by claude as f09b6ed.
- Plan approved (2026-12-05, batch 2026-12-05-1). All batch questions take their defaults (Ming: "duyệt hết, mặc định"); see the batch file's Questions for this ticket's numbers. D9/D10 recorded on main.

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the spec §10 plan (spaceM debt issue #82). Gate `plan-approval`: touches High paths (`app/**`).
- 2026-12-05 — claude — PLANNING (batch 2026-12-05-1); claimed.
- 2026-12-05 — claude — IMPLEMENT (slice a: 5 event types) done, State REVIEW; see impl-log Attempt 1. Invitations are MAIL-007b. Not run: `docker build` (no Docker daemon).
- 2026-12-05 — claude — REWORK attempt 1 done (review issues 1-4, security F1/F2), State REVIEW; see impl-log "Attempt 1 rework". `make check` 808 passed, 1 xfailed.
- 2026-12-05 — claude — REWORK attempt 2 done (review issues 1-3 + nit), State REVIEW; see impl-log "Attempt 2 rework". `make check` 815 passed, 1 xfailed.
- 2026-12-05 — claude — Review attempt 3 PASS (appsec PASS, no 🔴). State DONE; PR #18 ready for Ming. Follow-ups: spaceM#96 (preview 503 visibility, body cap, Identifier leftovers), #94. Ming: before deploy, every MAIL_APP_ORIGINS entry must be canonical (stricter parse_origin for all apps); before calechip P6a, APP_URL bare-origin check + plan Q3 measurement.
- 2026-12-05 — claude — PR #18 squash-merged (f09b6ed) on Ming's instruction under D19. State MERGED.
