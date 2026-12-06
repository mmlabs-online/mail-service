# Consult: api-platform-engineer — MAIL-004

# MAIL-004 consult: api-platform-engineer (read-only)

Read: the ticket, spec §5–§9, D1–D11, `CLAUDE.md`, the MAIL-002b/003c/007 notes, `app/**`, tests conftest, and org-admin-api `releases/body.py` with its callers. I could not read `work/tickets/MAIL-007b/consult-security-architect.md`; it does not exist, and 007b has only `ticket.md`. `gh issue view 96` is blocked here, so spaceM#96 item 1 is taken from your description (preview lacks a 503 in OpenAPI).

## 1. Findings

**Stale or wrong in the ticket**
- **Wrong path.** `app/api/v1/messages.py` cannot coexist with the module `app/api/v1.py`. The repo pattern is `app/modules/<name>/router.py`. Use `app/modules/messages/router.py`, and `schemas.py` next to it if wanted. Mount it unconditionally in `build_v1_router` (`app/api/v1.py:10-16`); only preview is gated by `PREVIEW_ENVS`.
- **`app/core/idempotency.py` is fine** as a location.
- **Missing `Retry-After`.** `RateLimitedError` (`errors.py:62`) is the only error class that sets it, so nothing else in the repo does.
- **Missing error classes.** `errors.py:145-158` already maps 411/413/415 to codes in `_HTTP_CODES`, but there are no `AppError` subclasses. `Conflict` exists but not `idempotency_conflict`. There is no `queue_full`.
- **Stale error-code list.** `ErrorBody.code`'s description (`errors.py:106-113`) must list `idempotency_conflict`, `queue_full`, `length_required`, `payload_too_large` and `unsupported_media_type`. Its `details` text must also stay accurate.
- **Test fixture already exists.** `running_app` is in `tests/conftest.py:64`. The ticket's "use the `running_app` fixture" is satisfied; it only needs `transport=FakeTransport()`.
- **Settings cost.** Every new `Settings` field must also be in `.env.example` (`test_env_example.py:38`), and `config.py` is a merge hotspot with MAIL-005.
- **Preview gap (spaceM#96 item 1).** `compose` can raise `ServiceUnavailableError` (`compose.py:50`, D3 fail closed), but `/v1/preview` documents only 401/403/422 (`preview/router.py:38-42`). It also reads `await request.body()` with no cap and no content-type check (`:56`).

**Facts the design builds on**
- `Dispatcher.submit` is synchronous and raises `QueueFull`. `DispatcherClosed` is a subclass of `QueueFull` (`dispatcher.py:40-47`). It can also raise `ValueError("message too large" | "duplicate message id" | "message not serialisable")` (`:100-112`). Returned `"suppressed"` means the staging allowlist matched.
- `compose()` and `build_email()` are synchronous. `RenderedMail.type/app` come from the registry (`compose.py:61-63`), so passing `rendered.type/app` into `OutboundMail` satisfies the log-injection guard by construction.
- `StatusRecord.app` exists (`status.py:23`). That is what makes the own-app check on GET possible. `StatusStore` keeps final records only 24 h, with a cap of 10 000.
- `get_caller` (`caller.py:29`) returns `Caller(app_key)`, and 401 is identical for every refusal.
- Preview already has the right test pins: unauthenticated malformed JSON is 401 (`test_caller.py:64`), and authenticated malformed JSON is 422 with no input echoed (`test_preview_api.py:151`).

## 2. Recommendations, mapped to ACs

### R1. Contract, `POST /v1/messages`

**Request**
- Model with `extra="forbid"` and `hide_input_in_errors=True`:
  - `type: TypeName`, `data: MailDataIn` and `locale: Locale | None`, reused from `app/api/schemas.py` (MAIL-002b R9).
  - `to: StrictStr` with `max_length=254`.
- Validate `to` in a `field_validator`:
  - It must be ASCII (D6 and the MAIL-003c security note).
  - It must pass `parse_single_recipient`.
  - It raises a fixed-text `ValueError`.
  - Result: lists, `cc` and `bcc` give 422 `validation_error` with only path/type/msg.
- Do not accept `priority`, `from` or `subject` from the caller.

**Header**
- `Idempotency-Key` as a declared `Header(...)`: 1..128 characters, pattern `^[\x21-\x7e]+$`.
- It shows up as required in OpenAPI. FastAPI raises a dependency error (401) before collecting param errors, so 401 still wins.
- A missing or invalid key gives 422 `validation_error` (AC4), loc `["header","idempotency-key"]`. The value is never echoed.
- The key is never logged. Mail logs keep only the D2 fields.

**Responses**
- 202 `{id, status: "queued"}`, with `Location: /v1/messages/{id}` and `Cache-Control: no-store`.
- Replay is 200 with the same body and the same `Location`.
- Declare `status: Literal["queued"]` (see Q1).
- Errors:
  - 401
  - 403 `type_not_allowed`
  - 409 `idempotency_conflict` (`ConflictError` subclass, `details: null`, fixed message)
  - 411, 413, 415
  - 422 (`validation_error`, `unknown_type`, `invalid_data`, `link_not_allowed`)
  - 503 `queue_full`, plus 503 `service_unavailable` for the D3 "type not configured" case

**503 `queue_full`**
- Map `QueueFull` to `ServiceUnavailableError` subclass `QueueFullError` (code `queue_full`) with `Retry-After: 5`.
- Map `DispatcherClosed` (also stopped or dead worker) to plain `service_unavailable`, also with `Retry-After`. A mislabelled `queue_full` would mislead operators. Check `DispatcherClosed` before `QueueFull` when catching.
- Spec §9's Python client treats 5xx as transient, so retries keep working.

**Order of checks (preserve 401 → body → 422 → 403)**
1. `get_caller` (401).
2. Header param validation (422).
3. `read_json_body`: 411, then 413, then 415, then bounded read (413/422 incomplete), then JSON parse → 422 `validation_error`.
4. Idempotency lookup. The key must not be recorded yet; see R3.
5. `compose` (422 `unknown_type`, 403, 422 `invalid_data`, 422 `link_not_allowed`, 503).
6. `build_email`, then `OutboundMail`, then `submit`.
7. Record the key.

**`ValueError` mapping**
- `build_email` and `OutboundMail.__post_init__` raise `ValueError("invalid recipient")`. The `to` validator should make this unreachable. If it happens anyway, return 422 `invalid_data` with `[{"field":"to","reason":"invalid_recipient"}]`.
- Add `class MessageTooLarge(ValueError)` in the dispatcher (a one-line, compatible change) so the router does not match on message strings. Map it to 422 `invalid_data` with `[{"field":"data","reason":"message_too_large"}]`. "duplicate message id" and "not serialisable" fall through to the 500 envelope. Keep that.

### R2. Router placement and dependencies (AC1)
- New `app/api/deps.py` with typed deps in the `get_caller` style:
  - `get_dispatcher`, `get_status_store`, `get_idempotency_store`
  - `DispatcherDep`, `StatusStoreDep`, `IdempotencyDep` as `Annotated[...]` aliases
  - a `get_registry` alias if wanted. Preview keeps reading `app.state` directly; do not refactor it.
- In `create_app` (`main.py`), add `app.state.idempotency = IdempotencyStore()`, one line next to the other state.
- The `create_app` signature stays unchanged. Tests swap `app.state.idempotency` for a store with a fake clock before sending requests.
- The queue-full test can swap in `Dispatcher(..., max_size=1)` unstarted. The router reads state per request.

### R3. Idempotency store (AC1–AC3)

**Scope and key**
- Key = `(caller.app_key, idempotency_key)`, compared exactly and case-sensitively. One app can never see or collide with another's keys. 409 and 200 reveal nothing across apps.

**What is hashed**
- A canonical JSON of the parsed request: `{type, to, locale, data}` with `sort_keys=True`, separators `(",",":")`, `ensure_ascii=True` and `allow_nan=False`.
- `allow_nan=False` turns NaN or Infinity into a 422 instead of a 500. Check whether pydantic's JSON parser lets them through `dict[str, Any]`; if not, this is only a safety net.
- Hash the parsed request before registry validation. That makes replay independent of the registry and compose.
- The hash is HMAC-SHA256 with a per-process random key (`secrets.token_bytes(32)`), compared with `hmac.compare_digest`.
  - A plain digest of a body containing a recipient is brute-forceable from a heap dump (R1).
  - The store holds only the digest, the id and the timestamp. It never holds `to`, `data` or the raw body (MAIL-007 security follow-up and the ticket's technical notes).

**What is recorded, and when**
- Record only after `submit` succeeds, as `{hash, id, created_at}`.
- Failed requests are never recorded:
  - 422, 403, 409, 503 `queue_full` and 5xx all leave the key free.
  - A client can retry with a corrected body, or retry after `queue_full`, using the same key.
  - This must be stated in the docs and pinned by tests.
- A body-level 422 or a bad header never reaches the store.

**Replay and conflict**
- Same app, key and hash gives 200 with the stored `{id, status:"queued"}`, unchanged even if the mail later failed or was dropped. The caller reads the outcome from GET.
- A different hash gives 409. No compose, no queue, no log of body details.
- Do the lookup before compose, so a replay works even if the registry or origins changed in between.

**Concurrency**
- `read_json_body` is the last `await`. Everything from lookup to `put` is synchronous: lookup, compose, build, `submit`, record.
- On a single event loop, two concurrent same-key requests are therefore serialised. The second sees the first's record and replays, with no in-flight state needed.
- Make this a documented invariant in the router: "no await between lookup and record". It would break if `compose` ever moves to a thread.
- Test it with two `asyncio.gather`ed identical posts: exactly one 202, one 200, one transport call.

**TTL and bound**
- Use the same shape as `StatusStore`: `OrderedDict`, injectable `now`, TTL 24 h, pruned on `get` and `put`.
- Unlike `StatusStore`, every entry is evictable, since there is no live state.
- Cap: spec §7.2 says "bounded, oldest evicted first". At 1 mail/s pacing the service can accept about 87k mails per 24 h in the worst case. A cap of 10 000 (the status store's) would silently evict keys inside the TTL under sustained load, so a retry could duplicate mail.
- Default cap: 100 000 entries, about 40–60 MB worst case. Document that eviction before 24 h is possible only above that rate.
- Eviction needs no log line: D2/D7 list events and a new one needs Ming.
- Replay can return an id whose GET is already 404, because the status store prunes finals at 10 000. That is acceptable; document it.

### R4. `GET /v1/messages/{id}` (AC6)
- Response `MessageStatus`:
  - `id`, `type`, `status` (`Literal` of the 5 states), `attempts`
  - `last_error_kind: Literal[transient|permanent|quota|auth|internal] | None`
  - `created_at`, `sent_at` (aware datetimes; `sent_at` may be null)
  - Never `app`, `to` or `data`.
  - `Cache-Control: no-store`.
- Auth first, then `status_store.get(id)`. Return 404 `not_found` when the record is missing or expired, `record.app != caller.app_key`, or the id is malformed.
  - The body is the standard 404 envelope, identical in all cases. Do not use 403.
- Declare the path as `Path(max_length=64)` only. Do not add a `^msg_[0-9a-f]{32}$` pattern that returns 422: a uniform 404 avoids an oracle and a differing error shape.
- An id is 128-bit random, so enumeration is not feasible.

### R5. Body limits (new AC), reference port
- Do not use middleware. Auth is a dependency and must run first, and the reference is a helper called from the handler after `get_caller`.
- Port `body.py` to `app/api/body.py`, covering `read_json_body` and `inline_schema`.
- Add `LengthRequiredError` (411 `length_required`), `PayloadTooLargeError` (413 `payload_too_large`) and `UnsupportedMediaTypeError` (415 `unsupported_media_type`) to `errors.py`, with generic fixed messages.
- Cap `Content-Length` and the streamed total. Return 415 unless the media type is `application/json`.
- On a read timeout or short body, 422 `unprocessable` with `[{"field":"body","reason":"incomplete"}]`.
- Constants, not settings: `MAX_BODY_BYTES = 64 * 1024` and `READ_TIMEOUT_S = 10`.
  - This avoids `.env.example` and `test_env_example` churn and the `config.py` hotspot (see Q2).
  - Tests that need a smaller cap monkeypatch the module constant or take `cap` as an argument.
  - 64 KiB is far above the real payloads: PlainText fields are length-bounded and the 512 KiB message cap sits behind it.
- Chunked uploads are refused (411). The spec §9 callers (httpx, Node fetch with a string body, `pg_net`) all send `Content-Length`. Flag for the P5 deployment entry: the proxy must not strip it.
- Migrate `/v1/preview` to the same helper:
  - It replaces `PreviewRequest.model_validate_json(await request.body())`.
  - Preview becomes strict on content type and length. That is a behaviour change on a dev-only route; note it in the PR.
  - The existing 401-before-malformed-JSON and 422-no-input tests still pass.
- Use `inline_schema` for the messages `requestBody` in OpenAPI. Preview currently emits `model_json_schema()` with `$defs`, which does not resolve in the hand-written `requestBody`; check it renders in Swagger.

### R6. OpenAPI
- Declare on `POST /v1/messages`:
  - `responses` 200, 202, 401, 403, 409, 411, 413, 415, 422 and 503, using `ErrorEnvelope` for the errors.
  - the `Idempotency-Key` header, via the declared param
  - a `Location` response header on 200/202
  - a `Retry-After` header on 503
- Declare on preview: 503, 411, 413, 415 (spaceM#96 item 1).
- Add a test that `/openapi.json` contains these statuses for both routes. `test_caller.py:73` is the pattern. Also assert that `X-Mail-App` is still not exposed.

### R7. Test strategy
- Use `running_app(settings, transport=FakeTransport(), registry=example_registry)` plus `ASGITransport(app=app)`.
  - httpx `ASGITransport` does not start the lifespan, so the `running_app` context supplies the worker.
  - Reuse `ORIGINS` and `make_settings(mail_app_origins=ORIGINS)`.
- For "reaches the transport once", poll `transport.calls` with `asyncio.wait_for`, not a fixed sleep. The dispatcher paces at 1/s, but the first send is immediate (`_last_call=-inf`), so one-message tests need no fake clock.
- Tests:
  - 202 plus the transport called once; recipient and subject checked on the message.
  - Replay: 200, same id, `len(calls) == 1`, same `Location`.
  - 409 on different `data`, different `to`, or different `locale`.
  - Missing or invalid key: 422. The key is never echoed. Cases: 129 characters, a space, non-ASCII.
  - Failed first request, then retry with the same key and a corrected body: 202. Same for a 503 `queue_full` followed by success.
  - Concurrent same key via `gather`.
  - 401 before a header or body error (no header, bad body, bad key).
  - Foreign type: 403. Unknown type: 422 `unknown_type`.
  - `to` as list/`cc`/`bcc`/non-ASCII/multiple addresses: 422 with no value in the response (sentinel check).
  - Cross-app key isolation: the same key from simap and calechip gives two independent 202s.
  - TTL: after a fake clock past 24 h the key is free again. Cap: oldest evicted first.
  - Store contents: no `to`, no `data`, no raw body (introspect `__dict__`/repr).
  - Log injection: `type="X\nmail_sent id=..."` gives 422 `unknown_type` and no forged line in `caplog`.
  - Staging allowlist with a stranger recipient: 202 and the transport called 0 times.
  - `caplog` at DEBUG for all loggers across the whole flow: no recipient, no data, no Idempotency-Key.
  - GET: own message 200 (keys exactly the model's, never `to`/`data`/`app`). Other app, unknown, malformed and expired ids give 404 with identical bodies. Unauthenticated gives 401.
  - Body limit: no CL → 411, over the cap → 413, `text/plain` → 415, short or timed-out body → 422 incomplete. The order is pinned: 401 first, then 411/413/415.
  - The same body-limit tests for preview.
  - OpenAPI statuses, as in R6.

## 3. Missing ACs (proposed additions)
1. A failed first request (any 4xx/5xx, including `queue_full`) does not consume the key.
2. Keys are scoped per app.
3. The store never contains the recipient, `data` or the raw body, and `Idempotency-Key` appears in no log or error.
4. `Idempotency-Key` is 1–128 printable ASCII; other values give 422.
5. `queue_full` and shutdown give 503 with `Retry-After`. The worker-dead case does not hang.
6. `GET` returns 404 for another app's, unknown, expired and malformed ids, with identical bodies, and a documented field set that excludes `app`.
7. Body limits: 401 first, then 411, 413, 415, 422. They apply to `/v1/preview` and `/v1/messages`.
8. OpenAPI covers the new statuses and headers, and preview gains its missing 503 (spaceM#96 item 1).
9. `to` is ASCII and single (D6; security note from MAIL-003c).
10. Log lines reuse the existing `mail_queued` event. The router adds no log line with request-derived text.

## 4. Risks
- **High (duplicate mail).** A cap lower than the 24 h acceptance rate evicts keys inside the TTL. Mitigation: R3 cap and a test.
- **Medium (race).** Adding an `await` or a thread hop between lookup and record breaks atomicity. Mitigation: comment, gather test.
- **Medium (stale record).** A replay returns "queued" for a mail that later failed; callers must read GET. Document in spec §6.1/§9.
- **Medium (merge hotspots).** `main.py` and `errors.py` are shared with MAIL-005. Keep edits to a single line each in `main.py`, and merge main before review.
- **Medium (breaking change on preview).** 411/415 for clients not sending `Content-Length` or JSON content type. Preview is a dev route; note it in the PR.
- **Low (proxy).** Chunked requests are refused. Flag in the P5 deployment entry.
- **Low (sync render).** Rendering runs on the event loop. Acceptable at this volume (≤1/s).

## 5. Size and split
This is bigger than M: body helper plus preview migration, 6 error classes, the idempotency store, two endpoints, OpenAPI work and about 40 tests. Both halves touch High paths (`app/**`).

Proposed default: split into two tickets and two PRs.
- **MAIL-004a** (S): `app/api/body.py`, the three body-limit errors, the preview migration, the preview OpenAPI 503/411/413/415, and their tests.
- **MAIL-004** (M): the messages router, `idempotency.py`, `deps.py`, `QueueFullError`, `IdempotencyConflictError`, the `MessageTooLarge` dispatcher subclass, the `main.py` line, and the docs for spec §6.1/§9.

004a is independent and reviewable apart (the same shape as how `PlainText` was split in 002b). If Ming prefers one PR, keep the two halves as separate commits.

## 6. Open questions (each with a default)
1. Should the POST body report the original `queued` even when the staging allowlist suppressed the mail? Default: yes, always `Literal["queued"]`. The suppression is visible via GET `suppressed` (spec §6.2) and POST never leaks allowlist membership. Alternative: return `suppressed`, which changes the enum.
2. Body cap constants or settings? Default: constants (64 KiB, 10 s). Avoids `.env.example` and config churn. Switch to `MAIL_MAX_BODY_BYTES` etc. if ops want to tune it without a release.
3. `Retry-After` on `queue_full` and shutdown 503. Default: 5 s. It is additive to the spec §6.1 table (which lists it only for `sending_paused`); update the spec table.
4. Missing `Idempotency-Key`: generic `validation_error` or a dedicated code such as `idempotency_key_required`? Default: generic `validation_error` (the preview pattern; clients branch on 422 anyway).
5. Idempotency cap 100 000 versus status cap 10 000. Default: 100 000, and leave the status store alone. Replay can then point at an id GET no longer knows; record this in the docs.
6. `MessageTooLarge` subclass in `dispatcher.py` (touches a MAIL-003c file). Default: yes, it is a three-line change. Alternative: pre-check size in the router, which duplicates the cap.
7. Split into 004a/004. Default: split (see §5).
8. Add an `Idempotent-Replayed: true` header on replays? Default: no. The 200 versus 202 status already distinguishes replays, and it is easy to add later.
9. `locale` in the hash? Default: yes, since "same body" means identical content. It is reserved and ignored, but it still counts.

Files are all under `/home/user/wt-MAIL-004`. Key references: `app/api/v1.py:10-16`, `app/api/caller.py:29`, `app/modules/preview/router.py:38-56`, `app/core/errors.py:106-113,145-158`, `app/delivery/dispatcher.py:40-112`, `app/delivery/status.py:23-82`, `app/render/compose.py:50`, `tests/conftest.py:64`, `tests/test_env_example.py:38`. Reference: `/home/user/mmlabs-online/org-admin-api/app/modules/releases/body.py`, wired in `releases/app_router.py:74-78`.
