# Consult: security-architect — MAIL-004

# Security consult (security-architect) for MAIL-004: POST /v1/messages and GET /v1/messages/{id}

This was a read-only consult. I edited, committed and pushed nothing, and opened no `.env*` or `~/.config` file. I read the files the brief listed. Two things to know about the sources:
- The MAIL-007b consult is not in this worktree. I read it from the `ticket/MAIL-007b` branch (`git show`, commit 5d33a8a, R9 at lines 101–105).
- `/home/user/wt-MAIL-004` is at 5abb778, which is main plus the claim commit.

## Findings

### What merged code already covers

1. **Staging and production fail closed (D4).** `get_caller` refuses every caller unless `app_env` is `local` or `test` (`app/api/caller.py:28-34`). Every refusal gets one identical 401 body with `WWW-Authenticate: Bearer`.
   - If the new routes take `Depends(get_caller)`, they are 401 in staging and production until MAIL-006. Nothing else is needed.
   - FastAPI runs that dependency before it validates header parameters, so 401 comes before the 422 for a missing `Idempotency-Key`.
   - Production cannot start without `ORG_ADMIN_*` (`app/core/config.py:109-119`).
2. **No real mail from a mis-set `APP_ENV=local`.** Gmail is refused in local/test and Mailpit is limited to local hosts (`config.py:149-161`). So a public deploy left on `local` cannot send real mail.
3. **Type ownership.** `compose` returns 422 `unknown_type` before 403 `type_not_allowed` (`app/render/compose.py:29-33`).
   - `RenderedMail.type` and `.app` come from the registry entry (`compose.py:56-58`).
   - So building `OutboundMail` from `rendered.type` and `rendered.app` satisfies the log-injection guard (MAIL-003c 🟢-3 / Q33c) with no extra code. **Never** use `body.type` or `caller.app_key` there.
4. **One recipient, end to end.**
   - `parse_single_recipient` refuses `,;<>`, CR/LF, whitespace and display names, and never echoes its input (`app/delivery/mail.py:13-29`).
   - `build_email` requires exactly one address equal to `to` (`app/render/message.py:16-32`).
   - `_prepare_headers` refuses Cc/Bcc (`app/delivery/transports.py:38-50`).
   - The envelope is always `[mail.to]`.
5. **Staging allowlist.** It is enforced in `submit` and in the transport wrapper (`app/delivery/dispatcher.py:101-115`, `app/delivery/allowlist.py`).
   - `submit` is synchronous (`dispatcher.py:86`). That matters for idempotency atomicity (Rec 4).
   - It returns `"suppressed"`, raises `QueueFull` / `DispatcherClosed` (the latter subclasses `QueueFull`, `:41-48`), or raises `ValueError` for a duplicate id, an unserialisable message or one over 512 KiB.
6. **Message ids are unguessable.** `msg_` + `uuid4().hex` gives 122 random bits from `os.urandom` (`app/delivery/ids.py:9-10`).
   - `StatusRecord` already stores `app`, so an owner check is possible.
   - It holds no recipient, subject or body (`app/delivery/status.py:20-29`).
7. **Error envelope (R7).**
   - Framework errors never echo `detail` (`app/core/errors.py:181-196`).
   - 500s log file:line only (`errors.py:224-269`).
   - `_SafeFormatter` and the asyncio handler drop tracebacks (D11, `app/main.py:35-70`).
   - `RequestIdMiddleware` never trusts a client id.
8. **Logging is safe.** `_log` is the dispatcher's only log path and never receives the recipient or the message (`dispatcher.py:294-321`).

### Gaps this ticket must close

9. **🟡 There is no request body limit anywhere.**
   - Preview reads `await request.body()` with no cap (`app/modules/preview/router.py:56`).
   - FastAPI and uvicorn set no limit by default.
   - NFKC cost grows with the body size (MAIL-007 F5: 5 MB → 0.28 s of CPU per field).
   - Today this is reachable only in local/test (D4), but MAIL-006 will open it.
10. **🟡 The `msg` field of a validation error is sent back to the caller** (`errors.py:150-163`, which keeps `msg`).
    - Pydantic's built-in messages are safe.
    - But a custom `field_validator` on `to` that raises `ValueError(f"... {v}")` would put the recipient in the response, as "Value error, …". This would break R1.
    - Every new validator must raise fixed text.
11. **🟢 Unknown key names are echoed back (spaceM#94, MAIL-007 F3).**
    - With `extra="forbid"`, a key like `cc`, `bcc` or `SECRET<script>` comes back in `loc` (`preview/router.py:59-63` → handler) and in compose `details` (`compose.py:38-41`).
    - POST /v1/messages would add a third place where this happens.
12. **🟢 `submit` raises a `ValueError` the HTTP layer does not map** (message too large, not serialisable, duplicate id). It would surface as a 500, which is safe (fixed envelope, frames-only log) but the wrong status.
13. **🟢 Recipient domains are not checked for ASCII or IDNA (MAIL-003c 💭-7).**
    - `a@x.com` followed by a zero-width space, `a@bücher.ch`, and domain literals such as `a@[10.0.0.1]` pass `parse_single_recipient`.
    - In production they would reach Gmail (smtplib uses SMTPUTF8 when the server offers it).
    - Python's built-in `idna` codec is IDNA 2003 and maps `ß` to `ss`, the same mailbox-confusion problem as casefold (D6).
14. **🟢 One app can fill the shared queue and starve the others.** The 1000-slot queue is shared (`dispatcher.py:31`). A leaked key from one app can fill it, and every other app then gets 503 `queue_full`. There is no 429 or per-app limit in scope.
15. **Info: `StatusStore` keeps fewer than 24 h of records under load.**
    - Its cap is 10 000 (`status.py:42`), but up to about 86 000 mails a day can be accepted.
    - So under load, GET can return 404 for a message sent less than 24 h ago, and a replay can return an id that GET no longer knows.
    - This affects behaviour, not confidentiality.

## Recommendations (mapped to ACs and rules)

**R-a. Order of checks (AC1–AC6, R1, R2).**
- POST: `get_caller` (401) → `Idempotency-Key` header check (422, no body read) → bounded body read (411 / 413 / 415 / 422) → parse → idempotency lookup (200 replay / 409) → `compose` (422 / 403 / 503) → `build_email` → `OutboundMail(id=new_message_id(), type=rendered.type, app=rendered.app, …)` → `dispatcher.submit` → store the result → 202.
- Run the idempotency lookup before `compose`. A replay then returns 200 without re-validating or re-rendering, even if origins or config changed since.
- Take the app only from `caller.app_key`. The stub stays the only place that reads `X-Mail-App`.

**R-b. Body limits: port `body.py` into `app/api/body.py` and use it from both POST /v1/messages and /v1/preview (ticket scope item, MAIL-007 F5).**
- Require `Content-Length` (411); reject a value over the cap (413).
- Accept only `application/json`, parameters allowed (415).
- Read with a streaming cap and `asyncio.timeout` (413, or 422 `incomplete`).
- Wrap `model_validate_json` errors with `include_input/context/url=False`, raised `from None`.
- Add `LengthRequiredError`, `PayloadTooLargeError` and `UnsupportedMediaTypeError` to `errors.py`. The code names `length_required`, `payload_too_large` and `unsupported_media_type` already exist in `_HTTP_CODES`; add them to the `ErrorBody` description.
- Default cap 64 KiB, timeout 10 s. The largest legitimate body is a few KB.
- Tests:
  - 64 KiB + 1 gives 413, both declared and streamed.
  - A missing `Content-Length` gives 411.
  - `text/plain` gives 415.
  - An unauthenticated oversized body gives 401 and is never read: in staging, check that `receive` is never called.

**R-c. `Idempotency-Key` (AC4).**
- Read it from `request.headers` by hand, after auth, as preview does with `X-Mail-App`. That gives a deterministic order and no FastAPI `msg` text.
- Accept `^[\x21-\x7E]{1,128}$`: printable ASCII, no spaces, no CR/LF, `isascii()`.
- Missing → 422 `validation_error` with details `[{"field": "header.Idempotency-Key", "reason": "missing"}]`; anything else → `"invalid"`. Never echo the key.
- Never log the key.
- Document the header in OpenAPI through `openapi_extra`.

**R-d. Idempotency store (`app/core/idempotency.py`; AC2, AC3, §7.2, MAIL-007b R9).**
- **Scope keys per app.** Key the store by `HMAC-SHA256(proc_key, app_key || 0x00 || idem_key)`. One app can then never replay, probe or collide with another app's key, and the store never keeps caller strings. Each entry is a fixed 32-byte key whatever the key length.
- **Fingerprint the parsed body, not the raw bytes.** Use `HMAC-SHA256(proc_key, canonical)` where `canonical = json.dumps(body.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()`. That covers type, to, locale and data.
  - Why HMAC and not plain SHA-256: `to` + small `data` has low entropy, so a plain hash found in a heap dump or a future accidental log could be brute-forced back to the recipient.
  - `proc_key = secrets.token_bytes(32)`, created per process, never logged, never in Settings. Restart already loses the store (M8).
  - Compare with `hmac.compare_digest`.
- **Store nothing else** (R9): key digest, fingerprint, the original response (`{id, status}`) and `created_at`. Never the body, `to`, `data` or rendered mail.
- **Store only accepted outcomes** (202 `queued` or `suppressed`).
  - Never store 401, 403, 409, 422 or 503 outcomes. A caller who fixes the request, or retries after `queue_full`, must get through.
  - If `submit` raises, store nothing and release the `OutboundMail`.
- **Replay** returns 200 with exactly the stored body (`id`, and `status` as it was at accept time). It does not re-read the status store and adds no fields.
- **Conflict** returns 409 `idempotency_conflict` with `details: null`. It reveals neither the stored id nor which field differs.
- **Atomicity.** There must be no `await` between the lookup and the insert. Today `compose`, `build_email`, `submit` and the store are all synchronous, so asyncio makes the sequence atomic.
  - Add a comment saying so.
  - Add a test that runs two identical requests with `asyncio.gather` and checks exactly one transport send and that both answers carry the same id.
  - If rendering ever moves to a thread, add a "pending" reservation first.
- **Bounded memory.** TTL 24 h, oldest evicted first.
  - Because only accepted mail is stored, the insert rate is bounded by the queue: about 1000 + 86 400 a day at 1 mail/s.
  - Set the cap to 100 000, about 15 MB. Eviction before the TTL is then impossible in production through the normal path.
  - Staging `suppressed` skips the queue, so there the cap is the only bound. That is fine: staging only, and auth applies.
- **Tests:**
  - Two apps using the same key are independent: both get 202 and two sends.
  - A replay does not queue again.
  - A different body gives 409.
  - A 503 or 422 does not burn the key.
  - Field-order and whitespace variants count as a replay.
  - Store entries contain neither the `to` sentinel nor the data sentinel. Check `repr`, `vars` and a scan of the containers.

**R-e. Recipient validation (AC4, R2, MAIL-003c 💭-7).**
- Declare `to: str` with strict string typing, so a list or object gives 422 `string_type`.
- Add a `field_validator` that raises fixed text only (`ValueError("invalid recipient")`) and requires:
  - `len ≤ 254` and `isascii()`;
  - `parse_single_recipient(v) == v`, which refuses comments and quoting that would rewrite the address;
  - local part ≤ 64 characters;
  - a domain of LDH labels with at least one dot;
  - no domain literal.
- v1 is ASCII-only: callers send IDN domains as A-labels (`xn--…`). Do not use Python's `idna` codec.
- Use `extra="forbid"`, so `cc`, `bcc` and `reply_to` give 422.
- Tests for `["a@x", "b@y"]`, `"a@x.com, b@y.com"`, `"Bob <a@x.com>"`, `"a@x.com\r\nBcc: c@y"`, a zero-width character, `a@bücher.ch` and `a@[1.2.3.4]`. Each must give 422 with the sentinel absent from the body.
- Staging interplay: the allowlist still sees exactly `mail.to`, which now equals the validated `to`.

**R-f. Errors never echo data (R1, R7, spaceM#94).**
- 503 `queue_full`: fixed message "Mail queue is full", `details: null`, `Retry-After: 30`. No queue depth and no app names. `DispatcherClosed` (shutdown) maps to the same response.
- Catch the `ValueError` from `build_email` and from `submit` outside the `except` block (`from None`). Map invalid recipient to 422, and message too large or not serialisable to 422 `invalid_data` with a fixed `reason`.
- In `_validation_error_handler` and in `compose`, for `extra_forbidden`, replace the last `loc` element with `"<unknown key>"` (see Q3).
- Add a leak test across 409, 422, 403, 503 and the 500 path. Put sentinels in `to`, `data` and `Idempotency-Key`, and assert they appear in neither the response body nor headers nor `caplog`. This extends the MAIL-007b leak test to the enqueue path (R9).

**R-g. GET `/v1/messages/{id}` (AC6, spec §6.2).**
- Use an explicit response model `{id, type, status, attempts, last_error_kind, created_at, sent_at}` with `extra="forbid"`. Never dump `StatusRecord`, which carries `app`.
- Authenticate first.
- Return one 404 for all of these: an id that does not match `^msg_[0-9a-f]{32}$` (checked in the handler, so no FastAPI 422), an id that is not found, and `record.app != caller.app_key`.
  - Use the same code path and the framework's exact envelope: `not_found`, "Not Found", `details: null`. That leaves no existence oracle.
  - Never echo the id.
- Set `Cache-Control: no-store` on both POST and GET responses.
- Test that the response key set is exactly that list, and that the `to` sentinel never appears.

**R-h. POST response.**
- `{id, status}` only.
- In staging, return the real `suppressed` status (the 003c risk is already accepted; see Q2).

**R-i. D4 tests.**
- With `create_app` in staging (mailpit with an allowlist) and in production settings, POST and GET return the identical 401 body.
- The transport is never called, the idempotency store stays empty, and the body is never read.
- Mount `/v1/messages` in every environment, unlike preview, so MAIL-006 only has to swap `get_caller`.

## Risks

1. **Cross-app queue starvation** (Finding 14) once MAIL-006 opens real callers. No 429 or per-app quota yet.
2. **Duplicate mail on retry after a restart or eviction.** This is the accepted M8/§7.2 behaviour; the 100 000 cap makes eviction before the TTL unrealistic.
3. **A future `await`** between the idempotency lookup and the insert, for example rendering in a thread pool, would silently reintroduce duplicate sends. Only the concurrency test guards this.
4. **Clients must send `Content-Length`** if 411 is enforced. pg_net (libcurl), httpx and Node `fetch` with a string body all do, but this is not yet confirmed per caller.
5. **`StatusStore` cap vs. the 24 h promise** (Finding 15). GET can return 404 early under load, which callers may misread.
6. **Staging can reveal allowlist membership** (`queued` vs `suppressed`). Already accepted in MAIL-003c.

## Open questions (each with a proposed default)

1. **HMAC with a per-process random key, rather than plain SHA-256, for the idempotency key digest and the body fingerprint (R-d)?** Default: **yes, HMAC**. Same cost, stdlib only, and the stored digest is useless outside the process. Reversible.
2. **In staging, should POST answer 202 `{status: "suppressed"}`, or always `queued`?** Default: **the real status**. GET reveals it anyway, the risk is already accepted, and it is honest for debugging.
3. **Fix the key-name echo (spaceM#94) in this ticket**, in `_validation_error_handler` and `compose`, about 10 lines? Default: **yes**. POST /v1/messages would otherwise widen the leak, and both files are already touched. Close #94 with a link to the PR. If Ming wants scope tight, leave #94 open and add only a test that pins the current behaviour.
4. **Body cap and timeout values?** Default: **64 KiB and 10 s, with `Content-Length` required (411)**, shared by preview and messages. Exposed as module constants, not env.
5. **Recipients: ASCII-only in v1, with IDN as A-labels supplied by the caller (R-e)?** Default: **yes**. The alternative (IDNA 2008 via the `idna` package) adds a dependency and a review.
6. **Idempotency store cap?** Default: **100 000 entries with a 24 h TTL**. Also raise the `StatusStore` cap to match, in this ticket? Default: **no**. Open a `debt` issue (`project:mail-service`) instead, because it changes MAIL-003b behaviour.
7. **Per-app limit on queued mail, or a 429 (Finding 14)?** Default: **out of scope here**. Open a `debt` issue linked to MAIL-006, which is where real callers arrive. Alternative: a cheap per-app in-flight cap of 50 % of the queue in `submit`.
8. **Map `ValueError` from `submit` ("message too large") to 422 rather than letting it become a 500?** Default: **422 `invalid_data`** with `details: [{"field": "body", "reason": "message_too_large"}]`.
