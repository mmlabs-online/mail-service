## Attempt 1 — 2026-12-04
Verdict: REWORK

Scope reviewed: slice 1 only (plan.md "Split proposal"; slice 2 is MAIL-003b). Diff `origin/main...HEAD` at `268e556`.

### Checks (run by reviewer)
- `make check` — exit 0. `ruff check` "All checks passed!"; `ruff format --check` "45 files already formatted"; `mypy app` "Success: no issues found in 13 source files"; `pytest -q` "99 passed". Matches impl-log.md.
- `docker build .` — not runnable in the agent sandbox (ghcr.io blocked). Evidence from CI on PR #3, check-runs for `268e556`: `check` success, `docker` success, `tier` success.
- `grep -rnE "exc_info|logger\.exception|set_debuglevel" app/delivery --include=*.py` — no matches (exit 1).
- Mailpit tag check (Docker Hub tags API): `axllent/mailpit:v1.21.8` exists (pushed 2024-12-20), but the current stable is `v1.34.1` (pushed 2026-11-30; `v1.34` / `v1` / `latest` point there). See Issue 1.

### Acceptance criteria
- [x] AC1 (S1 part) error classification that drives retry — evidence: `tests/test_delivery_transports.py › test_classification` 13 rows (11 ported + 534 auth + 553 sender refused) all pass, asserting kind and smtp_code. The retry loop is in MAIL-003b.
- [x] AC2 (S2) — moved to MAIL-003b. `test_outbound_mail_fields` covers `priority` (passes).
- [x] AC3 (S1 part) no address, data or reply text — evidence: `test_classification` asserts `__cause__`/`__context__` are None and no sentinel address, token, `<html` or reply text in `str`/`repr`; `test_console_transport_logs_id_and_type_only` (caplog); `test_invalid_recipient_error_hides_value`; `test_outbound_mail_repr_hides_recipient_and_message`; the grep above returns nothing.
- [x] AC4 (S2) — moved to MAIL-003b.
- [x] AC5 (S2) — moved to MAIL-003b.
- [x] AC6 no test or CI run opens a real SMTP connection — evidence: autouse fixture `tests/conftest.py:66-80` stubs `smtplib.SMTP` and `socket.create_connection`; `test_no_real_smtp_guard_blocks_default_factory` asserts `real_network_calls == ["smtplib.SMTP"]`; `_smtp()` resolves `smtplib.SMTP` at call time (`app/delivery/transports.py:59-60`), so the guard applies.
- [x] AC7 `APP_ENV=local|test` + gmail refuses to start, naming the key only — evidence: `app/core/config.py:84-88`; `test_gmail_refused_in_local_and_test[local|test]`, `test_gmail_allowed_in_staging_with_allowlist`, `tests/test_startup.py › test_import_fails_local_gmail` all pass.
- [x] Whole slice: `make check` green (reviewer run); `docker build .` green in CI.
- [ ] Plan file list: `docker-compose.yml` pinned to the current stable Mailpit tag — FAILED, see Issue 1.

Scope: every changed file is in plan.md "Files to create / modify" (plus the ticket's own `work/` files). `test_docs_enabled_override` changed in `tests/test_config.py` (a planned file); the reason is recorded in impl-log.md. No High path outside the plan. `.env.example`: 2 insertions and 0 deletions per `git diff --stat`, so the blind append did not join lines (the impl-log follow-up about the trailing newline is resolved). Values were not read.

### Issues
#### Issue 1 — 🔴 blocker — plan compliance (High path `docker-compose.yml`)
- **Where**: `docker-compose.yml:4`
- **Expected**: plan.md line 119 says to pin `axllent/mailpit:v<current stable>`. The plan's Assumptions say the implementer pins the current stable `v1.x` tag. The current stable is `v1.34.1` (Docker Hub, pushed 2026-11-30).
- **Actual**: `image: axllent/mailpit:v1.21.8`. The tag exists, but it is from 2024-12-20, about 2 years and 13 minor versions behind. impl-log.md says it was "chosen from memory" and was not verified. An old image misses two years of upstream fixes (Mailpit's web UI renders untrusted HTML mail).
- **Fix instruction**: change line 4 to `image: axllent/mailpit:v1.34.1`. Keep the explicit version tag (not `latest`/`v1`) and the 127.0.0.1 port bindings. In impl-log.md, replace the "Mailpit pin" note with "v1.34.1, verified via Docker Hub tags API 2026-12-04". Digest pinning stays with MAIL-010. No other change is needed.

### Rules (CLAUDE.md)
No violations found.
- R1: errors carry kind and code only and are raised outside `except` (`app/delivery/transports.py:90-101`, `:126-136`). The recipient error text is fixed (`app/delivery/mail.py:13-29`). The console log is id and type only (`transports.py:142`).
- R2: one addr-spec is enforced at construction (`mail.py:43-46`). At send, `To` is checked or set, Cc/Bcc are refused, and the envelope is explicit `to_addrs=[to]` (`transports.py:38-50`, `:97`, `:131`).
- R4: headers are set via `EmailMessage` only.
- R5: the gate, the conftest guard, and Mailpit bound to 127.0.0.1.
- R6: `MAILPIT_HOST`/`MAILPIT_PORT` are in `.env.example` (`tests/test_env_example.py` passes).
- R8: no other repo touched.

### Blockers from review agents
None at the time of writing. The orchestrator adds 🔴 findings from `security-review.md` (appsec-engineer is triggered by `app/**` and `.env.example`).

### Nits (do not block)
- `app/delivery/mail.py:10` — `(` and `)` are not in `_FORBIDDEN`, so `a@x.com(comment)` is accepted and normalised to `a@x.com`. Dotless domains (`a@x`) and domain literals (`a@[1.2.3.4]`) are also accepted. This is harmless because the normalised addr-spec is what gets sent, but stricter validation at the HTTP boundary (MAIL-004, `EmailStr`) would reject them.
- `app/delivery/transports.py:46` — `casefold()` on the whole addr-spec treats the local part as case-insensitive (RFC 5321 says it is case-sensitive). This is fine for Gmail and fail-safe (refuses on mismatch only).

### Follow-ups (out of scope)
- `app/delivery/errors.py:33-35` (ported as-is): for `SMTPRecipientsRefused`, `_classify_code` gets no reply bytes, so a Gmail `550 5.4.5` quota reply at RCPT time would be classified `permanent`, not `quota`. Check against real Gmail behaviour when MAIL-005 adds the quota pause.
- Production `SMTP_HOST`/`SMTP_PORT` pin: already a separate debt issue (Ming Q10).

### Ming verification after merge
- Mailpit round trip with the snippet in impl-log.md ("Manual Mailpit check"): From, To, Vietnamese subject diacritics, both text and HTML parts. `docker compose ps` shows 127.0.0.1 bindings only.
