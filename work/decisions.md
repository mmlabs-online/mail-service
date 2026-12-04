# Decisions

Project decisions that change or clarify scope. The planner quotes them. Append only; supersede an entry
with a new one that names it. Format: `D<n> — YYYY-MM-DD — <decision> — <why> (Ming)`.

| ID | Date | Decision | Why |
|---|---|---|---|

## D1 — Mailpit address keys (2026-12-04, Ming, batch 2026-12-04-1 Q9)
`MAILPIT_HOST` / `MAILPIT_PORT` (defaults `localhost` / `1025`), separate from `SMTP_*`, so the mailpit transport can never connect to Gmail and the App Password never goes to a non-Gmail host by mistake. Not in spec §8.

## D2 — Delivery log events (2026-12-04, Ming, batch 2026-12-04-1 Q12)
Add `mail_suppressed` (staging allowlist) and `mail_dropped` (shutdown, queue full) to spec §7.4's event list. Same fields only: id, type, app, attempt, SMTP code.

## D3 — `MAIL_APP_ORIGINS` until MAIL-006 (2026-12-04, Ming, batch 2026-12-04-1 Q7)
JSON map app key → allowed link origins. Empty = every link rejected (fail closed). Not part of the production start gate; the P5 deployment entry must set it. Replaced by origins from org-admin-api in MAIL-006 if available.

