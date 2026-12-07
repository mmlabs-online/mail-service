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
