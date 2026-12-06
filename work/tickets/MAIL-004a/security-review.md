

## Attempt 1

**Verdict: PASS.** No 🔴 findings. There is one 🟡: an authenticated caller can trigger a 500 with a `Content-Length` header made of more than 4300 digits. It is a cheap fix and I recommend it before merge.

Reviewed `git diff origin/main...HEAD` (7 commits, `13b0547`) after `git fetch origin`. The worktree `/home/user/wt-MAIL-004a` is untouched (`git status` is clean). All probing ran in a copy at `/tmp/claude-0/s/800010598047/scratchpad/m4a`, against real uvicorn 0.54.0 with both `--http httptools` (the Docker default, since `uvicorn[standard]` is installed) and `--http h11`. Starlette 1.10.0, FastAPI 0.165.1, pydantic-core 2.50.5.

`app/api/body.py` is the org-admin-api reader with only the docstring and the two constants changed (I checked with `diff`).

### Findings

🟡 **A long `Content-Length` with leading zeros gives a 500 instead of 411/413**, at `app/api/body.py:33` (`length = int(value)`).
- **Evidence:** I sent `Content-Length: ` followed by 5000 zeros and then `42`, with a valid 42-byte body.
  - Under httptools the parser accepts the header, because leading zeros do not overflow it. The app's `int(value)` then fails, because Python refuses to convert strings over 4300 digits (`sys.int_info.default_max_str_digits`).
  - The response is `500 internal_error`, and an `ERROR unhandled_exception … exc_type=ValueError … body.py:33 in _declared_length` line is logged.
  - h11 rejects the same request with a 400. The ASGI test client would also give a 500.
- **Risk:** Low. It needs an authenticated caller (auth runs first), nothing leaks, and the 500 envelope and log line are clean. But the check is supposed to be a strict guard, A1 promises a fixed 411/413, and any authenticated caller can produce ERROR log noise. MAIL-004 Part B will reuse this reader on `/v1/messages` in production.
- **Fix** (I applied it in the scratch copy: the probe then returns the normal 422, and `test_body.py` plus `test_preview_api.py` still pass, 52 tests):
  ```python
  def _declared_length(request: Request, cap: int) -> int:
      value = request.headers.get("content-length")
      if value is None or not value.isascii() or not value.isdigit():
          raise LengthRequiredError("Content-Length is required")
      digits = value.lstrip("0") or "0"
      if len(digits) > len(str(cap)) or int(digits) > cap:
          raise PayloadTooLargeError("Request body is too large")
      return int(digits)
  ```
- **Tests to add** in `tests/test_body.py`:
  - `"0" * 5000 + str(len(body))` passes the size checks.
  - `"9" * 5000` gives 413 with the fixed envelope.

💭 **Submitted key names are echoed back in error details.** This already happens on `main`, so it is not a regression here (A7 keeps preview unchanged).
- `PreviewRequest` uses `extra="forbid"`. An unknown top-level key comes back in `loc`: sending `{"victim@example.com":1}` returns `loc:["body","victim@example.com"]`.
- The `data` validation in compose does the same: `field:"data.victim@example.com"`.
- These go only to the caller who sent them, and they are never logged (I grepped the server log: 0 hits). But this is the shared reader for Part B, where R1 leaks would matter more. Suggest a `debt` issue to drop or mask keys on `extra_forbidden` (for example, report `loc` as `["body"]` with type `extra_forbidden`).

💭 **`received > length` in `_read` cannot happen under uvicorn.** Both parsers frame the body by `Content-Length`: httptools answers 400 to bytes past the declared length, and h11 treats them as the next request. Keep the check as defence in depth; the tests reach it through raw ASGI.

💭 **uvicorn reads and discards the rest of a declared body after an early 413.** On a keep-alive connection that declared 10 GB, uvicorn kept reading about 10 GB in 5 s on loopback. `on_body` throws the data away once the response is complete, so memory does not grow, but bandwidth and CPU are spent. Body size should also be capped at the reverse proxy; that belongs in a deployment-repo ticket (R8).

### What I probed (raw sockets against real uvicorn, both parsers)

**`Content-Length` forms**
- `+42`, `42 1`, `-1`, a 2^64 string of digits and `9`×5000: httptools answers 400 itself. h11 answers 400, except 2^64, which reaches the app and gets 413.
- Leading zeros (`00042`): accepted, correct.
- Two identical headers or `42, 42`: httptools 400; h11 merges them into one value and the request is handled normally.
- Two different values: 400 on both.
- 10 GB declared: 413 without reading the body.
- `Expect: 100-continue` with a declared length over the cap: 413, and no `100 Continue` is sent.

**Length versus the stream**
- Exactly 64 KiB: passes the size checks. 64 KiB + 1: 413.
- Declared longer than what is sent: 422 `incomplete` after exactly 10.0 s, and the connection stays usable.
- Declared shorter than what is sent: framed by the parser (see the third 💭).
- Chunked with no length: 411. Chunked plus `Content-Length`: httptools 400; h11 handles it normally.

**Timeout and tiny chunks**
- The 10 s timeout covers the whole read, not each chunk (`asyncio.timeout` wraps `_read`). Slowloris at 1 byte/s got 422 at 10.0 s on both parsers.
- 64 KiB sent as 65,536 one-byte TCP segments: handled in 0.3 s.

**`Content-Type`**
- 415 for: missing, `application/json-patch+json`, `application/jsonx`, `application/json, text/plain`.
- Accepted: `APPLICATION/JSON ; charset=UTF-8`.
- Two headers with JSON first: only the first is used, so it is accepted (harmless).
- `charset=utf-16`: 422 `json_invalid`.

**Auth before body (D4)**
- Unauthenticated 10 GB declared or chunked: identical 401 body, no read.
- The raw-ASGI tests confirm `receive` is never called in test and staging (401) and in production (404, because preview is not mounted there).
- Before the app runs, uvicorn buffers at most 64 KiB per connection, then stops reading.

**Echo**
- Every 411/413/415/422-incomplete body is fixed text.
- The uvicorn log at `--log-level debug` and the app log contained no submitted values. `body.py` has no logging.

**JSON abuse within 64 KiB** (`PreviewRequest.model_validate_json`)
- Nesting 30k arrays or 10k objects deep: `json_invalid` "recursion limit exceeded" in under 1 ms.
- A 65k-digit integer: `json_invalid` "number out of range".
- 6000 duplicate keys (the last one wins), 5500 keys, 7000 strings: each about 1 ms.
- `1e999999999`, `NaN` and long float strings are accepted into `data: dict[str, Any]` as inf/nan. That is harmless for preview, because the type's data model validates afterwards.

**D12 log line**
- `logger.warning("mail_type_unconfigured type=%s app=%s", mail_type.name, mail_type.app)`: both values come from the registry entry, which is found by exact `type_name` match.
- The test asserts the exact message, WARNING level, one line, and that the data sentinel never appears.
- `Retry-After: 30` reaches the response through `_app_error_handler(headers=exc.headers)`.

**Checks in the scratch copy:** `pytest` 997 passed, 1 xfailed; `ruff check` clean; `mypy --strict app` clean.

### Follow-ups (out of scope)
1. **org-admin-api:** the same `int(value)` 500 is in `app/modules/releases/body.py`, which `users/router.py` and both release routers use. Open a ticket there (R8).
2. **Debt:** stop echoing submitted keys in `extra_forbidden` details (the first 💭) before Part B ships `/v1/messages`.
3. **Deployment:** cap body size at the reverse proxy (for example `client_max_body_size 64k`), and note that uvicorn has no timeout on slow headers.
4. From the impl-log: M24 (reading the body before auth) shows up only as a hung test. Wrap `_raw` in `asyncio.wait_for` so it fails instead.
