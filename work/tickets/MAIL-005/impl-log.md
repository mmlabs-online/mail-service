# Impl log — MAIL-005 (slice 1 only; section B is MAIL-005a)

## Attempt 1 — 2026-12-07

### Files touched
| File | Required because |
|---|---|
| `app/delivery/errors.py` | Quota only on a leading `5.4.5` at MAIL FROM or DATA (AC6) |
| `app/delivery/dispatcher.py` | Pause state, probe loop, alert tasks, `SendingPaused`, `sending_state()`, drain skip, widened `_log` (AC1-5, 8) |
| `app/delivery/alerts.py` (new) | `Alert`, `AlertClient` Protocol, `alert_text()` (AC3, 4) |
| `app/core/errors.py` | `SendingPausedError`, `ErrorBody` docs (AC2, R7) |
| `app/modules/messages/router.py` | `except SendingPaused` -> 503 `sending_paused` (AC2) |
| `app/modules/status/{__init__,router}.py` (new), `app/api/v1.py` | `GET /v1/status` (AC2b) |
| `app/modules/health/router.py` | `/health/ready` degraded / stopped (AC2c) |
| `app/main.py` | `create_app(alert_client=...)` seam; `Dispatcher(alert=, app_env=)` |

### Tests added / changed
- `tests/test_delivery_transports.py › test_classification` (+8 rows)
- `tests/test_delivery_pause.py` (new, 25 tests: pause, probe, repeat, alerts, ordering, hang/raise/timeout, shutdown, stray cancel, submit ordering)
- `tests/test_alerts.py` (new, exact text, ICT conversion, fields)
- `tests/test_delivery_dispatcher.py`: `test_not_retried` now `permanent` only; `_scenario` quota/auth `[fail, None]`; `ALLOWED_KEYS` extended; whitelist accepts `alert_`; whitelist test runs quota and auth
- `tests/test_messages_api.py`: paused 503, replay, 409, 422 x2, key not consumed, OpenAPI
- `tests/test_status_api.py` (new), `tests/test_health.py` (+3)

### Checks (actual output summary)
- make check (ruff, format, mypy --strict, pytest): 1218 passed, 1 xfailed (baseline before the ticket: 1166 passed, 1 xfailed; +52)
- docker build .: NOT RUN, no Docker daemon in this sandbox. No Dockerfile or dependency change.
- Mutations run by hand (all caught): alert on every repeat (`test_repeat_quota_extends_pause_without_alert`), transient budget counts quota (`test_quota_not_counted_in_transient_budget`), always drain (`test_aclose_during_pause_skips_drain`), no alert lock (`test_alerts_are_ordered`). Other plan mutations not run.

### Deviations from the plan
1. `mail_paused ... repeat=` logs `true`/`false` (D13 text), not `repeat=1` as the plan body said. D13 wins.
2. `mail_paused` has no `id/type/app` (D13 lists reason, until, repeat only); the pause is global.
3. `_log` parameter for the `event=` field is named `alert_event` (the positional `event` name is taken); the logged key is `event`.
4. `Dispatcher.__init__` gets `alert` and `app_env` (default `"local"`) in commit 2 (plan lists the `create_app` wiring in commit 4; the seam in `main.py` is in commit 4 as planned).
5. `ALERT_TIMEOUT_SECONDS` (10 s) is a module constant so a test can shorten it.
6. The `resumed` alert carries the pause's `reason`; text ignores it.
7. A repeat pause may switch reason (quota -> auth); the status reflects the latest.
8. Commit 3 was first committed with one E501 lint error and amended before any push (local only), so every pushed commit passes `make check`.
9. Test fixture `h` is redefined in `test_delivery_pause.py` (5 lines) instead of imported, to avoid ruff F811 without touching pyproject.

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- MAIL-005a (Zalo client, httpx redaction, `ALERT_ZALO_*` hardening) must merge before P5.
- Plan debt items Q74 (per-app quota exhaustion) and the ming-todo for the deployment health check are orchestrator tasks.
- `mypy --strict tests` has pre-existing errors; `make check` only checks `app`.

### Scope self-check
- Could the diff be smaller? No; every piece maps to an AC.
- Diff size (app): +306 / -24 lines; tests about +770.

## Rework 1 — 2026-12-07

### What changed
1. Review issue 1 / appsec 🟡1: `Dispatcher._process` no longer calls `_resume()` before the transient branch. `_resume()` now runs only on a final outcome: suppressed, sent, or the final `failed` (including transient retries exhausted). A transient answer to the probe keeps the pause (submit 503, status paused) through the backoff; a following quota/auth is a silent repeat.
2. Appsec 💭2: `_remaining` returns `RETRY_AFTER_SECONDS` (30) once the deadline has passed and the pause has not ended (probe running or transient backoff). `sending_state()` then reports `paused_until = now + 30 s` (the next check) instead of the overdue deadline, so it matches `Retry-After`. Chosen over keeping the past time because a past `paused_until` reads as "should be resumed". Documented in spec §6.2.
3. Nits: `/v1/status` 503 now sets `Cache-Control: no-store` (local to that route; 401 untouched); `test_drop_skips_final_records_during_pause` asserts `count=2`; `test_one_alert_per_outage_many_queued` runs 1 pause + 3 repeat cycles.
4. Docs: spec §4 diagram (pause check in `Dispatcher.submit`, Q64) and §6.2 `/health/ready` (Q67 degraded 200; 503 only stopped/closing).

### Tests
Added `test_transient_probe_keeps_pause` (asserts the state during the backoff from inside the transport call: paused, Retry-After 30, submit 503; alerts `[paused, resumed]`; `mail_paused repeat=false` then `true`) and `test_transient_probe_exhausted_resumes`; extended `test_submit_raises_sending_paused_mid_pause` for Retry-After 30 / `paused_until`. Note: the backoff is 2/8 s, so it is observed from the transport rather than via `GatedTiming`.

### Checks
- make check: 1220 passed, 1 xfailed (+2); ruff, format, mypy --strict green.
- Mutation: put `_resume()` back before the transient branch: `test_transient_probe_keeps_pause` FAILS. Restored.
- docker build .: NOT RUN (no daemon); no Dockerfile or dependency change. CI must confirm.

### Out-of-plan files
None (`app/modules/status/router.py` and `docs/spec-v1.md` are in plan section A).

## Rework 2 — 2026-12-07

### Changes
1. Review attempt 2 issue 1 (blocker): `Dispatcher._process` resets `transient = 0` in the quota/auth branch before `continue`. Each hourly probe gets a full transient budget; `attempts` still counts every call. Several blips across one outage no longer fail the held mail or send a false "resumed".
2. 💭 Suppressed-probe `_resume()`: new `test_suppressed_probe_resumes`. The seam is a scripted callable raising `RecipientNotAllowed` in `FakeTransport` (what the allowlist wrapper does), so no production change. Expects `suppressed`, state `ok`, alerts `[paused, resumed]`.
3. 💭 `docs/spec-v1.md` `503 sending_paused` row now states `Retry-After` is 30 once the deadline has passed and the probe is running.
4. 💭 `sending_state` reads the clock once (`overdue`), so `retry_after` and `paused_until` come from the same instant.

### Tests
`test_transient_budget_resets_per_probe` (script `[quota, T, quota, T, quota, T, quota, None]`): after each of 3 releases the mail is still `queued`, state `paused`, alerts `[paused]`; at the end `sent`, `attempts == 8`, alerts `[paused, resumed]`, `mail_paused repeat` = false, true, true, true. `test_quota_not_counted_in_transient_budget` unchanged and passing.

### Checks
- make check: 1222 passed, 1 xfailed (+2); ruff, format, mypy --strict green.
- Mutation "remove `transient = 0`": `test_transient_budget_resets_per_probe` FAILS on an assertion (`assert 'failed' == 'queued'`, after the third release), not via the `_settle` timeout. Restored.
- Mutation "remove `_resume()` in the suppressed branch": `test_suppressed_probe_resumes` FAILS (`assert 'paused' == 'ok'`). Restored.

### Own audit: other paths that end the pause or send "resumed" while Gmail refuses
- `_resume()` call sites: suppressed, sent, final `failed` (permanent, or transient budget exhausted). `aclose`/`_drop_all`/stray cancel never alert resumed (tests exist).
- Permanent answer: Gmail answered the probe (not quota/auth), so sending is not refused; resume is right (Q65).
- Transient exhausted within one probe: the budget is per probe now, so this needs 3 consecutive transients with no quota answer; the connection is genuinely failing, and keeping the pause would block submit forever (see the empty-queue note). Accepted behaviour (Q69 / plan l.348).
- Suppressed: the wrapper refuses before contacting Gmail, so it proves nothing about Gmail. It is kept as a resume (Q65) because with an empty queue nothing would ever probe and `submit` would stay 503. It is unreachable in production (the allowlist is a frozenset checked at `submit`), now covered by a test seam.
- No other path found. Nothing else changed.

### Follow-ups
- Observation, not fixed (out of scope): if `_process` raises an unexpected internal exception during a probe, `_run` marks the mail `failed` but leaves `_pause` set. With an empty queue nothing probes and `submit` stays 503 `sending_paused` until restart. Unreachable in tests today; worth a `debt` issue (orchestrator).

### Out-of-plan files
None.
