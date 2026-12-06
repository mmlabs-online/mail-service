# MAIL-004: POST /v1/messages and GET /v1/messages/{id} with in-memory idempotency

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P1 |
| Size | M |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | MAIL-002b, MAIL-003c, MAIL-004a |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-04 |
| Claimed by | claude@2026-12-05T11:11:48Z |
| PR | https://github.com/mmlabs-online/mail-service/pull/23 |

## Goal
Expose the public send API: validate, render, queue and report status, with required idempotency keys so caller retries never duplicate mail.

## Scope reference
docs/spec-v1.md §6.1, §6.2, §7.2; decisions M8, M11, M13 (one recipient).

## Scope
- `POST /v1/messages` {type, to, locale?, data}: 202 `{id, status: queued}`; required `Idempotency-Key` (≤ 128 chars)
- Idempotency store in memory (24 h, bounded): same key + same body → 200 same response; different body → 409 `idempotency_conflict`
- Errors: 422 `unknown_type` / `invalid_data` / `link_not_allowed`, 403 `type_not_allowed`, 503 `queue_full`
- `GET /v1/messages/{id}`: own app only; never recipient or data
- Exactly one recipient; reject lists, cc/bcc

- Request body limits (port org-admin-api `body.py`: 411/413/415/422 order, after auth) — also covers `/v1/preview` (MAIL-002b gap)

## Out of scope
- Real key verification (MAIL-006; a stub identifies the app until then)
- Pause / `503 sending_paused` (MAIL-005)

## Acceptance criteria
- [x] A valid request returns 202 and the message reaches the transport once
- [x] Replaying the same key and body returns 200 with the same id and does not queue a second mail
- [x] Same key with a different body returns 409
- [x] Missing `Idempotency-Key` returns 422; an address list in `to` returns 422
- [x] A type owned by another app returns 403 `type_not_allowed`
- [x] `GET /v1/messages/{id}` of another app's message returns 404; the body never contains the recipient

## Technical notes
- Files: `app/api/v1/messages.py`, `app/core/idempotency.py`
- Hash the canonical body for idempotency comparison; never store the raw body beyond the queue

## Technical notes (added 2026-12-05)
- Build `OutboundMail` only from registry-validated `type` and `app` (log-injection guard; MAIL-003c consult, batch 2026-12-05-1 Q33c). Use `request.app.state.dispatcher` / `request.app.state.status_store` (set by MAIL-003c) and the `running_app` test fixture.

## Test plan
- API tests with httpx and the fake transport
- Manual: curl example from spec §9 against Mailpit

## Notes / answers from Ming
- Merge approved (2026-12-06, Ming)
- 2026-12-06 — 409 returning the original id: later ticket (default) → MAIL-013.
—

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the spec §10 plan (spaceM debt issue #82). Gate `plan-approval`: touches High paths (`app/**`).
- 2026-12-05 — claude — PLANNING (batch 2026-12-05-1, ticket 6); claimed.
- 2026-12-06 — claude — Plan approved by Ming (Q41–Q59 defaults). Split (Q41): Part A → MAIL-004a (first PR), this ticket keeps Part B and waits for MAIL-004a to merge. D12 recorded; M-10 added; debt spaceM#100 (StatusStore cap), #101 (per-app fairness); spaceM#94 commented (Q50).
- 2026-12-06 — claude — MAIL-004a merged (#22). IMPLEMENT Part B.
- 2026-12-06 — claude — IMPLEMENT Part B done (6 commits, `make check` 1102 passed, 1 xfailed); impl-log Attempt 1. REVIEW.
- 2026-12-06 — claude — Reviewer Attempt 1 PASS (2 doc 🟡), appsec Attempt 1 PASS (3 🟢). Fixed in one commit (1105 passed). DONE; PR ready for Ming. Follow-ups: 409 could return the original id (API change, Ming's call); uvicorn access log prints query strings (deployment repo, R8).
- 2026-12-06 — claude — PR #23 squash-merged by claude on Ming's instruction (D19: DONE, reviewer PASS, no 🔴, CI green, not draft, clean) as 90f5a39.
