# MAIL-003c: Dispatcher slice 2: staging allowlist, production refusal, lifespan and wiring, app logging

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P1 |
| Size | S |
| Areas | architecture, security |
| Gate | plan-approval |
| Depends on | MAIL-003b |
| Needs Ming | — |
| Attempts | 1 |
| Created | 2026-12-04 |
| Claimed by | claude@2026-12-05T04:19:16Z |
| PR | https://github.com/mmlabs-online/mail-service/pull/19 |

## Goal
Staging never reaches real people, and the dispatcher runs inside the app with visible logs.

## Scope reference
docs/spec-v1.md §7–§8; D6, D7, D8; split from MAIL-003b (`work/tickets/MAIL-003b/plan.md` → Split proposal, slice 2, already designed).

## Scope
- Allowlist config validator (parse, ASCII-only, lowercase), staging requires it for every non-console transport, production refuses it (D6)
- `AllowlistTransport` wrapper + check in `submit` and before every send
- FastAPI lifespan: build transport in `create_app` (fail fast), start the worker, `aclose(5.0)` on shutdown
- Minimal idempotent `app.*` INFO logging handler
- Message-ID domain from `MAIL_FROM`; flip `test_staging_mailpit_needs_no_allowlist`; `test_health` gmail tests inject a fake transport
- Carried from MAIL-003b review: when the worker is cancelled outside `aclose` (not `_closing`), log `dispatcher_stopped exc_type=CancelledError` and drop the in-flight id, without setting `_closing` (keep `test_submit_refuses_after_stray_worker_cancel` meaningful); add a test for the `suppress(Exception)` bookkeeping in `dispatcher.py`

## Out of scope
- Pause, `/v1/status`, alert (MAIL-005); HTTP send API (MAIL-004)

## Acceptance criteria
- [ ] Staging: a recipient outside the allowlist ends `suppressed`; the transport is never called (submit path and worker path)
- [ ] Staging with a non-console transport and no allowlist refuses to start; production with an allowlist refuses to start (key names only)
- [ ] Shutdown with a non-empty queue returns in ~5 s through the lifespan and logs the dropped count
- [ ] `app.*` INFO log lines reach stdout in the container

## Technical notes
- Files: see MAIL-003b plan Split proposal (slice 2)
- Ming must set `MAIL_RECIPIENT_ALLOWLIST` in staging before deploying this (M-7)

## Test plan
- Unit/API: pytest with fake transport / lifespan context
- Manual: —

## Notes / answers from Ming
- Merge approved (2026-12-05, Ming: "merge #19", D19) — squash-merged by claude as 6b30475.
Split approved by Ming (2026-12-04, batch 2026-12-04-2 Q12). The design is in the parent plan's Split proposal; it still gets its own plan and plan approval.

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the MAIL-003b split proposal (batch 2026-12-04-2).
- 2026-12-05 — claude — PLANNING (batch 2026-12-05-1, ticket 4); claimed.
- 2026-12-05 — claude — Plan approved by Ming (Q27–Q34 defaults; D11; debt spaceM#97 for MAIL_FROM). IMPLEMENT.
- 2026-12-05 — claude — Implemented in 5 commits (make check green: 646 passed, 1 xfailed). impl-log.md written. REVIEW.
- 2026-12-05 — claude — Attempt 1 rework done (review issues 1-4, security 🟢-1, nits; make check green: 648 passed, 1 xfailed). REVIEW.
- 2026-12-05 — claude — Review attempt 2 PASS (appsec attempt 1 PASS; 🟢-1 implemented and reviewed). State DONE; PR #19 ready. Ming: M-7 staging allowlist before deploy; not set in production.
- 2026-12-05 — claude — PR #19 squash-merged (6b30475) on Ming's instruction under D19. State MERGED.
