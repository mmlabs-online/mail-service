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


## D4 — Caller auth stub only in local/test (2026-12-04, Ming, batch 2026-12-04-2 Q2)
The `X-Mail-App` stub authenticates only when `APP_ENV` is `local` or `test`. Staging and production answer 401 (identical body, `WWW-Authenticate: Bearer`) until MAIL-006. Overrides the MAIL-002 Split proposal ("any env except production"): in staging the stub would let anyone send real mail to allowlisted recipients. Preview in staging waits for MAIL-006.

## D5 — Free-text data is `PlainText`; registry default-deny (2026-12-04, Ming, batch 2026-12-04-2 Q1, Q6–Q8, Q10)
Every data leaf must be an allowed type: `PlainText` (required `max_length`, single-line, NFKC, rejects URLs, schemes, `www.`, e-mail addresses, domain-like tokens incl. dotted product names such as `Node.js`, IPs, control/format characters; error reason `plain_text_link`), `HttpUrl` declared in `link_fields`, `int`, `bool`, `Decimal`, `AwareDatetime`, `date`, `Literal`, `Enum`, nested `MailData`, and `X | None` of these. Containers (`list`, `dict`, `tuple`) are refused in v1. Spec §5 example updated to match. Closes spaceM#86.

## D6 — Staging allowlist for every non-console transport; ASCII-only (2026-12-04, Ming, batch 2026-12-04-2 Q13–Q15)
In staging, `MAIL_RECIPIENT_ALLOWLIST` must be non-empty for any transport except console; it is refused in production. Entries are parsed, must be ASCII, and are compared lowercased (`mail.to.lower()`); a non-ASCII recipient never matches. Replaces "casefold" from batch 2026-12-04-1 Q12 (casefold can match a different mailbox, e.g. `ß`/`ss`).

## D7 — Addendum to D2: extra log fields (2026-12-04, Ming, batch 2026-12-04-2 Q17)
`mail_dropped` may carry `reason` (`shutdown` | `queue_full`) and `count`; `mail_failed` may carry `kind` (`transient|permanent|quota|auth|internal`) and, for `internal`, `exc_type` (class name only). Still never an address, data, subject, reply text or exception message.

## D8 — No error tracker in v1 (2026-12-04, Ming, batch 2026-12-04-2 Q22)
No Sentry-like error tracker in v1. Any tracker added later must disable local-variable capture and default PII (`include_local_variables=False`, `send_default_pii=False`): traceback frames hold the rendered message and the recipient (R1).

## D9 — Origin set for IDENTITY_* links (2026-12-05, Ming, batch 2026-12-05-1 Q2)
IDENTITY_* links point at the app the user came from (org-admin-api ADR-0007 §2), so `MAIL_APP_ORIGINS["admin"]` holds the union of the registered origins of every app that serves `/verify-email`, `/reset-password` and `/accept-invitation`, maintained by the deployer until MAIL-006 sources it from org-admin-api as all active apps' origins. No wildcard and no allow-any-origin mode. Until it is set, identity mail fails closed (D3). Token links are strict: one fixed path per type, no query or userinfo, fragment exactly `token=[A-Za-z0-9_-]{43}` (Q1). Follow-ups: spaceM#93.

## D10 — `Identifier` leaf type (addendum to D5) (2026-12-05, Ming, batch 2026-12-05-1 Q25)
Machine identifiers that are not free text (calechip `org_code`, `event.id`, `guest_token`) use a new leaf type `Identifier`: ASCII only, an anchored full-match pattern and `max_length` are both required, no NFKC and no whitespace stripping. The registry walker refuses an `Identifier` without a pattern. `PlainText` stays the only free-text type. An after-mode `model_validator` that only compares fields (e.g. `end_date >= start_date`) is allowed under D5 (Q26).

## D11 — Addendum to D2/D7: exception class fields (2026-12-05, Ming, batch 2026-12-05-1 Q32)
`dispatcher_stopped` (worker died or was cancelled outside an orderly close) and `asyncio_error` (loop exception handler) carry `exc_type` (class name only). The app log formatter drops `exc_info`/`stack_info` and appends only ` exc_type=<class>` when a record carried an exception (Q28). Same rules as D7: never a message, traceback, address, data, subject or reply text.

## D12 — Addendum to D2/D7: `mail_type_unconfigured` (2026-12-06, Ming, batch 2026-12-05-1 Q57)
When compose refuses a type because its app has no usable origin (D3, 503 `service_unavailable` with `Retry-After: 30`), it logs one WARNING `mail_type_unconfigured type=<TYPE> app=<app>`. Both values come from the registry, never from the request. Same rules as D7: never an address, data, subject or exception message. Closes spaceM#96 item 1 with MAIL-004a.

## D13 — Addendum to D2/D7/D11: pause and alert log events (2026-12-07, Ming, batch 2026-12-05-1 Q68)
MAIL-005/MAIL-005a add these log events:
- `mail_paused reason=<quota|auth> until=<UTC ISO time> repeat=<true|false>` (WARNING);
- `mail_resumed reason=` (INFO);
- `alert_sent event=` (INFO);
- `alert_failed event= http_status= exc_type=` (WARNING; `http_status` or `exc_type` may be empty);
- `alert_skipped reason=not_configured` (INFO, once per process).

Same rules as D2/D7/D11: never message text, address, data, SMTP reply, URL or token. An alert's text is a fixed template and is never logged.
