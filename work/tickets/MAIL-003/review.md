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

## Attempt 2 — 2026-12-04
Verdict: PASS

Scope reviewed: Attempt 2 rework (`268e556..f63f12f`) plus a regression pass over the full slice-1 diff `origin/main...HEAD` at `f63f12f`.

### Checks (run by reviewer)
- `make check` — exit 0. `ruff check` "All checks passed!"; `ruff format --check` "45 files already formatted"; `mypy` "Success: no issues found in 13 source files"; `pytest` "125 passed" (99 → 125). Matches impl-log.md Attempt 2.
- `docker build .` — not runnable in the agent sandbox. CI check-runs on PR #3 for `f63f12f`: `check` success, `docker` success, `tier` success.
- Mutation 1 (throwaway `git archive HEAD` copy, not the worktree): `app/delivery/transports.py:85` `if error is None and not delivered:` → `if error is None:`. Result: `test_quit_error_after_delivery_is_not_a_failure[_gmail]` and `[_mailpit]` FAIL (`MailDeliveryError: mail delivery failed: transient`). The guard is covered.
- Mutation 2 (same copy): `:85` → `if not delivered:` (a QUIT error overwrites the original). Result: `test_quit_error_after_failed_send_keeps_original_error[_gmail]` and `[_mailpit]` FAIL. The "original error kept" path is covered.
- `grep -rnE "exc_info|logger\.exception|set_debuglevel" app/delivery` — no matches.

### Acceptance criteria
- [x] Attempt 1 Issue 1 (Mailpit tag) — evidence: `docker-compose.yml:4` `axllent/mailpit:v1.34.1`; `:6-7` both ports bound to `127.0.0.1`. The impl-log "Mailpit pin" note is updated (impl-log.md:33-34).
- [x] appsec 🟡 QUIT after delivery — evidence: shared `_deliver` (`app/delivery/transports.py:63-88`) is used by both `GmailSmtpTransport` and `MailpitTransport`. `delivered = True` is set right after `send` (`:80`). An outer exception is classified only if `error is None and not delivered` (`:85`). `raise error` is outside any handler (`:88`), so there is no chained reply text. Tests: `test_quit_error_after_delivery_is_not_a_failure[_gmail|_mailpit]` (QUIT 421 carrying the token sentinel returns normally) and `test_quit_error_after_failed_send_keeps_original_error[_gmail|_mailpit]` (550 permanent is kept; no sentinel in `str`/`repr`). Both pass, and both mutations above kill them.
- [x] appsec 🟡 Mailpit host/port gate — evidence: `app/core/config.py:95-104` `_mailpit_gate`. In local/test, the host must be in `MAILPIT_LOCAL_HOSTS` (`:9-11`). In every non-production env, ports 25/465/587 are refused (`:12`). Messages name the key only. Tests: `tests/test_config.py:218` (10 allowed cases), `:226` (refused; sentinel host not in the error), `:240` (local/test/staging × 25/465/587), `:251` (gate ignored for other transports). All pass.
- [x] appsec 💭 `SMTP_SSL` guard — evidence: `tests/conftest.py:79` in the autouse network guard.
- [x] Prior ACs (AC1, AC3, AC6, AC7, `test_outbound_mail_fields`) — still pass in the 125-test run; no regression.

Scope: Attempt 2 changes only `app/core/config.py`, `app/delivery/transports.py`, `docker-compose.yml`, `tests/{conftest,test_config,test_delivery_transports}.py` and the ticket's `work/` files. All of these are planned files, or the rework items named by Attempt 1 / security-review.md. No new feature and no new High path. The `ticket.md` Attempts 0→1 change is bookkeeping.

### Issues
None.

### Rules (CLAUDE.md)
No violations found. R1: the classified error is raised outside `except`, and the QUIT reply text is not leaked (tested with a sentinel). R5: the Mailpit gate plus the 127.0.0.1 bindings, and the network guard now also covers `SMTP_SSL`.

### Blockers from review agents
None. The security-review.md Attempt 1 had no 🔴; both 🟡 are fixed above.

### Nits (do not block)
- `app/core/config.py:100` — the host check is an exact, case-sensitive match (`LOCALHOST` or `localhost.` is refused). This fails safe; no change needed.
- `app/delivery/transports.py:84-86` — once `delivered` is True, any exception from `__exit__` is swallowed silently. That is correct for the retry semantics. MAIL-003b may want a kind/code-only debug log for it.

### Follow-ups (out of scope)
- MAIL-003b: the staging `MAILPIT_HOST` is not restricted here. Apply `MAIL_RECIPIENT_ALLOWLIST` to every non-console transport, and keep "delivered, then QUIT failed = sent" in the retry loop (impl-log.md Attempt 2, "MAIL-003b plan input").
- Security 💭 not addressed (recorded in impl-log): `msg["To"].addresses` assumes `policy.default`; traceback frames hold `msg`/`to` (MAIL-003b/005 worker logging).
- Carried from Attempt 1: RCPT-time `550 5.4.5` is classified `permanent` (MAIL-005); production SMTP host pin (debt #84).

### Ming verification after merge
- Mailpit round trip with the snippet in impl-log.md ("Manual Mailpit check"): From, To, Vietnamese subject diacritics, text and HTML parts. `docker compose ps` shows 127.0.0.1 bindings only, image `v1.34.1`.
