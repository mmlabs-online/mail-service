Status: APPROVED (2026-12-07, Ming, Q63–Q75 defaults)

# Plan — MAIL-005: Pause sending on Gmail quota/auth errors, GET /v1/status and Zalo alert to Ming

Gate: `plan-approval` (P1, High paths `app/**`). Questions Q63–Q75 below are **non-blocking**: each has a
default, and the plan is written for those defaults. Ming approves the plan and answers (or accepts the defaults) in one round.

## Scope summary
Quoted from the scope sources:
- Spec §7.1: "`quota` (Gmail `550 5.4.5`) or `auth` → **pause all sending 1 h**, alert the admin (§7.3), new
  requests get `503 sending_paused`. Queued mail stays queued while the pause lasts (better than
  org-admin-api today, which drops it)." It also says: "Clean shutdown drains up to 5 s, then logs `mail_dropped reason=shutdown count=N`."
- Spec §7.3: "One alert per pause (not per mail), again when sending resumes." The channel is set by M12: "a Zalo message to Ming through a bot token held only by mail-service's deploy
  environment". The section ends: "Always also: `GET /v1/status`, `/health/ready` degraded, and a `mail_paused reason=quota` log line."
- Spec §6.1: "`503 sending_paused` + `Retry-After`, `details.reason` = `quota` \| `auth`". On keys it says: "A failed request (any error
  response) does not consume the key". On replays: "`200` same body | replay".
- Spec §6.2: "`GET /v1/status` | `{sending: "ok" \| "paused", reason?, paused_until?}` — any valid key".
- Spec §7.4: "`mail_queued|mail_sent|mail_retry|mail_failed|mail_paused id= type= app= attempt= smtp_code=` only."
  D2, D7 and D11 extend this list. The new events need D13 (Q68).
- Spec §8 lists the config keys `ALERT_ZALO_BOT_TOKEN` and `ALERT_ZALO_CHAT_ID` (M12). They already exist in `app/core/config.py:49-50` and in the production gate (l.114-115).
- M7: "**No daily cap** in mail-service. When Gmail refuses for quota, sending pauses and **the admin is told**".
  M8: "Queue **in memory** … a restart loses queued mail."
- Ticket technical notes (2026-12-05):
  - "ready-degraded must cover it".
  - "After a stray worker cancel the dispatcher is `_stopped` … ready/status must report it".
  - "add a test for `_drop`'s `status != "queued"` guard".
  - "A root log handler must reuse `_SafeFormatter` or set `propagate=False`". This plan adds no root handler (see Approach B3).
- MAIL-004 invariant (`app/modules/messages/router.py:71-73`, MAIL-004 plan l.391): "no `await` below this line". The pause check lives in the synchronous `Dispatcher.submit`, so the invariant holds.

## Split proposal
**Default (Q63): two PRs.** The full ticket is about 420 app lines plus about 850 test lines, which is more than one review cycle. The ticket's "Size S" is too low.

| Slice | Ticket | Content | Estimate |
|---|---|---|---|
| 1 | **MAIL-005** (this branch) | Quota classification tightening, pause state with probe-on-resume, alert seam (`AlertClient` protocol, fixed text templates, fire-and-forget task), 503 `sending_paused`, `GET /v1/status`, `/health/ready` degraded/stopped, drain skip, `_drop` guard test | ~280 app + ~550 test lines, commits 1–4 |
| 2 | **MAIL-005a** (new, depends on MAIL-005) | `ZaloAlertClient` over httpx, wiring in `create_app` and the lifespan, httpx log level and redaction, `ALERT_ZALO_*` hardening (chat id `SecretStr`, token charset) | ~140 app + ~300 test lines, commits 5–6 |

- Slice 1 meets every acceptance criterion with a fake alert client. Slice 2 makes the alert real. MAIL-005a must merge before P5 (the first production deploy). Until then production logs `alert_skipped reason=not_configured`.
- If Ming prefers one PR, commits 1–6 go on this branch unchanged.

Both slices are planned in full below. Rows marked **[S2]** belong to MAIL-005a.

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | A `quota` error pauses sending: no transport call for 1 h (fake clock), queued messages remain and are sent after | `tests/test_delivery_pause.py › test_quota_pauses_one_hour_then_sends_queue_in_order`: transport call times are recorded; there are none in `(t_fail, t_fail+3600)`; then m1 (the probe), m2 and m3 are sent in priority/FIFO order; records go `queued` to `sent` |
| 1a | `auth` behaves the same | `› test_auth_pauses_like_quota` |
| 1b | Mail is kept, not counted as failed (Q69) | `› test_quota_not_counted_in_transient_budget`, `› test_held_mail_stays_queued_with_last_error_kind` |
| 1c | Probe-on-resume (Q65) | `› test_repeat_quota_extends_pause_without_alert` (3 cycles), `› test_resume_after_probe_success`, `› test_new_outage_after_resume_alerts_again` |
| 2 | During the pause, new sends get 503 `sending_paused` with `Retry-After` | `tests/test_messages_api.py › test_sending_paused_503`: exact body `{"code":"sending_paused","message":"Sending is paused","details":{"reason":"quota"}}`, `Retry-After` an integer in `1..3600` equal to the remaining seconds |
| 2a | Replay and 409 stay before the 503; 422 wins; the key is not consumed | `› test_replay_200_while_paused`, `› test_conflict_409_while_paused`, `› test_invalid_data_422_while_paused`, `› test_too_large_422_while_paused`, `› test_paused_503_does_not_consume_key` (same key gets 202 after resume) |
| 2b | `GET /v1/status` | `tests/test_status_api.py`: `{"sending":"ok"}` exactly; paused `{"sending":"paused","reason":"quota","paused_until":"…Z"}`; 401 without a caller; 503 `service_unavailable` + `Retry-After: 30` when stopped (Q66); `Cache-Control: no-store` |
| 2c | `/health/ready` degraded while paused | `tests/test_health.py › test_ready_degraded_when_paused` (200, body exactly `{"status":"degraded"}`), `› test_ready_503_when_stopped` (stray worker cancel), `› test_ready_503_when_closing` |
| 3 | Exactly one alert per pause and one on resume, even with many queued messages | `test_delivery_pause.py › test_one_alert_per_outage_many_queued`: 50 queued mails, 3 re-quota cycles, then success; the fake client records exactly `[paused(quota), resumed]` |
| 4 | The alert text contains no recipient, data or SMTP reply text | `tests/test_alerts.py › test_alert_text_exact` (exact-string allowlist per event/reason). `test_delivery_pause.py › test_alert_never_carries_mail_content`: the quota comes from `FakeSMTP` with `SMTPDataError(550, b"5.4.5 … <SENTINEL addr>")`; recipient, subject and data sentinels are absent from the recorded `Alert`, its text, all logs, the status record, the 503 body and `/v1/status` |
| 5 | A failing Zalo call does not crash the worker or change the pause | `test_delivery_pause.py › test_failing_alert_keeps_pause_and_worker` (client raises), `› test_hanging_alert_does_not_block_worker_or_shutdown` (client hangs). **[S2]** `test_alerts.py › test_zalo_http_errors_are_swallowed` (500, timeout, connect error via `httpx.MockTransport`) |
| 6 | Quota classification tightening (security R-A) | `tests/test_delivery_transports.py › test_classification` new rows (see Tests) |
| 7 | Logs `mail_paused` / `mail_resumed` (+ D13 events) carry only allowed keys | `test_delivery_dispatcher.py › test_log_keys_whitelist` extended with `pause`, `resume`, `alert_failed` and `alert_skipped` scenarios |
| 8 | Shutdown during a pause: no 5 s drain, held and queued mail dropped, final records untouched | `test_delivery_pause.py › test_aclose_during_pause_skips_drain`, `› test_drop_skips_final_records_during_pause` (MAIL-003c S4) |
| 9 | **[S2]** Token never leaks | `test_alerts.py › test_token_sentinel_never_leaks` (root logger at DEBUG + `capsys`, httpx error text containing the URL), `› test_zalo_request_shape`, `test_main.py › test_httpx_loggers_quiet_and_redacted`, `test_config.py › test_alert_settings_hidden` |

`make check` must pass for both slices, and so must `docker build .`.

## Ming verification after merge
1. **M-3, extended (Q73), before P5:**
   - Check the Zalo Bot API host, path and payload against the official docs. Compare them with `ZALO_API_HOST`, `ZALO_SEND_PATH` and the JSON `{chat_id, text}` in `app/delivery/alerts.py`. If they differ, open a fix ticket.
   - Check that the production server can reach that host over HTTPS, with no proxy (Q71).
   - Put `ALERT_ZALO_BOT_TOKEN` and `ALERT_ZALO_CHAT_ID` in the production deploy env.
   - Confirm the token matches the startup charset check (Q72b). If it does not, the app refuses to start and names the key only.
   - Optionally, call the API yourself once from the server to confirm delivery (Q75).
2. **Deployment health check (Q67):**
   - Confirm that `mmlabs-online/deployment` restarts containers on `/health/live` only.
   - `/health/ready` returns 200 `degraded` during a pause, and 503 only when the dispatcher is stopped.
   - This is a ming-todo item. No change in that repo from this ticket (R8).
3. **Local (optional), after slice 1:** `make check`. The ticket's manual test, "force `quota` with a fake transport in local and watch `/v1/status`", is covered by `test_status_api.py › test_status_paused_then_ok_after_probe`. That test runs the real app with the lifespan and a fake transport, which a local `make dev` cannot inject.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/delivery/errors.py` | `_classify_code` (l.20-25): quota only when `code == 550`, the reply **starts** with `5.4.5` followed by whitespace or the end (`re.match(rb"\s*5\.4\.5(?=\s\|$)", reply)`), and the exception is `SMTPSenderRefused`/`SMTPDataError` (pass a `stage_ok: bool` from `classify_smtp_error` l.36-38). The reply stays a local boolean input, never stored | AC6, security R-A | **Yes** |
| `app/delivery/dispatcher.py` | Pause state, `SendingPaused`, `SendingState`, `sending_state()`, probe loop in `_process` (l.257-296, marker l.262), pause check in `submit` (l.90-146), alert tasks, drain skip in `aclose` (l.193-195), widened `_log` (l.298-325) | AC1–5, 8 | **Yes** |
| `app/delivery/alerts.py` (new) | S1: `Alert` dataclass, `AlertClient` Protocol, `alert_text()`. **[S2]** `ZaloAlertClient`, `AlertDeliveryError`, `build_alert_client()` | AC3–5, 9 | **Yes** |
| `app/core/errors.py` | `SendingPausedError(ServiceUnavailableError)`; `ErrorBody.code` doc + `sending_paused`; `details` doc: "an object for rate_limited and sending_paused" (l.154-170) | AC2, R7 | **Yes** |
| `app/modules/messages/router.py` | `except SendingPaused` (before `QueueFull`, l.127-145), raise `SendingPausedError` outside the handler; 503 description lists `sending_paused` | AC2 | **Yes** |
| `app/modules/status/__init__.py`, `app/modules/status/router.py` (new) | `GET /status` with `StatusOut`, `Depends(get_caller)`, `no-store`, 401/503 responses | AC2b | **Yes** |
| `app/api/v1.py` | `router.include_router(status_router)` (l.247-249) | AC2b | **Yes** |
| `app/modules/health/router.py` | `ready` (l.15-20): keep the `transport_configured` check; then stopped → 503, paused → 200 `{"status":"degraded"}` | AC2c | **Yes** |
| `app/main.py` | S1: `create_app(..., alert_client: AlertClient \| None = None)` passed to `Dispatcher(alert=…, app_env=…)`. **[S2]** `alert_client = build_alert_client(settings)` when not given; close it in `_lifespan` `finally` after `dispatcher.aclose`; `_configure_logging` sets `httpx`/`httpcore` to WARNING and adds `_TokenRedactFilter` to the `httpx` logger and the `mail-service` handler | AC3, 9 | **Yes** |
| `app/core/config.py` **[S2]** | `alert_zalo_chat_id: SecretStr \| None` (Q72a); `field_validator("alert_zalo_bot_token")` with charset `^[A-Za-z0-9:_-]{20,200}$` and a fixed message naming `ALERT_ZALO_BOT_TOKEN` (Q72b) | AC9, R6 | **Yes** |
| `tests/test_delivery_pause.py` (new) | Pause, probe, alerts, shutdown (fake clock, gated sleep, fake transport, fake alert client) | AC1, 3–5, 8 | No |
| `tests/test_delivery_dispatcher.py` | `test_not_retried` (l.287): drop `quota`/`auth` (they now pause). `_scenario` (l.481-565): quota/auth now `[fail, None]`, expect paused then sent. Add `pause`/`resume`/`alert_*` scenarios. `ALLOWED_KEYS` (l.478) += `until, repeat, event, http_status`. Whitelist prefix `mail_` or `alert_` (l.585) | Existing tests encode "quota → failed" | No |
| `tests/test_delivery_transports.py` | New classification rows (l.190-246) | AC6 | No |
| `tests/test_messages_api.py` | Paused 503, replay/409/422 ordering, key not consumed | AC2, 2a | No |
| `tests/test_status_api.py` (new) | `/v1/status` | AC2b | No |
| `tests/test_health.py` | Degraded, stopped and closing ready | AC2c | No |
| `tests/test_alerts.py` (new) | S1: exact text. **[S2]** Zalo client with `httpx.MockTransport`, leak sentinels | AC4, 5, 9 | No |
| `tests/test_main.py` **[S2]** | httpx loggers quiet and redacted, alert client closed in the lifespan, `create_app` builds none without settings | AC9 | No |
| `tests/test_config.py` **[S2]** | Chat id `SecretStr`, token charset, repr/validation-error leak | AC9 | No |

- `.env.example` needs no change: the names already exist, and `tests/test_env_example.py` guards them.
- No dependency change: `httpx>=0.28.1` is already a runtime dependency (`pyproject.toml:12`).

## Data model / migration
None. All state is in memory (M8, M11). The pause state is per process and is lost on restart.

## API contract
| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| POST | `/v1/messages` | unchanged | unchanged | **new** `503 sending_paused`, `Retry-After: <remaining s, 1..3600>`, `details: {"reason": "quota"\|"auth"}`. Order: auth → body → canonical/422 → replay 200 / 409 → compose 422/403/503 → build → submit: closed 503 → size 422 → **paused 503** → allowlist → enqueue / queue_full 503 | any valid key (stub until MAIL-006, D4) |
| GET | `/v1/status` (new) | — | `{"sending":"ok"}` or `{"sending":"paused","reason":"quota"\|"auth","paused_until":"<ISO 8601 UTC, Z>"}` (`response_model_exclude_none=True`), `Cache-Control: no-store` | 200, 401, 503 `service_unavailable` + `Retry-After: 30` when stopped/closing (Q66) | any valid key |
| GET | `/health/ready` | — | `{"status":"ok","transport":"ok"}` (unchanged) or `{"status":"degraded"}` while paused (no reason, no time) | 200, 503 when the transport is unconfigured or the dispatcher is stopped/closing | public |

## Tests to write
**Fakes:**
- `Timing`, reused from `test_delivery_dispatcher.py:64-80`.
- `GatedTiming`: sleeps of 60 s or more block on an `asyncio.Event` until the test releases them. This lets the test inspect state mid-pause.
- `FakeTransport` (script, l.50-62).
- `FakeAlertClient`: records `Alert`s, with `mode = ok | raise | hang`.
- `FakeSMTP` via `_mailpit()`, for real classification paths.
- `httpx.MockTransport` **[S2]**.

Sentinels:
- `SENTINEL` addr, subject and data from `test_delivery_dispatcher.py:29`.
- `SENTINEL-TOKEN-` + 30 safe characters **[S2]**.
- `SENTINEL-CHAT` **[S2]**.

| Test (file › name) | Covers |
|---|---|
| `test_delivery_transports.py › test_classification` new rows: `SMTPDataError(550, b"5.4.5 Daily user sending limit exceeded")` → quota; `SMTPSenderRefused(550, b"5.4.5 Daily …", FROM)` → quota; `SMTPDataError(550, b"5.7.1 blocked [45.4.5.12]")` → permanent; `SMTPDataError(550, b"5.7.1 id 125.4.5 x")` → permanent; `SMTPDataError(550, b"5.4.51 x")` → permanent; `SMTPResponseException(550, b"5.4.5 …")` (connect/HELO stage) → permanent; `SMTPRecipientsRefused({ADDRESS: (550, b"5.4.5 …")})` → permanent; `SMTPDataError(552, b"5.4.5 …")` → permanent | AC6 |
| `test_delivery_pause.py › test_quota_pauses_one_hour_then_sends_queue_in_order` | AC1 |
| `› test_auth_pauses_like_quota` | AC1a |
| `› test_held_mail_stays_queued_with_last_error_kind` (GatedTiming: m1 `queued`, `last_error_kind="quota"`, `attempts=1`) | AC1b |
| `› test_quota_not_counted_in_transient_budget` (script quota, transient, transient, None → sent, `attempts=4`; quota, transient×3 → failed after 3 transients) | Q69 |
| `› test_repeat_quota_extends_pause_without_alert` (quota ×4: pauses at t, t+3600, t+7200; `paused_until` and `Retry-After` move; alerts `[paused]` only; `mail_paused … repeat=1` ×3) | Q65 |
| `› test_resume_after_probe_success` (`mail_resumed`, alert `resumed` after `paused`, `sending_state().kind == "ok"`, `submit` accepts) | Q65, AC3 |
| `› test_resume_on_permanent_probe` (probe gets 550 5.1.1 → mail failed, pause ends, resumed alert) | Q65 rule "any answer but quota/auth" |
| `› test_new_outage_after_resume_alerts_again` | AC3 |
| `› test_one_alert_per_outage_many_queued` (50 queued, 3 cycles) | AC3 |
| `› test_submit_raises_sending_paused_mid_pause` (GatedTiming: `reason`, `retry_after` in 1..3600 = ceil(remaining)) | AC2 |
| `› test_paused_submit_does_not_enqueue_or_record` (queue size and status store unchanged; no `mail_queued`) | AC2, key not consumed |
| `› test_closed_beats_paused`, `› test_too_large_beats_paused`, `› test_paused_beats_queue_full` (queue at max) | Q64 order |
| `› test_failing_alert_keeps_pause_and_worker` (`mode=raise` with sentinel text: `alert_failed event=paused exc_type=…`, no sentinel, pause unchanged, mail sent after) | AC5 |
| `› test_hanging_alert_does_not_block_worker_or_shutdown` (`mode=hang`: queue still processed after the deadline; `aclose(0)` returns and cancels the task) | AC5 |
| `› test_alerts_are_ordered` (slow `paused` alert, fast `resumed`: delivered in order) | security R-E |
| `› test_alert_skipped_logged_once_without_client` | D13 `alert_skipped` |
| `› test_alert_never_carries_mail_content` (FakeSMTP quota reply quoting the sentinel recipient) | AC4, R1 |
| `› test_aclose_during_pause_skips_drain` (real `asyncio` time: `aclose(5.0)` during the pause returns in < 1 s; m1 + queued dropped; `mail_dropped reason=shutdown count=N`) | AC8 |
| `› test_drop_skips_final_records_during_pause` (pause with m1 held, m2/m3 queued; `store.update("m3", status="failed")`; `aclose` → m1, m2 `dropped`, m3 stays `failed`, `count=2`) | AC8, MAIL-003c S4 |
| `› test_stray_cancel_during_pause_reports_stopped` (`sending_state().kind == "stopped"`, records dropped) | ticket note |
| `test_delivery_dispatcher.py › test_log_keys_whitelist`, `› test_sentinel_never_leaks` (updated scenarios + new `pause`, `resume`, `alert_failed`, `alert_skipped`) | AC7, R1 |
| `test_messages_api.py › test_sending_paused_503` | AC2 |
| `› test_replay_200_while_paused`, `› test_conflict_409_while_paused` | AC2a |
| `› test_invalid_data_422_while_paused`, `› test_too_large_422_while_paused` | Q64 |
| `› test_paused_503_does_not_consume_key` | spec §6.1 |
| `› test_openapi_lists_sending_paused` (`ErrorBody.code` description contains `sending_paused`) | R7 |
| `test_status_api.py › test_status_ok_exact_body`, `› test_status_paused_body`, `› test_status_401_without_caller`, `› test_status_503_when_stopped`, `› test_status_no_store`, `› test_status_paused_then_ok_after_probe` (running app, gated pause, then release) | AC2b |
| `test_health.py › test_ready_degraded_when_paused`, `› test_ready_503_when_stopped`, `› test_ready_503_when_closing`, existing `test_ready_console_ok` unchanged | AC2c |
| `test_alerts.py › test_alert_text_exact` (parametrized: paused/quota, paused/auth, resumed; envs; fixed `resume_at` → `HH:MM ICT`) | AC4, Q70 |
| `test_alerts.py › test_alert_dataclass_fields_are_enums_only` (`Alert` field set == `{event, reason, resume_at}`) | AC4 by construction |
| **[S2]** `test_alerts.py › test_zalo_request_shape` (MockTransport: `POST`, scheme `https`, host `== ZALO_API_HOST`, path `/bot<token>/sendMessage`, empty query, JSON `{"chat_id","text"}` only, chat id not in the URL) | security R-C |
| **[S2]** `› test_zalo_no_redirect_follow` (302 → failure, the second host is never requested) | R-C |
| **[S2]** `› test_zalo_http_errors_are_swallowed` (500, `{"ok": false}` with 200, `ReadTimeout`, `ConnectError`): `AlertDeliveryError` with `http_status` int/None; the dispatcher logs `alert_failed event= http_status= exc_type=` and keeps the pause | AC5 |
| **[S2]** `› test_token_sentinel_never_leaks` (root logger `caplog.set_level(DEBUG)` on every logger incl. `httpx`/`httpcore`, `capsys`; handler raises `httpx.ConnectError(f"boom {request.url}")`; also a 500 whose body echoes `SENTINEL-CHAT`): no token or chat sentinel in any record, stdout or exception `str`/`repr`; `__cause__`/`__context__` None | AC9, R1 |
| **[S2]** `› test_token_not_stored_on_client` (`SENTINEL-TOKEN` not in `repr(client)` or in any `vars(client)` value other than the `SecretStr`) | R-C |
| **[S2]** `› test_client_settings` (`follow_redirects is False`, `trust_env is False` per Q71, timeout 5 s / connect 3 s) | R-C |
| **[S2]** `› test_build_alert_client_none_without_settings` | Q72c |
| **[S2]** `test_main.py › test_httpx_loggers_quiet_and_redacted` (levels ≥ WARNING; a WARNING record on `httpx` containing `/bot<SENTINEL>/` is formatted as `/bot***/`), `› test_lifespan_closes_alert_client` | AC9 |
| **[S2]** `test_config.py › test_alert_settings_hidden` (`repr(settings)` and a `ValidationError` contain neither sentinel), `› test_bad_token_charset_refused` (`"a/b?c#d"`, too short: message names `ALERT_ZALO_BOT_TOKEN` only), `› test_production_gate_still_requires_alert_keys` | Q72, R6 |

## Approach
### A. Slice 1 (MAIL-005)
**A1. Classification (`errors.py`, commit 1).**
- In `classify_smtp_error`, compute `stage_ok = isinstance(exc, (smtplib.SMTPSenderRefused, smtplib.SMTPDataError))` and pass it to `_classify_code(code, reply, stage_ok)`.
- Quota iff `stage_ok and code == 550 and _QUOTA_RE.match(reply)`, with `_QUOTA_RE = re.compile(rb"\s*5\.4\.5(?=\s|$)")`.
- `SMTPRecipientsRefused` keeps passing no reply, so it stays permanent.
- Nothing about the reply is stored (R1).

**A2. Pause state (`dispatcher.py`, commit 2).**
- `PAUSE_SECONDS = 3600.0`.
- Private `@dataclass _Pause(reason: Literal["quota","auth"], until_mono: float, until_dt: datetime)`.
- `self._pause: _Pause | None = None`.
- Public frozen `SendingState(kind: Literal["ok","paused","stopped"], reason, paused_until, retry_after)`. `sending_state()` is sync. `stopped` uses the same predicate as `submit` l.92, factored into `_accepting()`. `retry_after = min(3600, max(1, ceil(until_mono - clock())))`.
- `class SendingPaused(Exception)` with `reason` and `retry_after` and a fixed text. It is **not** a `QueueFull` subclass.

**A3. Worker (`_process`).** Replace `for attempt in range(...)` with a `while True` loop that keeps `attempt` (every transport call, reported in `attempts`) and `transient` (the budget, Q69):

```text
loop:
  if self._pause:                       # the single pause check (marker l.262)
      while (r := self._pause.until_mono - self._clock()) > 0: await self._sleep(r)
      # deadline passed: this attempt is the probe; state stays "paused" until its outcome
  pacing (unchanged); attempt += 1; send
  quota/auth -> status.update(attempts, last_error_kind=kind) (stays queued)
              -> new pause: set state FIRST, log mail_paused (WARNING, + until), alert(paused)
                 repeat (self._pause already set): extend both deadlines by 1 h, log mail_paused repeat=1, NO alert
              -> continue (same mail is the next probe; not requeued)
  any other outcome while self._pause set -> clear, log mail_resumed reason=…, alert(resumed)   (Q65)
  then the existing suppressed / sent / transient (index BACKOFF_SECONDS[transient-1]) / failed branches
```

- The held mail is the probe, so a pause can never be left with nothing to probe (no deadlock).
- The single worker sleeps through the pause, so no other mail reaches the transport. That makes "one alert per pause" hold by construction.

**A4. Alerts (`alerts.py` + dispatcher, commit 2).**
- `Alert(event: Literal["paused","resumed"], reason: Literal["quota","auth"] | None, resume_at: datetime | None)`. It is frozen, and its fields are enums and a datetime only, so mail content cannot reach it (AC4).
- `AlertClient` Protocol: `async def notify(self, alert: Alert) -> None` and `async def aclose(self) -> None`.
- `alert_text(alert, app_env) -> str` uses fixed templates (Q70) and ICT = `timezone(timedelta(hours=7), "ICT")`, so no tzdata is needed.
- In the dispatcher, `_alert(alert)`:
  - With no client: log `alert_skipped reason=not_configured` once per process.
  - Otherwise: `create_task(self._send_alert(alert))`, keep it in `self._alert_tasks: set`, and discard it in a done callback.
- `_send_alert`:
  - Runs `async with self._alert_lock:` (keeps the order), then `async with asyncio.timeout(10): await client.notify(alert)`.
  - On success: `alert_sent event=`.
  - On `Exception`: take the class name and the `http_status` attribute if it is an `AlertDeliveryError` (S2), `del exc`, then log `alert_failed event= http_status= exc_type=` outside the handler. It never touches `_pause`.
- `aclose` cancels and gathers `_alert_tasks` in its `finally`, after `_drop_all`.

**A5. `submit` (commit 2).** After the size check (l.103-104) and before the allowlist (l.105), add `if self._pause is not None: raise SendingPaused(...)`. This makes:
- closed beat paused,
- every 422 (`message_too_large`) beat paused, consistent with Q64,
- paused beat suppressed and queue_full.

`submit` stays sync, so the MAIL-004 invariant is untouched.

**A6. `aclose` (commit 2).** Run the `wait_for(self._queue.join(), timeout)` (l.193-195) only when `self._pause is None` (drain skip). The `_drop`/`_drop_all` guard is unchanged and is now tested.

**A7. `_log` (commit 2).**
- Widen `reason` to `Literal["shutdown","queue_full","quota","auth","not_configured"]`.
- Add the keyword fields `until` (ISO string), `repeat` (int), `event` (`paused|resumed`) and `http_status` (int).
- Values come only from code enums, the clock and `int`s, never from SMTP text or the request.

**A8. API (commits 3–4).**
- `SendingPausedError(reason, retry_after)` → 503, `details={"reason": reason}`, `headers={"Retry-After": str(retry_after)}`.
- In the router: `except SendingPaused as exc:` sets `outcome = "paused"` and copies `exc.reason` / `exc.retry_after` into locals; raise outside the handler, with `del mail`, following the existing pattern.
- Status router: `StatusOut(sending, reason, paused_until: AwareDatetime | None)`. Stopped → `ServiceUnavailableError("Service Unavailable", headers={"Retry-After": str(RETRY_AFTER_SECONDS)})`.
- Health: as in the API contract.
- `create_app` gains `alert_client=None` and passes `alert=` and `app_env=settings.app_env` to `Dispatcher`.

### B. Slice 2 (MAIL-005a)
**B1. `ZaloAlertClient(token: SecretStr, chat_id: SecretStr, app_env, *, transport: httpx.AsyncBaseTransport | None = None)`.**
- Module constants: `ZALO_API_HOST = "bot-api.zaloplatforms.com"` and `ZALO_SEND_PATH = "/bot{token}/sendMessage"` (unverified, Q73).
- One `httpx.AsyncClient(timeout=httpx.Timeout(5.0, connect=3.0), follow_redirects=False, trust_env=False, transport=transport)`. TLS verify stays on (the default).
- `notify`:
  - Builds the URL locally from `token.get_secret_value()` and asserts `httpx.URL(url).scheme == "https"` and `.host == ZALO_API_HOST`.
  - Posts `json={"chat_id": chat_id.get_secret_value(), "text": alert_text(alert, app_env)}`.
  - Never calls `raise_for_status`, and never reads or logs the body beyond `resp.json().get("ok") is False`, which is a failure.
  - httpx errors: record the class name and `del exc`; then raise `AlertDeliveryError(http_status=None, exc_type=name)` outside the handler (no `__context__` with the URL).
  - Non-2xx: raise `AlertDeliveryError(http_status=code)`. Its text is fixed.
- No retry (security R-E allowed one at most; zero keeps it simple).

**B2. `build_alert_client(settings)`.** Returns `None` unless both keys are set (staging and local optional, Q72c).

**B3. `_configure_logging`.**
- Set `logging.getLogger("httpx")` and `("httpcore")` to WARNING. httpcore's children inherit the level.
- Add `_TokenRedactFilter` to the `httpx` logger and to the `mail-service` handler. It rewrites `/bot[^/\s]+/` to `/bot***/` in `record.getMessage()` and sets `args=()`.
- No root handler is added, so the ticket's `_SafeFormatter`/`propagate` note is satisfied by not adding one. Record this in the impl-log.

**B4. Config.**
- `alert_zalo_chat_id: SecretStr | None`. The production gate's `not value` still works (`SecretStr("")` is falsy, and `env_ignore_empty`).
- The token charset validator runs only when the value is set. Its message is fixed (`hide_input_in_errors` already applies).

**B5. Lifespan.** `create_app` builds the client after the transport (fail fast) and stores it on `app.state.alert_client`. `_lifespan` `finally` awaits `alert_client.aclose()` after `dispatcher.aclose(...)`.

### Rules
- **R1:**
  - Alerts come from enums only.
  - Logs carry ids, enums, ints and exception class names.
  - The SMTP reply is used only as a boolean input.
  - The token is never on `self` as `str`, in a URL that is logged, or in an exception.
- **R5:** tests use fake transports, a fake alert client and `httpx.MockTransport`. `real_network_calls` (conftest l.107) still blocks sockets.
- **R6:** no new env names, and secrets go by name only.
- **R7:** the one envelope.
- **R8:** the deployment health-check confirmation and the Zalo egress are ming-todo items, not edits here.

## Commit sequence
1. `MAIL-005: quota only on a leading 5.4.5 at MAIL FROM or DATA` (`errors.py`, transports tests)
2. `MAIL-005: pause sending on quota/auth with probe-on-resume and one alert per outage` (`dispatcher.py`, `alerts.py` S1 part, `test_delivery_pause.py`, `test_alerts.py` text, dispatcher test updates)
3. `MAIL-005: 503 sending_paused on POST /v1/messages` (`core/errors.py`, messages router, API tests)
4. `MAIL-005: GET /v1/status and degraded /health/ready` (status module, `v1.py`, health router, `main.py` seam, status/health tests)
5. **[S2]** `MAIL-005a: Zalo alert client` (`alerts.py`, `test_alerts.py`)
6. **[S2]** `MAIL-005a: wire Zalo alerts, quiet and redact httpx logs, harden ALERT_ZALO_* settings` (`main.py`, `config.py`, main/config tests)

## Mutation list (reviewer)
| Mutation | Must fail |
|---|---|
| Remove the pause check at the top of the loop | `test_quota_pauses_one_hour_then_sends_queue_in_order` |
| Clear the pause at the deadline instead of on the probe outcome | `test_repeat_quota_extends_pause_without_alert` |
| Alert on every repeat pause | `test_one_alert_per_outage_many_queued` |
| Requeue the held mail instead of probing with it | `test_quota_pauses_…_in_order` (order), `test_held_mail_stays_queued…` |
| Count quota toward `MAX_ATTEMPTS` | `test_quota_not_counted_in_transient_budget` |
| Move the `submit` pause check before the size check | `test_too_large_beats_paused`, `test_too_large_422_while_paused` |
| Move the pause check into the router before the replay lookup | `test_replay_200_while_paused`, `test_conflict_409_while_paused` |
| `store.put` before `submit` / on 503 | `test_paused_503_does_not_consume_key` |
| `Retry-After` = `RETRY_AFTER_SECONDS` | `test_sending_paused_503` |
| `await` the alert in the worker | `test_hanging_alert_does_not_block_worker_or_shutdown` |
| Drop the `except Exception` in `_send_alert` | `test_failing_alert_keeps_pause_and_worker` |
| Set the pause after scheduling the alert, or let the alert touch `_pause` | `test_failing_alert_keeps_pause_and_worker` |
| Remove the alert lock | `test_alerts_are_ordered` |
| Revert to the `b"5.4.5" in reply` substring | `test_classification` (IP rows) |
| Accept quota at any stage | `test_classification` (`SMTPResponseException` row) |
| Always drain 5 s in `aclose` | `test_aclose_during_pause_skips_drain` |
| Remove `status != "queued"` in `_drop` | `test_drop_skips_final_records_during_pause` |
| Ready 503 while paused, or `reason` in the ready body | `test_ready_degraded_when_paused` |
| `/v1/status` `sending: "stopped"` | `test_status_503_when_stopped` |
| **[S2]** `raise_for_status()` / `str(exc)` in the log | `test_token_sentinel_never_leaks` |
| **[S2]** `follow_redirects=True` | `test_zalo_no_redirect_follow` |
| **[S2]** `trust_env=True` | `test_client_settings` |
| **[S2]** httpx logger left at INFO, or the filter removed | `test_httpx_loggers_quiet_and_redacted` |
| **[S2]** Store the URL/token string on `self` | `test_token_not_stored_on_client` |
| **[S2]** Chat id in the query string | `test_zalo_request_shape` |
| **[S2]** `alert_zalo_chat_id: str` | `test_alert_settings_hidden` |

## Specialist input used
**api-platform-engineer, adopted:**
- Pause in `Dispatcher` with both deadlines computed once.
- `sending_state()`, cleared only by the worker.
- The held mail as the probe, and `while` instead of `for`.
- 503 raised from `submit` (Q64), with replay 200 and 409 before it.
- `/v1/status` returns 503 when stopped (Q66).
- Ready 200 degraded, 503 when stopped.
- Fire-and-forget alert tasks with strong references.
- No `raise_for_status`, httpx loggers at WARNING.
- Drain skip.
- The `_drop` guard test.
- The Zalo URL as a constant plus an M-3 check.

**api-platform-engineer, adapted:**
- The pause check sits **after** the size check, not before it, so every 422 wins (still before queue_full).
- Resume at the deadline (its Q5) is **rejected** in favour of security R-B (Q65).

**security-architect, adopted:**
- R-A tightening.
- R-B probe-on-resume with silent extension (Q65). The per-process cap is offered, default off.
- R-C hardening: host constant, local URL, no redirects, `trust_env=False` (Q71), redacting filter, chat id `SecretStr` (Q72a), token charset (Q72b).
- R-D fixed templates with exact-string tests.
- R-E state before alert, ordered alerts, cancelled on close.
- R-F minimal ready body.
- R-G events: D13 (Q68).
- R-I sentinel leak tests.
- Risk 1 → debt issue (Q74).

**security-architect, rejected:**
- R-F "check the pause before compose" (Q64: the 422 is more deterministic for callers, and compose is bounded by the 64 KiB cap). It gains no security property, since the caller is already authenticated.
- R-F `sending: "stopped"` (Q66: keeps the spec enum).
- R-D "Queued: <n>" in the text: kept out by default (Q70), as it is minimal and not asked for.

## Assumptions
- The pause, its deadline and the alert dedup are per process and are lost on restart (M8). A restart during an outage starts with an empty queue, so it re-pauses, and re-alerts, only when the next accepted mail hits quota.
- The pause ends on any probe outcome other than quota/auth: sent, permanent, transient after its retries, or worker-time suppressed (Q65). This avoids a pause that never ends with nothing left to probe.
- A type refused by compose for missing origins (D12) still answers 503 `service_unavailable` during a pause. Compose runs before `submit`.
- `attempts` in `GET /v1/messages/{id}` counts every transport call, quota probes included (Q69).
- Gmail returns `5.4.5` at MAIL FROM or DATA (`SMTPSenderRefused`/`SMTPDataError`), which matches public smtplib reports. If Gmail answered at RCPT, the mail would be classified permanent. That is unchanged from today, is unverifiable without a real outage, and is listed under risks.
- The 454 `Too many login attempts` reply comes as `SMTPAuthenticationError`, so it pauses for 1 h as `auth`. This is accepted (security F1b).
- Hotspots:
  - The only other open ticket is MAIL-007c (REVIEW, PR #24). It touches `app/registry/model.py` and `app/render/compose.py`, so there is no overlap.
  - MAIL-012 and MAIL-013 (BACKLOG) touch the messages router and `core/errors.py`, so expect a rebase if they run first.
- `.env.example` was not read (deny rule). Its names are guarded by `tests/test_env_example.py`, and none change.
- Slice 1 production wiring has no alert client, so it logs `alert_skipped reason=not_configured`. MAIL-005a must merge before P5.

## Blocking questions
None blocking. These are questions for Ming with defaults, and the plan follows the defaults:

63. **Split into two PRs?** Why: the work is ~420 app + ~850 test lines, more than one review cycle. **Default: yes.** MAIL-005 = slice 1 (commits 1–4). The orchestrator creates MAIL-005a = Zalo client (commits 5–6), which depends on MAIL-005 and is needed before P5.
64. **Where does the 503 `sending_paused` go?**
    - Why: in `submit` (api-platform), 422s still win and the check is atomic with the enqueue. A pre-check before compose (security) saves compose work but turns a 422 into a 503 while paused.
    - **Default: in `Dispatcher.submit`.** Order: closed → `message_too_large` 422 → `sending_paused` → allowlist → enqueue/queue_full.
    - Either way, replay 200 and 409 come before it, and a 503 never consumes the key.
65. **When does sending count as resumed?**
    - Why: the spec-literal reading resumes at the 1 h deadline with an alert. During a daily-quota outage that gives about 2 alerts per hour for up to ~24 h.
    - **Default: probe-on-resume (security R-B).** At the deadline the held mail is sent as a probe:
      - any answer other than quota/auth ends the pause, with `mail_resumed` and one resumed alert;
      - a repeated quota/auth extends the pause by 1 h, logs `mail_paused … repeat=1`, and sends **no** alert.
    - No per-process alert cap. Option: cap at 6 alerts per process per 24 h with `alert_skipped reason=cap`.
66. **What does `/v1/status` return when the dispatcher is stopped?** Why: a third enum value breaks strict clients and changes spec §6.2. **Default: 503 `service_unavailable` with `Retry-After: 30`.** The enum stays `ok|paused`.
67. **`/health/ready` while paused?** Why: both consults agree, but it relies on the deploy restarting only on `/health/live`. **Default: 200 `{"status":"degraded"}`** (no reason, no time), and 503 only when stopped or closing. Add a ming-todo item to confirm the deployment health check.
68. **D13 addendum to D2/D7/D11 for the new log events?** Why: D2 limits events and fields. **Default: yes, same rules** (never a message text, address, data, reply, URL or token):
    - `mail_paused` (+ `reason`, `until`, `repeat`), WARNING.
    - `mail_resumed reason=`, INFO.
    - `alert_sent event=`, INFO.
    - `alert_failed event= http_status= exc_type=`, WARNING.
    - `alert_skipped reason=not_configured` (once per process), INFO.
69. **Do quota/auth attempts count toward the 3-attempt transient budget?** Why: if they do, a mail held through 3 pauses would fail. **Default: no.** `attempts` still counts every transport call.
70. **Alert wording?** Why: these are fixed templates, tested by exact string. **Default:**
    - `[mail-service <env>] Sending paused: Gmail daily quota reached. Queued mail is kept. Next try about HH:MM ICT.`
    - The auth variant replaces the reason with `Gmail login refused (check SMTP_PASSWORD).`
    - `[mail-service <env>] Sending resumed.`
    - No queue count.
71. **Zalo client `trust_env`?** Why: `True` would send the token-bearing URL through any environment proxy or `.netrc`. **Default: `trust_env=False`.** Ming confirms in M-3 that the production server reaches the Zalo host directly.
72. **`ALERT_ZALO_*` hardening:**
    - (a) `alert_zalo_chat_id` → `SecretStr`. It is not a secret, but it identifies Ming. **Default: yes.**
    - (b) Token charset check `^[A-Za-z0-9:_-]{20,200}$` at startup, with an error that names the key only. **Default: yes.** Ming adjusts it in M-3 if the real token format differs.
    - (c) Alerts are optional outside production, and `alert_skipped` is logged once. **Default: yes.**
73. **The Zalo API URL and payload are unverified** (`bot-api.zaloplatforms.com/bot<token>/sendMessage`, JSON `{chat_id, text}`). **Default: keep it as a module constant**, tested only with `httpx.MockTransport`. Extend M-3: Ming verifies the docs and egress before P5. This is not a blocker.
74. **Debt issue for per-app quota exhaustion?** Why: any app with `mail:send` can burn the shared daily Gmail quota and pause every app, and M7 has no caps. **Default: yes.** Open a workspace `debt` issue (`project:mail-service`): per-app soft cap or 429 after v1. No change in this ticket.
75. **Alert self-test command?** Why: without one, the Zalo path is first exercised in a real outage. **Default: no**, to stay in scope. Ming makes one manual call from the production server as part of M-3. Option: a `python -m app.delivery.alerts selftest` that sends a fixed `Alert test.` text.

## Risks (top)
1. **Token leak** through the httpx INFO line, exception text or `raise_for_status`. Mitigated in B1/B3 and by the sentinel tests (S2).
2. **Restart on ready.** If the deploy restarts on non-2xx `/health/ready`, a 503 would lose the queue. Mitigated by 200 `degraded` (Q67) plus the ming-todo confirmation.
3. **Unverified Zalo API** (host, token placement, error shape, token charset). The wrong guess fails silently as `alert_failed`, or at startup on the charset check. Covered by M-3 (Q72b, Q73).
4. **Shared-quota DoS by one app** (M7, accepted). Covered by the debt issue (Q74).
5. **Quota reply at RCPT stage** would be classified permanent, not paused. This is unchanged from today and cannot be verified without a real outage.
6. **A held probe blocks newer high-priority mail** during an outage. This is acceptable: nothing can be sent anyway.
