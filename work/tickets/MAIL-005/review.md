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
None. Appsec attempt 1 PASS with no 🔴; its 🟡1 is the same issue as reviewer attempt-1 🔴, fixed in rework 1.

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

## Attempt 2 — 2026-12-07
Verdict: REWORK

Reviewed: rework 1, commit 8d4c717 (impl-log "Rework 1").

### Checks (run by reviewer)
- `make check` — exit 0. ruff "All checks passed!", `ruff format --check` clean, mypy "Success: no issues found in 51 source files", pytest **1220 passed, 1 xfailed**. This matches impl-log.
- `docker build .` — CI check run `docker` is **success** on head 8d4c717 (also `check` and `tier` are success; read with `gh api …/commits/8d4c717…/check-runs`). Attempt-1 Issue 2 is closed.
- Mutations on a scratch copy of HEAD, run against the pause/dispatcher/status/messages/health tests:
  - Killed (7 of 8):
    - `_resume()` back before the transient branch (the attempt-1 bug).
    - `_resume()` before the backoff sleep.
    - No `_resume()` on `failed`.
    - No `_resume()` on `sent`.
    - `_remaining` past the deadline = 1.
    - Past deadline keeps the overdue `paused_until`.
    - `paused_until = now` (no +30 s).
  - **Survived (1)**: no `_resume()` in the suppressed branch. See the 💭 below.
- Test timeout: the attempt-1 mutation fails `test_transient_probe_keeps_pause` in about 2 s, through `asyncio.wait_for(d._queue.join(), 2)` in `_settle` (`tests/test_delivery_dispatcher.py:125-126`). It raises `TimeoutError`, so it is a bounded test failure and not a hang of the suite. The test also asserts directly on the state during the backoff (`seen[1] == ("paused", 30)`), and `submit` raises `SendingPaused` from inside the retry call. This is acceptable.

### Attempt-1 issues
- Issue 1 (🔴, transient probe ends the pause): **fixed for one probe**.
  - `app/delivery/dispatcher.py:355-383`: `_resume()` now runs only on suppressed (l.361), sent (l.366) and final `failed` (l.378). `continue` after the backoff keeps `_pause`. The loop top (l.335-338) then retries at once, because the deadline has passed.
  - During the backoff, `submit` returns 503 with `Retry-After: 30`, and status shows paused.
  - A quota answer on the retry is a silent repeat (`repeat=true`, no alert).
  - Exhausted retries end with `failed` plus a single `resumed`.
  - The tests `test_transient_probe_keeps_pause` and `test_transient_probe_exhausted_resumes` cover this.
  - **The same symptom remains across probes**: see the new Issue 1.
- Issue 2 (🟡, docker): closed by CI (see above).
- Nits:
  - `Cache-Control` on the stopped 503 (`app/modules/status/router.py:36-39`): done.
  - `count=2` assertion: done.
  - 1 + 3 repeat cycles: done.
  - The 401 still has no `no-store`. That is fine.
- Follow-ups:
  - Spec §4 diagram (`docs/spec-v1.md:83-86`): matches Q64.
  - §6.2 `/health/ready` (`docs/spec-v1.md:205`): matches Q67.
  - The past-deadline `paused_until`/`Retry-After` rule is documented on the `/v1/status` row (`docs/spec-v1.md:202`).

### Past-deadline behaviour (appsec 💭2)
- `_remaining` (`app/delivery/dispatcher.py:133-137`) returns 30 once `until_mono - clock <= 0`. Otherwise it returns `min(3600, ceil(left))`, which is always ≥ 1, so dropping the `max(1, …)` floor is safe.
- `sending_state` (l.139-149) then reports `paused_until = now() + 30 s`. The deadline test uses the monotonic clock. The displayed time uses the wall clock. This is correct, and wall-clock jumps cannot end or extend a pause.
- The 503 (`SendingPausedError`, `app/core/errors.py:92-102`, `Retry-After` only, no time in the body) and `/v1/status` use the same `_remaining`, so they agree. `test_submit_raises_sending_paused_mid_pause` asserts both.
- 💭 `sending_state` reads the clock twice (l.141 via `_remaining`, and l.146). If the deadline passes between the two reads, the result is `retry_after=1` with `paused_until = now+1 s`. This is still self-consistent and still in the future, so it is harmless.

### Acceptance criteria
- [x] AC1, AC1a, AC1b, AC2, AC2a, AC2b, AC2c, AC4, AC5, AC6, AC7, AC8: unchanged since attempt 1. The suite is green, and the attempt-1 evidence still holds.
- [ ] AC1c / AC3 (one alert per pause and one on resume): fixed for a single transient probe, but a held mail still produces a false `resumed` when transients accumulate over several probes. See Issue 1.

Scope: the 5 changed files are in plan section A or `work/`. There are no out-of-plan files. Section B / MAIL-005a was not reviewed.

### Issues
#### Issue 1 — 🔴 blocker — correctness (false "resumed" and a lost held mail during one outage; AC3, Q69)
- **Where**: `app/delivery/dispatcher.py:333` and `:355-359`. The transient budget `transient` is counted per mail across pauses: it is never reset when a probe answers quota/auth.
- **Expected**: The pause ends only when the probe shows sending works, or when *this probe's* transient retries run out (plan Assumptions l.348: "transient after its retries"). Q69 exists so that "a mail held through pauses would [not] fail". A quota answer between two transients shows the connection works, so it should start a fresh transient budget.
- **Actual**: Reproduced with a scripted test on a scratch copy, outside the repo. Script `[quota, transient, quota, transient, quota, transient, quota, None]` on one held mail gives:
  - The third transient (at the third hourly probe) exhausts the budget, so `m1` is marked **failed** (`attempt=6 kind=transient`).
  - The `_resume()` at l.378 fires, so Ming gets alerts `['paused:quota', 'resumed:quota']` and `sending_state()` becomes `ok`, while Gmail is still answering quota.
  - The next submit is accepted. The next mail probes at once, gets quota and opens a **new** pause with a new `paused` alert.

  This is the same false "Sending resumed" / "Sending paused" pair as attempt-1 Issue 1. It only needs 3 network blips spread over the hourly probes of a ~24 h quota outage. The mail that would have gone out after the outage is also lost.
- **Fix instruction**:
  1. In the quota/auth branch (l.355-359), add `transient = 0` before `continue`. Each probe then gets the full transient budget, and `attempts` still counts every call.
     - This keeps `test_quota_not_counted_in_transient_budget` valid: quota, transient×3 still fails, and quota, transient, transient, None is still sent with `attempts=4`.
  2. Add `test_delivery_pause.py › test_transient_budget_resets_per_probe`:
     - Script `[quota, transient, quota, transient, quota, transient, quota, None]` with `_gated` + `FakeAlertClient`. Release the hourly sleeps 4 times.
     - Assert `m1` is `sent` with `attempts == 8`.
     - Assert `client.events == ["paused:quota", "resumed:quota"]`.
     - Assert the `mail_paused` repeats are `false, true, true, true`.
  3. Run the mutation "remove `transient = 0`". The new test must fail on an assertion, not only through the `_settle` timeout.

### Rules (CLAUDE.md)
No violations found.
- R1: no new log fields or alert content. `mail_retry`/`mail_failed` carry the same keys as before.
- R6: no new env names.
- R7: `SendingPausedError` is unchanged.
- R8: no other repos touched.

### Blockers from review agents
None. Appsec attempt 1 PASS with no 🔴; its 🟡1 is the same issue as reviewer attempt-1 🔴, fixed in rework 1.

### Nits (do not block)
- 💭 The suppressed-probe `_resume()` (`app/delivery/dispatcher.py:361`) has no test. Its mutation survives.
  - In practice it cannot be reached. The allowlist is a `frozenset` checked at `submit` (`app/delivery/allowlist.py:10-30`), so a held mail that was accepted is never refused at send time.
  - If it were removed, the next mail would probe at once anyway.
  - Optional: a test that swaps `d._allowlist`/the wrapper allowlist mid-pause, or a comment saying the branch is defence in depth.
- 💭 `docs/spec-v1.md:187` (`503 sending_paused` row) does not repeat the "`Retry-After` 30 once the deadline has passed" rule that the `/v1/status` row (l.202) states. Add "(30 once the deadline has passed and the probe is running)" for callers who only read §6.1.
- 💭 Close during the transient backoff (code reading):
  - `aclose` sees `_pause` set and skips the drain. `worker.cancel()` interrupts the backoff sleep. `_drop_all` marks the probe and the queue `dropped`. Alert tasks are cancelled.
  - There is no `mail_resumed`/`resumed` alert, and the probe is not counted as failed. This is correct, and it is the same path as `test_aclose_during_pause_skips_drain`.
  - `_drop` only touches `queued` records, so a probe already `sent` cannot be overwritten.

### Follow-ups (out of scope)
- Unchanged from attempt 1: MAIL-005a before P5. Q74 debt issue and the ming-todo for the deployment health check (Q67) are orchestrator tasks.

## Attempt 3 — 2026-12-07
Verdict: PASS

Reviewed: rework 2, commit efa7a25 (impl-log "Rework 2").

### Checks (run by reviewer)
- `make check` — exit 0. ruff "All checks passed!", `ruff format --check` "120 files already formatted", mypy "Success: no issues found in 51 source files", pytest **1222 passed, 1 xfailed**. This matches impl-log.
- `docker build .` — CI check run `docker` is **success** on head efa7a25. `check` and `tier` are also success (`gh api …/commits/efa7a25…/check-runs`). The PR is still a draft, `mergeable_state: clean`.
- Mutations on a scratch copy of HEAD, run against the pause/dispatcher/status/messages/health tests. **All 8 killed**, and each one fails on an assertion, not on the `_settle` timeout (except the attempt-1 mutation, as noted in attempt 2):
  - No `transient = 0` (the attempt-2 bug). `test_transient_budget_resets_per_probe` fails `'failed' == 'queued'` at `tests/test_delivery_pause.py:275`.
  - No `_resume()` in the suppressed branch (it survived in attempt 2). `test_suppressed_probe_resumes` fails `'paused' == 'ok'` at l.302.
  - No `_resume()` on sent. No `_resume()` on final failed.
  - `_resume()` before the transient branch (the attempt-1 bug). This one is killed through the `_settle` timeout.
  - Overdue keeps the stale `until_dt`. Overdue `retry_after = 1`.
  - Extra: also reset `transient` after each transient retry, which would give an endless budget. `test_quota_not_counted_in_transient_budget` kills it.

### Attempt-2 issues
- Issue 1 (🔴, the transient budget accumulates across probes): **fixed**.
  - `app/delivery/dispatcher.py:360`: `transient = 0` in the quota/auth branch, before `continue`. `attempt` (l.333, l.344) still counts every call.
  - `test_transient_budget_resets_per_probe` (`tests/test_delivery_pause.py:264-285`) asserts all of the following:
    - Between probes: `queued`, `paused`, and only `[paused:quota]`.
    - At the end: `sent` with `attempts == 8`.
    - Alerts `[paused:quota, resumed:quota]`.
    - Repeats `false, true, true, true`.
  - This is exactly the attempt-2 scenario.
- Nits:
  - Suppressed probe test: done. `test_suppressed_probe_resumes` (l.287-303) uses a seam (a scripted `RecipientNotAllowed` in `FakeTransport`) with no production change.
  - Spec §6.1 `503 sending_paused` row: done (`docs/spec-v1.md:187`).
  - Single clock read in `sending_state`: done (`app/delivery/dispatcher.py:145-149`).

### Implementer's residual: internal exception during a probe (judged on the code)
- **Path**: `_process` raises a non-`MailDeliveryError`, non-`RecipientNotAllowed` exception while `_pause` is set. `_run` (`app/delivery/dispatcher.py:314-325`) marks the mail `failed`/`internal` and logs only the class name, but never clears `_pause`.
  - **Reproduced** on the scratch copy: script `[quota, raise RuntimeError]` gives:
    - the mail `failed`,
    - `sending_state() == paused/quota, retry_after=30`,
    - alerts `[paused:quota]` only,
    - a new `submit` raises `SendingPaused`.
  - Other queued mails would probe at once (the deadline has passed) and heal the state. **With an empty queue nothing probes, so `submit` stays 503 until restart.**
- **`paused_until`**: it does **not** go into the past. Once overdue, `sending_state` (l.145-149) reports `now() + 30 s` and `Retry-After: 30`, so the value keeps moving forward on every read. Callers see "the probe is running" forever.
  - `/health/ready` stays 200 `degraded` (Q67), so the deployment health check will not restart the container.
  - Ming got a `paused` alert and never a `resumed` alert. That is a true signal that sending is not working, but it reads as "Gmail is still refusing".
- **Reachability**: no input reaches it in the current code. Every failure inside an SMTP session is mapped to `MailDeliveryError`:
  - `_deliver` catches `Exception` around connect, setup, send and QUIT (`app/delivery/transports.py:71-88`).
  - `_prepare_headers` raises only `MailDeliveryError`, and it is idempotent: the probe mail already passed it on its quota attempt.
  - What remains is a future bug in `classify_smtp_error`/`StatusStore`/`_log`, `MemoryError`, or `asyncio.to_thread` after the executor has shut down (only during loop shutdown, where `aclose` drops everything anyway).
- **Severity**: fail-closed. No mail goes out, and nothing leaks: R1 holds, since only `exc_type` is logged. It is an availability problem that needs a restart, with the alert and the logs (`mail_failed kind=internal` at WARNING) pointing at it. **Not a blocker for this ticket. 🟡 follow-up (debt).**
- **Minimal fix (for the debt issue / MAIL-005a, which touches the dispatcher anyway)**:
  - In `_run`, as the first statement inside `with contextlib.suppress(Exception):` at `app/delivery/dispatcher.py:319`, add `self._resume()`. This treats an internal failure as a final `failed` outcome, the same as l.380 (Q65).
  - Add a test: script `[_fail("quota"), raise RuntimeError]`, then expect:
    - `m1` failed/internal,
    - `sending_state().kind == "ok"`,
    - alerts `[paused:quota, resumed:quota]`,
    - a new `submit` returns `"queued"`.
  - I checked this on the scratch copy: with the one line added, the full suite passes (1223 passed with the extra test) and the stuck state is gone.
  - Accepted cost: one possibly misleading `resumed` alert. If Gmail still refuses, the next mail opens a new pause with a new alert. That is the same trade-off already accepted for "transient exhausted" (impl-log Rework 2 audit).

### Acceptance criteria
- [x] AC1, AC1a, AC1b, AC2, AC2a, AC2b, AC2c, AC4, AC5, AC6, AC7, AC8: unchanged since attempt 1. The suite is green, and the attempt-1 evidence still holds.
- [x] AC1c / AC3 (one alert per pause and one on resume, probe-on-resume):
  - `test_transient_probe_keeps_pause`, `test_transient_probe_exhausted_resumes`, `test_transient_budget_resets_per_probe`, `test_suppressed_probe_resumes`, `test_repeat_quota_extends_pause_without_alert`.
  - `_resume()` call sites are only suppressed (l.363), sent (l.368) and final failed (l.380). A transient `continue` (l.379) keeps the pause.
- AC9 is slice 2 (MAIL-005a), so it is not reviewed here.
- Ming verification after merge: per plan.md (unchanged).

Scope: the 4 changed files (`app/delivery/dispatcher.py`, `docs/spec-v1.md`, `tests/test_delivery_pause.py`, impl-log) are in plan section A or `work/`. There are no out-of-plan files. Section B / MAIL-005a was not reviewed.

### Issues
#### Issue 1 — 🟡 should-fix (follow-up, not blocking) — availability
- **Where**: `app/delivery/dispatcher.py:318-325` (`_run` failure branch).
- **Expected**: Any final outcome of a probe ends the pause, so `submit` does not stay 503 with an empty queue.
- **Actual**: An internal exception during a probe leaves `_pause` set. `submit` is 503 `sending_paused` (`Retry-After: 30`) until restart, and `/v1/status` shows a rolling `paused_until = now + 30 s`. The path is not reachable from any input today (see the analysis above).
- **Fix instruction**: The orchestrator files a `debt` issue (`project:mail-service`) or folds it into MAIL-005a: add `self._resume()` at the start of the `suppress` block at l.319, plus the test described above. No change in this PR.

### Rules (CLAUDE.md)
No violations found.
- R1: no new log fields or alert content.
- R6: no new env names.
- R7: unchanged.
- R8: no other repos touched.

### Blockers from review agents
None. Appsec attempt 1 PASS with no 🔴; its 🟡1 is the same issue as reviewer attempt-1 🔴, fixed in rework 1.

### Nits (do not block)
- 💭 `sending_state` (`app/delivery/dispatcher.py:145-146`): when not overdue, `_remaining` reads the clock a second time.
  - If the deadline passes between the two synchronous reads (microseconds, no `await`), the result is `retry_after=30` with the stale `until_dt`, a few microseconds in the past.
  - This is harmless. To close it fully, pass the single `now` into `_remaining`.

### Follow-ups (out of scope)
- The debt issue for Issue 1 above, unless it is folded into MAIL-005a.
- Unchanged from attempts 1–2:
  - MAIL-005a before P5.
  - The Q74 debt issue and the ming-todo for the deployment health check (Q67) are orchestrator tasks.
- The PR is High tier (`app/**`). Ming reviews and merges, or gives the merge instruction under D19.
