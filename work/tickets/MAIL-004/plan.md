Status: APPROVED (2026-12-06, Ming: Q41–Q59 defaults)

# Plan — MAIL-004: POST /v1/messages and GET /v1/messages/{id} with in-memory idempotency

Gate: `plan-approval` (P1, High paths `app/**`). Ming's choices are in `## Questions for Ming` (Q41–Q59). Every
question has a default, and none of them blocks the plan, so the status is `READY`.

**Proposed split (Q41, default: split).** This plan covers two tickets and two PRs, in this order:
- **Part A = MAIL-004a.** Request body limits for `/v1/preview`, and the preview OpenAPI 503 plus `Retry-After`
  (spaceM#96 items 1–2). This is the **first PR**. The orchestrator creates the `MAIL-004a` ticket on main if Ming
  approves the split.
- **Part B = MAIL-004.** The messages API, idempotency and GET status. It builds on Part A's `read_json_body`.

If Ming chooses one ticket instead, the implementer applies the Part A commits first and then the Part B commits on
`ticket/MAIL-004`, all in one PR.

---

## Scope summary

**Ticket (`work/tickets/MAIL-004/ticket.md`), Scope:**
> - `POST /v1/messages` {type, to, locale?, data}: 202 `{id, status: queued}`; required `Idempotency-Key` (≤ 128 chars)
> - Idempotency store in memory (24 h, bounded): same key + same body → 200 same response; different body → 409 `idempotency_conflict`
> - Errors: 422 `unknown_type` / `invalid_data` / `link_not_allowed`, 403 `type_not_allowed`, 503 `queue_full`
> - `GET /v1/messages/{id}`: own app only; never recipient or data
> - Exactly one recipient; reject lists, cc/bcc
> - Request body limits (port org-admin-api `body.py`: 411/413/415/422 order, after auth) — also covers `/v1/preview` (MAIL-002b gap)

**Ticket, Out of scope:** real key verification (MAIL-006); pause / `503 sending_paused` (MAIL-005).

**Ticket, Technical notes:**
> Hash the canonical body for idempotency comparison; never store the raw body beyond the queue
> Build `OutboundMail` only from registry-validated `type` and `app` (log-injection guard; MAIL-003c consult, batch 2026-12-05-1 Q33c). Use `request.app.state.dispatcher` / `request.app.state.status_store` (set by MAIL-003c) and the `running_app` test fixture.

**Spec §6:**
> Error shape is the org-admin-api one: `{"error": {"code", "message", "details"}}`. `details` never contains submitted values, only field paths.

**Spec §6.1:**
> | `202` `{ "id": "msg_…", "status": "queued" }` | accepted |
> | `200` same body | replay: same key, same body (within 24 h, same process) |
> | `409 idempotency_conflict` | same key, different body |
> | `401 unauthorized` | missing, unknown or revoked key |
> | `403 type_not_allowed` | type belongs to another app |
> | `422 unknown_type` / `invalid_data` / `link_not_allowed` | validation |
> | `503 queue_full` | in-memory queue full (default 1000) |
>
> `202` means queued, not delivered. A restart loses queued mail (M8).

(`429 rate_limited` and `503 sending_paused` from the same table are out of scope: there is no rate-limit ticket,
and `sending_paused` belongs to MAIL-005.)

**Spec §6.2:**
> `GET /v1/messages/{id}` | `{id, type, status, attempts, last_error_kind, created_at, sent_at}`; own app only; kept in memory 24 h; never the recipient or data. Status: `queued`, `sent`, `failed`, `dropped`, `suppressed` (staging allowlist).

**Spec §7.2:**
> Idempotency keys and message status: 24 h, bounded (oldest evicted first). Lost on restart.

**Spec §7.4:**
> `mail_queued|mail_sent|mail_retry|mail_failed|mail_paused id= type= app= attempt= smtp_code=` only. Never address, data, link or SMTP reply text.

**Decisions:**
- **M8 / M11:** queue, idempotency keys and status are in memory; no database.
- **M13:** "one `to` per request".
- **D2 / D7:** log events and fields only. The router adds no new log line; `mail_queued`, `mail_suppressed` and
  `mail_dropped reason=queue_full` already come from the dispatcher.
- **D4:** the caller stub works only in local/test; staging and production answer 401.
- **D6:** recipients are ASCII.
- **D3:** a type with no usable origin fails closed with 503.

**Project rules:**
- **R1:** no leaks.
- **R2:** one recipient, own types, `Idempotency-Key` required.
- **R7:** one error shape.
- **loop.config Domain focus:** "one recipient per request; `Idempotency-Key` required".

**Open debt issues this plan answers:**
- **spaceM#96 item 1:** preview 503 is missing from OpenAPI; no log line; no `Retry-After`.
- **spaceM#96 item 2:** no body cap.
- **spaceM#94** (422 echoes key names): handled in Q50.

## Acceptance criteria → verification

### Part A — MAIL-004a (body limits and preview)
The ticket's scope line on body limits, consult R5 / R-b, and spaceM#96 items 1–2.

| # | Criterion | How the reviewer verifies it |
|---|---|---|
| A1 | `/v1/preview` reads its body through the bounded reader. The order is: 401 (auth) → 411 if `Content-Length` is missing or not digits → 413 if the declared length is over 64 KiB → 415 unless the media type is `application/json` (parameters allowed) → 413 if the streamed body is longer than declared or over the cap → 422 `unprocessable` `[{"field":"body","reason":"incomplete"}]` for a short body or a 10 s read timeout → 422 `validation_error`. | `tests/test_body.py` (all); `test_preview_api.py › test_preview_body_limits_*` |
| A2 | An unauthenticated request with an oversized or chunked body gets the identical 401 body, and its body is never read. This holds in test (no header), staging and production. | `test_body.py › test_unauthenticated_body_never_read[test,staging,production]` (raw ASGI call; `receive` is never called) |
| A3 | A body of exactly 64 KiB passes the size checks; 64 KiB + 1 gives 413, both declared and streamed. | `test_body.py › test_cap_boundary`, `test_streamed_over_declared_413` |
| A4 | Every 411/413/415/422-incomplete response uses the R7 envelope with fixed text, and no submitted value appears in the response. | `test_body.py › test_errors_echo_nothing` (sentinel in the body and in `Content-Type`) |
| A5 | Preview OpenAPI lists 401, 403, 411, 413, 415, 422 and 503 (spaceM#96 item 1). Its `requestBody` schema has `$defs` inlined. `x-mail-app` is still absent. | `test_preview_api.py › test_preview_openapi_statuses`, the existing `test_preview_request_body_in_openapi`, the existing `test_stub_header_not_in_openapi` |
| A6 | The compose 503 ("Mail type is not configured", D3) carries `Retry-After: 30` (Q48), and with Q57 it logs one `mail_type_unconfigured type=… app=…` WARNING line. The line holds only type and app, both from the registry. | `test_render_context.py › test_no_origin_503_retry_after_and_log` |
| A7 | Existing preview behaviour is unchanged for well-formed JSON requests: 401 before a malformed body, an authenticated malformed body gives 422 with no input echoed, and 403/422 codes stay as they are. | the existing `test_preview_api.py`, `test_caller.py` and `test_calechip_types.py › test_preview_503_without_origin` all pass unmodified |

### Part B — MAIL-004 (messages API)

ACs 1–6 come from the ticket. ACs 7–20 are the consults' proposed additions (API §3 items 1–10, security R-a…R-i),
kept only where a scope line or a rule supports them.

| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | **Ticket AC1.** A valid request returns 202 `{id, status:"queued"}`, and the message reaches the transport exactly once, with the right recipient and subject. | `test_messages_api.py › test_post_202_reaches_transport_once` |
| 2 | **Ticket AC2.** Replaying the same key and body returns 200 with the same body and does not queue a second mail. Field order and whitespace do not matter. | `› test_replay_200_same_id_no_second_submit`, `› test_replay_ignores_key_order_and_whitespace` |
| 3 | **Ticket AC3.** The same key with a different body returns 409 `idempotency_conflict` with `details: null`. "Different" covers `to`, `data`, `type` and `locale`. | `› test_conflict_409[to,data,type,locale]` |
| 4 | **Ticket AC4.** A missing `Idempotency-Key` returns 422. An address list in `to` returns 422. | `› test_missing_key_422`, `› test_to_list_422` |
| 5 | **Ticket AC5.** A type owned by another app returns 403 `type_not_allowed`. | `› test_foreign_type_403` |
| 6 | **Ticket AC6.** GET of another app's message returns 404, and the body never contains the recipient. | `test_messages_status_api.py › test_other_app_404_identical`, `› test_get_never_has_recipient` |
| 7 | A failed first request does not consume the key: after 422, 403, 503 `queue_full` or 503 closed, the same key with a corrected body is accepted with 202. | `› test_failed_request_does_not_consume_key[...]` |
| 8 | Keys are scoped per app: the same key from simap and calechip gives two 202s and two sends. | `› test_same_key_two_apps_independent` |
| 9 | The idempotency store holds no recipient, `data`, raw body or raw key. `Idempotency-Key` appears in no response, log line or error. | `test_idempotency.py › test_store_holds_no_caller_strings`; `test_messages_api.py › test_leak_sentinels_everywhere` |
| 10 | `Idempotency-Key` must be 1–128 printable ASCII characters (`\x21-\x7e`). Anything else gives 422 `validation_error` with loc `["header","Idempotency-Key"]` (alias as declared) and no value echoed. | `› test_bad_key_422[empty,129,space,tab,non_ascii]` |
| 11 | `QueueFull` gives 503 `queue_full`; `DispatcherClosed` (shutdown or dead worker) gives 503 `service_unavailable` (Q54). Both carry `Retry-After: 30` and `details: null`, and the request never hangs. | `› test_queue_full_503_retry_after`, `› test_dispatcher_closed_503` |
| 12 | GET returns one identical 404 body (`not_found`, "Not Found", `details: null`) for another app's id, an unknown id, an expired id and a malformed id. The id is never echoed. | `test_messages_status_api.py › test_404_bodies_identical[...]` |
| 13 | The GET 200 body has exactly the keys `{id, type, status, attempts, last_error_kind, created_at, sent_at}`: never `app`, `to` or `data`. | `› test_get_own_200_exact_keys` |
| 14 | Body limits apply to POST `/v1/messages` in the same order as A1, after auth and after header validation. | `test_messages_api.py › test_post_body_limits[411,413,415,incomplete]`, `› test_401_before_header_and_body` |
| 15 | `to` is exactly one plain ASCII addr-spec: at most 254 characters, local part at most 64, a domain of LDH labels with at least one dot, no domain literal, no display name, no comments. Lists, `cc`, `bcc` and `reply_to` give 422, and the value is never echoed (D6, M13, MAIL-003c 💭-7). | `test_recipient.py` (all); `› test_to_variants_422_no_echo` |
| 16 | The router adds no log line. Logs across the whole flow contain no recipient, data or key (caplog at DEBUG, all loggers). | `› test_leak_sentinels_everywhere` |
| 17 | Two concurrent requests with the same key and body give one 202 and one 200 with the same id, one `submit` and one send. | `› test_concurrent_same_key_one_send` |
| 18 | **D4.** In staging and production, POST and GET answer the identical 401. The transport is never called, the idempotency store stays empty, and the body is never read. | `› test_d4_staging_production_401[staging,production]` |
| 19 | POST (200/202) and GET 200 responses carry `Cache-Control: no-store`. | asserted in the tests for AC1, AC2 and AC13 |
| 20 | `OutboundMail.type` and `.app` come from `rendered.type` and `rendered.app`. A type such as `"X\nmail_sent id=…"` gives 422 `unknown_type`, and no forged line appears in the log. | `› test_log_injection_type_422`, plus a code read |
| 21 | Replay works even after the registry or origins changed: the lookup runs before compose. | `› test_replay_before_compose` (swap `app.state.registry` for an empty registry; replay still 200) |
| 22 | OpenAPI for POST lists 200, 202, 401, 403, 409, 411, 413, 415, 422 and 503, with the required `Idempotency-Key` header parameter. OpenAPI for GET lists 200, 401 and 404. `x-mail-app` is absent. | `› test_messages_openapi` |
| 23 | With the local allowlist set and a stranger recipient: POST returns 202 `queued` (Q42), the transport gets 0 calls, and GET returns `suppressed`. | `› test_allowlist_suppressed_post_queued_get_suppressed` |

## Ming verification after merge

1. **Local curl against Mailpit (after Part B).** The service runs locally on uvicorn's default port 8000.

   ```bash
   docker compose up -d mailpit
   APP_ENV=local MAIL_TRANSPORT=mailpit MAIL_APP_ORIGINS='{"simap":["https://simap.mmlabs.online"]}' make dev
   KEY=$(uuidgen)
   BODY='{"type":"SIMAP_DEVICE_ASSIGN","to":"an@example.com","data":{"member_name":"An","device":{"name":"MBP-14 #23"},"assigned_by":"Binh","assigned_at":"2026-12-04T09:00:00+07:00"}}'
   curl -sS -i http://localhost:8000/v1/messages -H "X-Mail-App: simap" -H "Idempotency-Key: $KEY" -H "Content-Type: application/json" -d "$BODY"
   ```

   Then check each step in turn:
   - The first call gives 202 with `{"id":"msg_…","status":"queued"}`.
   - Repeating the same command gives 200 with the same id. The Mailpit UI (http://localhost:8025) shows exactly **one** mail, to `an@example.com`.
   - The same key with `"member_name":"Bình"` gives 409 `idempotency_conflict`.
   - `curl -sS http://localhost:8000/v1/messages/<id> -H "X-Mail-App: simap"` gives `"status":"sent"`, with no `to` in the body.
   - The same GET with `-H "X-Mail-App: calechip"` gives 404.
   - Adding `-H "Transfer-Encoding: chunked"` to the POST gives 411 `length_required`.

   `X-Mail-App` stands in for `Authorization: Bearer` until MAIL-006 (D4).

2. **Content-Length requirement for callers (before P5 / P6a / P6b).** Every caller must send `Content-Length` (no
   chunked upload) and `Content-Type: application/json`.
   - httpx with `json=`, Node `fetch` with a string body, curl `-d` and `pg_net` (libcurl, jsonb body) all do.
   - Ming confirms for each caller when it switches over. The `mmlabs-online/deployment` proxy entry (P5) must not
     strip `Content-Length` or re-chunk the request.
   - Proposed new `work/ming-todo.md` item, which the orchestrator adds on main.
3. **Spec doc updates (Part B, commit B6).** The implementer edits `docs/spec-v1.md` in the PR. Ming reviews those
   edits, because the spec is the source of truth:
   - §6.1: adds 411/413/415, `Retry-After` on `queue_full`, and "a failed request does not consume the key; keys
     are per app; the replay returns the original body".
   - §6.2: 404 for another app's id.
   - §9: the `Content-Length` note, and "409 is permanent; read GET for the outcome".

## Files to create / modify

### Part A — MAIL-004a

| File | Change | Required because | High path? |
|---|---|---|---|
| `app/core/errors.py` | Add `RETRY_AFTER_SECONDS = 30` (Q48). Add `LengthRequiredError` (411 `length_required`), `PayloadTooLargeError` (413 `payload_too_large`) and `UnsupportedMediaTypeError` (415 `unsupported_media_type`), next to `ServiceUnavailableError` (l.71-73). Add the three codes to the `ErrorBody.code` description (l.106-113). Leave `_HTTP_CODES` (l.145-158) alone: it already has them. | A1, A4, R7 | **Yes** |
| `app/api/body.py` | **New.** Port of org-admin-api `app/modules/releases/body.py` (`read_json_body`, `inline_schema`), with module constants `MAX_BODY_BYTES = 64 * 1024` and `READ_TIMEOUT_S = 10.0` (Q56). Callers pass `cap`/`timeout_s`, so tests can shrink them. Keep the docstring order line and credit the source. | A1–A4 | **Yes** |
| `app/modules/preview/router.py` | Replace `PreviewRequest.model_validate_json(await request.body())` and its `except` (l.54-63) with `body = await read_json_body(request, PreviewRequest, cap=MAX_BODY_BYTES, timeout_s=READ_TIMEOUT_S)`. Use `inline_schema(PreviewRequest)` in `openapi_extra` (l.32-37). Add 411, 413, 415 and 503 to `responses` (l.38-42). Remove the now-unused imports. | A1, A5 | **Yes** |
| `app/render/compose.py` | At l.47-51: `raise ServiceUnavailableError("Mail type is not configured", headers={"Retry-After": str(RETRY_AFTER_SECONDS)})`. With Q57, add one `logger.warning("mail_type_unconfigured type=%s app=%s", mail_type.name, mail_type.app)` just before it, plus a module `logger`. | A6, spaceM#96 item 1 | **Yes** |
| `tests/test_body.py` | **New.** Exercises `read_json_body` through a minimal FastAPI app built in the test (one route, `cap=1024`) plus the real `/v1/preview` for D4 (A2). | A1–A4 | No |
| `tests/test_preview_api.py` | Add the body-limit cases on the real route (411 chunked, 415 `text/plain`, 413 over the cap via a monkeypatched `MAX_BODY_BYTES` or a 64 KiB + 1 body) and `test_preview_openapi_statuses`. Existing tests stay unmodified. | A1, A5, A7 | No |
| `tests/test_render_context.py` | Add `test_no_origin_503_retry_after_and_log` next to `test_no_origin_is_503_after_validation` (l.147). | A6 | No |
| `tests/test_errors.py` | Add one parametrized test: the three new classes give status, code, fixed message and `details: null` through the handler. | A4 | No |

### Part B — MAIL-004

| File | Change | Required because | High path? |
|---|---|---|---|
| `app/api/recipient.py` | **New, pure.** `strict_recipient(value: str) -> str` (rules in API contract below). It raises only `ValueError("invalid recipient")`, never chained from an exception that quotes the input. It reuses `parse_single_recipient` (`app/delivery/mail.py:13-29`) and adds the ASCII, length, LDH and literal checks. | AC15, D6, R2 | **Yes** |
| `app/core/idempotency.py` | **New, pure.** `canonical_json`, `IdempotencyConflict`, `IdempotencyStore` (design in Approach §B2). No FastAPI import. | AC2, AC3, AC7–AC9, §7.2 | **Yes** |
| `app/core/errors.py` | Add `QueueFullError(ServiceUnavailableError)` (code `queue_full`, message "Mail queue is full", `Retry-After`). Add `IdempotencyConflictError(ConflictError)` (code `idempotency_conflict`, message "Idempotency-Key reused with a different body", `details=None`). Add both codes to the `ErrorBody` description. | AC3, AC11 | **Yes** |
| `app/delivery/dispatcher.py` | Add `class MessageTooLarge(ValueError)` after `DispatcherClosed` (l.45-47), and raise `MessageTooLarge("message too large")` at l.111-112 (same text, so the existing tests at `test_delivery_dispatcher.py:199,765` still pass) (Q53). | AC (422 not 500) | **Yes** |
| `app/modules/messages/__init__.py` | **New**, empty. | repo pattern (`app/modules/<name>/router.py`, consult API §1) | **Yes** |
| `app/modules/messages/schemas.py` | **New.** `MessageRequest`, `MessageAccepted`, `MessageStatus` (see API contract). | AC1, AC13, AC15 | **Yes** |
| `app/modules/messages/router.py` | **New.** `POST /messages` and `GET /messages/{message_id}` (Approach §B3/§B4). | AC1–AC23 | **Yes** |
| `app/api/v1.py` | `router.include_router(messages_router)` unconditionally, next to `types_router` (l.12-13). Not gated by `PREVIEW_ENVS`. | AC18 (mounted everywhere, D4 handled by `get_caller`) | **Yes** |
| `app/main.py` | One line after l.112: `app.state.idempotency = IdempotencyStore()`, plus its import. | AC2 | **Yes** |
| `tests/test_recipient.py` | **New.** Unit tests for `strict_recipient`. | AC15 | No |
| `tests/test_idempotency.py` | **New.** Unit tests for the store and `canonical_json`. | AC2, AC3, AC7–AC9 | No |
| `tests/test_messages_api.py` | **New.** POST API tests. | AC1–AC5, AC7–AC11, AC14–AC23 | No |
| `tests/test_messages_status_api.py` | **New.** GET API tests. | AC6, AC12, AC13, AC18 | No |
| `docs/spec-v1.md` | Edits to §6.1, §6.2 and §9 (see Ming verification 3). Does not touch the §0 decisions. | Ming verification 3 | No (docs) |

**Not touched:**
- Hotspots and out of scope: `app/registry/**`, `templates/**`, `tests/test_identifier.py`, `tests/test_calechip_*`
  (MAIL-007b).
- `app/core/config.py` and `.env.example`: no new settings (Q56).
- `app/delivery/status.py`: the cap stays as it is (Q52, Q55).
- `app/api/caller.py`, `app/api/schemas.py`: reused unchanged.
- The `app/api/deps.py` that consult R2 proposed: not created (see Specialist input).

## Data model / migration

No database (M11). Memory only:
- **`IdempotencyStore`**: `OrderedDict[bytes, _Entry]`.
  - Key: `HMAC-SHA256(secret, app_key + "\x00" + idempotency_key)`, 32 bytes.
  - `_Entry` is a frozen slots dataclass with `fingerprint: bytes` (32 bytes), `message_id: str`,
    `status: Literal["queued"]` (or the `MailStatus` subset if Q42 chooses the real status) and
    `created: float` (`time.monotonic`).
  - `secret = secrets.token_bytes(32)` per store instance, so per process. It is never logged, never in Settings,
    and has `repr=False`.
  - TTL 24 h, cap 100 000 (Q52). Worst case is roughly 30–50 MB.

## API contract

| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| POST | `/v1/preview` (Part A) | unchanged body; `Content-Length` and `Content-Type: application/json` now required | unchanged | 200, 401, 403, **411**, **413**, **415**, 422, **503** (+`Retry-After`) | stub caller, local/test (D4) |
| POST | `/v1/messages` | Header `Idempotency-Key` (required, `^[\x21-\x7e]{1,128}$`); body `MessageRequest` `{type, to, locale?, data}` (≤ 64 KiB, JSON) | 202 / 200 `MessageAccepted` `{id, status:"queued"}`, `Cache-Control: no-store` | 202, 200 (replay), 401, 403 `type_not_allowed`, 409 `idempotency_conflict`, 411, 413, 415, 422 (`validation_error`, `unprocessable`, `unknown_type`, `invalid_data`, `link_not_allowed`), 503 `queue_full` / `service_unavailable` (+`Retry-After: 30`) | own types only (registry `app` == caller) |
| GET | `/v1/messages/{message_id}` | — | 200 `MessageStatus`, `Cache-Control: no-store` | 200, 401, 404 | own app only (`record.app == caller.app_key`) |

**`MessageRequest`:** `ConfigDict(extra="forbid", hide_input_in_errors=True)`, with fields:
- `type: TypeName`
- `to: Annotated[StrictStr, Field(max_length=254), AfterValidator(strict_recipient)]`
- `locale: Locale | None = None` (reserved, ignored)
- `data: MailDataIn`

`TypeName`, `Locale` and `MailDataIn` come from `app/api/schemas.py`. There is no `cc`, `bcc`, `from`, `subject`,
`priority` or `reply_to` field.

**`strict_recipient` rules**, all raising `ValueError("invalid recipient")`:
- `value.isascii()`, and `len(value) <= 254`.
- `parse_single_recipient(value) == value`. This refuses `,;<>`, whitespace, CR/LF and display names, and refuses
  any rewrite such as comments or quoting.
- Exactly one `@`, and a local part of 1–64 characters.
- The domain has at least 2 labels; each label matches `[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?`. That allows
  `xn--` A-labels, and refuses `[...]` literals, a trailing dot and empty labels.
- No IDNA codec (Q51).

**`MessageAccepted`:** `{id: str, status: Literal["queued"]}`.

**`MessageStatus`:** `ConfigDict(extra="forbid")`, with fields:
- `id: str`
- `type: str`
- `status: MailStatus`
- `attempts: int`
- `last_error_kind: ErrorKind | None`
- `created_at: datetime`
- `sent_at: datetime | None`

It is built field by field from `StatusRecord` (`app/delivery/status.py:20-29`). Never `asdict`, never `app`.

**Error envelope details:**
- 409 `details: null`.
- 503 `details: null`.
- 422 `invalid_data` for `MessageTooLarge`: `[{"field":"data","reason":"message_too_large"}]`.
- 422 `invalid_data` for a `ValueError` from `build_email` (unreachable after the validator; defence in depth):
  `[{"field":"to","reason":"invalid_recipient"}]`.

## Tests to write

### Part A

| Test (file › name) | Covers |
|---|---|
| `test_body.py › test_ok_reads_and_validates` (also `application/json; charset=utf-8`) | A1 |
| `› test_missing_length_411` (async generator body → chunked) | A1 |
| `› test_non_digit_length_411[“-1”, “1e3”, “ 12”, “١٢”]` | A1 (`isascii` + `isdigit`) |
| `› test_declared_over_cap_413_not_read` (receive spy: no `http.request` consumed) | A1, A3 |
| `› test_cap_boundary` (exactly `cap` → passes size checks; `cap + 1` → 413) | A3 |
| `› test_streamed_over_declared_413` (declared small, sends more: ASGI `receive` script) | A3 |
| `› test_wrong_media_type_415[text/plain, missing, application/jsonx]` | A1 |
| `› test_order_411_before_415` (no length and text/plain → 411) and `› test_413_before_415` | A1 order |
| `› test_short_body_422_incomplete` | A1 |
| `› test_read_timeout_422_incomplete` (`receive` that blocks; `timeout_s=0.05`) | A1 |
| `› test_client_disconnect_422_incomplete` | A1 |
| `› test_malformed_json_422_validation_error_loc_body` | A1, A4 |
| `› test_errors_echo_nothing` (sentinel in body, Content-Type and Content-Length) | A4 |
| `› test_unauthenticated_body_never_read[test-no-header, staging, production]` (raw ASGI call to `/v1/preview`, 1 MiB declared) | A2 |
| `› test_inline_schema_has_no_defs` | A5 |
| `test_preview_api.py › test_preview_body_limits[411,413,415]` | A1 on the real route |
| `test_preview_api.py › test_preview_openapi_statuses` (401, 403, 411, 413, 415, 422, 503) | A5 |
| `test_render_context.py › test_no_origin_503_retry_after_and_log` (`Retry-After == "30"`; caplog has exactly one `mail_type_unconfigured type=CTX app=…` line, with no data sentinel) | A6 |
| `test_errors.py › test_body_limit_errors_envelope[411,413,415]` | A4, R7 |

### Part B

| Test (file › name) | Covers |
|---|---|
| `test_recipient.py › test_valid[“an@example.com”, “a.b+c@sub.example.co”, “x@xn--bcher-kva.ch”]` | AC15 |
| `› test_invalid[list-as-str “a@x.com, b@y.com”, “Bob <a@x.com>”, “a@x.com\r\nBcc: c@y.com”, zero-width “a@x.com​”, “a@bücher.ch”, “ä@x.com”, “a@[1.2.3.4]”, “a@localhost”, “a@x..com”, “a@-x.com”, “a@x.com.”, “(c)a@x.com”, “\"a b\"@x.com”, 65-char local, 255 total, “”, “a@@x.com”]` | AC15 |
| `› test_error_text_fixed` (message == "invalid recipient", `__cause__` and `__context__` are None) | R1 |
| `test_idempotency.py › test_canonical_json_order_and_whitespace_insensitive` | AC2 |
| `› test_canonical_json_ascii_and_vietnamese` (`canonical_json({"n":"Nguyễn"}).isascii()`; the `é` NFC vs NFD bodies differ) | Q46 |
| `› test_canonical_json_nan_refused` (ValueError) | robustness |
| `› test_get_miss_then_put_then_replay` | AC2 |
| `› test_conflict_raises` | AC3 |
| `› test_scope_per_app` | AC8 |
| `› test_key_case_sensitive` | AC2 |
| `› test_ttl_boundary` (fake clock: just under 24 h → hit; at 24 h + ε → miss) | §7.2 |
| `› test_cap_evicts_oldest` (cap=3) | §7.2 |
| `› test_put_existing_raises` | invariant |
| `› test_store_holds_no_caller_strings` (scan `vars`, `repr` and every entry for the key, app, `to` and data sentinels; the entry key is 32 bytes) | AC9 |
| `› test_hmac_not_plain_sha256` and `› test_secret_per_instance` (two stores give different digests) | Q45 |
| `test_messages_api.py › test_post_202_reaches_transport_once` (poll `transport.calls` with `wait_for`) | AC1, AC19 |
| `› test_replay_200_same_id_no_second_submit` (spy on `Dispatcher.submit`) | AC2 |
| `› test_replay_ignores_key_order_and_whitespace` | AC2 |
| `› test_conflict_409[to,data,type,locale]` | AC3 |
| `› test_missing_key_422`, `› test_bad_key_422[...]` | AC4, AC10 |
| `› test_to_list_422`, `› test_to_variants_422_no_echo[cc, bcc, reply_to, object, int, non-ascii, two addrs]` | AC4, AC15 |
| `› test_foreign_type_403`, `› test_unknown_type_422`, `› test_invalid_data_422`, `› test_link_not_allowed_422` | AC5, scope errors |
| `› test_failed_request_does_not_consume_key[422 data, 403, queue_full, closed]` | AC7 |
| `› test_same_key_two_apps_independent` | AC8 |
| `› test_queue_full_503_retry_after` (swap `app.state.dispatcher` for an unstarted `Dispatcher(..., max_size=1)`) | AC11 |
| `› test_dispatcher_closed_503` (`await dispatcher.aclose(0)` inside `running_app`) | AC11 |
| `› test_message_too_large_422` (monkeypatch `dispatcher.MAX_MESSAGE_BYTES` small) | Q53 |
| `› test_post_body_limits[411,413,415,incomplete]` | AC14 |
| `› test_401_before_header_and_body` (no `X-Mail-App` + missing key + bad body → 401) | AC14, D4 |
| `› test_422_header_before_body_read` (bad key + chunked body → 422, not 411) | order |
| `› test_concurrent_same_key_one_send` (`asyncio.gather`) | AC17 |
| `› test_replay_before_compose` | AC21 |
| `› test_allowlist_suppressed_post_queued_get_suppressed` (`make_settings(mail_recipient_allowlist=[...])`) | AC23, Q42 |
| `› test_log_injection_type_422` | AC20 |
| `› test_leak_sentinels_everywhere` (sentinels in the `to` local part, data and the key; across 202, 200, 409, 422, 403, 503 ×2 and a forced 500 via a monkeypatched `build_email` raising `RuntimeError(sentinel)`; asserts on body, headers and caplog at DEBUG for all loggers) | AC9, AC16, R1 |
| `› test_d4_staging_production_401[staging,production]` (identical body, store empty, transport untouched) | AC18 |
| `› test_messages_openapi` | AC22 |
| `test_messages_status_api.py › test_get_own_200_exact_keys` (+ `Cache-Control`, ISO datetimes) | AC13, AC19 |
| `› test_get_after_send_status_sent` | §6.2 |
| `› test_other_app_404_identical`, `› test_404_bodies_identical[other, unknown, expired (fake now on StatusStore), malformed “x”, “msg_ZZ…”, 300-char]` | AC6, AC12 |
| `› test_get_never_has_recipient` | AC6 |
| `› test_get_unauthenticated_401` | D4 |

## Approach

### Part A (MAIL-004a)

1. **Errors.** Add the classes listed above. Each takes a message and nothing else, and passes `details=None` to
   `AppError` (as `RateLimitedError` does, l.62-69). `RETRY_AFTER_SECONDS = 30` lives in `errors.py`, so
   compose and Part B use one constant.
2. **`app/api/body.py`.** Port `body.py` verbatim (PEP 695 generic `read_json_body[M: BaseModel]` is fine on 3.12),
   adapted to this repo:
   - `UnprocessableError` already exists (`errors.py:48-52`).
   - The 422 path re-raises `RequestValidationError` with `loc` prefixed by `"body"`, and
     `include_url/input/context=False`, `from None`. This matches what preview does today (l.57-63), so
     `_validation_error_handler` keeps only type/loc/msg.
3. **Preview.** Call `read_json_body` right after the `get_caller` dependency. Nothing else in the handler changes.
   This is a behaviour change on a dev-only route (411/415 for clients without `Content-Length` or JSON); note it
   in the PR body.
4. **Compose 503.** Add `Retry-After`. With Q57, also add the single log line, using `mail_type.name` and
   `mail_type.app` from the registry, never `type_name`.
5. **Rules:**
   - R1: every new error text is fixed, and the tests carry a sentinel.
   - R7: the envelope comes from `AppError`.
   - R6: no new settings.

### Part B (MAIL-004)

**B1. `strict_recipient`** (pure; rules in API contract).
- Compute everything into a boolean, then `raise ValueError("invalid recipient")` **outside** any `except` block,
  as `parse_single_recipient` does, so there is no `__context__` that quotes the input.

**B2. `app/core/idempotency.py`** (pure).
- `canonical_json(value: Mapping[str, Any]) -> bytes` =
  `json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")`.
  The value is `body.model_dump(mode="json")`, with `locale` included (Q46/Q58).
- `class IdempotencyConflict(Exception)`.
- `IdempotencyStore(*, ttl_seconds=86_400.0, cap=100_000, clock=time.monotonic, secret: bytes | None = None)`.
- `_scope(app, key) -> bytes` and `_fingerprint(canonical) -> bytes` use HMAC-SHA256 with `self._secret`.
- `get(app, key, canonical) -> tuple[str, str] | None`:
  - prune first;
  - a miss returns None;
  - a hit with a matching fingerprint (`hmac.compare_digest`) returns `(message_id, status)`;
  - a mismatch raises `IdempotencyConflict`.
- `put(app, key, canonical, message_id, status) -> None`:
  - raises `ValueError` if the scope key exists (unreachable by the invariant below);
  - appends, prunes the TTL, then pops the oldest while `len > cap`.
- `__len__` for tests.
- Pruning is front-to-back while `created <= now - ttl`. Insertion order is age: there is no re-insert on a hit.

**B3. POST handler** (`app/modules/messages/router.py`). Order, matching both consults (R-a / API R1):

```python
@router.post("/messages", status_code=202, openapi_extra={"requestBody": ... inline_schema(MessageRequest)},
             responses={200: {"model": MessageAccepted, "description": "Replay"}, 401/403/409/411/413/415/422/503: ErrorEnvelope})
async def send_message(request, response, caller: Annotated[Caller, Depends(get_caller)],
                       idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128,
                                                              pattern=r"^[\x21-\x7e]+$")]) -> MessageAccepted:
    body = await read_json_body(request, MessageRequest, cap=MAX_BODY_BYTES, timeout_s=READ_TIMEOUT_S)
    # INVARIANT: no `await` below this line. lookup -> compose -> submit -> record runs as one step on the
    # event loop, so two requests with the same key can never both send (AC17). Moving compose or build_email
    # to a thread needs a "pending" reservation first.
    ...
```

Then, with no await:
1. `canonical = canonical_json(body.model_dump(mode="json"))`.
2. `store.get(...)`:
   - `IdempotencyConflict` → `IdempotencyConflictError()`, raised outside the except (flag pattern).
   - A hit → `response.status_code = 200` and return the stored body.
3. `rendered = compose(registry, caller_app=caller.app_key, type_name=body.type, data=body.data, origins=settings.mail_app_origins)`.
4. `message = build_email(rendered, to=body.to)`. A `ValueError` → 422 `invalid_data` `to/invalid_recipient` (flag pattern).
5. Build the mail:

   ```python
   OutboundMail(id=new_message_id(), type=rendered.type, app=rendered.app,
                priority="high" if rendered.priority is Priority.HIGH else "normal",
                to=body.to, message=message)
   ```

   Never `body.type` or `caller.app_key` (Q33c). The explicit priority mapping keeps mypy strict without a cast.
6. `dispatcher.submit(mail)`. Catch **`DispatcherClosed` before `QueueFull`** (subclass, `dispatcher.py:45`):
   - `DispatcherClosed` → `ServiceUnavailableError("Service Unavailable", headers=Retry-After)`.
   - `QueueFull` → `QueueFullError()`.
   - `MessageTooLarge` → 422.
   - Any other `ValueError` (duplicate id, not serialisable) is left to propagate to the 500 envelope.
   - Raise outside the `except` and `del mail` on failure.
7. `store.put(caller.app_key, idempotency_key, canonical, mail.id, "queued")`, only after `submit` returned (Q47).
8. `response.headers["Cache-Control"] = "no-store"`, then return `MessageAccepted(id=mail.id, status="queued")` (Q42).

Other points:
- State is read per request from `request.app.state.{settings,registry,dispatcher,idempotency}`, as in the ticket
  note. Tests can swap the dispatcher.
- No log line in the router (AC16). The dispatcher already logs `mail_queued`, `mail_suppressed` and
  `mail_dropped reason=queue_full`.

**B4. GET handler.**
1. `get_caller`.
2. If `not _ID.fullmatch(message_id)` (`^msg_[0-9a-f]{32}$`), or the record is None, or
   `record.app != caller.app_key`, then `raise NotFoundError("Not Found")`. That is one statement, so every case
   takes one code path and gets the same envelope as the framework's 404 (`not_found`, "Not Found", null).
3. Set `Cache-Control: no-store`.
4. Return a `MessageStatus` built field by field.

No `Path` constraints, so there is no FastAPI 422 for odd ids (Q49).

**B5. Wiring.** Mount the router in `v1.py` and add the `main.py` state line.

**B6. Spec docs.** Edit §6.1, §6.2 and §9 as listed in Ming verification 3.

**Rules applied:**
- **R1:** fixed texts, sentinels everywhere, no new log lines.
- **R2:** own types via compose, `strict_recipient`, a required key.
- **R4:** headers only via `build_email`.
- **R5:** the fake transport only, and `real_network_calls` stays autouse.
- **R6:** no new env.
- **R7:** `AppError` subclasses.
- **R8:** no other repo touched.

### Commit sequence

**Part A, MAIL-004a.** About 330 changed lines (about 120 app, 210 tests).
1. `feat: body-limit errors (411/413/415) and RETRY_AFTER_SECONDS` — `errors.py`, `test_errors.py`.
2. `feat: bounded JSON body reader ported from org-admin-api` — `app/api/body.py`, `tests/test_body.py` (minimal
   app parts).
3. `feat: /v1/preview reads its body through the bounded reader` — `preview/router.py`, `test_preview_api.py`,
   the D4 cases in `test_body.py`.
4. `fix: compose 503 carries Retry-After and logs mail_type_unconfigured (spaceM#96)` — `compose.py`,
   `test_render_context.py`.

**Part B, MAIL-004.** About 1 000 changed lines (about 330 app, 620 tests, 40 docs).
1. `feat: strict single-recipient validator` — `app/api/recipient.py`, `tests/test_recipient.py`.
2. `feat: in-memory idempotency store with HMAC-scoped keys` — `app/core/idempotency.py`,
   `tests/test_idempotency.py`.
3. `feat: queue_full and idempotency_conflict errors; MessageTooLarge` — `errors.py`, `dispatcher.py`.
4. `feat: POST /v1/messages with required Idempotency-Key` — `modules/messages/{__init__,schemas,router}.py`
   (POST), `v1.py`, `main.py`, `tests/test_messages_api.py`.
5. `feat: GET /v1/messages/{id}, own app only` — `router.py` and `schemas.py` (GET),
   `tests/test_messages_status_api.py`.
6. `docs: spec §6.1/§6.2/§9 for idempotency, body limits and Retry-After` — `docs/spec-v1.md`.

### Mutation list for the reviewer

Each mutant must make at least one listed test fail.

| # | Mutant | Killed by |
|---|---|---|
| M1 | Remove `store.put` | `test_replay_200_same_id_no_second_submit` |
| M2 | `put` before `submit`, or `put` in a `finally` | `test_failed_request_does_not_consume_key[queue_full,closed]` |
| M3 | Fingerprint over `data` only, or without `locale` | `test_conflict_409[to,type,locale]` |
| M4 | Scope key without `app` | `test_same_key_two_apps_independent`, `test_scope_per_app` |
| M5 | Lookup after `compose` | `test_replay_before_compose` |
| M6 | `await asyncio.sleep(0)` between lookup and `put` | `test_concurrent_same_key_one_send` |
| M7 | TTL `<` ↔ `<=`, or the TTL check removed | `test_ttl_boundary` |
| M8 | Cap evicts the newest | `test_cap_evicts_oldest` |
| M9 | A plain `hashlib.sha256`, or the secret drawn per call | `test_hmac_not_plain_sha256`, `test_replay_…` |
| M10 | `ensure_ascii=False` | `test_canonical_json_ascii_and_vietnamese` |
| M11 | GET without the `record.app` check | `test_other_app_404_identical` |
| M12 | GET 403 for another app, or 422 for a malformed id | `test_404_bodies_identical` |
| M13 | GET returns `asdict(record)` (adds `app`) | `test_get_own_200_exact_keys` |
| M14 | Drop `isascii`, the dot rule or the literal rule in `strict_recipient` | `test_recipient.py › test_invalid[...]` |
| M15 | Validator error text includes the value | `test_to_variants_422_no_echo` |
| M16 | `Idempotency-Key` pattern allows a space, or `max_length` 129 | `test_bad_key_422` |
| M17 | `except QueueFull` before `except DispatcherClosed` | `test_dispatcher_closed_503` (expects `service_unavailable`) |
| M18 | `Retry-After` removed from `QueueFullError` or the compose 503 | `test_queue_full_503_retry_after`, `test_no_origin_503_retry_after_and_log` |
| M19 | `OutboundMail(type=body.type, app=caller.app_key)` | code read (behaviourally equal after compose; the reviewer checks the line) |
| M20 | `body.py`: skip the `Content-Length` check, `>` ↔ `>=` on the cap, or no `received > length` check | `test_missing_length_411`, `test_cap_boundary`, `test_streamed_over_declared_413` |
| M21 | `body.py`: no content-type check, or a prefix match (`startswith("application/json")`) | `test_wrong_media_type_415[application/jsonx]` |
| M22 | Preview still calls `request.body()` | `test_preview_body_limits[411]` |
| M23 | `Cache-Control` removed | AC19 asserts |
| M24 | `get_caller` moved after `read_json_body` | `test_unauthenticated_body_never_read`, `test_401_before_header_and_body` |
| M25 | `MessageTooLarge` not caught (500) | `test_message_too_large_422` |

## Specialist input used

Both consults agree on most points. Where they differ:

| Topic | API platform engineer | Security architect | Plan |
|---|---|---|---|
| Path | `app/modules/messages/router.py`, not `app/api/v1/messages.py` (clashes with `app/api/v1.py`) | — | **Adopted** |
| Split | split 004a/004 | — | **Adopted as default** (Q41) |
| Check order | 401 → header 422 → body → lookup → compose → submit → record | same | **Adopted** |
| POST status in staging | always `queued` | real `suppressed` | **Default `queued`** (Q42): spec §6.1 shows exactly `"status": "queued"` for 202 and the spec wins. GET still shows `suppressed`. |
| `Idempotency-Key` read | declared `Header` | manual after auth | **Default declared `Header`** (Q43). Both consults agree that FastAPI resolves the `get_caller` dependency before validating params, so 401 still wins; a test pins it. Pydantic messages for length/pattern carry no input, OpenAPI documents the header for free, and the loc is the standard `["header", …]`. |
| Key scoping | composite `(app, key)` | HMAC digest | **Default HMAC digest** (Q44): fixed 32 bytes per entry, and no caller string kept for 24 h (a key like `device-assign:123` or a calechip notification id can be meaningful). It costs the same, since the HMAC secret exists anyway. |
| Fingerprint | HMAC per-process key | same | **Adopted** (Q45) |
| `ensure_ascii` | `True` | `False` | **Default `True`** (Q46). Both are deterministic for equal parsed values. `True` makes the output pure ASCII, so `.encode("ascii")` can never fail, even on a lone surrogate from a `\ud800` escape if the JSON parser lets one through, where `False` + UTF-8 encode would raise and give a 500. Size makes no difference at ≤ 64 KiB. |
| Store what | only accepted | only accepted | **Adopted** (Q47) |
| `Retry-After` | 5 s | 30 s | **Default 30 s** (Q48). The queue drains at 1 mail/s, so 5 s on a full 1000-slot queue mostly invites another 503 and a retry storm. A shutdown or restart takes longer than 5 s. One constant serves queue_full, closed and compose. |
| `DispatcherClosed` | `service_unavailable` | same as `queue_full` | **Default `service_unavailable`** (Q54): honest for operators. Callers retry any 5xx the same way (spec §9). |
| GET malformed id | `Path(max_length=64)` (422 when too long) | regex in handler → 404 | **Default handler regex → 404** (Q49): one shape, no oracle |
| `Location`, `Idempotent-Replayed` headers | `Location` yes, replay header no | — | **Rejected** (Q59): not in spec §6.1 (planner rule 1), and easy to add later |
| `app/api/deps.py` typed deps | yes | — | **Rejected**: the ticket note says to use `request.app.state.*` directly as preview does. It saves a file and avoids reshaping preview. |
| `MessageTooLarge` subclass | yes | 422 `invalid_data` | **Adopted** (Q53), field `data` (the only caller-controlled content; `body` is used for transport-level problems) |
| spaceM#94 fix here | — | yes, about 10 lines | **Default no** (Q50): the fix changes the expectations in `tests/test_calechip_types.py` l.161/166/256, a MAIL-007b file in progress. See Q50. |
| Recipient strictness | ASCII + `parse_single_recipient` | + LDH, ≥ 1 dot, no literal, local ≤ 64 | **Adopted the stricter set** (Q51) |
| Cap | 100 000 | 100 000 | **Adopted** (Q52). `StatusStore` is unchanged; debt issue (Q55). |
| Body cap | constants 64 KiB / 10 s | same | **Adopted** (Q56) |
| Per-app queue fairness | — | debt linked to MAIL-006 | **Adopted as debt** (Q55) |
| `allow_nan=False` | yes | — | **Adopted** (a safety net: a NaN reaching it gives a `ValueError` in tests; in the API pydantic's JSON parser is expected to refuse `NaN` first, and a test pins 422) |
| D4 tests, mount everywhere | — | R-i | **Adopted** (AC18) |
| Missing key code | generic `validation_error` | `validation_error` with custom details | **Generic `validation_error`** (follows from Q43) |

## Assumptions

- **MAIL-007b (IN_PROGRESS, parallel)** touches `app/registry/**`, `templates/calechip/**`,
  `tests/test_identifier.py`, `tests/test_calechip_types.py`, `tests/test_calechip_parity.py` and `tests/golden/**`.
  This plan touches none of them. The 007b preview test at `test_calechip_types.py:295-305` uses httpx `json=`, which
  sends `Content-Length` and `application/json`, so it passes after Part A unchanged.
- **MAIL-005 (BACKLOG, after this ticket)** also edits `app/main.py`, `app/core/errors.py` and
  `app/delivery/dispatcher.py`. The edits here are kept small (`main.py` +2 lines, `dispatcher.py` +4 lines,
  `errors.py` additive classes) so MAIL-005 rebases cleanly. MAIL-005 should reuse `RETRY_AFTER_SECONDS` or its own
  pause value for `sending_paused`.
- **spaceM#96** item 3 (Identifier leftovers) is closed by MAIL-007b (batch Q36). Items 1–2 are closed by Part A.
  Whichever of the two PRs merges last closes #96 (orchestrator).
- `httpx.ASGITransport` does not run the lifespan. Tests that need the worker use `running_app(...)`; others use
  `create_app` + `ASGITransport` as the preview tests do. `FakeTransport` is imported from
  `tests/test_delivery_dispatcher.py:50` (or a 6-line local copy, implementer's choice).
- FastAPI does not read the request body for a route without a body parameter. The implementer confirms this with
  the receive-spy test (A2/AC18). If FastAPI does read it, stop and record it in impl-log.
- Pydantic's JSON parser (jiter) rejects `NaN`/`Infinity` and lone surrogates in strings. Either way the plan is
  safe: `allow_nan=False` + `ensure_ascii=True`. The implementer records what jiter does in impl-log.
- Two `asyncio.gather`ed requests over `ASGITransport` actually interleave at the body read. If the test cannot show
  interleaving, it stays as a regression guard and the invariant comment carries the argument.
- The replay `id` may be unknown to GET once `StatusStore` has evicted it (cap 10 000 < the 24 h volume). This is
  accepted and documented in spec §6.1 (Q52/Q55).
- Part B starts from `main` after Part A merges (split case), so `read_json_body` exists.

## Blocking questions

None.

## Split proposal

The whole ticket is about 1 330 changed lines across 2 endpoints, body limits, the store and about 75 tests. That
is more than one implement/review cycle (planner rule 2).

**Recommendation (Q41 default): two tickets, two PRs, both High.**
1. **MAIL-004a** (S, about 330 lines, 4 commits): body limits (`app/api/body.py`, the three errors), the preview
   migration, the preview OpenAPI 411/413/415/503, and `Retry-After` plus the log line on the compose 503
   (spaceM#96 items 1–2). Independent of the messages work, and reviewable on its own.
2. **MAIL-004** (M, about 1 000 lines, about 62 % tests, 6 commits): everything else above.

**Alternatives:**
- (b) One ticket and one PR with 10 commits, Part A commits first.
- (c) Three tickets, moving GET out to MAIL-004b (about 200 lines). Not recommended: GET is small and shares the
  router and the own-app rule.

## Questions for Ming

41. **Split into MAIL-004a (body limits + preview) and MAIL-004 (messages API)?**
    - Why: one PR would be about 1 330 lines, more than one review cycle. 004a is independent and closes spaceM#96
      items 1–2.
    - **Default: split, 004a first** (the orchestrator creates the MAIL-004a ticket on main).
42. **POST status in staging (allowlist suppressed): always `queued`, or the real `suppressed`?**
    - Why: the security consult prefers honesty for debugging. Spec §6.1 shows exactly `"status": "queued"`, and
      GET already shows `suppressed`.
    - **Default: always `queued`** (spec as written; POST never reveals allowlist membership).
43. **Read `Idempotency-Key` with a declared FastAPI `Header` (pattern `^[\x21-\x7e]{1,128}$`) or manually after
    auth?**
    - Why: declared is less code and documents itself in OpenAPI, and 401 still comes first (the dependency is
      resolved before params; pinned by a test). Manual gives custom `details`.
    - **Default: declared `Header`**, giving 422 `validation_error` with loc `["header","Idempotency-Key"]`.
44. **Per-app key scoping: composite `(app, key)` or an HMAC digest of `app\0key`?**
    - Why: the digest keeps no caller strings in memory for 24 h and has a fixed size. Same cost.
    - **Default: HMAC digest.**
45. **HMAC-SHA256 with a per-process random secret (`secrets.token_bytes(32)`, never logged or configured) for the
    key digest and the body fingerprint, instead of plain SHA-256?**
    - Why: `to` + small `data` is low-entropy. A plain hash found in a heap dump could be brute-forced back to the
      recipient. A restart already loses the store (M8).
    - **Default: yes, HMAC.**
46. **Canonical JSON for the fingerprint: `ensure_ascii=True` or `False`?**
    - Why: both are deterministic. `True` gives pure ASCII output that can never fail to encode (a lone
      surrogate would 500 under `False`).
    - **Default: `ensure_ascii=True`**, with `sort_keys=True`, separators `(",",":")`, `allow_nan=False`, over
      `{type, to, locale, data}`.
47. **Store only accepted outcomes (202), so a 4xx/5xx never consumes the key?**
    - Why: a caller that fixes its body or retries after `queue_full` must get through.
    - **Default: yes.** Stated in spec §6.1.
48. **`Retry-After` value for 503 `queue_full`, shutdown/closed, and the compose "type not configured" 503?**
    - Why: the queue drains at 1/s, so 5 s mostly triggers another 503, and a restart takes longer than 5 s.
    - **Default: 30 s** (one constant `RETRY_AFTER_SECONDS`). The spec §6.1 table gains it for `queue_full`.
49. **GET with a malformed id: 404 from the handler (regex `^msg_[0-9a-f]{32}$`) rather than a FastAPI 422?**
    - Why: one shape for other-app / unknown / expired / malformed, so there is no oracle.
    - **Default: 404 in the handler, no `Path` constraints.**
50. **Fix spaceM#94 (422 echoes caller-chosen key names) in this ticket?**
    - Why: the fix changes expectations in `tests/test_calechip_types.py` (l.161/166/256), which MAIL-007b is
      editing now. The leak is low (authenticated caller only, not logged), and `/v1/messages` inherits it rather
      than worsening it.
    - **Default: no.** Leave #94 open with a comment that `/v1/messages` inherits it. Fix it in a small follow-up
      ticket right after MAIL-007b merges.
51. **Recipient strictness for `to`?** The rules: ASCII only, ≤ 254 characters, local part ≤ 64, LDH domain labels
    with at least one dot, no domain literal, no display name or comments, and `parse_single_recipient(v) == v`.
    IDN domains must be sent as `xn--` A-labels. No IDNA codec.
    - Why: D6 is ASCII-only, and Python's `idna` is IDNA 2003 (`ß`→`ss`, the same mailbox confusion).
    - **Default: yes, as listed.**
52. **Idempotency store cap: 100 000 entries (about 30–50 MB worst case), TTL 24 h, oldest evicted first; keep the
    `StatusStore` cap at 10 000?**
    - Why: about 87 k mails/24 h can be accepted at 1/s, so a 10 000 cap would evict keys inside the TTL and allow
      duplicate mail.
    - **Default: yes.** A replay may then return an id that GET no longer knows; this is documented.
53. **Add `class MessageTooLarge(ValueError)` in `dispatcher.py` and map it to 422 `invalid_data`
    `[{"field":"data","reason":"message_too_large"}]`?**
    - Why: the router should not match on message strings. Today it would become a 500. It is a 3-line compatible
      change.
    - **Default: yes.**
54. **What should `DispatcherClosed` (shutdown or dead worker) return?**
    - Why: labelling it `queue_full` misleads operators, and clients retry any 5xx the same way.
    - **Default: 503 `service_unavailable` + `Retry-After: 30`**, caught before `QueueFull`.
55. **Open two `debt` issues (`project:mail-service`)?**
    - (a) The `StatusStore` cap of 10 000 is below the 24 h volume, so GET can 404 early and a replay can point at
      an evicted id.
    - (b) Per-app queue fairness or a 429: one leaked key can fill the shared 1000-slot queue. Linked to MAIL-006.
    - Why: both are real but out of this ticket's scope.
    - **Default: yes, the orchestrator files both.**
56. **Body cap: module constants 64 KiB / 10 s read timeout, `Content-Length` required (411), shared by preview and
    messages?**
    - Why: the largest legitimate body is a few KB. Settings would add `.env.example` and `config.py` churn (a
      MAIL-005 hotspot).
    - **Default: constants.** Switch to env settings only if ops need tuning without a release.
57. **spaceM#96 item 1 asks for a log line when a type has no usable origin: add `mail_type_unconfigured type=…
    app=…` (WARNING, registry values only) and record it as D12 (addendum to D2/D7)?**
    - Why: a missing `MAIL_APP_ORIGINS["calechip"]` would otherwise fail every calechip mail with no trace in the
      logs. A new event name needs your decision.
    - **Default: yes, record D12.**
58. **Is `locale` part of the "same body" comparison?**
    - Why: it is reserved and ignored in v1, but it is in the request.
    - **Default: yes.** Same content means same bytes after canonicalisation, and a different `locale` gives 409.
59. **Extra response headers not in the spec: `Location: /v1/messages/{id}` on 202/200 and `Idempotent-Replayed`?**
    - Why: the consult suggested `Location`, but spec §6.1 does not list it, and the 200/202 status already marks
      a replay.
    - **Default: neither, for now.** `Cache-Control: no-store` stays (preview precedent).
