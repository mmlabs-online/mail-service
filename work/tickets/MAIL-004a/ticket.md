# MAIL-004a: Request body limits for /v1/preview, preview OpenAPI 503, Retry-After and the mail_type_unconfigured log

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P1 |
| Size | S |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | MAIL-003c |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-06 |
| Claimed by | claude@2026-12-06T01:46:20Z |
| PR | https://github.com/mmlabs-online/mail-service/pull/22 |

## Goal
Requests to mail-service cannot exhaust memory or hang a worker through their body, and an unconfigured mail type is visible to callers (OpenAPI, `Retry-After`) and operators (log line).

## Scope reference
MAIL-004 plan, Part A (`ticket/MAIL-004`: `work/tickets/MAIL-004/plan.md`; copied to this ticket's `plan.md`). spaceM#96 items 1–2. Approved by Ming 2026-12-06 (batch 2026-12-05-1 Q41–Q59 defaults).

## Scope
- `app/api/body.py`: bounded JSON reader ported from org-admin-api (`read_json_body`, `inline_schema`); `MAX_BODY_BYTES = 64 KiB`, `READ_TIMEOUT_S = 10` (Q56).
- `app/core/errors.py`: 411 `length_required`, 413 `payload_too_large`, 415 `unsupported_media_type`; `RETRY_AFTER_SECONDS = 30` (Q48).
- `/v1/preview` reads its body through the reader; OpenAPI lists 401, 403, 411, 413, 415, 422, 503.
- Compose 503 "Mail type is not configured" carries `Retry-After: 30` and logs `mail_type_unconfigured type= app=` (D12).

## Acceptance criteria
- [x] A1–A7 of the plan's "Part A — MAIL-004a" table.

## Notes / answers from Ming
- Merge approved (2026-12-06, Ming)
- 2026-12-06 — Q41 split, Q48 30 s, Q56 constants, Q57 D12 (all defaults).

## Handoff
- 2026-12-06 — claude — Created from the MAIL-004 split (Q41). Plan Part A approved by Ming. IN_PROGRESS (batch 2026-12-05-1, ticket 6).
- 2026-12-06 — claude — IMPLEMENT done (4 commits, `make check` 997 passed, 1 xfailed); impl-log Attempt 1. REVIEW.
- 2026-12-06 — claude — Reviewer Attempt 1 PASS (2 test 🟡), appsec Attempt 1 PASS (1 🟡: >4300-digit Content-Length → 500). All three fixed by the orchestrator in one commit (1000 passed). DONE; PR ready for Ming. Follow-ups: CI `timeout-minutes` debt; org-admin-api same `int()` 500 (R8, debt); proxy body cap (M-10); key-name echo spaceM#94 before `/v1/messages` ships.
- 2026-12-06 — claude — PR #22 squash-merged by claude on Ming's instruction (D19: DONE, reviewer PASS, no 🔴, CI green, not draft, clean) as a4934b4.
