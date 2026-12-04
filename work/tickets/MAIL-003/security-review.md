# Security review — MAIL-003 slice 1 (appsec-engineer)

## Attempt 1

Scope: `git diff origin/main...HEAD` on `ticket/MAIL-003` (`app/delivery/{__init__,mail,errors,transports}.py`, `app/core/config.py`, `docker-compose.yml`, tests). `make check` 99 passed; `smtplib.SMTP.__exit__` checked in `.venv`. `.env.example` checked via numstat (+2) and `tests/test_env_example.py` only.

**Verdict: no 🔴 blockers.** One recipient enforced at construction and at send, explicit envelope; TLS via `create_default_context()` min TLSv1.2, mandatory STARTTLS, Gmail and Mailpit separate classes; `SecretStr` until `login()`, no debuglevel/exc_info; `MailDeliveryError` raised outside `except` (no chained reply text, tested with sentinels); gmail refused in local/test; autouse network guard effective; Mailpit bound to 127.0.0.1. No send path is live until MAIL-003b/004.

### Findings

- 🟡 **app/core/config.py:84-88, app/delivery/transports.py:145-152: `mailpit` is a generic unauthenticated SMTP client; the gate checks only the transport name.** `MAIL_TRANSPORT=mailpit MAILPIT_HOST=<real MX or open relay> MAILPIT_PORT=25` in local/test/staging delivers real mail in plaintext (R5). Staging with mailpit needs no allowlist.
  **Fix:** in local/test require `mailpit_host` in `{localhost, 127.0.0.1, ::1, mailpit, host.docker.internal}`; in every non-production env refuse `mailpit_port` in (25, 465, 587); names-only messages; parametrized tests. Staging: MAIL-003b applies the allowlist to every non-console transport.
- 🟡 **app/delivery/transports.py:92-101 (and 129-135): an error on QUIT after a successful send is reported as a delivery failure.** `SMTP.__exit__` raises on a non-221 QUIT (or timeout/OSError); it is classified transient/permanent although the mail was delivered, so the MAIL-003b retry loop would send duplicates carrying live tokens.
  **Fix:** `delivered = True` right after `send_message`; raise only if `not delivered`; add a `FakeSMTP` `fail["quit"]` case (`SMTPResponseException(421, b"... <sentinel>")`) asserting `send` returns normally.
- 💭 transports.py:45: `msg["To"].addresses` assumes `policy.default`; refuse other policies and use `get_all()` for To/Cc/Bcc.
- 💭 transports.py:91-101: traceback frames hold `msg` and `to`; MAIL-003b/005 workers log kind/code only and any error tracker disables local-variable capture.
- 💭 tests/conftest.py: network guard misses `smtplib.SMTP_SSL`/`LMTP`; add `SMTP_SSL`, and an `httpx` guard when Zalo alerts land.
- 💭 docker-compose.yml:4: Mailpit tag unverified and not digest-pinned (local-only).

### Follow-ups (out of scope)
- Production SMTP host pin → spaceM debt #84.
- Python floor ≥3.12.5 (CVE-2024-6923) → MAIL-010.
- Staging Mailpit UI must stay on an internal network (P5 / deployment repo).
- MAIL-003b plan: allowlist for every transport; keep the "delivered then QUIT failed = sent" rule in the retry loop.
