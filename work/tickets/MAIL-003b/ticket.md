# MAIL-003b: Dispatcher: in-memory priority queue, pacing, retry, drain, staging allowlist, status store, lifespan

| Field | Value |
|---|---|
| State | PLANNING |
| Priority | P1 |
| Size | M |
| Areas | architecture, security |
| Gate | plan-approval |
| Depends on | MAIL-003 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-04 |
| Claimed by | claude@2026-12-04T14:46:54Z |
| PR | — |

## Goal
Rendered mail is delivered in priority order with retry and a bounded shutdown, and staging never reaches real people.

## Scope reference
docs/spec-v1.md §7.1, §7.2, §8; split from MAIL-003 (`work/tickets/MAIL-003/plan.md` → Split proposal; MAIL-003 AC1–AC5).

## Scope
- `PriorityQueue` (rank, sequence), max 1000, one worker, ≤ 1 mail/s; `submit()` returns `queued`/`suppressed`, raises `QueueFull`
- Retry 3 attempts 2 s / 8 s ±20 % inline; permanent → failed; quota/auth → failed until MAIL-005
- Shutdown drain ≤ 5 s, `mail_dropped reason=shutdown count=N`; worker started from the FastAPI lifespan
- Staging allowlist: exact case-insensitive match at submit and before send; refused at startup if set in production
- Status store (24 h, cap 10 000, no recipient field); log events `mail_suppressed`, `mail_dropped` (D2)

## Out of scope
- Pause, `/v1/status`, alert (MAIL-005)
- HTTP send API (MAIL-004)

## Acceptance criteria
- [ ] Transient errors retried up to 3 times; permanent not retried
- [ ] High-priority mail sent before normal mail queued earlier
- [ ] Logs carry only event, id, type, app, attempt, SMTP code (sentinel test)
- [ ] Shutdown with a non-empty queue returns in ~5 s and logs the dropped count
- [ ] Staging: a recipient outside the allowlist ends `suppressed`; the transport is never called

## Technical notes
- A send already running in a thread may finish after the drain (documented)
- Ming's defaults for these choices: batch 2026-12-04-1 question 12

## Test plan
- Unit/API: pytest with fake transport / test app
- Manual: —

## Notes / answers from Ming
Split approved by Ming (2026-12-04, batch 2026-12-04-1). The design was already reviewed in the parent plan's Split proposal; it still gets its own plan and plan approval.

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the parent ticket's split proposal (batch 2026-12-04-1).
