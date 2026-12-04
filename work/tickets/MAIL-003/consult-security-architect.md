# Consult: security-architect — MAIL-003 (2026-12-04, read-only)

## Findings
1. **Recipient header can carry several addresses (High).** The reference sets `msg["To"] = email.to` and calls `send_message(msg)`. A value like `"a@x, b@y"` passes the CR/LF check (R4), sends to both addresses, and bypasses the allowlist and R2.
2. **The gmail gate is still open.** `config.py` `_staging_allowlist_gate` only checks staging. `local`/`test` with `MAIL_TRANSPORT=gmail` still starts (MAIL-001 🟡 #1).
3. **The reference TLS setup is sound.** It uses `create_default_context()`, mandatory `starttls`, then EHLO again. `SMTPNotSupportedError` maps to `permanent`, so there is no plaintext fallback. It does not set a minimum TLS version. `SMTP_HOST`/`SMTP_PORT` can be set freely, so a wrong host gets the App Password, sent over TLS.
4. **Reply text is mostly contained.** Errors are mapped outside the `except` block, so the exception chain carries no reply text. But `str()` of any smtplib exception contains the reply. One `logger.exception` / `exc_info=True` in the worker would break R1. `smtp.set_debuglevel(>0)` would print the base64 AUTH line, which contains the password.
5. **Lifetime of rendered bodies.** Bodies stay in memory through the queue, retries (~10 s) and, during a pause, up to 1 h (MAIL-005). Python cannot wipe strings. Removing every reference is the only control.
6. **Shutdown and in-flight sends.** `asyncio.to_thread` sends cannot be cancelled. An in-flight send can run past the 5 s drain, by up to 15 s per SMTP step.

## Recommendations
- **R2/R4:** Parse the recipient into exactly one addr-spec at the boundary (`email-validator`) and again in the transport (`len(msg["To"].addresses) == 1`). Call `send_message(msg, from_addr=MAIL_FROM, to_addrs=[addr])` with explicit arguments. Test with commas, `<…>` display names, CR/LF and a Bcc-like subject.
- **Allowlist (AC5):** Match exactly on `addr.casefold()` after `strip()`. Do not strip `+tag` subaddresses and do not use domain wildcards. Normalise entries when config loads and reject entries that do not parse. Enforce the allowlist in a transport decorator at send time in the worker, not only at enqueue. A `suppressed` message never reaches `send`.
- **Gate (AC7):** Add `gmail and app_env in ("local","test") → ValueError` (key names only). In production, refuse `SMTP_HOST != smtp.gmail.com` or `SMTP_PORT != 587`. Refuse `mailpit` in production.
- **TLS:** `ctx = ssl.create_default_context(); ctx.minimum_version = ssl.TLSVersion.TLSv1_2`. Keep `check_hostname` and `CERT_REQUIRED` at their defaults and never make them configurable.
- **Credential:** Keep `SecretStr` through to `login()`. Call `get_secret_value()` only there. Never set a debug level. Add a test that `repr()` of the transport and settings does not contain the sentinel password.
- **R1 (AC3):** Log through one helper `_log(event, id, type, app, attempt, smtp_code)` and never use `exc_info`. Test with a fake SMTP that raises with a reply containing a sentinel address or token. Assert the sentinel is absent from `caplog.text` and from `str()`/`repr()` of the raised `MailDeliveryError`.
- **Memory (§7.2):** The message object goes only into the queue item. Status records hold only id, type, app, timestamps, attempts and kind. Drop the item on `sent`, `failed`, `suppressed` and `dropped`. Use `repr=False` on to/subject/text/html.
- **No real SMTP (AC6):** Add an autouse conftest fixture that replaces `smtplib.SMTP` and `socket.create_connection` with versions that raise. Inject a fake SMTP class into `GmailSmtpTransport`. CI has no SMTP secrets and `APP_ENV=test` refuses gmail anyway.
- **Mailpit:** In compose, bind `127.0.0.1:1025` and `127.0.0.1:8025`, because the UI shows tokens. No credentials.
- **Python:** Require ≥ 3.12.5 (CVE-2024-6923, a newline header injection in `email`).

## Risks
- In-flight thread sends make shutdown take longer than ~5 s (AC4). Measure this, or accept it and document it.
- Queued tokens are lost or exposed only if the process is dumped. Disable core dumps in the container.

## Open questions (defaults)
1. Should production pin the SMTP host and port? **Default: yes.**
2. Should allowlist entries match subaddresses or domains? **Default: no, exact match only.**
3. Is mailpit allowed in staging, given that its UI shows tokens? **Default: yes, but only on an internal network, never public.**
