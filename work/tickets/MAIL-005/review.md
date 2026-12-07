# Review — MAIL-005 (slice 1: plan section A, commits 1–4)

## Attempt 1 — 2026-12-07
Verdict: REWORK

### Checks (run by reviewer)
- `make check` (ruff lint, `ruff format --check`, `mypy --strict app`, pytest) — exit 0; "Success: no issues found in 51 source files"; **1218 passed, 1 xfailed**. Matches impl-log.
- `docker build .` — NOT RUN: there is no Docker daemon in the review sandbox. No Dockerfile or dependency file is in the diff, so the risk is low, but the check is still open. CI or Ming should confirm it.
- Mutation run (on a scratch copy of HEAD, against the pause/messages/status/health/dispatcher/transports/alerts/main test files). All **26 killed, 0 survived**:
  - Plan mutations the implementer did not run: remove the loop pause check; clear the pause at the deadline; requeue the held mail; move the `submit` pause check before the size check; move the pause check into the router before the replay lookup; `store.put` before `submit`; `Retry-After` = `RETRY_AFTER_SECONDS`; `await` the alert in the worker; drop the `except Exception` in `_send_alert`; let the alert clear `_pause`; go back to the `b"5.4.5" in reply` substring; accept quota at any stage; remove the `_drop` `status != "queued"` guard; ready 503 while paused; `reason` in the ready body; `/v1/status` `sending: "stopped"`.
  - Extra mutations: regex `.search` instead of `.match`; no `_cancel_alerts` in `aclose`; no `Cache-Control` on status; no 1 s floor on `retry_after`; no alert lock (timeout outside the lock); no resumed alert; `alert_skipped` logged every time; no stopped check in ready; `closing` not counted as stopped.

### Acceptance criteria
- [x] AC1: quota pauses 1 h, queue kept and sent after. Evidence: `test_quota_pauses_one_hour_then_sends_queue_in_order`, `test_held_mail_stays_queued_with_last_error_kind`.
- [x] AC1a: auth behaves the same. Evidence: `test_auth_pauses_like_quota`.
- [x] AC1b: quota is not counted in the transient budget. Evidence: `test_quota_not_counted_in_transient_budget`.
- [ ] AC1c / AC3: probe-on-resume, with exactly one alert per pause and one on resume. Repeat quota and success are covered, but a **transient answer to the probe ends the pause**. See Issue 1.
- [x] AC2: 503 `sending_paused` with `Retry-After`, exact body. Evidence: `test_sending_paused_503`, `test_submit_raises_sending_paused_mid_pause`.
- [x] AC2a: replay 200 and 409 come before the 503, the 422s win, and the key is not consumed. Evidence: `test_replay_200_while_paused`, `test_conflict_409_while_paused`, `test_invalid_data_422_while_paused`, `test_too_large_422_while_paused`, `test_paused_503_does_not_consume_key`. There is no `await` between the lookup and the enqueue: `app/modules/messages/router.py:100-162` is synchronous, and `submit` is sync.
- [x] AC2b: `GET /v1/status` contract (exact ok body; paused body with a `Z` time; 401; 503 + `Retry-After: 30` when stopped; `no-store`). Evidence: `tests/test_status_api.py` (6 tests).
- [x] AC2c: `/health/ready` is 200 `{"status":"degraded"}` while paused, and 503 when stopped or closing. Evidence: `tests/test_health.py` (3 new tests).
- [x] AC4: alert text carries no recipient, data or reply. Evidence: `test_alert_text_exact`, `test_alert_dataclass_fields_are_enums_only`, `test_alert_never_carries_mail_content` (FakeSMTP 5.4.5 reply quoting the sentinel address).
- [x] AC5: a failing or hanging alert keeps the pause and the worker. Evidence: `test_failing_alert_keeps_pause_and_worker`, `test_hanging_alert_does_not_block_worker_or_shutdown`, `test_alert_timeout_is_logged`. Order is kept: `test_alerts_are_ordered`.
- [x] AC6: quota classification tightened. Evidence: 8 new `test_classification` rows. The regex mutations and the stage mutation are killed.
- [x] AC7: D13 log keys. Evidence: `ALLOWED_KEYS` += `until, repeat, event, http_status`; quota and auth scenarios in `test_log_keys_whitelist`; exact `alert_failed` line in `test_failing_alert_keeps_pause_and_worker`. I checked `_log` (`app/delivery/dispatcher.py:436-470`): `mail_paused` logs `reason, until, repeat` only, `mail_resumed` logs `reason`, `alert_sent` logs `event`, `alert_failed` logs `event, http_status, exc_type`, and `alert_skipped` logs `reason`. All values come from enums, ints, the clock or a class name. Nothing goes beyond D13.
- [x] AC8: shutdown during a pause skips the drain; the guard keeps final records. Evidence: `test_aclose_during_pause_skips_drain`, `test_drop_skips_final_records_during_pause`, `test_stray_cancel_during_pause_reports_stopped`.
- AC9 is slice 2 (MAIL-005a), so it is not reviewed here.

Scope: every changed file is in the plan's file list for slice 1. The impl-log lists no out-of-plan files. No High path appears that the plan did not name. The impl-log deviations (`repeat=true|false` per D13, no id on `mail_paused`, `alert_event` parameter name) are justified.

### Issues
#### Issue 1 — 🔴 blocker — correctness (false "resumed" during an outage; AC3, plan Assumptions l.348)
- **Where**: `app/delivery/dispatcher.py:352-353`. `if self._pause is not None: self._resume()` runs before the transient-retry branch at l.362.
- **Expected**: The plan's Assumptions say: "The pause ends on any probe outcome other than quota/auth: sent, permanent, **transient after its retries**, or worker-time suppressed". AC3 asks for one alert per pause and one on resume. A probe that gets a transient answer (an `OSError`/timeout/`SMTPServerDisconnected` with no Gmail reply at all, or a 4xx such as Gmail's `421 4.7.0 Try again later`) has not shown that sending works. The pause should stay in force while that mail's transient retries run. If a retry then gets quota/auth, the pause is a silent repeat extension.
- **Actual**: The first transient answer to the probe clears the pause. That logs `mail_resumed`, sends a `resumed` alert to Ming and makes `submit` accept again. The retry a minute later gets quota, which opens a **new** pause with a new `paused` alert. I reproduced this with a scripted check on a scratch copy, outside the repo: script `[quota, transient, quota, None]` gives alerts `['paused:quota', 'resumed:quota', 'paused:quota', 'resumed:quota']` and logs `mail_paused … repeat=false` twice. During a ~24 h quota outage, every network blip at the hourly probe sends Ming a false "Sending resumed." followed by a new "Sending paused". Callers also see `sending: ok` for about 60 s.
- **Fix instruction**:
  1. In `_process`, call `self._resume()` only on a **final** outcome: suppressed, sent, or the `failed` fall-through. Do not call it when a transient retry is about to `continue`.
     - Concrete option: delete l.352-353. Add `if self._pause is not None: self._resume()` as the first statement of the suppressed branch, of the sent branch, and before the final `failed` update. Or put a helper on the paths that `return`.
     - Keep the order "state first, then the alert".
  2. Add `test_delivery_pause.py › test_transient_probe_keeps_pause`:
     - Script `[_fail("quota"), _fail("transient"), _fail("quota"), None]` with a `FakeAlertClient`.
     - Assert `client.events == ["paused:quota", "resumed:quota"]`.
     - Assert the `mail_paused` lines end in `repeat=false` then `repeat=true`.
     - Assert `d.sending_state().kind == "paused"` during the transient backoff (use `GatedTiming`, or check the state after the transient).
  3. Add `test_transient_probe_exhausted_resumes`:
     - Script `[quota, transient×3]`.
     - Expect the mail `failed` and the pause ended with one `resumed` alert.
     - This matches "transient after its retries".

#### Issue 2 — 🟡 should-fix — checks
- **Where**: `loop.config.md` Checks table, `docker build .`.
- **Expected**: Every check is run before PASS.
- **Actual**: Neither the implementer nor the reviewer could run it (no Docker daemon).
- **Fix instruction**: With the rework, make sure the PR's CI image build is green, or note in impl-log that CI ran it. No code change is needed. The diff touches no Dockerfile or dependency file.

### Rules (CLAUDE.md)
No violations found.
- R1: alerts are built from enums and a datetime. Logs carry enums, ints and class names. `del exc` is applied in `_send_alert`. The `SendingPaused` text is fixed. The 503 body has only `reason`.
- R5: fakes only.
- R6: no new env names.
- R7: one envelope, via `SendingPausedError` (`app/core/errors.py:92-102`).
- R8: no other repos touched.

### Blockers from review agents
<filled by the orchestrator from security-review.md>

### Nits (do not block)
- 💭 `app/modules/status/router.py:36-38`: the 503 on stopped and the 401 have no `Cache-Control: no-store`. This is harmless, since error responses are rarely cached, but it would match the messages router.
- 💭 `app/main.py:113`: `alert_client` is passed to the dispatcher, but the lifespan never calls `alert_client.aclose()`. Fine for slice 1 (test seam only). MAIL-005a B5 covers it.
- 💭 `test_drop_skips_final_records_during_pause` does not assert `mail_dropped … count=2`, which the plan's test row names.
- 💭 `test_one_alert_per_outage_many_queued` uses 3 quota answers (1 pause + 2 repeats), not "3 re-quota cycles". It is still adequate, and the M2 mutation is killed.
- 💭 `aclose` skips the drain while a probe is already in flight after the deadline (`_pause` is still set). The probe may deliver and its record is marked `dropped`. This is covered by the existing "dropped may have been sent" contract.

### Follow-ups (out of scope)
- Spec §4 architecture diagram (`docs/spec-v1.md:83`) shows "5. paused? → 503" before render and enqueue. Q64 (approved) placed the check in `Dispatcher.submit` after compose and the size check. Spec §6.2/§203 says ready = "transport configured and introspection reachable", without `degraded`. Update the spec text to match Q64/Q67 (docs-only, Low).
- MAIL-005a must merge before P5 (production logs `alert_skipped reason=not_configured` until then).
- Q74 debt issue (per-app quota exhaustion) and the ming-todo for the deployment health check (Q67): orchestrator tasks. Confirm they exist.
