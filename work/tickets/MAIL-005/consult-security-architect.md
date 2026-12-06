

## MAIL-005: security-architect consult (read-only)

I read: the agent definition, `CLAUDE.md`, `ticket.md`, spec §6, §7 and §8, `work/decisions.md` (D1 to D12), `app/delivery/{dispatcher,transports,errors}.py`, `app/main.py` (`_SafeFormatter`, `_configure_logging`), `app/core/{config,errors}.py`, `app/modules/{messages,health}/router.py`, `app/api/caller.py`, `Dockerfile` and `work/ming-todo.md` (M-3, M-5). There is no `secrets.refs.yaml` in the repo. I did not read `.env.example`: the read was refused, and secret names come from `config.py` and spec §8 instead. No files were written.

### Findings

1. **The pause can be triggered by a caller in two ways.**
   - **F1a, the `quota` match is loose (Medium).** `errors._classify_code` treats any 550 as quota when `b"5.4.5"` appears anywhere in the reply (`SMTPSenderRefused` / `SMTPDataError`). DATA-stage replies depend on the message: a 550 5.7.1 spam or policy reject is caused by the caller's content, and such replies can carry an IP or an id where "5.4.5" shows up as a substring (for example `[45.4.5.12]` or `125.4.51.x`). Then one caller's content would pause every app for 1 h, and again after each resume.
   - **What is already safe:** a 5.4.5 at RCPT goes through `SMTPRecipientsRefused` with no reply text, so it is `permanent` and never pauses. A recipient address cannot cause a pause.
   - **F1b, `auth` (Low).** It is only raised by `SMTPAuthenticationError`, which comes from `login()` before any recipient or data is sent, so a caller cannot trigger it directly. Note that a Gmail `454 4.7.0 Too many login attempts` is also an `SMTPAuthenticationError`, so it counts as `auth` and pauses for 1 h. Pausing on it is arguably fine because it stops us hammering the login.
2. **The real cross-app DoS is running out the quota (High impact, accepted by M7).** Any app holding `mail:send` can use up the shared daily Gmail quota just by sending normal mail. Pacing is 1 mail/s, about 3 600 per hour, which is more than the Gmail daily limit. Once that happens every app is paused. M7 says there are no caps, and the 429 `rate_limited` from spec §6.1 is defined in `errors.py` but nothing in the app raises it yet.
3. **Alert storm built into the design (Medium).** The Gmail quota is daily but the pause lasts 1 h. With a resume alert on timer expiry, each hourly retry hits 5.4.5 again and starts a new pause: up to about 2 alerts per hour until the quota resets, around 40 to 48 Zalo messages. Restarts make it worse: pause and alert dedup live only in memory (M8), so a crash-looping or redeployed container re-pauses and re-alerts each time it starts.
4. **The token sits in the URL path, and today it stays out of logs only by accident.**
   - Telegram-style Zalo bot APIs put the token in the path (`.../bot<TOKEN>/sendMessage`).
   - `httpx` logs `HTTP Request: POST <full URL> ...` at INFO on logger `httpx`. Right now nothing prints it, because `_configure_logging` only attaches a handler to `app` and the lastResort handler only shows WARNING and above. Any future root handler (uvicorn `--log-config`, `basicConfig`, a debugging session) would print the token.
   - `httpx.HTTPStatusError.__str__` (from `raise_for_status()`) contains the full URL.
   - `repr(httpx.Request)` contains the URL, and exception tracebacks keep the URL in frame locals.
   - `_SafeFormatter` drops tracebacks, but only on the `app` handler.
5. **Health and status exposure.**
   - `/health/ready` is unauthenticated. The whole host (`mail.mmlabs.online`) is exposed through the Cloudflare tunnel (M-5), so its body is public.
   - `/health/ready` uses `ServiceUnavailableError` (503). If ready turns 503 while paused and anything restarts containers that are "unhealthy" (Swarm, autoheal, a deploy health gate), the restart loses the queue and the pause state, then re-pauses and re-alerts. That is F3 again, plus lost mail.
   - `/v1/status` uses `get_caller`. Today that means local/test only (D4) until MAIL-006, which is correct.
6. **Config.** `alert_zalo_bot_token` is a `SecretStr` (good) and is required in production (good). `alert_zalo_chat_id` is a plain `str` and still shows in `repr(settings)`. It identifies Ming's personal account, so it is PII-ish, not a secret. `hide_input_in_errors=True` already keeps values out of validation errors.
7. **Logging events are not all covered by decisions.** `mail_paused reason=` is allowed by spec §7.3. `mail_resumed`, `alert_sent`, `alert_failed` and a `paused_until` field are not in §7.4, D2, D7 or D11. Also, `Dispatcher._log`'s `reason` is typed `Literal["shutdown","queue_full"]` and must be widened.
8. **Placement.** The `# MAIL-005: the single pause check goes here.` marker in `_process` is the right single choke point: there is one worker, so there is no race between the pause check and a send.

### Recommendations

**R-A: tighten quota classification (F1a; AC1, R1).**
- Count `quota` only when the reply's first line starts with the enhanced code: `code == 550 and re.match(rb"\s*5\.4\.5\b", reply)`. smtplib strips the numeric code and keeps `5.4.5 Daily user sending limit…`.
- Optionally limit it to `SMTPSenderRefused` / `SMTPDataError`.
- Keep RCPT refusals out of the pause, as today.
- Never store or log the reply; it is only used for the boolean.
- Table tests: 550 with "5.4.5" inside an IP gives `permanent`; RCPT 550 5.4.5 gives `permanent`; 550 5.7.1 gives `permanent`; `SMTPAuthenticationError` (535 / 534) gives `auth`.

**R-B: alert storm control (F3; AC3).**
- A "pause episode" ends only after a successful send, not when the timer runs out.
- When the timer expires, send one probe mail (the head of the queue). On success: send the `resumed` alert and log `mail_resumed`.
- If the probe hits quota or auth again: extend the pause by 1 h, log `mail_paused reason=… repeat=1`, and send **no** new Zalo alert.
- At most 2 alerts per real outage. A test covers 50 queued mails and three timer cycles of re-quota, expecting exactly 1 pause alert and 0 resume alerts until a success.
- **Restarts:** accept the risk (M8) and say so in the plan. Optionally add a simple guard: no more than N (for example 6) alerts per process per 24 h, plus a `alert_suppressed` log line.

**R-C: Zalo client hardening (F4; R1, R6).**
- **Host and URL:** hard-code the host as a module constant with `https` (not from env, so no SSRF knob). Build the URL only inside the send call from `token.get_secret_value()` and never store it on `self`. After building it, assert `httpx.URL(u).host == ZALO_HOST and u.startswith("https://")`.
- **Token check at startup:** validate the token charset (for example `^[A-Za-z0-9:_-]{20,200}$`, or whatever pattern the docs give) so it cannot inject a path, query or fragment. The error message names the key only.
- **chat_id** goes in the JSON body, never in the URL or query.
- **Client settings:** `follow_redirects=False` (the default; set it explicitly), TLS verify on, `timeout=5s`, a fresh `httpx.AsyncClient`, and `trust_env=False` so no `.netrc` or environment proxy gets the token. That last one depends on Q5.
- **Calls and errors:**
  - Never call `raise_for_status()`.
  - Catch `Exception` around the whole call. Log only `alert_failed kind=paused|resumed status=<int|-> exc_type=<class>`.
  - Never `str(exc)`, `logger.exception`, `exc_info=True`, the response body (Zalo's error `description` may echo the chat id), or `repr(request)`.
  - Set the exception aside outside the `except` block (`del exc`), as `dispatcher` already does.
- **Logging config:** in `_configure_logging`, set the `httpx` and `httpcore` loggers to WARNING and add a redacting `logging.Filter` to both. The filter rewrites `/bot[^/\s]+/` to `/bot***/` in `record.getMessage()` and clears `args`. This is defence in depth for any future root handler, and it follows the ticket note about root handlers and `_SafeFormatter`.
- Make `alert_zalo_chat_id` a `SecretStr`, or at least `Field(repr=False)`.

**R-D: alert content (AC4; R1, D7).**
- Use a fixed, allowlisted template built from enums only. For example: `[mail-service <APP_ENV>] Sending paused: <quota|auth>. Retrying at <HH:MM ICT>. Queued: <n>.` and `[mail-service <APP_ENV>] Sending resumed.`
- **Never in the alert:** recipient, data, subject, link, SMTP reply text, exception text, message id, the triggering app.
- `smtp_code` is optional. Leave it out by default.
- **Test** with an exact-string comparison (allowlist), not just "does not contain". Use sentinel values for the recipient, data, subject and an SMTP reply that quotes the recipient.

**R-E: failure isolation (AC5).**
- Set the pause state **before** dispatching the alert.
- Send the alert in a separate `asyncio.Task` with a strong reference, not awaited by the worker. Run one alert at a time in order (an `asyncio.Lock`, or a queue of size 2) so `resumed` never overtakes `paused`.
- One attempt, at most one retry. No loops.
- `Dispatcher.aclose` cancels or awaits the alert task within the drain budget.
- Alert code never touches dispatcher state.
- **Tests:**
  - The fake client raises: the pause is unchanged, the worker keeps going, and mail is sent after the pause.
  - The fake client hangs: timeout, and shutdown is not blocked.
  - An `httpx.ConnectError` whose message contains the sentinel token: the sentinel shows up in no output.

**R-F: `/v1/status` and `/health/ready` (F5).**
- **`/v1/status`:**
  - Auth via `get_caller`, `Cache-Control: no-store`.
  - The body is exactly `{sending, reason?, paused_until?}`: no smtp_code, no triggering app, no queue depth.
  - It also reports the dispatcher `_stopped` / closed state from the ticket note, for example `sending: "stopped"`. That needs a schema decision (Q3).
- **`/health/ready`:**
  - Public body, kept minimal: `{"status":"degraded"}` with no reason and no `paused_until`.
  - Return **200 with `degraded`**, not 503, while paused (Q2), so no orchestrator restarts the container and loses the queue.
  - Keep 503 for a truly not-ready state: dispatcher stopped or closing.
- **`POST /v1/messages` while paused:**
  - 503 `sending_paused`, `details: {"reason": …}` (an enum only).
  - `Retry-After = max(1, ceil(paused_until - now))`.
  - Check the pause before compose, after auth. It must not consume the idempotency key (spec §6.1).

**R-G: logging (D2, D7, D11).**
- `mail_paused reason=quota|auth until=<ISO>`, plus `repeat=1` per R-B, and `mail_resumed`.
- `alert_sent kind=`, `alert_failed kind= status= exc_type=`, `alert_skipped reason=not_configured` (local/staging without a token, logged once).
- Ask Ming for a **D13 addendum** (Q1) covering these events and fields.
- Widen the `_log` `reason` literal. Both values come from code enums, never from SMTP or the request.

**R-H: the mail that triggered the pause stays `queued` and is put back at its priority/seq position.**
- Not counted as a failed attempt.
- Add the `_drop` `status != "queued"` guard test the ticket asks for, because a pause adds a new non-sending state.

**R-I: leak tests (beyond the ones above).**
- Use `caplog.set_level(DEBUG)` on the root logger plus `capsys`, and stream every logger, `httpx` included. With token `SENTINEL-TOKEN-…`, chat id `SENTINEL-CHAT`, recipient, data and subject sentinels, assert none of them appear in any formatted record, in stdout, or in a 500 or 503 body.
- Use an `httpx.MockTransport` to assert host, scheme, path shape, an empty query, and the chat id only in the body.
- Assert `repr(settings)` and the settings validation errors contain neither the token nor the chat id.
- A bad token charset fails at startup with a message that names the key only.

### Risks

- **Risk 1 (M7, accepted): any one app can use up the quota for everyone.** Proposal: record it as a `debt` issue (per-app daily soft cap or 429), not in this ticket (R8).
- **Restarts lose the pause and dedup (M8):** expect re-alerts on every redeploy during a quota outage. R-B's per-process cap limits this.
- **Zalo API shape is unverified:** host, token placement and the error body format. If the token cannot go in a header, the URL leak risk stays and is only contained by R-C.
- **Pausing on `auth` 454 throttling** costs 1 h of sending on a transient condition. That is acceptable but worth noting.
- **Hidden dependency:** without outbound allowlisting at the deploy level, the host pin is enforced only in code. Egress filtering is a deployment ticket (R8).
- **The probe-on-resume flow (R-B) changes when the "resume" alert fires:** on the first success rather than at the 1 h mark. This is a small reading of AC3 "one on resume" and must be stated in the plan.

### Open questions (each with a proposed default)

1. **Q1: D13 addendum for the new log events and fields** (`mail_resumed`, `alert_sent|failed|skipped`, `until`, `repeat`, `status`) under D2/D7/D11? *Default: yes, same rules (no message text, address, data, reply or token).*
2. **Q2: what should `/health/ready` return while paused?** *Default: HTTP 200 `{"status":"degraded"}` with no reason; 503 only when the dispatcher is stopped or closing.*
3. **Q3: how should `/v1/status` show a stopped dispatcher?** *Default: `sending: "stopped"` with no reason (a third enum value, a small spec §6.2 addition flagged to Ming).*
4. **Q4: when does sending count as resumed?** *Default: on the first successful send after the timer (probe). A repeated quota or auth error extends the pause by 1 h with no new alert. Optional cap of 6 alerts per process per 24 h.*
5. **Q5: should the Zalo client use `httpx` `trust_env`?** *Default: `trust_env=False`, unless the production host needs an egress proxy; Ming to confirm.*
6. **Q6: exact Zalo Bot API host and token placement.** *Default: confirm from the official Zalo Bot docs before implementing. Use a hard-coded https host constant and a header if the API supports one, else the path with R-C controls. Add the host to M-3 in `ming-todo` (allow it outbound from the production server).*
7. **Q7: alerts in staging.** *Default: alerts are sent only when both `ALERT_ZALO_*` are set, prefixed with `APP_ENV`. Staging does not require them. Without them, log `alert_skipped reason=not_configured` once.*
8. **Q8: should `alert_zalo_chat_id` become a `SecretStr`?** *Default: yes (not a secret, but it identifies Ming; keep it out of repr and logs).*
9. **Q9: per-app quota abuse (Risk 1).** *Default: open a workspace `debt` issue (`project:mail-service`) for a per-app soft cap / 429 after v1. No change in MAIL-005.*
