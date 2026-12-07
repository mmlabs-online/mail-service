# Security review (appsec-engineer): MAIL-005

## Attempt 1

Scope: `git diff origin/main...HEAD` on `ticket/MAIL-005` @ `47799f5`, draft PR mmlabs-online/mail-service#25. This is slice 1 only (plan section A): the Gmail quota/auth pause with probe-on-resume, 503 `sending_paused`, `GET /v1/status`, `/health/ready` degraded, and the `AlertClient` Protocol, which has no real client yet. The Zalo client (MAIL-005a) is out of scope.

Inputs: ticket, plan (A), consult-security-architect (R-A to R-I), impl-log, D2/D7/D11/D13, spec §6.1, §6.2, §7.1, §7.3, and project rules R1–R8.

Checks: `make check` in the worktree gave **1218 passed, 1 xfailed**. I wrote one throwaway probe test (a transient error on the probe, see 🟡1), ran it, and deleted it. The worktree is clean. I read no `.env*` or secrets, and I did not dump the environment.

## Verdict: **PASS** (no 🔴, one 🟡)

### Information leaks
I found no leak paths.
- **SMTP reply text** is only matched as a boolean (`errors.py:23,27`). It is never stored, logged or returned.
- **`Alert`** holds only enums and a datetime (`alerts.py:15-19`), and `alert_text` uses fixed templates.
- **`alert_failed`** logs only `type(exc).__qualname__` and an int `http_status`, and the exception is `del`'d (`dispatcher.py:419-423`).
- **`mail_paused` / `mail_resumed`** carry only `reason`, `until` and `repeat`, which matches D13.
- **503 `sending_paused` body** is exactly `{code, message, details:{reason}}`.
- **`GET /v1/status`** has `response_model_exclude_none=True` on `StatusOut`. It returns only `sending`, `reason` and `paused_until`: no smtp_code, no queue depth, no app that triggered the pause.
- **`/health/ready`** (public) returns only `{"status":"degraded"}`, with no reason or time.

### Authentication on `/v1/status`
It uses `Depends(get_caller)`, the same as the other `/v1` routes, so until MAIL-006 it is local/test only (D4). Spec §6.2 says "any valid key", and that is correct: callers need it to show "mail paused", and it holds nothing app-specific. It sets `Cache-Control: no-store`.

### Abuse paths
- **Triggering a pause.**
  - Quota requires a 550 whose reply *starts* with `5.4.5`, and only at MAIL FROM or DATA (`errors.py:23,44`). An IP or id that contains `5.4.5` does not match.
  - RCPT refusals carry no reply, so they are always transient or permanent.
  - `auth` only comes from `SMTPAuthenticationError` at login, before any caller content is sent.
  - A caller cannot cause a pause except by using up the shared quota, which M7 accepts (follow-up below).
- **Bypassing the pause.** The `submit` check (`dispatcher.py:158-159`) runs before the allowlist and the enqueue. The worker is the single sender and sleeps through the pause (`:329`). No other path reaches the transport.
- **Idempotency.**
  - Replay 200 and 409 are decided before the pause check. The key store is scoped by `caller.app_key`, so the paused 503 reveals nothing across apps, and inside an app it behaves exactly as when not paused.
  - The paused 503 does not store the key (`messages/router.py:154-156`, tested).
- **Queue growth while paused.** `submit` refuses, so nothing new is enqueued. The held probe is the only mail in flight, and its status record stays `queued`, so it is never evicted.

### DoS
- The pause wait is bounded: 1 h a cycle, monotonic clock.
- Each alert `notify` has a 10 s timeout inside the lock (`:413-417`). Alerts run in tasks the worker does not await, so they never block it. There are at most 2 alerts per outage, so the lock queue is bounded.

### Fail-closed behaviour
- `aclose` sets `_closing` first, so `submit` raises `DispatcherClosed`.
- During a pause, `aclose` skips the drain, cancels the worker and drops held and queued mail.
- After a stray cancel, the state is `stopped`: `/v1/status` returns 503 and ready returns 503.

## Findings

- 🟡 **1. A transient error on the probe ends the pause while the quota is still used up. Each such error gives a false "resumed" alert and a fresh "paused" alert.** `app/delivery/dispatcher.py:352-353` (the resume runs before the transient branch at `:362`).
  - **What happens.** `_resume()` runs on *any* kind except quota/auth, including the *first* transient (for example an `OSError`, a 421 at connect, or a network blip). Then the backoff retry hits 5.4.5 again and starts a new pause with a new alert.
  - **Reproduced** with the existing harness. The script `[quota, transient 421, quota, sent]` produced alerts `['paused:quota', 'resumed:quota', 'paused:quota', 'resumed:quota']`. The expected result is `['paused:quota', 'resumed:quota']`.
  - **Risk.**
    - This brings back the alert storm that consult F3 / R-B and AC3 ("exactly one alert per pause and one on resume") were meant to close, here during network flakiness in a quota outage.
    - It tells Ming "Sending resumed" when it did not resume.
    - It also opens `submit` for the backoff window, which can be up to `BACKOFF_SECONDS[0]`.
  - **Plan deviation.** Plan Assumptions (plan.md l.348) say the pause ends on "transient *after its retries*". The impl-log does not record this deviation.
  - **Fix.**
    - Do not resume on a transient that will be retried.
    - In `_process`, move `if self._pause is not None: self._resume()` so it runs only on the terminal outcomes: suppressed, sent, and the final `failed`. In other words, after the `if kind == "transient" … continue` block, plus in the suppressed and sent branches.
    - Leave the transient backoff with the pause still set. Its deadline has already passed, so the loop's pause check is a no-op and the retry proceeds as the next probe.
  - **Test to add:** `test_transient_probe_keeps_pause`, with script `[quota, transient, quota, None]`. Expect alerts `[paused:quota, resumed:quota]`, `mail_paused … repeat=true` once, and `submit` raising `SendingPaused` during the transient backoff.
- 💭 **2. `Retry-After: 1` and a past `paused_until` while the probe is running.** `dispatcher.py:132-133` (`_remaining` floors at 1 once `until_mono` has passed). During pacing and the probe's SMTP call, which can last up to the SMTP timeout, every rejected caller is told to retry in 1 s, and `/v1/status` shows a `paused_until` in the past.
  - Harmless for confidentiality. It invites tight retry loops from callers that honour `Retry-After`.
  - **Fix (optional):** when `until_mono <= clock()`, return `RETRY_AFTER_SECONDS` (30).
- 💭 **3. Alert shutdown is bounded only by client behaviour.** `dispatcher.py:266-270` `_cancel_alerts` awaits `gather` with no timeout. Also, no code calls `AlertClient.aclose()` (`app/main.py` lifespan).
  - Safe with the slice-1 seam (no client).
  - **For MAIL-005a:**
    - Bound the gather with `asyncio.wait_for(…, timeout)` so a client that swallows `CancelledError` cannot hang shutdown. The same swallow would also defeat `asyncio.timeout` in `_send_alert`.
    - Call `client.aclose()` in the lifespan after `dispatcher.aclose()`.
- 💭 **4. Public `/health/ready` shows when sending is degraded** (any outage is visible through the tunnel). This was accepted in Q2/Q67, and the body carries no reason or time. No change.
- 💭 **5. `auth` covers Gmail `454 4.7.0 Too many login attempts`,** so a throttling event costs 1 h. This is accepted (consult F1b, plan Risks). No change.

## Consult recommendations: status in slice 1
- **R-A:** done.
- **R-B:** done, apart from 🟡1.
- **R-D:** done; the exact-text test is in `test_alerts.py`.
- **R-E:** done. The state is set before the alert, the alert runs in its own task with a lock and a timeout, and `aclose` cancels the alert tasks.
- **R-F:** done.
- **R-G:** done, per D13.
- **R-H:** done.
- **R-C and the token and chat-id parts of R-I:** MAIL-005a.

## Follow-ups (out of scope)
- **MAIL-005a** must cover: R-C hardening (host constant, `trust_env=False`, no `raise_for_status`, redaction filter on the `httpx`/`httpcore` loggers, `alert_zalo_chat_id` as `SecretStr`), 💭3, and the token-sentinel leak tests. Merge it before P5.
- **Q74 / consult Risk 1:** one app can use up the shared Gmail quota for every app (M7 accepted). Confirm that the workspace `debt` issue (`project:mail-service`) exists; this is an orchestrator task.
- **Ming:** confirm that the deployment health check treats a 200 `degraded` as healthy (Q67 ming-todo).
