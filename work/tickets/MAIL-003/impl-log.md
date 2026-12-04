## Attempt 1 — 2026-12-04

Slice 1 only (transports, classification, gate, Mailpit compose, no-real-SMTP guard). Dispatcher etc. is MAIL-003b.

### Files touched
| File | Required because |
|---|---|
| `app/delivery/__init__.py` | new package |
| `app/delivery/mail.py` | `OutboundMail`, `parse_single_recipient` (R2) |
| `app/delivery/errors.py` | classification ported from org-admin-api (class renamed `MailDeliveryError`) |
| `app/delivery/transports.py` | `Transport`, Gmail/Mailpit/Console, `build_transport` |
| `app/core/config.py` | `mailpit_host`/`mailpit_port`, `_local_test_gmail_gate` (AC7) |
| `.env.example` | blind append of `MAILPIT_HOST=` and `MAILPIT_PORT=` (names only) |
| `docker-compose.yml` | Mailpit, `axllent/mailpit:v1.21.8`, ports bound to 127.0.0.1 |
| `tests/conftest.py` | `CONFIG_KEYS` + autouse `real_network_calls` guard (AC6) |
| `tests/test_config.py` | rewrite `test_transport_configured` under staging; gate and Mailpit tests |
| `tests/test_startup.py` | `test_import_fails_local_gmail` |
| `tests/test_delivery_mail.py`, `tests/test_delivery_transports.py` | new tests per plan |

### Tests added / changed
- test_delivery_mail: accepts, rejects (11 rows), error hides value, outbound fields, repr hides.
- test_delivery_transports: gmail TLS/login, headers set once, To mismatch, Cc/Bcc, STARTTLS missing, cert error, classification (13 rows), password repr, Mailpit plain and error, console log, build_transport, no-real-SMTP guard.
- test_config: gate (local/test), staging allowed, Mailpit defaults, rewritten transport_configured; `test_docs_enabled_override` now also sets `MAIL_TRANSPORT=console` (it left gmail set under `APP_ENV=test`).
- test_startup: `test_import_fails_local_gmail`.

### Checks (actual output summary)
- lint: ruff check "All checks passed!"; `ruff format --check` "45 files already formatted"
- typecheck: mypy --strict "Success: no issues found in 13 source files"
- test: "99 passed"
- `grep -rnE "exc_info|logger\.exception|set_debuglevel" app/delivery --include=*.py` returns nothing
- build: `docker build .` not run (Docker/ghcr.io not available to agents; CI job covers it)

### Mailpit pin
`v1.21.8` chosen from memory. I could not verify "current stable" (no network access to the release list). Ming or CI should confirm or bump it.

### Manual Mailpit check (Ming, after merge)
`docker compose up -d mailpit`, then:
```
APP_ENV=local MAIL_TRANSPORT=mailpit uv run python - <<'PY'
import asyncio
from email.message import EmailMessage
from app.core.config import Settings
from app.delivery.mail import OutboundMail
from app.delivery.transports import build_transport

m = EmailMessage()
m["Subject"] = "Chào Ngọc"
m.set_content("Xin chào Ngọc (text)")
m.add_alternative("<p>Xin chào <b>Ngọc</b> (html)</p>", subtype="html")
mail = OutboundMail(id="msg_demo", type="DEMO", app="demo", priority="normal", to="ngoc@example.com", message=m)
asyncio.run(build_transport(Settings()).send(mail))
PY
```
Open http://127.0.0.1:8025: check From, To, subject diacritics, both parts. `docker compose ps` should show 127.0.0.1 bindings.

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- Confirm the Mailpit tag is the current stable v1.x.
- `.env.example` was appended blind; if it lacked a trailing newline the first new line may be joined to the previous one. `tests/test_env_example.py` passes, so the names parse.

### Scope self-check
- Could the diff be smaller? No; code is the plan's file list, tests are the plan's table.
- Diff size: see `git show --stat HEAD`.
