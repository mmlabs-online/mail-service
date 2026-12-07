# MAIL-005a security review (appsec-engineer), attempt 1

Scope: `git diff origin/main...HEAD` on `ticket/MAIL-005a` @ `788524e`, draft PR mmlabs-online/mail-service#26.
The diff has the Zalo alert client, `build_alert_client`, the httpx/httpcore log level and redaction filter,
`ALERT_ZALO_*` settings hardening, lifespan wiring, the probe internal-error resume fix and the bounded alert cancel.
Inputs: ticket, impl-log, MAIL-005 plan §B and Rules, consult R-A..R-E (R-C in particular), MAIL-005 security-review follow-ups, D2/D7/D11/D13.

## Verdict: **PASS**

No 🔴 and no 🟡. All the R-C items and the MAIL-005 security-review follow-ups for MAIL-005a are done and covered by tests. The four 💭 notes below are optional hardening and diagnosability. None of them is exploitable in the current code.

## Checks run
- `pytest tests/test_alerts.py tests/test_main.py tests/test_config.py tests/test_delivery_pause.py`: 183 passed.
- One-off probe with fake sentinels only (`SENTINELTOKEN_…`, `SENTINELCHAT_42`). The setup was the root logger at DEBUG with its own handler, then `_configure_logging()`, then a real `ZaloAlertClient` on `httpx.MockTransport`.
  - Three cases:
    - `ConnectError` whose message holds the URL and the body.
    - A 500 whose body echoes the chat id.
    - A 200 with `{"ok": false, "description": <chat id>}`.
  - For each case the probe collected `str`, `repr`, `traceback.format_exception`, `vars(exc)`, `repr(client)`, `vars(client)`, `repr(Settings(...))` and every log line.
  - The token and the chat id appear nowhere. The only hit was in `ValidationError.errors()`, whose `input` field holds the raw value. That is pydantic's documented behaviour. The app never calls `.errors()` on `Settings`; `app/core/errors.py:216` is request validation. `str(e)` and the formatted traceback of the settings `ValidationError` hide the input (`hide_input_in_errors=True`), and the error has no `__cause__` or `__context__`.

## Leak-path review (token / chat id)
| Path | Result |
|---|---|
| httpx `HTTP Request: POST <url>` (INFO, `httpx/_client.py:1740`) | `httpx` is held at WARNING, so the line is never created (`app/main.py:76-80`). The logger-level `_TokenRedactFilter` also rewrites it before it propagates to any root or uvicorn handler. A logger filter runs in `Logger.handle` before `callHandlers`. |
| httpcore child loggers (`httpcore.connection`, `.http11`) | No logger-level filter, but they inherit WARNING. Their DEBUG trace lines show the host, port and `<Request [b'POST']>`, never the path. Acceptable, and recorded in impl-log deviation 5. |
| uvicorn `--log-config` / dictConfig | uvicorn applies its config before it imports the app, so `_configure_logging` runs afterwards and its levels stand. |
| Exceptions | `AlertDeliveryError` has fixed text and is raised outside the `except`, so `__context__` and `__cause__` are `None` (`app/delivery/alerts.py:104-114`). The dispatcher keeps only the class name and `http_status`, then `del exc` (`dispatcher.py:434-438`). Frame locals (`url`, `payload`) are never formatted, because `_SafeFormatter` prints no traceback. |
| `httpx.URL(url)` outside the `try` (`alerts.py:95`) | It could raise `InvalidURL` only for a token that bypassed the settings charset check, which is possible only through direct construction. Even then, `_send_alert` logs only the class name. |
| `repr`/`str` | `ZaloAlertClient.__repr__` shows `app_env` only. Token and chat id are held as `SecretStr`, and the URL is never stored on `self`. `Settings.alert_zalo_chat_id` is now `SecretStr` (`config.py:52`). |
| Pydantic validation | The charset validator has a fixed message naming the key (`config.py:54-60`), and `hide_input_in_errors=True` applies. The production gate's `not value` works with `SecretStr`. |
| Alert text | Built from enums plus `app_env` (a `Literal`) plus `HH:MM` only (`alerts.py:42-50`). The Zalo response body is read only for `ok is False` and is never logged or kept. |
| Chat id placement | It goes in the JSON body only. httpx does not log bodies. A test asserts that the query is empty. |

## SSRF / transport
- Host and path are module constants (`alerts.py:17-18`), with no env knob. The scheme and host are checked and a query is refused (`alerts.py:95-97`).
- The token charset `[A-Za-z0-9:_-]{20,200}` cannot add `/ ? # % @` or whitespace, so it cannot add a path, query, fragment or userinfo.
- `follow_redirects=False`: a 3xx becomes `AlertDeliveryError(http_status=3xx)`. With `trust_env=False`, no proxy env, `.netrc` or `SSL_CERT_FILE` is used. TLS verification stays on by default, and the `transport=` seam is not used by `build_alert_client`.
- Timeouts: httpx allows 5 s for read, write and pool, and 3 s for connect. The outer `asyncio.timeout(ALERT_TIMEOUT_SECONDS=10)` in `_send_alert` caps slow-drip responses.
- Alerts run in their own tasks behind a lock, so a slow or hostile endpoint cannot block the worker. It can only delay later alerts, by at most 10 s each.
- Shutdown is bounded: `asyncio.wait(..., timeout=1.0)` (`dispatcher.py:276-282`). `ZaloAlertClient` does not swallow `CancelledError` (`except Exception`).
- `client.aclose()` does not wait on the network: httpcore uses non-standard-compatible TLS close.

## Configured vs unconfigured
- Production: the `_production_gate` requires both `ALERT_ZALO_*` keys (`config.py:124-125`), so the app fails at startup. `test_production_gate_still_requires_alert_keys` covers this.
- Staging and local: `build_alert_client` returns `None` unless both keys are set, and the dispatcher logs `alert_skipped reason=not_configured` once.
- Production with a bad token charset also fails at startup (`test_token_charset_checked_outside_production` covers non-production too).

## Dispatcher changes
- `_resume()` in the `_run` failure branch (`dispatcher.py:322-323`) runs only after `_process` raised a non-cancel exception. In the reachable case, the transport raises during a probe after the deadline has passed. That is a final outcome under Q65, consistent with the permanent-failure and suppressed branches. It does not reopen the transient false-resume from MAIL-005 review 🟡1: transient retries still `continue` with the pause kept (`dispatcher.py:376-382`).
- The cost of one possibly misleading "resumed" is accepted (impl-log deviation 7).
- The bounded cancel cannot hang shutdown. A leftover task, which only a cancel-swallowing client can leave, is abandoned.

## Findings
- 💭 **1. The fail-open edge in the new `_resume()`.** `app/delivery/dispatcher.py:322-323`.
  - The problem: if an exception is raised inside `_enter_pause` after the pause is set (`_log` or `_alert`), or in the quota-branch `_status.update` during a repeat, the pause ends at once. The next queued mail then goes straight to Gmail.
  - The risk: if that exception were deterministic (a latent bug), every queued mail (up to `QUEUE_MAX=1000`) would get one quota or auth attempt and a paused+resumed alert pair. That is an alert storm, plus repeated Gmail logins after an auth refusal. Before this change the pause stayed set in that case, so it failed closed.
  - Reachability: not reachable with today's code, since `_log` and `create_task` do not raise in practice.
  - Optional fix: resume only when the failing mail was a probe, i.e. the deadline had passed.

    ```python
    pause = self._pause
    if pause is not None and pause.until_mono <= self._clock():
        self._resume()
    ```

    `test_internal_error_on_probe_ends_the_pause` still passes with this fix. Trade-off: a raise inside a fresh `_enter_pause` with an empty queue would then fail closed, as a stuck 503 until restart.
- 💭 **2. `alert_failed` loses the real failure kind.** `app/delivery/dispatcher.py:435`.
  - `exc_type` is always `AlertDeliveryError`. The useful `exc.exc_type` (`ReadTimeout`, `ConnectError`, `ZaloNotOk`, `InvalidAlertUrl`) is dropped. This is diagnosability, not a leak.
  - Fix: read the attribute, which holds only a class name or fixed token and is therefore safe to log.

    ```python
    inner = getattr(exc, "exc_type", None)
    name = inner if isinstance(inner, str) else type(exc).__qualname__
    ```

  - Add a test asserting `exc_type=ZaloNotOk` in the log.
- 💭 **3. `_TokenRedactFilter.filter` can raise.** `app/main.py:62`.
  - `record.getMessage()` raises on a malformed log call (args mismatch). Inside a filter the exception propagates to the caller instead of going to `Handler.handleError`.
  - Fix: wrap it in `try/except Exception: return True`. Or better, drop the record (`return False`) so a half-formatted line holding the token is never emitted.
- 💭 **4. `trust_env=False` means alerts cannot use an egress proxy.**
  - If the production server reaches the internet only through `HTTPS_PROXY`, every alert ends as `alert_failed exc_type=…ConnectError…`, and it does so silently.
  - This is intended (Q71). Add "direct outbound 443 to `bot-api.zaloplatforms.com`" to M-3 next to the host verification (Q73).

## Follow-ups (out of scope)
- **M-3 (Ming, before P5):** verify `ZALO_API_HOST` and `ZALO_SEND_PATH` against the official Zalo Bot docs (Q73), including whether a header-based token is supported. A header would remove the URL leak class entirely. Also allow direct egress to the host (see 💭4).
- Egress allowlisting at deploy level remains a deployment ticket (R8).
