Status: READY

# Plan — MAIL-003: In-memory priority queue and worker, Gmail SMTP transport, console and Mailpit transports

> **This plan covers slice 1 only** (transports, error classification, config gate, local Mailpit, the
> no-real-SMTP guard). The whole ticket is about 1,100–1,200 changed lines, which is more than one
> implement/review cycle. Slice 2 (queue/worker, allowlist, status store, lifespan) is outlined under
> `## Split proposal`, with its design decisions already settled, so Ming can approve both in this round.

## Scope summary
Ticket `## Scope` items covered by this slice (quoted):
- "`Transport` protocol; `GmailSmtpTransport` (587 STARTTLS, cert/hostname checked, 15 s timeout, error kinds `transient|permanent|quota|auth`, no SMTP reply text)"
- "`ConsoleTransport` (logs id and type only), `MailpitTransport` (+ `docker-compose.yml` with Mailpit for local)"
- "Config gate: `MAIL_TRANSPORT=gmail` refused when `APP_ENV` is `local` or `test` (MAIL-001 security-review 🟡 #1; CLAUDE.md R5)"
- Technical note: "Port, do not rewrite: keep org-admin-api's classification and its tests as a starting point"

Scope sources:
- spec §4: "GmailSmtpTransport (587 STARTTLS, App Password) · ConsoleTransport (local) · MailpitTransport (local/staging)"
- spec §8: "local | `console` (prints type and id) or `mailpit` (docker compose, UI on :8025) | no credentials needed"; "production | `gmail` | refuses to start without every key below"
- spec §7.4: "Never address, data, link or SMTP reply text."
- spec §11: "The `Transport` interface makes the switch a config change."
- M3 (Gmail over SMTP, the org-admin-api account), M6 (all of `app/**` is High).
- CLAUDE.md R1 (no leaks), R2 ("one recipient per request"), R4 (headers built with `EmailMessage`), R5 ("Tests and CI use a fake transport; local uses console/Mailpit"), R6 (env only, names in `.env.example`).
- MAIL-001 `security-review.md` 🟡 #1: "in `_staging_allowlist_gate`, add `if self.mail_transport == "gmail" and self.app_env in ("local", "test"): raise ValueError(...)`. Add a parametrized test for local and test."
- `work/decisions.md`: no entries yet.

## Acceptance criteria → verification
Criteria fully owned by this slice are marked **(S1)**. Criteria marked **(S1 part)** are covered here at the
transport level and finished in slice 2. Criteria marked **(S2)** move to MAIL-003b.

| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | (S1 part) A transient error is retried up to 3 times; a permanent error is not retried | Slice 1 provides the classification that drives retry: `tests/test_delivery_transports.py › test_classification` (ported table, 11 rows + 2 new rows) shows each SMTP error mapped to the right kind. The retry loop itself is S2. |
| 2 | (S2) High-priority messages are sent before normal ones queued earlier | MAIL-003b. Slice 1 only adds `OutboundMail.priority` (`test_outbound_mail_fields`). |
| 3 | (S1 part) Logs contain only event, id, type, app, attempt, SMTP code: a test asserts no address, data or reply text appears | `test_classification` asserts that `str()`/`repr()` of `MailDeliveryError` contain no sentinel address, reply text or HTML, and that `__cause__`/`__context__` are `None`. `test_console_transport_logs_id_and_type_only` checks `caplog`. `test_invalid_recipient_error_hides_value` checks the validation error. `grep -rnE "exc_info|logger\.exception|set_debuglevel" app/delivery` returns nothing. Dispatcher logs are S2. |
| 4 | (S2) Shutdown with a non-empty queue returns within ~5 s and logs the dropped count | MAIL-003b. |
| 5 | (S2) In staging mode a recipient outside the allowlist ends `suppressed` and the transport is never called | MAIL-003b. |
| 6 | (S1) No test or CI run opens a real SMTP connection | The autouse fixture `tests/conftest.py › _no_real_network` replaces `smtplib.SMTP` and `socket.create_connection` with stubs that record the call and raise. `test_no_real_smtp_guard_blocks_default_factory` shows that a `GmailSmtpTransport` built without an injected factory hits the guard, not the network. CI has no SMTP secrets and `APP_ENV=test`, which refuses gmail (AC7). |
| 7 | (S1) `APP_ENV=local` or `test` with `MAIL_TRANSPORT=gmail` refuses to start, naming the key only | `tests/test_config.py › test_gmail_refused_in_local_and_test[local/test]` asserts that `MAIL_TRANSPORT` is in the error and that a sentinel set as `SMTP_PASSWORD`/`SMTP_USERNAME`/`MAIL_FROM` is not. `tests/test_startup.py › test_import_fails_local_gmail` asserts that `import app.main` exits non-zero and that stderr names `MAIL_TRANSPORT` without the sentinel. |
| — | Whole slice | `make check` is green. `docker build .` is green (the CI `docker` job, if ghcr.io is blocked locally). |

## Ming verification after merge
- **Mailpit round trip (ticket "Manual: send through Mailpit, check headers and both parts").** A real rendered
  message needs MAIL-002, so this is the transport-only part. Run `docker compose up -d mailpit`, then
  `APP_ENV=local MAIL_TRANSPORT=mailpit uv run python -c "<snippet in impl-log>"`. The implementer writes a ≤ 15-line
  snippet into `impl-log.md` that builds a two-part UTF-8 `EmailMessage` (Vietnamese subject, e.g. "Chào Ngọc")
  and sends it with `build_transport(Settings())`. Open http://127.0.0.1:8025 and check From, To, the subject
  diacritics, and that both the text and HTML parts are present.
  Also check that ports 1025 and 8025 are bound to 127.0.0.1 only (`docker compose ps`).
- The full end-to-end check through the queue happens after MAIL-003b and MAIL-004.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/delivery/__init__.py` | create; one-line docstring | New package that owns delivery. MAIL-002 owns `app/registry`/`app/render`; MAIL-004 is the glue. | **High** |
| `app/delivery/mail.py` | create: `Priority = Literal["high","normal"]`; frozen `OutboundMail(id, type, app, priority, to: repr=False, message: EmailMessage repr=False)`; `parse_single_recipient(value) -> str` | The unit the transports send. Enforces one recipient (R2) at construction. | **High** |
| `app/delivery/errors.py` | create: `DeliveryErrorKind`, `MailDeliveryError(kind, smtp_code)`, `_classify_code`, `classify_smtp_error`, ported **unchanged** from org-admin-api `sender.py:25,43-79` (renamed `EmailDeliveryError` → `MailDeliveryError`) | Classification table (ticket technical note: port, do not rewrite) | **High** |
| `app/delivery/transports.py` | create: `Transport` Protocol, `GmailSmtpTransport`, `MailpitTransport`, `ConsoleTransport`, `build_transport(settings)`, private `_prepare_headers`, `_tls_context` | Ticket scope items 1–2 | **High** |
| `app/core/config.py` | modify: add `mailpit_host: str = "localhost"`, `mailpit_port: int = Field(default=1025, ge=1, le=65535)`; add validator `_local_test_gmail_gate` after `_staging_allowlist_gate` (lines 70-80) | AC7. The Mailpit transport needs an address (Q2). | **High** |
| `.env.example` | append the two names `MAILPIT_HOST=` and `MAILPIT_PORT=` (names only, no values). Append blind (`printf 'MAILPIT_HOST=\nMAILPIT_PORT=\n' >> .env.example`); agents do not open `.env*` files. `tests/test_env_example.py` verifies the result. | R6. `test_env_example_covers_every_setting` fails otherwise. | no (review trigger) |
| `docker-compose.yml` | create: one service `mailpit`, image `axllent/mailpit:v<current stable>` pinned to an explicit version tag (never `latest`), ports `127.0.0.1:1025:1025` and `127.0.0.1:8025:8025`, no credentials, no app service | Ticket scope item 2. Spec §8 local. | **High** |
| `tests/conftest.py` | modify: add `"MAILPIT_HOST"`, `"MAILPIT_PORT"` to `CONFIG_KEYS` (lines 10-25); add autouse fixture `_no_real_network` | AC6. Clean env for the new keys. | no |
| `tests/test_config.py` | modify: rewrite `test_transport_configured` (lines 160-178) so the gmail rows run under `APP_ENV=staging` with `MAIL_RECIPIENT_ALLOWLIST='["a@example.com"]'`; add the gate tests and Mailpit default tests | The new gate breaks the old rows (software-architect finding 5). AC7. | no |
| `tests/test_startup.py` | modify: add `test_import_fails_local_gmail` | AC7, "refuses to start" end to end | no |
| `tests/test_delivery_mail.py` | create | Pure logic: recipient parsing, `OutboundMail` repr | no |
| `tests/test_delivery_transports.py` | create: ported `FakeSMTP` + tests from org-admin-api `tests/test_email_sender.py` (lines 31-200, minus the logo/builder tests) plus the new cases | Ported tests (technical note), AC1 part, AC3 part, AC6 | no |

No file outside this list. `Makefile`, `Dockerfile`, `pyproject.toml`, `uv.lock` and `app/main.py` are **not** touched in this slice; no new dependency is added.

## Data model / migration
None (M11: no database).

## API contract
None. No endpoint changes. `/health/ready` keeps using `Settings.transport_configured` unchanged.

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_delivery_mail.py › test_parse_single_recipient_accepts_plain_address` | `a@example.com`, `A.B+tag@sub.example.com` → returned as-is (`addr_spec`) |
| `tests/test_delivery_mail.py › test_parse_single_recipient_rejects[...]` | parametrized edge cases: `"a@x.com, b@y.com"`, `"a@x.com; b@y.com"`, `"An <a@x.com>"`, `"a@x.com\r\nBcc: c@z.com"`, `"a@x.com\n"`, `""`, `"   "`, `"no-at-sign"`, `"@x.com"`, `"a@"`, `"a b@x.com"` → `ValueError` |
| `tests/test_delivery_mail.py › test_invalid_recipient_error_hides_value` | The `ValueError` text is the fixed `"invalid recipient"` and contains no sentinel; `__cause__`/`__context__` are `None` (stdlib `Address` errors quote the input) |
| `tests/test_delivery_mail.py › test_outbound_mail_fields` | `priority` accepts only `high`/`normal`; frozen; construction with a bad `to` raises |
| `tests/test_delivery_mail.py › test_outbound_mail_repr_hides_recipient_and_message` | `repr()`/`str()` contain id/type/app but no address, subject or body sentinel |
| `tests/test_delivery_transports.py › test_gmail_starttls_tls12_and_login` | Port of `test_gmail_sender_starttls_with_default_context_and_login`: calls `["ehlo","starttls","ehlo","login","send_message","quit"]`, args `("smtp.gmail.com", 587, 15.0)`, `check_hostname is True`, `CERT_REQUIRED`, `minimum_version >= TLSVersion.TLSv1_2`, login args, `from_addr == MAIL_FROM`, `to_addrs == [to]` |
| `tests/test_delivery_transports.py › test_gmail_sets_from_and_to_only_when_absent` | No From/To → `From: mmlabs <from>`, `To: <to>`. Existing From kept. Subject and both MIME parts unchanged. Calling `send` twice (retry) does not duplicate headers. |
| `tests/test_delivery_transports.py › test_message_to_header_must_match_recipient` | `To` header with two addresses, or one address that differs from `mail.to` → `MailDeliveryError("permanent")` and **no** SMTP connection (`FakeSMTP.instances == []`) |
| `tests/test_delivery_transports.py › test_cc_or_bcc_header_refused` | `Cc` or `Bcc` present → permanent, no connection |
| `tests/test_delivery_transports.py › test_starttls_not_offered_is_permanent` | Port: no login, no send |
| `tests/test_delivery_transports.py › test_cert_error_is_permanent` | Port |
| `tests/test_delivery_transports.py › test_classification[...]` | Port of the 11-row table, plus 2 new rows: `smtplib.SMTPAuthenticationError(534, …)` raised at `login` → `auth`, and `SMTPSenderRefused(553, …)` → `permanent`. Asserts `kind`, `smtp_code`, no `__cause__`/`__context__`, and no sentinel address/token/`<html` in `str`/`repr`. |
| `tests/test_delivery_transports.py › test_password_never_in_repr` | `repr(transport)` and `repr(build_transport(settings))` do not contain the sentinel password; `FakeSMTP` receives it only in `login` |
| `tests/test_delivery_transports.py › test_mailpit_plain_smtp_no_login` | calls `["ehlo","send_message","quit"]` (no `starttls`, no `login`), host/port from `MAILPIT_HOST`/`MAILPIT_PORT`, explicit `to_addrs` |
| `tests/test_delivery_transports.py › test_mailpit_errors_classified` | A connect `ConnectionRefusedError` → `transient` (Mailpit not running) |
| `tests/test_delivery_transports.py › test_console_transport_logs_id_and_type_only` | `caplog` holds `mail_console id=msg_x type=TEST_TYPE`. No address, subject, body or app secret. No SMTP connection. |
| `tests/test_delivery_transports.py › test_build_transport[...]` | console → `ConsoleTransport`; mailpit → `MailpitTransport`; gmail (staging, configured) → `GmailSmtpTransport`; gmail not configured → `ValueError` naming the keys, no values |
| `tests/test_delivery_transports.py › test_no_real_smtp_guard_blocks_default_factory` | Without an injected factory, `GmailSmtpTransport.send` reaches the conftest guard (guard call list has 1 entry) and raises `MailDeliveryError`; no socket opened |
| `tests/test_config.py › test_gmail_refused_in_local_and_test[local/test]` | AC7: error names `MAIL_TRANSPORT`; sentinel values for `SMTP_USERNAME`/`SMTP_PASSWORD`/`MAIL_FROM` absent |
| `tests/test_config.py › test_gmail_allowed_in_staging_with_allowlist` | The gate does not over-block |
| `tests/test_config.py › test_mailpit_defaults` | `mailpit_host == "localhost"`, `mailpit_port == 1025`; port out of range → error without value |
| `tests/test_config.py › test_transport_configured` (rewritten) | Same 7 rows; gmail rows under staging + allowlist |
| `tests/test_startup.py › test_import_fails_local_gmail` | AC7 end to end: `APP_ENV=local MAIL_TRANSPORT=gmail SMTP_PASSWORD=<sentinel>` → non-zero exit, stderr names `MAIL_TRANSPORT`, no sentinel |

Test fixtures build a tiny two-part `EmailMessage` (`set_content` plus `add_alternative(html)`) with a sentinel
address and a sentinel token in the body. No MAIL-002 import.

## Approach
1. **`app/delivery/mail.py`** (pure).
   - `parse_single_recipient(value: str) -> str`: reject any of `\r \n , ; < >`, whitespace, or an empty value. Then
     `email.headerregistry.Address(addr_spec=value)` inside `try`, mapped **outside** the `except` to
     `ValueError("invalid recipient")`. The stdlib message quotes the input, so it must not be chained (R1).
     Require a non-empty `username` and `domain`, and return `addr.addr_spec`.
   - `@dataclass(frozen=True) class OutboundMail`: `id: str`, `type: str`, `app: str`,
     `priority: Priority`, `to: str = field(repr=False)`, `message: EmailMessage = field(repr=False)`.
     `__post_init__` checks the priority and runs `parse_single_recipient(self.to)`. Docstring, as in the
     reference: never pass it through `dataclasses.asdict` or logs, because `repr=False` does not hide fields there.
2. **`app/delivery/errors.py`**: copy `DeliveryErrorKind`, the exception and both classify functions from
   org-admin-api `sender.py:25,43-79` verbatim, renaming the class to `MailDeliveryError` with the message
   `"mail delivery failed: {kind}"`. Keep the "map outside `except`" pattern.
3. **`app/delivery/transports.py`**:
   - `class Transport(Protocol): async def send(self, mail: OutboundMail) -> None` ("deliver or raise
     `MailDeliveryError`").
   - `_prepare_headers(mail, from_header) -> None`: if `Cc` or `Bcc` is present, raise `MailDeliveryError("permanent")`.
     If `To` is absent, set it to `mail.to`. If `To` is present, it must hold exactly one address whose
     `addr_spec.casefold() == mail.to.casefold()`, else permanent. If `From` is absent, set
     `formataddr(("mmlabs", from_address))` (`SENDER_NAME` ported). These are the only mutations, and they
     are idempotent across retries. Nothing is added to the body or parts (MAIL-002 owns the content and logo).
   - `_tls_context()`: `ssl.create_default_context()` plus `minimum_version = ssl.TLSVersion.TLSv1_2`. Nothing
     here is configurable.
   - `GmailSmtpTransport(*, host, port, username, password: SecretStr, from_address, timeout=15.0,
     smtp_factory: Callable[..., smtplib.SMTP] | None = None)`. Resolve `smtplib.SMTP` **at call time** when the
     factory is `None`, so the conftest guard applies. `send`: `_prepare_headers`, then
     `await asyncio.to_thread(self._send_sync, mail.message, mail.to)`. `_send_sync` is a port of `sender.py:115-127`
     with `starttls(context=_tls_context())`, `login(username, password.get_secret_value())` (the only call to
     `get_secret_value`), and `send_message(msg, from_addr=self._from, to_addrs=[to])`. Never call
     `set_debuglevel`; never log here.
   - `MailpitTransport(*, host, port, from_address, timeout=15.0, smtp_factory=None)`: its own `_send_sync`
     with `ehlo` and `send_message(msg, from_addr=…, to_addrs=[to])`, no TLS, no login, and the same error mapping. It is a
     separate class so Gmail can never lose TLS through a flag.
   - `ConsoleTransport`: `logger.info("mail_console id=%s type=%s", mail.id, mail.type)`; no SMTP.
   - `build_transport(settings) -> Transport`:
     - console → `ConsoleTransport()`.
     - mailpit → `MailpitTransport(host=settings.mailpit_host, port=settings.mailpit_port,
       from_address=settings.mail_from or "mail-service@localhost")`.
     - gmail → if `not settings.transport_configured`, raise `ValueError("SMTP_USERNAME, SMTP_PASSWORD and MAIL_FROM must be set for MAIL_TRANSPORT=gmail")`
       (names only); otherwise build `GmailSmtpTransport` from `smtp_host`/`smtp_port`/`smtp_username`/`smtp_password`/`mail_from`.
     - Slice 2 calls this from the lifespan.
4. **`app/core/config.py`**: add the two Mailpit fields. Add `_local_test_gmail_gate`:
   `if self.mail_transport == "gmail" and self.app_env in ("local", "test"): raise ValueError("MAIL_TRANSPORT=gmail is only allowed in staging or production")`.
   `hide_input_in_errors=True` already keeps values out.
5. **`docker-compose.yml`**, **`.env.example`** (blind append), then the tests. Port `FakeSMTP` with
   `send_message(self, msg, from_addr=None, to_addrs=None)` recording both, and inject it through `smtp_factory`.
6. **`tests/conftest.py`**: `_no_real_network` (autouse) monkeypatches `smtplib.SMTP` and
   `socket.create_connection` with a stub that appends to a list (exposed as fixture `real_network_calls`) and
   raises `RuntimeError("real network in tests")`. It does not break the httpx `ASGITransport` (no sockets) or the
   subprocess startup tests.
7. Run `make check`.

CLAUDE.md rules:
- **R1**: one fixed log format in the console transport. Errors carry kind and code only and are never chained. The recipient error text is fixed. The grep check is in AC3.
- **R2**: one recipient is enforced in `OutboundMail` and again at send, with an explicit envelope `to_addrs=[to]`, so a `To` header can never add recipients (security-architect finding 1).
- **R4**: headers set only through `EmailMessage`.
- **R5**: the gate; the conftest guard; Mailpit ports bound to localhost.
- **R6**: new keys are listed in `.env.example`.
- **R8**: no change to org-admin-api (read-only reference).

## Specialist input used
software-architect:
- **Adopted:**
  - Rec 1 (`app/delivery/`, `OutboundMail` with `repr=False`; transport adds no content, only `From`). Extended: `To` is also set when absent and checked when present.
  - Rec 4 (port the classification and its table unchanged; "raise outside `except`").
  - Rec 5 (Protocol; Gmail port; Console id/type; Mailpit plain SMTP; production refusal of mailpit already exists in `_production_gate`).
  - Rec 8 (gate plus rewriting `test_transport_configured` under staging).
  - Rec 9 (autouse guard; `FakeSMTP`).
  - Finding 6 / Q1 (new `MAILPIT_*` keys, defaults `localhost`/`1025`; Ming Q2).
- **Moved to slice 2** (design kept as written, see Split proposal): Recs 2, 3, 6, 7, 10; Q2–Q6.
- **Rejected:** none.

security-architect:
- **Adopted:**
  - R2/R4 parsing into one addr-spec at construction and again at send.
  - Explicit `send_message(..., to_addrs=[addr])`.
  - Tests with commas, display names and CR/LF.
  - Gate AC7.
  - TLS 1.2 minimum with default hostname/cert checks, not configurable.
  - `SecretStr` until `login()`; no debug level; repr test.
  - No `exc_info`; sentinel tests on errors.
  - Autouse network guard.
  - Compose bound to 127.0.0.1.
- **Changed:**
  - "`email-validator` at the boundary" → stdlib `email.headerregistry.Address` here, so slice 1 adds no new dependency (`pyproject.toml`/`uv.lock` are High and hotspots). MAIL-004 may still use `EmailStr` at the HTTP boundary.
  - Cc/Bcc headers are refused outright rather than only ignored.
- **Moved to slice 2:** allowlist matching and enforcement point; memory lifetime of bodies; in-flight send vs. 5 s drain.
- **Not adopted here (follow-ups, Ming Q3/Q4):**
  - Pin `SMTP_HOST`/`SMTP_PORT` in production: not in the ticket scope.
  - Python ≥ 3.12.5 floor (CVE-2024-6923): it protects header building, which MAIL-002 owns, and it touches `pyproject.toml`.
  - Disabling core dumps: a deployment-repo concern (R8).
  - Mailpit in staging only on an internal network: a deployment concern, recorded for P5.

## Assumptions
- **Hotspots:**
  - `app/core/config.py`, `tests/conftest.py` (`CONFIG_KEYS`) and `.env.example` are probably also edited by MAIL-002 (link-origin config). Whichever lands second rebases; the additions here are small and separate (two fields, one validator).
  - `docker-compose.yml` is new; MAIL-010 (digest pinning) may want to pin its image by digest later.
  - `app/main.py` is not touched in this slice. MAIL-002 can add routers without conflict; MAIL-003b adds the lifespan.
- The default From display name stays `mmlabs` (ported). If MAIL-002 sets `From` (e.g. per layout), the transport keeps it.
- With `MAIL_FROM` unset, Mailpit uses `mail-service@localhost` (local only; production requires `MAIL_FROM`).
- Non-ASCII recipient addresses are not specially handled. `smtplib` uses SMTPUTF8 when the server offers it; otherwise the send fails and is classified `permanent`.
- Mailpit image: the implementer pins the current stable `v1.x` tag and records it in `impl-log.md`.
- Docker may not be available to agents (MAIL-001 impl-log: ghcr.io blocked), so the Mailpit run is a Ming step and `docker build .` is verified by the CI job.
- `mypy --strict` runs on `app/` only (Makefile); tests follow the existing style.

## Blocking questions
None. Non-blocking questions for Ming (reversible; defaults apply if unanswered):
1. **Split.** Split MAIL-003 into MAIL-003 (this plan) and MAIL-003b (below), with MAIL-004 and MAIL-005 depending on MAIL-003b?
   Default: **yes**. The orchestrator creates MAIL-003b from the Split proposal, which carries the same plan-approval gate.
2. **Mailpit address keys.** Add new keys `MAILPIT_HOST`/`MAILPIT_PORT` (defaults `localhost`/`1025`), which are not in spec §8, or reuse `SMTP_HOST`/`SMTP_PORT`?
   Default: **new keys**. The orchestrator records them as D1 in `work/decisions.md`. Reusing the SMTP keys would point Mailpit at `smtp.gmail.com` by default.
3. **Production SMTP pin.** Should production refuse `SMTP_HOST != smtp.gmail.com` or `SMTP_PORT != 587`, so a wrong host never receives the App Password?
   Default: **yes, but as a separate small ticket or debt issue, not in MAIL-003** (outside the ticket scope).
4. **Python floor.** Raise `requires-python` to `>=3.12.5` (CVE-2024-6923, newline injection in `email` headers)?
   Default: **yes, in MAIL-002** (it builds the headers), or in MAIL-010 if MAIL-002 is already approved without it.

## Split proposal
| Slice | Ticket | Content | Est. lines |
|---|---|---|---|
| 1 (this plan) | MAIL-003 | Transport protocol, `OutboundMail`, classification port, Gmail/Mailpit/Console transports, `build_transport`, local/test gmail gate, `MAILPIT_*`, `docker-compose.yml`, no-real-SMTP guard. ACs 6, 7; ACs 1 and 3 in part. | ~250 app + ~350 tests (mostly ported) |
| 2 | MAIL-003b (new, depends on MAIL-003; MAIL-004 and MAIL-005 then depend on it) | Dispatcher, allowlist, status store, ids, lifespan. ACs 1–5. | ~300 app + ~350 tests |

Slice 2 design, settled now from the two consults so MAIL-003b planning is mechanical (defaults; Ming may override in this round):
- **Dispatcher** `app/delivery/dispatcher.py`, ported from org-admin-api `dispatcher.py`:
  - Interface:
    - `submit(mail) -> Literal["queued","suppressed"]`, raising `QueueFull`. MAIL-004 maps that to 503 `queue_full`; nothing is silently dropped.
    - `start()` and `aclose(timeout=5.0)`, called from a new FastAPI lifespan in `app/main.py`, never at import.
  - Queue:
    - `asyncio.PriorityQueue` of `(rank, seq, mail)`; `seq` comes from `itertools.count()`.
    - Max 1000. One worker.
    - ≥ 1 s between transport calls, retries included, using an injected clock and sleep.
  - Retry: inline, as in the port (3 attempts, 2 s / 8 s ±20 %). A transient failure stalls the queue for up to ~10 s; this is accepted for v1.
  - Error kinds: `permanent` → `failed`. `quota|auth` → `failed`, no retry. MAIL-005 adds the pause at the single check at the top of each attempt.
  - Shutdown: drain for at most 5 s, then mark the queued items and the in-flight item `dropped` and log `mail_dropped reason=shutdown count=N`. A send already in a thread may still complete after this (documented, not hidden).
- **Logs**: one helper `_log(event, mail, attempt=, smtp_code=)`, never `exc_info`. Events are those in §7.4 plus `mail_suppressed` and `mail_dropped`; the orchestrator records this as D2.
- **Allowlist** (staging only):
  - Matching: entries are normalised at config load (strip, casefold, must parse as one addr-spec, else startup error naming the key only). Exact match only: no `+tag` stripping, no domain wildcards.
  - Enforcement point: checked in `submit`, where a non-match gets status `suppressed`, is never queued and logs `mail_suppressed`. Checked again just before the transport call in the worker (defence in depth).
  - Production: `MAIL_RECIPIENT_ALLOWLIST` set in production is refused at startup.
- **Status store** `app/delivery/status.py`:
  - Fields: `OrderedDict` of `id, type, app, status, attempts, last_error_kind, created_at, sent_at`, with no recipient field.
  - TTL 24 h on an injected UTC clock. Cap 10 000 (≥ 10× queue max), oldest evicted first.
  - The status record is written in the same synchronous step as `put_nowait`.
  - The `OutboundMail` reference is dropped at every final state (§7.2).
- **Ids** `app/delivery/ids.py`: `new_message_id()` returns `msg_` + uuid4 hex. MAIL-004 calls it.
