# MAIL-003: In-memory priority queue and worker, Gmail SMTP transport, console and Mailpit transports

| Field | Value |
|---|---|
| State | IN_PROGRESS |
| Priority | P1 |
| Size | M |
| Areas | architecture, security |
| Gate | plan-approval |
| Depends on | MAIL-001 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-04 |
| Claimed by | claude@2026-12-04T14:19:55Z |
| PR | — |

## Goal
Deliver rendered messages reliably within one process: ported Gmail sender and dispatcher from org-admin-api, with priority, retry and a bounded shutdown drain.

## Scope reference
docs/spec-v1.md §7.1, §7.2, §7.4, §8; decisions M3, M8, M11; org-admin-api `app/modules/email/sender.py`, `dispatcher.py`, ADR-0007 §5–6.

## Scope
- `Transport` protocol; `GmailSmtpTransport` (587 STARTTLS, cert/hostname checked, 15 s timeout, error kinds `transient|permanent|quota|auth`, no SMTP reply text)
- `ConsoleTransport` (logs id and type only), `MailpitTransport` (+ `docker-compose.yml` with Mailpit for local)
- Priority queue (high before normal, then FIFO), max 1000, one worker, ≤ 1 mail/s
- Retry: 3 attempts, 2 s / 8 s ±20 %; permanent → failed
- Clean shutdown drains ≤ 5 s, then logs `mail_dropped reason=shutdown count=N`
- Staging `MAIL_RECIPIENT_ALLOWLIST`: others → `suppressed`, never sent
- In-memory message status store (24 h, bounded) used by MAIL-004
- Config gate: `MAIL_TRANSPORT=gmail` refused when `APP_ENV` is `local` or `test` (MAIL-001 security-review 🟡 #1; CLAUDE.md R5)

## Out of scope
- Pause on quota/auth, `/v1/status`, Zalo alert (MAIL-005)
- HTTP endpoints (MAIL-004)

## Acceptance criteria
- [ ] A transient error is retried up to 3 times; a permanent error is not retried
- [ ] High-priority messages are sent before normal ones queued earlier
- [ ] Logs contain only event, id, type, app, attempt, SMTP code: a test asserts no address, data or reply text appears
- [ ] Shutdown with a non-empty queue returns within ~5 s and logs the dropped count
- [ ] In staging mode a recipient outside the allowlist ends `suppressed` and the transport is never called
- [ ] No test or CI run opens a real SMTP connection
- [ ] `APP_ENV=local` or `test` with `MAIL_TRANSPORT=gmail` refuses to start, naming the key only

## Technical notes
- Port, do not rewrite: keep org-admin-api's classification and its tests as a starting point
- Risk: Gmail 1 mail/s pacing vs. bursts; queue full → 503 `queue_full` (MAIL-004)

## Test plan
- Unit: fake transport for retry/priority/drain; error classification table
- Manual: send through Mailpit, check headers and both parts

## Notes / answers from Ming
Plan approved (2026-12-04, batch 2026-12-04-1). Split approved (slice 1 here, rest in MAIL-003b). Q9: separate `MAILPIT_HOST`/`MAILPIT_PORT` (D1, already recorded in `work/decisions.md` on main — do not edit decisions.md on this branch). Q10: production SMTP host pin is a separate debt issue, not here.

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the spec §10 plan (spaceM debt issue #82). Gate `plan-approval`: touches High paths (`app/**`).
