

MAIL-005 consult (api-platform-engineer, read-only). I wrote no files. I did not read `.env*` or `~/.config`. I could not check `.env.example` or `tests/conftest.py`; `.env.example` hit a deny rule.

## Findings

Code facts from the repo at `/home/user/wt-MAIL-005`:
- **Transports:** they live in the single file `app/delivery/transports.py`, not a package. `Transport.send(mail)` raises `MailDeliveryError(kind, smtp_code)`, and the kinds already include `quota` and `auth`.
- **Dispatcher:** `Dispatcher._process` has a `# MAIL-005: the single pause check goes here.` marker at the top of the attempt loop.
  - Today `quota` and `auth` fall through to `failed`.
  - The dispatcher already injects `clock`, `sleep` and `now`, so a fake-clock test needs no new seam.
  - `submit()` is synchronous. It checks closed, duplicate, size, then the allowlist, and only then `put_nowait`.
- **`POST /v1/messages`:** the MAIL-004 invariant is "no `await` after `read_json_body`".
  - The order is canonical JSON, then `store.get` (409 or 200 replay), then `compose`, then `build_email`, then `dispatcher.submit`, then `store.put`.
  - `store.put` only runs after a successful submit. A 503 therefore does not consume the key, which matches spec §6.1.
  - `DispatcherClosed` already maps to a generic 503 `service_unavailable` with `Retry-After: 30`.
- **`/health/ready`:** it only checks `settings.transport_configured`. That 503 branch is dead after MAIL-003c (fail fast at startup), as the ticket says. It does not look at the dispatcher at all, so a `_stopped` worker still reports ready.
- **Errors:** `AppError` supports `headers`, and `ServiceUnavailableError` and `QueueFullError` are the template to copy. `ErrorBody.code` has a doc string that lists the codes, and its `details` doc says "object for rate_limited, otherwise null". Both need updating.
- **Config:** `alert_zalo_bot_token` (`SecretStr | None`) and `alert_zalo_chat_id` already exist and are required by the production gate. No settings work is needed.
- **Auth and routing:** `get_caller` is the auth dependency, and any valid caller is "any valid key". `build_v1_router` mounts the sub-routers. There is no `/v1/status` yet.
- **Logging:** `Dispatcher._log` has `reason: Literal["shutdown","queue_full"]`. D2, D7 and D11 list the allowed log events and fields. `mail_paused`, `mail_resumed` and an alert-failure event are not in them yet.
- **Shutdown:** `aclose` waits up to 5 s on `queue.join()`. During a 1 h pause that wait always times out.

## Recommendations

**1. Pause state (AC1, AC2)**
- Keep it inside `Dispatcher` as a private `_pause: _Pause | None`. It holds `reason` (`quota|auth`), `until_mono` and `until_dt`.
- Compute both deadlines once, at pause time: `until_mono = clock() + PAUSE_SECONDS` and `until_dt = now() + 3600 s`, with `PAUSE_SECONDS = 3600.0`.
- Expose a read-only sync `sending_state()`. It returns a frozen dataclass: `kind: ok | paused | stopped`, `reason`, `paused_until` and `retry_after`. `retry_after` is `max(1, ceil(until_mono - clock()))`.
- `stopped` means `_closing`, `_stopped`, or `_worker` done. This is the same predicate `submit` already uses for `DispatcherClosed`, so factor it into one `_accepting` helper.
- The state is cleared only by the worker, when it wakes at the deadline. Do not derive "paused" from a clock comparison. Status, the 503 and ready then all agree.
- Do not use a module global. The state is per process, which is fine for the in-memory queue.

**2. Worker behaviour: keep the queue, resume after 1 h**
- Change `for attempt in range(...)` to a `while`, so a quota or auth failure does not consume the transient retry budget.
- On `kind in ("quota","auth")`:
  - Update the record with `last_error_kind=kind`. The status stays `queued`, so `GET /v1/messages/{id}` shows queued plus `quota`.
  - Log `mail_paused`.
  - Set `_pause` and schedule the alert.
  - Wait with `while (r := until - clock()) > 0: await sleep(r)`. The loop tolerates a fake sleep that wakes early.
  - Then clear the state, log `mail_resumed`, schedule the resume alert, and `continue` with the same mail. The held mail is the probe and nothing is requeued.
- The one pause check goes at the top of the attempt loop, where the marker is. It should be a no-op unless `_pause` is set.
- Exactly one alert per pause holds by construction. The single worker sleeps in the pause and never calls the transport meanwhile, so 500 queued mails cannot cause 500 alerts. Test this with 20 or more queued mails.
- Trade-off: the held mail is "in flight", so a later high-priority mail waits behind it. That is acceptable for a 1 h outage.
- `aclose` and `_on_worker_done` already drop the in-flight and queued mail (`_in_flight` is set during the pause). Add one improvement: skip the `queue.join()` drain when `_pause` is set. It can never finish, and it saves 5 s on every deploy during a pause.
- Add the test MAIL-003c S4 asked for. Close or cancel during a pause drops the held and queued mails with `mail_dropped reason=shutdown count=N`. A record that is already final is not re-marked by `_drop`'s `status != "queued"` guard.

**3. `POST /v1/messages` and the 503**
- Add `SendingPausedError(ServiceUnavailableError)` with `code="sending_paused"`, message "Sending is paused", and `details={"reason": "quota"|"auth"}`. This is an object, so update the `ErrorBody.details` doc.
- The header is `Retry-After: <remaining seconds>` (integer, at most 3600). Do not reuse `RETRY_AFTER_SECONDS = 30`.
- Add `sending_paused` to the `ErrorBody.code` doc and to the `503` description in OpenAPI.
- Raise a new `SendingPaused(reason, retry_after)` from `Dispatcher.submit`, as the first check after the closed check. Do not put it in a way that makes it a `QueueFull` subclass.
  - It sits before the duplicate, size, allowlist and `put_nowait` checks. During a pause the queue can fill to 1000, and callers should still see `sending_paused`, not `queue_full`.
  - `submit` is sync, so the check and the enqueue are atomic. The MAIL-004 no-await invariant is untouched, and there is no new await anywhere.
  - In the router, add `except SendingPaused` before `except QueueFull`, and use the same `outcome` string pattern with `del mail`. Raise the error from the `outcome` block, not inside the `except`, as the existing code does.
- **Replay while paused should still return 200.** The ordering is auth, body, canonical, replay or 409, then compose and validation, then submit (503).
  - A replay means the mail was already accepted and is queued, so 200 is truthful. A 503 would make the caller think the mail was lost and send a new key, which duplicates it.
  - 409 stays before 503 for the same reason.
  - A new request with a bad body gets 422 even while paused, which is more deterministic for callers.
  - The cost is that compose runs while paused. That work is bounded by the 64 KiB body cap and the rate limits.
  - A cheaper alternative is a pre-check after the replay lookup and before compose. It would turn 422 into 503 while paused, so I do not recommend it. If chosen, keep the `submit` check as well.
- A 503 does not call `store.put`, so the key is not consumed (spec §6.1). Add a test: 503 during the pause, then the same key succeeds after the pause with 202.

**4. `GET /v1/status` (spec §6.2)**
- Add `app/modules/status/router.py`, mounted in `build_v1_router`. Use `Depends(get_caller)`, which gives any valid key. Set `Cache-Control: no-store`.
- Add `StatusOut` with `sending: Literal["ok","paused"]`, `reason: Literal["quota","auth"] | None` and `paused_until: AwareDatetime | None`. Use `response_model_exclude_none=True`, so `ok` returns exactly `{"sending":"ok"}`. Datetimes are ISO 8601 UTC with a `Z`.
- Declare 401 and 503 responses with `ErrorEnvelope`.
- **Stopped dispatcher:** do not add a third enum value like `"stopped"`, because strict clients would break. Answer 503 `service_unavailable` with `Retry-After: 30`, the same as `POST` does today. Then `sending` stays exactly the spec's two values.
- The reason and `paused_until` are visible only to authenticated callers. Spec §6.2 chose this deliberately.

**5. `/health/ready` degraded**
- Keep HTTP 200 while paused, with body `{"status":"degraded","transport":"ok","sending":"paused"}`.
  - Return 200, not 503. If the deploy health check restarts on a non-2xx ready, a pause would kill the process and lose the queued mail, defeating the ticket.
  - Do not put `reason` or `paused_until` in this unauthenticated body. Operators see the reason via the log, the alert and `/v1/status`.
- When the dispatcher is stopped, return 503 `service_unavailable`. That is the real "not ready" case, and it replaces the dead `transport_configured` branch's role. Keep the `transport_configured` check as defence in depth.
- Test the state `ok`, `paused` and `stopped`. For stopped, cancel the worker the way the existing MAIL-003c test does.
- Ask the deployment repo owner (a ming-todo item) to confirm the health check uses `/health/live` for restarts. Do not edit that repo (R8).

**6. Alert client (AC3, AC4, AC5; R1, R6)**
- Add `app/delivery/alerts.py`:
  - `class AlertClient(Protocol): async def notify(self, event: Literal["paused","resumed"], reason: Literal["quota","auth"] | None) -> None`.
  - `ZaloAlertClient(token: SecretStr, chat_id: str, *, client: httpx.AsyncClient | None = None)`. It builds the text from fixed templates only. The input is just the event, the reason enum and the resume time (UTC `HH:MM`), plus `APP_ENV` if wanted. A recipient, mail data or SMTP text cannot reach it, because the interface does not accept them.
  - `build_alert_client(settings) -> AlertClient | None`. It returns `None` when the token or chat id is unset, which only happens outside production, since the production gate already requires both. `None` means no alert and no error.
- HTTP details:
  - One `httpx.AsyncClient` with `Timeout(5.0, connect=3.0)`, `follow_redirects=False`, and no retries. Close it in the lifespan `finally`.
  - Check `resp.status_code` manually. Do not call `raise_for_status()`, because httpx error text includes the URL, and the token is in the URL path for the Zalo bot API.
  - Never log the response body or the exception text. Log `alert_failed event=paused exc_type=<Class>` or `status=<int>`.
  - Wrap the call in `asyncio.timeout(10)` as a belt-and-braces bound.
- **Token in logs:** httpx logs `HTTP Request: POST https://…/bot<TOKEN>/…` at INFO. Set `logging.getLogger("httpx").setLevel(logging.WARNING)` (and `httpcore`) in `_configure_logging`. Test it with `caplog`.
- Fire-and-forget in the dispatcher: `_alert(event, reason)` does `t = asyncio.create_task(self._send_alert(...))`.
  - Keep a strong reference in a `set` and discard it in a done callback.
  - `_send_alert` catches `Exception`, logs the type only, and swallows it.
  - `aclose` cancels the pending alert tasks.
  - The worker never awaits an alert, so a failing Zalo call cannot crash it or change the pause (AC5).
- Wire it in `create_app(..., alert_client=None)`, a test seam like `transport=`. Store it on `app.state.alert` and close it in the lifespan.
- The settings already exist. Only call `.get_secret_value()` when building the client. Tests use a dummy string like `"test-token"`.
- Verify the Zalo bot API base URL and response shape before merge. I believe it is `https://bot-api.zaloplatforms.com/bot<token>/sendMessage` with JSON `{chat_id, text}`, but I could not verify it. Keep the base URL a module constant, and make this a manual check for Ming (ming-todo M-3), not an agent step.

**7. Logs**
- Add `mail_paused id= type= app= attempt= smtp_code= reason=` and `mail_resumed`, both at WARNING and INFO respectively.
- Add `alert_failed event= exc_type=`.
- Extend `_log`'s `reason` Literal to include `quota` and `auth`.
- These need a decision addendum (D13, like D7 and D11), because D2 and D7 limit the log events and fields. I did not touch the decisions log.

**8. Test strategy**
- `tests/test_delivery_pause.py`:
  - Use a fake transport that raises `MailDeliveryError("quota", 550)` once and then succeeds.
  - Use a fake clock with a `sleep` that records calls and advances the clock.
  - Assert that no transport call happens between the pause and `t0 + 3600` by recording the clock time at each transport call.
  - Assert the queued mails are then sent in order, priority is kept, and the first mail is retried exactly once.
  - Also test:
    - `auth` behaves the same as `quota`.
    - Transient retries do not count a quota attempt.
    - A second quota error after resume gives a new pause and a new alert.
    - Shutdown during the pause.
- Gate the sleep with an `asyncio.Event` for one test. That lets it inspect the state mid-pause: `submit` raises `SendingPaused` with `retry_after` in 1..3600, `/v1/status` is paused, and `/ready` is degraded.
- A fake alert client records `(event, reason)`. Assert exactly one paused and one resumed with 20 or more queued mails. Assert the text matches the fixed templates and contains no `@`.
- `tests/test_alerts.py`:
  - Use `httpx.MockTransport` to check URL, JSON body, timeout and no retry.
  - Cover a 500, a timeout and a connect error: the dispatcher worker stays alive and the pause is unchanged.
  - Check that the token string appears in no log line (`caplog`).
- API tests in `test_messages_api.py`, `test_health.py`, and a new status test:
  - During a pause: 503 `sending_paused` with `Retry-After` and `details.reason`.
  - A replay of an already-accepted key during a pause returns 200. A different body with that key returns 409.
  - After the pause, the same key succeeds.
  - `/v1/status` returns 401 without a caller, `{"sending":"ok"}`, then the paused body, and 503 when stopped.
  - OpenAPI documents `sending_paused`.

## Risks
- **Health restart loop (High):** if the deploy health check uses `/health/ready` and treats non-2xx as unhealthy, a 503 on pause would kill the process and drop the queue. Hence 200 with `degraded`.
- **Token leak (High):** via the httpx INFO log line, exception text, or `raise_for_status`. Mitigated in Recommendation 6.
- **Flapping alerts:** if Gmail stays refused, a resume followed immediately by a new pause gives two alerts per hour (spec-literal).
- **Unbounded wait:** a pause that never ends (for example, a permanently bad App Password) holds one mail forever and the queue fills to `queue_full`. That is intended. The log, status, ready and alert are the signals.
- **Per-process state:** the pause is per process, which is fine with one worker. Multiple uvicorn workers would break the in-memory design anyway.
- **Zalo endpoint unverified:** the host must be reachable from production (ticket note).
- **Alert on shutdown:** alert tasks pending at shutdown are cancelled, so a last resume alert can be lost. This is acceptable.
- **High-tier ticket:** it touches `app/**` and `secrets handling`, so the plan-approval gate applies.

## Open questions (each with a proposed default)
1. Replay of an accepted key while paused: 200 or 503? Default: **200** (409 also before 503).
2. Should the pause 503 come before or after 422 validation? Default: **after** (in `submit`), so invalid bodies still get 422.
3. `/health/ready` while paused: 200 `degraded` or 503? Default: **200 degraded, no reason or `paused_until`**. 503 only for a stopped dispatcher.
4. `/v1/status` when the dispatcher is stopped: Default: **503 `service_unavailable`** with `Retry-After: 30`. The enum stays `ok|paused`.
5. Resume alert timing: at the deadline (spec-literal) or after the first successful send? Default: **at the deadline**. It is simpler and deterministic, and a failed probe gives a new pause and a new alert.
6. Does a quota or auth attempt count toward `MAX_ATTEMPTS`? Default: **no**. The held mail is retried indefinitely after each pause, and the attempt counter still increments.
7. Alert wording, and whether it includes `APP_ENV` and the resume time. Default: fixed English templates, with `APP_ENV` and an `HH:MM UTC` resume time.
   - Paused: "[mail-service:<env>] Sending paused: Gmail quota reached. Queued mail is kept. Retry about HH:MM UTC."
   - Auth variant: "Gmail login refused. Check the App Password."
   - Resumed: "Sending resumed."
8. New log events (`mail_paused`, `mail_resumed`, `alert_failed`) and the `reason` values `quota|auth`: record as a new decision D13? Default: **yes, Ming adds it**. The ticket proceeds with the names above in the meantime.
9. Skip the 5 s shutdown drain while paused? Default: **yes**.
10. Zalo API URL and payload: Ming verifies it manually (M-3). Default: the constant above, covered by `MockTransport` tests only.
