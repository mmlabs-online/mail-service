## Attempt 1 — 2026-12-07
Verdict: REWORK

Reviewed head `788524e` (plus `48aee61` security review, no code). Diff `origin/main...HEAD`: 10 files, +561/-7.

### Checks (run by reviewer)
- `make check` — exit 0: ruff clean, format clean, `mypy --strict` clean, pytest `1249 passed, 1 xfailed in 26.09s` (matches impl-log).
- `docker build .` — not run locally (no Docker/dependency change); CI on head `788524e`: `check` success, `docker` success, `tier` success. PR #26 is a draft.

### Mutations (run by reviewer on a copy of the tree; each restored)
| Mutation | Result |
|---|---|
| `raise_for_status()` instead of the `is_success` check | caught: `test_zalo_no_redirect_follow` (status 302 lost) |
| `raise AlertDeliveryError(...) from None` inside `except` (`__context__` chained) | caught: `test_token_sentinel_never_leaks` |
| `str(exc)` as `exc_type` | caught: `test_zalo_transport_errors_become_delivery_errors` |
| Store the full URL on `self` | caught: `test_token_not_stored_on_client` |
| Store `token.get_secret_value()` on `self` | caught: `test_token_not_stored_on_client` |
| Drop the query guard | caught: `test_url_with_query_is_refused` |
| `{"ok": false}` ignored | caught: `test_zalo_http_errors[ZaloNotOk]` |
| Chat id as a query parameter | caught: `test_zalo_request_shape` |
| `build_alert_client` with one key | caught: `test_build_alert_client_none_without_settings` |
| Timeout 30 s | caught: `test_client_settings` |
| Validator `search` instead of `fullmatch` / no length bound / message echoes value | caught: `test_bad_token_charset_refused` |
| Redaction regex `/bot\w+/` | caught: `test_httpx_loggers_quiet_and_redacted` |
| `httpcore` level not set | caught: `test_httpx_loggers_quiet_and_redacted` |
| Handler filter removed | caught: `test_app_handler_redacts_bot_path` |
| Lifespan does not close the client | caught: `test_lifespan_closes_alert_client` |
| `create_app` never builds the client | caught: `test_create_app_builds_zalo_client_only_with_both_keys` |
| No `_resume()` in the `_run` failure branch | caught: `test_internal_error_on_probe_ends_the_pause` |
| `gather` back in `_cancel_alerts` | caught: `test_alert_that_swallows_cancel_does_not_hang_shutdown` hangs (killed by timeout) |
| `__repr__` override removed | survives. Equivalent: the default `object` repr shows no secret. |
| Client closed **before** `dispatcher.aclose` | survives (see Nit 2) |

### Acceptance criteria
Ticket:
- [x] A pause sends exactly one alert and a resume sends one, with the fixed text — evidence: `test_zalo_request_shape` (body `{"chat_id", "text": alert_text(...)}`); dispatcher one-per-outage tests from MAIL-005 unchanged and green.
- [ ] A Zalo failure (timeout, non-2xx, `ok: false`) logs `alert_failed` and never changes the pause — partially met. The pause is kept and the worker survives. But the failure kind is never logged, and the plan's dispatcher-level check is missing. See Issue 1.
- [x] No log record, exception or `repr` contains the token or chat id; a test covers the httpx log path — evidence: `test_token_sentinel_never_leaks`, `test_httpx_log_path_never_leaks`, `test_token_not_stored_on_client`, `test_alert_settings_hidden`, plus the mutations above. Child loggers (`httpcore.connection`, `.http11`, …) inherit WARNING. I grepped installed `httpx`/`httpcore`: they log only at INFO/DEBUG, so nothing logs the URL at WARNING or above. Residual: traceback frame locals, see Issue 2.
- [x] A probe that raises an internal exception ends the pause — evidence: `test_internal_error_on_probe_ends_the_pause`. I saw it fail with the `_resume()` line removed.
- [x] Unset keys outside production log `alert_skipped reason=not_configured` once — evidence: `test_alert_skipped_logged_once_without_client` (MAIL-005); `build_alert_client` returns `None` (`test_build_alert_client_none_without_settings`, `test_create_app_builds_zalo_client_only_with_both_keys`).

Plan verification table, [S2] rows:
- Row 5 [S2] (`test_zalo_http_errors_are_swallowed`: "the dispatcher logs `alert_failed event= http_status= exc_type=` and keeps the pause") — FAILED, see Issue 1.
- Row 9 [S2] (token never leaks) — met; evidence as above.
- Scope additions: stuck-pause fix and test (MAIL-005 review 3 🟡): met. Bounded alert cancel (appsec 💭3): met (`dispatcher.py:276-282`, test above).

### Issues
#### Issue 1 — 🔴 blocker — plan AC5 [S2] not met: the Zalo failure kind never reaches the log
- **Where**: `app/delivery/dispatcher.py:435-436` (`_send_alert`); `tests/test_alerts.py:114` (`test_zalo_http_errors`).
- **Expected**: plan B1 has the client raise `AlertDeliveryError(http_status=..., exc_type=name)`. Plan AC5 [S2] says the dispatcher then logs `alert_failed event= http_status= exc_type=` and keeps the pause, for 500, `ok: false`, timeout and connect error.
- **Actual**: the dispatcher logs `type(exc).__qualname__`, so every Zalo failure is `alert_failed event=paused exc_type=AlertDeliveryError`. I reproduced this with a real `ZaloAlertClient` and a `ReadTimeout` MockTransport. `AlertDeliveryError.exc_type` (`ReadTimeout`, `ConnectError`, `ZaloNotOk`, `InvalidAlertUrl`) is dead data. This is exactly the signal Ming needs for M-3 (unverified host, Q73; direct egress, Q71). Without it he cannot tell "host unreachable" from "wrong chat id". No test drives a Zalo failure through the dispatcher. impl-log deviation 1 says no dispatcher change was needed, which is not true for the plan's log line. Appsec raised the same as 💭2.
- **Fix instruction**:
  1. In `_send_alert`, after `name = type(exc).__qualname__`, add:
     ```python
     detail = getattr(exc, "exc_type", None)
     if isinstance(detail, str):
         name = detail
     ```
     The value is a class name or a fixed token, so it is safe (R1). Keep `http_status` as it is.
  2. Add a test (`test_delivery_pause.py` or `test_alerts.py`): a dispatcher with a real `ZaloAlertClient` on `httpx.MockTransport`, parametrized over 500 / `{"ok": false}` / `ReadTimeout` / `ConnectError`. Assert:
     - the exact `alert_failed` line (`http_status=500` / `exc_type=ZaloNotOk` / `exc_type=ReadTimeout` / `exc_type=ConnectError`);
     - `sending_state().kind == "paused"` after the failed paused-alert;
     - the queue is still processed after the probe;
     - no `SENTINEL` in the logs.
  3. Update `test_log_keys_whitelist`/sentinel scenarios if the new values need it.

#### Issue 2 — 🟡 should-fix — the token stays reachable from the raised exception's traceback
- **Where**: `app/delivery/alerts.py:91-114` (`ZaloAlertClient.notify`).
- **Expected**: plan Rules R1: "The token is never … in an exception."
- **Actual**: `AlertDeliveryError.__traceback__.tb_frame.f_locals` holds `url` (token in the path), `parsed`, `payload` (chat id) and, on a non-2xx, `response` (whose `request.url` holds the token). I checked this with a script. Today the dispatcher drops `exc` and `_SafeFormatter` prints the type only, so nothing leaks. But any future traceback-with-locals renderer (Sentry, `rich`, `logging.exception` under another formatter) would print the token.
- **Fix instruction**: before the final `raise AlertDeliveryError(...)` (and the `InvalidAlertUrl` raise), drop the secrets from the frame. Either `del url, parsed, payload` plus `response = None`, or move the URL build and post into a helper that returns `(status, failed)`, so its frame is gone when `notify` raises. Extend `test_token_sentinel_never_leaks`: walk `err.__traceback__` and assert that no `repr` of any frame's local holds `TOKEN` or `CHAT`.

### Rules (CLAUDE.md)
- R1: no violation in emitted output (see Issue 2 for the latent one).
- R5: tests use `MockTransport` only; the `real_network_calls` guard still applies.
- R6: no new env names; `hide_input_in_errors=True` (`config.py:25`); the validator message names the key only (`config.py:59`); the production gate is unchanged (`test_production_gate_still_requires_alert_keys`).
- R8: the scope is within plan B plus the two ticket additions. `tests/conftest.py` (fake token lengthened) is outside the plan's file list. It is justified in impl-log "Out-of-plan files" (forced by the Q72b length rule), Low tier and test-only: accepted.

### Blockers from review agents
None (`security-review.md` attempt 1: PASS; its 💭2 is the same as Issue 1 here).

### Nits (do not block)
- 💭1 `app/main.py:61-62`: `_TokenRedactFilter.filter` calls `record.getMessage()` unguarded. A malformed log call then raises into the caller instead of going to `handleError` (appsec 💭3). Wrap it in `try/except Exception: return False`.
- 💭2 `app/main.py:111-116`: no test pins "close the client **after** `dispatcher.aclose`" (the mutation survives). A test with a client whose `aclose` records the dispatcher state (or the call order) would pin it.
- 💭3 `app/delivery/dispatcher.py:276-282`: consequences of `asyncio.wait(timeout=1.0)`:
  - A cancel-swallowing task is left running, un-awaited, and the lifespan then closes the httpx client under it. Its next `post` fails and is logged as `alert_failed` (harmless).
  - At process exit, `asyncio.run` cancels and gathers every remaining task. A task that truly swallows cancels forever would still hang the exit, so the bound protects the lifespan step only.
  - The real client honours cancellation (httpx, 5 s timeout, `ALERT_TIMEOUT_SECONDS=10` outer bound), so there is no practical leak or "Task was destroyed but it is pending" warning. Accepted as is. Optionally say this in the comment.
- 💭4 `app/delivery/alerts.py:112`: `del exc` is redundant, because Python unbinds `exc` at the end of the `except` block. Harmless; keep it if you prefer it as documentation.
- 💭5 `app/delivery/dispatcher.py:322-323`: the fail-open edge of `_resume()` on an internal error after a fresh `_enter_pause` (appsec 💭1). It is not reachable today; accepted per review attempt 3.

### Ming verification after merge
From plan "Ming verification after merge" (not verified by the reviewer):
1. M-3 (before P5): verify `ZALO_API_HOST`/`ZALO_SEND_PATH`/payload against the official Zalo Bot docs (Q73). Allow direct outbound HTTPS to the host, with no proxy (`trust_env=False`, Q71). Set `ALERT_ZALO_BOT_TOKEN`/`ALERT_ZALO_CHAT_ID` in the production env. Confirm the token passes `[A-Za-z0-9:_-]{20,200}`.
2. Deployment health check: restart on `/health/live` only (ming-todo).

### Follow-ups (out of scope)
- A header-based token, if Zalo supports one, would remove the URL-leak class entirely (appsec; part of M-3).
- Egress allowlisting at deploy level: a deployment-repo ticket (R8).

## Attempt 2 — 2026-12-07
Verdict: REWORK

Reviewed head `89dc8ca` (rework 1). Fixes 1–4 are correct, and each is pinned by a test that I saw fail under mutation. Fix 5 re-opens the stuck-503 state that this ticket exists to remove (Issue 1).

### Checks (run by reviewer)
- `make check` — exit 0: ruff clean, `120 files already formatted`, mypy `Success: no issues found in 51 source files`, `1256 passed, 1 xfailed`. Matches impl-log.
- `docker build .` — not run locally. CI `docker` = success on `89dc8ca`.
- CI on head `89dc8ca`: `check` success, `docker` success, `tier` success. PR #26 is a draft, mergeable.

### Mutations re-run (each restored; `git status` clean afterwards)
| Mutation | Result |
|---|---|
| `dispatcher.py:439-441` exc_type override removed | `test_zalo_failure_kind_is_logged_and_pause_kept[_zalo_not_ok]` fails (the 500 case still passes, as expected: `exc_type=None` there) |
| a token local added to `notify`'s frame (`alerts.py:94`) | `test_token_sentinel_never_leaks` fails in `_assert_no_secret_in_frames` |
| `main.py:62-66` getMessage guard removed | `test_redact_filter_survives_malformed_log_call` fails |
| lifespan closes the client before `dispatcher.aclose` | `test_lifespan_closes_alert_client_after_dispatcher` fails |
| `_run` resume made unconditional again | only `test_internal_error_right_after_entering_pause_keeps_it` fails (it fails at `status == "failed"`, see Issue 1 part b) |

### Acceptance criteria
- [x] A pause sends exactly one alert and a resume sends one, with the fixed text — unchanged from attempt 1; green.
- [x] A Zalo failure (timeout, non-2xx, `ok: false`) logs `alert_failed` and never changes the pause or crashes the worker — evidence: `test_delivery_pause.py:487-526` drives a real `ZaloAlertClient` on `httpx.MockTransport` through the dispatcher. It covers 500, `ok:false`, ReadTimeout and ConnectError, checks the exact `alert_failed` lines for paused and resumed, checks that the pause is kept and the queue still runs, and checks for no `SENTINEL`. `dispatcher.py:439-441` reads only `AlertDeliveryError.exc_type`, which is a class name or a fixed token, so R1 holds.
- [x] No log record, exception or `repr` contains the token or chat id — evidence: `alerts.py:91-118`. The URL, payload and response live only in `_post`, which never raises; `notify` raises from a frame holding `self`, `alert`, `status` and `failed`. `test_alerts.py:139-154` walks every traceback frame's locals and requires that it reached the `ZaloAlertClient` frame, so the test cannot pass vacuously. The mutation above shows it is meaningful. The residual raises inside `_post` before `try` are `httpx.URL(...)` → `InvalidURL` on control characters, and `alert_text`. Both are unreachable, because the settings validator restricts the token charset (`config.py:54-60`).
- [ ] A probe that raises an internal exception ends the pause (no stuck 503) — the probe case passes (`test_internal_error_on_probe_ends_the_pause`). But fix 5 brings back a stuck 503 for an error raised while the deadline is still ahead. See Issue 1.
- [x] Unset keys outside production log `alert_skipped reason=not_configured` once — unchanged; green.

### Issues
#### Issue 1 — 🔴 blocker — fix 5 brings back the stuck-503-until-restart state
- **Where**: `app/delivery/dispatcher.py:321-332` (the `_run` failure branch); test `tests/test_delivery_pause.py:329-343`.
- **Expected**: ticket AC "A probe that raises an internal exception ends the pause (**no stuck 503**)". The ticket's prescribed fix is "`self._resume()` first inside the `contextlib.suppress(Exception)` block". Review attempt 1 💭5 accepted the fail-open edge.
- **Actual**: if `_process` raises while `pause.until_mono > clock()` (a raise inside `_enter_pause` after the pause is set, by `_log` or `_alert`, on a first pause or on a repeat that just extended the deadline), the pause is kept. Nothing then ends it:
  - The worker is parked on `self._queue.get()`. No timer or task re-checks the deadline. Only `_process` (the next probe) and `_resume` clear `_pause`.
  - `submit` (`dispatcher.py:168-169`) raises `SendingPaused` whenever `_pause is not None`, so no new mail can enter the queue to become the probe.
  - After the deadline, `_remaining` (`:134-138`) returns `RETRY_AFTER_SECONDS`, and `sending_state` (`:146-150`) reports `paused` with `paused_until = now + 30 s`. That is a rolling "try again in 30 s" that never comes true.
  - `/health/ready` stays 200 degraded, so nothing restarts the process. The trigger is `_alert` raising, so the `paused` alert itself may never have reached Ming: this is a silent total outage.
  - I reproduced it with a throwaway test (deleted afterwards). It used the setup of `test_internal_error_right_after_entering_pause_keeps_it`, then advanced the clock by 10 h with an empty queue. Result: `sending_state()` = `paused, retry_after=30`, and `submit("m2")` still raised `SendingPaused`.
  - The stuck state therefore happens only when the queue is empty at the error. When other mail is queued, the next mail waits out the deadline as the probe and ends the pause.
- **Decision (safer default)**: go back to the unconditional resume. A false resume corrects itself: the next send that hits quota or auth re-enters the pause and alerts again. It is bounded by pacing and `QUEUE_MAX`, and each affected mail ends in a visible `failed` status. A stuck pause is unbounded, needs an operator restart and may be silent. Both edges are unreachable with today's code, so choose the one whose failure recovers without Ming.
- **Part b (found while checking the revert)**: the attempt-1 shape is not safe either. `_resume()` and the bookkeeping share one `suppress` block. When `_resume` raises (its `self._alert(...)` at `:417`, which is the very failure that triggers this edge), the `failed` status update and the `mail_failed` log are skipped, and the mail stays `queued` forever. With the unconditional resume, the existing test fails at `assert h.status("m1") == "failed"` (actual `queued`).
- **Fix instruction** (I verified it in a scratch edit, then reverted it: `make check` exit 0, `1256 passed, 1 xfailed`):
  1. `app/delivery/dispatcher.py:322-326`: replace the conditional with two separate blocks:
     ```python
     if failure is not None:
         with contextlib.suppress(Exception):  # a final outcome (Q65) ends the pause
             self._resume()
         with contextlib.suppress(Exception):  # bookkeeping must not end the loop
             record = self._status.get(mail.id)
             ...  # unchanged: status update + mail_failed log
     ```
  2. `tests/test_delivery_pause.py:329-343`: rename to `test_internal_error_right_after_entering_pause_ends_it`. Keep the setup (`_alert` raising), keep `assert h.status("m1") == "failed"`, and replace the `paused` / `SendingPaused` asserts with `assert d.sending_state().kind == "ok"` and `assert d.submit(_mail("m2")) == "queued"`. This also pins part b: putting `_resume` back into the shared block makes the status assert fail.
  3. impl-log: record the decision (unconditional resume, appsec 💭1 trade-off accepted as fail-open) and the mutation results.

### Rules (CLAUDE.md)
- R1: fixed. `alert_failed` carries only `http_status` and a class name or fixed token (`dispatcher.py:439-441`). No token or chat id is held in any raised frame (`alerts.py:91-118`). The filter fallback text is fixed (`main.py:62-66`).
- R8: the rework touches only files already in the plan or accepted in attempt 1. No out-of-plan files.
- No other violations found.

### Blockers from review agents
None (`security-review.md` attempt 1: PASS; 💭1 is the trade-off decided in Issue 1, 💭2 and 💭3 are fixed by rework 1).

### Nits (do not block)
- 💭1 `app/delivery/dispatcher.py:439-441`: the 500 case logs `exc_type=AlertDeliveryError` next to `http_status=500`. That is accurate but redundant. It is acceptable as is.
- Attempt-1 nits 💭3 (bounded `asyncio.wait` comment) and 💭4 (`del exc`) remain open. Both are optional.

### Ming verification after merge
Unchanged from attempt 1: M-3 (Zalo host, path and payload against the official docs; direct egress; production env keys; token charset) and the restart on `/health/live` only.

### Follow-ups (out of scope)
- Fail closed without getting stuck: on an internal error while the deadline is ahead, the worker could wait out the deadline and then resume, or `_run` could re-check the deadline when the queue is empty. This keeps appsec 💭1's fail-closed intent and still guarantees the pause ends. It is new behaviour in a High path, so it needs its own ticket if Ming wants it.

## Attempt 3 — 2026-12-07
Verdict: PASS

Reviewed head `ed7a1bc` (rework 2). The change matches the attempt-2 fix instruction exactly, and it closes Issue 1 (both parts).

### Checks (run by reviewer)
- `make check` — exit 0: ruff `All checks passed!`, `120 files already formatted`, mypy `Success: no issues found in 51 source files`, `1257 passed, 1 xfailed` (one more than attempt 2: the new test).
- `docker build .` — not run locally. CI `docker` = success on `ed7a1bc`.
- CI on head `ed7a1bc`: `check` success, `docker` success, `tier` success. PR #26 is still a draft.

### Diff check (`git diff 89dc8ca ed7a1bc`)
- Code and test files: only `app/delivery/dispatcher.py` and `tests/test_delivery_pause.py`. Work files: the attempt-2 `review.md` and `impl-log.md` "Rework 2". Nothing else changed.
- `dispatcher.py:321-328`: `self._resume()` is unconditional and sits in its own `contextlib.suppress(Exception)` block. The bookkeeping block (status → `failed`, `mail_failed` log) follows it unchanged. The deadline condition and the `pause` local are gone. This matches fix instruction 1 line for line.
- `_resume` (`dispatcher.py:410-415`) clears `self._pause` before it logs and alerts. So even when its alert raises, the pause has ended, and the separate block lets the bookkeeping run.

### Tests
- `test_internal_error_right_after_entering_pause_ends_it` (`tests/test_delivery_pause.py:329-343`): renamed as prescribed. It keeps the setup (`_alert` raising inside `_enter_pause` while the deadline is ahead) and `status == "failed"`. It now asserts `sending_state().kind == "ok"` and that `submit("m2")` returns `queued`. This pins "no stuck 503".
- `test_resume_raising_still_fails_the_mail_and_logs_it` (`:346-361`): this one was not prescribed, but it is in scope and useful. `_alert` raises in both `_enter_pause` and `_resume`. The test asserts `failed` and the exact `mail_failed ... kind=internal exc_type=RuntimeError` line. It pins Issue 1 part b, and the exact-line match also shows that the `SENTINEL` in the exception text does not reach the log (R1).

### Mutations re-run (each restored; `git status` clean afterwards)
| Mutation | Result |
|---|---|
| Deadline condition put back (`if pause is not None and pause.until_mono <= self._clock(): self._resume()`) | `test_internal_error_right_after_entering_pause_ends_it` fails: `assert 'paused' == 'ok'`. 1 failed, 35 passed |
| The two blocks merged back (`_resume()` first in the bookkeeping block) | `..._ends_it` and `test_resume_raising_still_fails_the_mail_and_logs_it` both fail: `assert 'queued' == 'failed'`. 2 failed, 34 passed |

Both match the results in impl-log "Rework 2".

### Acceptance criteria
- [x] A pause sends exactly one alert and a resume sends one, with the fixed text. Unchanged; green.
- [x] A Zalo failure logs `alert_failed` and never changes the pause or crashes the worker. Unchanged since attempt 2; green.
- [x] No log record, exception or `repr` contains the token or chat id. Unchanged since attempt 2; green.
- [x] A probe that raises an internal exception ends the pause (no stuck 503). Evidence: `test_internal_error_on_probe_ends_the_pause` covers the probe case, and `..._right_after_entering_pause_ends_it` covers the deadline-ahead case. Both pass, and the mutation above shows the second one is meaningful.
- [x] Unset keys outside production log `alert_skipped reason=not_configured` once. Unchanged; green.

### Issues
None.

### Rules (CLAUDE.md)
- R1: holds. `mail_failed` carries only a class name (exact-line assert above).
- R8: no out-of-plan files.
- No violations found.

### Blockers from review agents
None. Appsec attempt 1 PASS with no 🔴 (4 💭; 💭2 = reviewer attempt-1 🔴, fixed in rework 1).

### Nits (do not block)
- 💭1 `tests/test_delivery_pause.py:329-361`: the two tests share the same setup, and both fail under the merged-blocks mutation. The second adds the log assertion, so the overlap is acceptable.
- Attempt-2 💭1 (redundant `exc_type=AlertDeliveryError` next to `http_status=500`) and attempt-1 💭3 and 💭4 remain open. All are optional.

### Ming verification after merge
Unchanged: M-3 (Zalo host, path and payload against the official docs; direct egress; production env keys; token charset) and the restart on `/health/live` only.

### Follow-ups (out of scope)
- Unchanged from attempt 2: fail closed without getting stuck (wait out the deadline, then resume). This is new High-path behaviour, so it needs its own ticket if Ming wants it.
