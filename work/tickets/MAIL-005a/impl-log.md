## Attempt 1 — 2026-12-07

Plan: `work/tickets/MAIL-005/plan.md` section B (B1-B5, commits 5-6), plus the two ticket scope additions. Slice-1 code (`AlertClient`, `Alert`, `_send_alert`, `create_app(alert_client=)`) was already on main; only the delta was built.

### Files touched
| File | Required because |
|---|---|
| `app/delivery/alerts.py` | B1 `ZaloAlertClient`, `AlertDeliveryError`, Zalo host/path constants (Q73, unverified); B2 `build_alert_client` |
| `app/core/config.py` | B4: `alert_zalo_chat_id` is `SecretStr`; token charset validator `[A-Za-z0-9:_-]{20,200}` with a fixed message naming the key only |
| `app/main.py` | B3 `_TokenRedactFilter` + httpx/httpcore at WARNING; B5 client built in `create_app` (when none is injected), stored on `app.state.alert_client`, closed in the lifespan after `dispatcher.aclose` |
| `app/delivery/dispatcher.py` | Scope additions: `self._resume()` first in the `_run` failure `suppress` block (review attempt 3 🟡); `_cancel_alerts` uses `asyncio.wait(timeout=ALERT_CANCEL_SECONDS=1.0)` (appsec 💭3) |
| `tests/test_alerts.py`, `test_main.py`, `test_config.py`, `test_delivery_pause.py` | plan tests + the two new tests |
| `tests/conftest.py` | fake production token lengthened to pass the new charset/length check (`zalo-fake-token-0123456789`) |

### Tests added
- `test_alerts.py`: `test_zalo_request_shape`, `test_zalo_no_redirect_follow`, `test_zalo_http_errors` (500, `ok:false`, non-JSON 200 = delivered), `test_zalo_transport_errors_become_delivery_errors` (ReadTimeout, ConnectError), `test_token_sentinel_never_leaks` (error path: `str`/`repr`/`args`, `__cause__`/`__context__` None, caplog, stdout/stderr), `test_token_not_stored_on_client`, `test_client_settings`, `test_url_with_query_is_refused`, `test_build_alert_client_none_without_settings`.
- `test_main.py`: `test_httpx_loggers_quiet_and_redacted`, `test_app_handler_redacts_bot_path`, `test_httpx_log_path_never_leaks` (real `ZaloAlertClient` on `MockTransport`, root at DEBUG, success and 500), `test_lifespan_closes_alert_client`, `test_create_app_builds_zalo_client_only_with_both_keys`.
- `test_config.py`: `test_alert_settings_hidden`, `test_bad_token_charset_refused` (x4), `test_token_charset_checked_outside_production`, `test_production_gate_still_requires_alert_keys`.
- `test_delivery_pause.py`: `test_internal_error_on_probe_ends_the_pause` (`[quota, RuntimeError]`; written first and seen FAILING before the fix: pause stayed set), `test_alert_that_swallows_cancel_does_not_hang_shutdown`.
- No test makes a network call: `MockTransport` only; the autouse `real_network_calls` guard still applies.

### Checks (actual output summary)
- `make check`: ruff clean, format clean, `mypy --strict` no issues (51 files), pytest `1249 passed, 1 xfailed` (baseline 1223 + 1 xfailed from MAIL-005 review; +26 tests).
- build (`docker build .`): not run (no Docker change).

### Mutations run (each restored; targeted test file fails)
| Mutation | Result |
|---|---|
| `follow_redirects=True` | `test_zalo_no_redirect_follow` fails |
| `trust_env=True` | `test_client_settings` fails |
| httpx/httpcore level INFO | `test_main.py` fails (`test_httpx_loggers_quiet_and_redacted`, `test_httpx_log_path_never_leaks`) |
| redaction filter body removed | `test_main.py` fails |
| `alert_zalo_chat_id: str` | `test_config.py` fails (`test_alert_settings_hidden`) |
| chat id in the query string | `test_zalo_request_shape` / query guard fails |
| `str(exc)` as `exc_type` | `test_token_sentinel_never_leaks` fails |
| no `_resume()` in the `_run` failure branch | `test_internal_error_on_probe_ends_the_pause` fails |
| `gather` back in `_cancel_alerts` | `test_alert_that_swallows_cancel_does_not_hang_shutdown` hangs (killed by an outer timeout) |

### Deviations from plan B (delta against slice-1 code)
1. `AlertDeliveryError` did not exist on main; defined in `alerts.py` with fixed text and `http_status`/`exc_type`. The dispatcher already logs `http_status` and the class name, so no dispatcher change was needed for it.
2. `build_alert_client` lives in `alerts.py` (imports `Settings`), not `main.py`.
3. `ZaloAlertClient.__repr__` is overridden (shows only `app_env`). The `SecretStr`s are held on `self` (they mask in repr); the URL is built per call and never stored.
4. The URL guard also refuses a non-empty query (token charset is enforced at startup, so this only backs it up); `{"ok": false}` is reported as `exc_type="ZaloNotOk"`; a 200 with a non-JSON body counts as delivered.
5. Redaction filters are attached to the `httpx` and `httpcore` loggers and the `mail-service` handler. A logger-level filter does not apply to child loggers (`httpcore.connection`), but they inherit WARNING and httpcore does not log URLs at WARNING. No root handler added (so no `_SafeFormatter` change).
6. The plan's token-sentinel test is split: the error path is in `test_alerts.py`; the httpx log path is in `test_main.py` because it needs `_configure_logging` (the httpx INFO line holds the full URL without it).
7. Stuck-pause fix and `_cancel_alerts` use `asyncio.wait` (not `wait_for(gather)`): `wait_for` would itself wait for the cancelled gather, which a cancel-swallowing client defeats. The leftover task is not awaited further. Accepted cost: the `_resume()` in the `_run` failure branch may send one slightly misleading "resumed" (review attempt 3).
8. `tests/conftest.py` change (token length) is outside the plan's file list; required by the new charset rule (min length 20).
9. Process note: commit 3 was first created in a form that failed `ruff` (E501), then squashed with the fix via `git reset --soft` before any push; the three pushed commits each pass `make check`.

### Out-of-plan files
`tests/conftest.py` (see deviation 8). No `.env.example` change (no new names).

### Follow-ups (noticed, not done)
- Zalo host/path (`ZALO_API_HOST`, `ZALO_SEND_PATH`) are unverified (Q73). M-3 (Ming): confirm against the official docs and allow the host outbound on the production server before P5.
- Egress allowlisting at deploy level is a deployment ticket (R8).

### Scope self-check
- Could the diff be smaller? No; each piece maps to B1-B5 or a scope addition.

## Rework 1 — 2026-12-07
Fixes for review attempt 1 (REWORK) and security-review 💭 notes.

### Changes
1. Review issue 1 / appsec 💭2: `_send_alert` (`app/delivery/dispatcher.py`) logs `exc.exc_type` when it is a string (class name or fixed token), else the class name; `http_status` as before. The 500 case has `exc_type=None`, so the line is `http_status=500 exc_type=AlertDeliveryError`.
2. Review issue 2: `ZaloAlertClient.notify` (`app/delivery/alerts.py`) now calls `_post`, which builds the URL and payload, posts, and returns `(http_status, exc_type)`; it never raises. `notify` raises `AlertDeliveryError` from a frame holding only `self`, `alert`, `status`, `failed`. `self` holds `SecretStr`s and a custom repr; the new walk checks that.
3. `_TokenRedactFilter.filter` (`app/main.py`): `getMessage()` is guarded; on failure `msg="log_format_error"`, `args=()`, record kept (no silent drop, no leak).
4. Test pinning lifespan order: dispatcher `aclose` first, then the client `aclose`.
5. `_run` failure branch resumes only if `pause.until_mono <= clock()`. In `[quota, RuntimeError]` the probe runs after the gated sleep released (clock advanced by the full pause), so the deadline has passed and the pause still ends; the existing test is unchanged and green. An internal error right after `_enter_pause` (deadline ahead) now keeps the pause (fail closed; trade-off from appsec: stuck 503 until restart if the error were deterministic with an empty queue).

### Tests added
- `test_delivery_pause.py::test_zalo_failure_kind_is_logged_and_pause_kept` (4 cases: 500, `ok:false`, ReadTimeout, ConnectError): exact `alert_failed` lines for paused and resumed, pause kept, queue runs after the probe, no `SENTINEL` in logs/stdout/stderr.
- `test_alerts.py::_assert_no_secret_in_frames` (used by `test_token_sentinel_never_leaks`): walks `tb_frame.f_locals` for the whole traceback; asserts the `ZaloAlertClient` frame (`self`) was reached and its attributes hold no plain token/chat id.
- `test_main.py::test_redact_filter_survives_malformed_log_call`, `test_lifespan_closes_alert_client_after_dispatcher`.
- `test_delivery_pause.py::test_internal_error_right_after_entering_pause_keeps_it`.

### Check results
`make check` exit 0: ruff, format, `mypy --strict` clean; `1256 passed, 1 xfailed` (was 1249; +7).

### Mutations (each restored)
| Mutation | Result |
|---|---|
| Fix 1 reverted (`detail` ignored) | `test_zalo_failure_kind_is_logged_and_pause_kept[_zalo_not_ok]` fails (`ZaloNotOk` lost); the timeout/connect cases lose their type too |
| Fix 2 reverted (a `url` local with the token in the raising frame) | `test_token_sentinel_never_leaks` fails |
| Filter guard removed | `test_redact_filter_survives_malformed_log_call` fails (raises) |
| Resume unconditional again | `test_internal_error_right_after_entering_pause_keeps_it` fails |
| Client closed before `dispatcher.aclose` | `test_lifespan_closes_alert_client_after_dispatcher` fails |

### Out-of-plan files
None.

## Rework 2 — 2026-12-07
Decision (reviewer, orchestrator agrees): back to the unconditional resume on an internal error in `_run`, in its own `contextlib.suppress` block, separate from the bookkeeping block (status update + `mail_failed` log). Reason: a false resume self-corrects (the next quota/auth failure re-enters the pause and alerts); a stuck pause with an empty queue is unbounded and needs a restart. A raising `_resume` (its alert) no longer skips the `failed` status and the log.

Files: `app/delivery/dispatcher.py` (`_run` failure branch), `tests/test_delivery_pause.py`.
Tests: `test_internal_error_right_after_entering_pause_keeps_it` renamed to `..._ends_it` (asserts `failed`, `sending_state` ok, `submit` returns `queued`); new `test_resume_raising_still_fails_the_mail_and_logs_it`. The `[quota, RuntimeError]` probe test is unchanged and passes.

Mutations (each restored):
- Re-add the `until_mono <= clock()` condition: `..._ends_it` fails.
- Merge the two blocks back: `test_resume_raising_still_fails_the_mail_and_logs_it` fails.
