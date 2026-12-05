<!-- Consult: security-architect — MAIL-003b (2026-12-04, read-only), saved verbatim -->

# Security consult: MAIL-003b (dispatcher, allowlist, status store, lifespan)

Read-only. Sources: ticket, project `CLAUDE.md`, spec §0, §3, §6.1, §7–§8, `work/decisions.md` D1–D3, the MAIL-003 plan (Split proposal), the two MAIL-003 consults, `security-review.md`, `review.md` (Attempt 2), `app/delivery/*`, `app/core/config.py`, `app/core/errors.py`, `app/render/message.py`, `app/main.py`.

## Findings

1. **High: the staging allowlist is required only for gmail.** `config.py` `_staging_allowlist_gate` checks only `mail_transport == "gmail"`. `tests/test_config.py:104` `test_staging_mailpit_needs_no_allowlist` pins that behaviour. In staging `MAILPIT_HOST` has no restriction; only ports 25/465/587 are blocked. So a staging mailpit pointed at any relay on port 2525 or 1025 can reach real people with an empty allowlist. Both reviews already carried this to 003b ("apply the allowlist to every non-console transport").

2. **High: nothing refuses an allowlist in production.** `_production_gate` does not look at `mail_recipient_allowlist`. The Split proposal asks for that refusal, but no code does it yet.

3. **Medium: allowlist entries are not normalised or validated.** The field is a bare `list[str]`. An entry like `" Alice@X.com"` never matches, which fails closed. An entry like `"a@x.com, b@y.com"` is kept as one string and never matches. There is no casefold and no parse.

4. **Medium: `casefold()` matching is not a safe exact match for non-ASCII.** `"straße@x".casefold() == "strasse@x"`. Unicode folding can match a different mailbox than the one listed. Recipients are not restricted to ASCII: the MAIL-003 plan notes say SMTPUTF8 is used when the server offers it.

5. **Medium: a retry can duplicate a delivered mail when the SMTP outcome is unknown.**
   - The "delivered, then QUIT failed = sent" rule in `_deliver` is correct and tested.
   - The open gap: a timeout or disconnect after the final `.` of DATA and before the `250` reply is classified `transient`. The mail is retried and can arrive twice, each copy carrying a live token.
   - The duplicate is also not suppressed downstream. `render/message.py:10` says "No From/Date/Message-ID: the transport sets them", but `_prepare_headers` sets only `To` and `From`. So every attempt gets a new Message-ID from Gmail, and the recipient's mailbox cannot dedupe the copies.

6. **Medium: the worker could re-send if send has a timeout or cancel.** `asyncio.to_thread` cannot be cancelled. If the worker ever wraps `transport.send` in `wait_for`/`timeout`, or retries after a `CancelledError`, a second send runs while the first thread may still deliver. This is a duplicate, and a second concurrent SMTP session.

7. **Medium: exceptions in the worker.**
   - `MailDeliveryError` is raised outside `except`, so it has no chained reply text. But its `__traceback__` holds the `_deliver`/`_send_sync` frames, which hold `msg` (the rendered body with tokens) and `to`.
   - If a worker keeps the exception (for example `item.error = exc`, `last_exc = exc`, or `logger.exception`), the message stays alive past its final state (§7.2).
   - If an error tracker with local-variable capture is ever added (Sentry's default), the recipient and the token are exported.
   - An unexpected `Exception` that escapes the loop kills the worker task. asyncio's default handler then logs a full traceback with `str(exc)`, and the queue silently stops draining while `submit` still returns `queued`.

8. **Medium: the status-store cap can evict live records.** With "cap 10 000, oldest evicted first", a burst of `suppressed` records (staging) or `failed` records can evict a record that is still `queued`. This matters most during a MAIL-005 pause of up to 1 h. The worker's later status update then gets a `KeyError`, which crashes it (see 7), or silently re-creates a record.

9. **Low: memory bound per item.** `asyncio.PriorityQueue(maxsize=1000)` bounds the count, not the bytes. Total memory is 1000 × the largest rendered mail, plus 1 in flight. No limit on rendered size exists in `app/render`. Unless MAIL-004 caps the request body or field lengths, this is the real memory bound.

10. **Low: `submit` after shutdown.** After `aclose()`, a `submit` that still returns `queued` would put mail into a dead queue and report 202.

11. **Info: R1 surface.** These are fine:
    - `OutboundMail` has `repr=False` on `to` and `message`.
    - The classification carries no reply text.
    - `ConsoleTransport` logs only id and type.
    - `errors.py` `_log_unhandled`/`_frames` is a good existing pattern (type names and `file:line` only) that the worker can reuse.

    The remaining R1 risk sits in the new log helper, the `QueueFull` message, the status record and the worker's catch-all.

## Recommendations

**Allowlist (AC5, R5, spec §8)**

1. **Config validator on `mail_recipient_allowlist`:**
   - Strip each entry.
   - Require ASCII: refuse an entry with `not e.isascii()`.
   - Parse it with `parse_single_recipient` and store `addr_spec.lower()`.
   - Store the result as a `frozenset` or sorted tuple.
   - Error text names the key only: `"MAIL_RECIPIENT_ALLOWLIST entries must each be one plain ASCII address"`. `hide_input_in_errors` is already on.
   - Tests: an entry with a comma, a display name, CR/LF, non-ASCII, and a sentinel entry that must not appear in the error.

2. **Gate changes in `config.py`:**
   - `_production_gate`: a non-empty allowlist in production → `ValueError("MAIL_RECIPIENT_ALLOWLIST must not be set in production")`.
   - `_staging_allowlist_gate`: require a non-empty allowlist for **every non-console transport** in staging, not only gmail.
   - Flip `test_staging_mailpit_needs_no_allowlist` into a refusal test, and add the production refusal test. A sentinel entry must not appear in either message.

3. **When the allowlist applies:** decide it once, from settings. Default rule:
   - Staging → enforce (an empty set suppresses everything, which fails closed).
   - Production → no check, and the startup gate guarantees the list is empty.
   - Local/test → no check. Console needs none, and Mailpit is restricted to local hosts there.

   Pass the dispatcher `allowlist: frozenset[str] | None`. Do not let the dispatcher read `app_env` itself.

4. **Match:**
   - Use `mail.to.lower()` in the allowlist set. A non-ASCII `mail.to` never matches.
   - Check `mail.to`, the same value the transport passes as `to_addrs=[mail.to]`. `_prepare_headers` already ties the `To` header to it.
   - No `+tag` stripping and no domain wildcards.

5. **Enforce twice:**
   - In `submit`: before any `put_nowait`, record status `suppressed`, log `mail_suppressed`, and return `"suppressed"`.
   - In the worker, immediately before each `transport.send` call (every attempt): a mismatch → `suppressed`, and no transport call.
   - Prefer the second check as a wrapper, `AllowlistTransport(inner, allowlist)`, applied by the one factory that builds the dispatcher's transport. Then no code path can hold an unwrapped transport in staging.
   - AC5 test: the fake transport's call list stays empty for both the submit path and a forced worker path (the wrapper alone).

**Retry and duplicates**

6. **Worker contract:**
   - A normal return from `transport.send` means `sent`, with no further checks. This keeps the QUIT rule.
   - Never wrap `send` in `wait_for` or `timeout`. The SMTP timeout (15 s per step) is the only timeout.
   - Never retry after `CancelledError`. On drain cancel, mark the in-flight item `dropped` and do not touch it again.
   - Document that its thread may still deliver (already in the ticket's technical notes).
   - Test: a fake transport that blocks, then `aclose()` → exactly one call.

7. **Set `Message-ID` and `Date` once, before the first attempt**, so every retry carries the same id and Gmail can dedupe in the recipient's mailbox.
   - Use `make_msgid(domain=<MAIL_FROM domain>)`. Do not use the default, which calls `socket.getfqdn()` and leaks the container hostname.
   - Do it in `submit`, or in a header step in the dispatcher.
   - This fixes the gap between `message.py`'s docstring and `transports.py`.
   - Test: two attempts carry the same Message-ID.

8. **Guard by id:**
   - `submit` refuses an id already in the status store (`ValueError("duplicate message id")`), so a caller bug cannot enqueue one mail twice.
   - The worker skips an item whose status is already final.

**Exceptions and R1 in the worker**

9. **Per-item handling:**
   - `except MailDeliveryError as exc:` → copy `kind` and `smtp_code` into locals, then keep nothing else.
   - `except Exception as exc:` → log `mail_failed id= type= app= attempt= kind=internal exc_type=<type(exc).__qualname__>`. Reuse the `_frames`-style helper if frames are wanted. Mark the item `failed` and **continue the loop**.
   - Re-raise `CancelledError`.
   - Never use `exc_info`, `logger.exception`, `str(exc)` or `repr(exc)`.
   - Never assign the exception to anything that outlives the block.
   - Add a test with a sentinel: a fake transport raises `RuntimeError("<sentinel>")`. Assert that no sentinel appears in `caplog`, that the worker keeps running, and that the next item is sent.

10. **Clear the item on every final state** (`sent`, `failed`, `suppressed`, `dropped`, `internal`) by dropping the `OutboundMail` reference. Test with a `weakref` to the `OutboundMail`: after `sent` and `gc.collect()`, it is dead. This proves no traceback or record keeps it alive.

11. **One `_log(event, mail_id, type, app, attempt=None, smtp_code=None, **fixed)` helper:**
    - Allowed extras: `reason` (`shutdown`/`queue_full`), `count`, `kind`.
    - Values are ids, registry keys or ints only.
    - Format with `%s`.
    - `QueueFull` / `QueueClosed` carry no mail fields in their message.
    - Sentinel test, as AC3 requires: put the sentinel in `to`, a data field, the subject and an SMTP reply. Run the paths for sent, retry, failed, suppressed, dropped, internal and queue-full. Assert that the sentinel is absent from `caplog.text`, from every status record's `repr`, and from every exception's `str`/`repr`.

12. **Policy for error trackers:** none in v1. If one is added later, it must set `include_local_variables=False` and `send_default_pii=False`. Record this as a line in `CLAUDE.md` or the plan's Assumptions so MAIL-005 and later tickets inherit it.

**Bounded memory**

13. Use `asyncio.PriorityQueue(maxsize=QUEUE_MAX)` and `put_nowait`. Map `asyncio.QueueFull` to `QueueFull`, then log `mail_dropped reason=queue_full`, with no record left as `queued`. Test with 1000 items queued plus 1 → `QueueFull`.

14. **Status store:**
    - Use a fixed `@dataclass(frozen=True, slots=True)` record with exactly `id, type, app, status, attempts, last_error_kind, smtp_code, created_at, updated_at/sent_at`. A test asserts the field set, so nobody can add `to` later.
    - Purge by TTL on every write, not only on read.
    - Evict oldest **final-state** records first. Never evict a `queued` or `sending` record; the cap may be exceeded by at most the queue max plus 1.
    - Updating a missing id is a no-op plus a `kind=internal` log, never a crash.

15. **Per-mail size cap:** enforce a cap in `submit`, for example `len(mail.message.as_bytes()) <= 512 KiB`, else `ValueError("message too large")`, or rely on a MAIL-004 body limit (see Q3). Either way, document the real worst-case memory.

16. **Shutdown:**
    - `aclose()` sets `closed` first; a later `submit` raises `QueueClosed`, which MAIL-004 maps to 503.
    - The drain must interrupt backoff sleeps through the injected sleep or an event. Otherwise an 8 s backoff overruns the 5 s bound.
    - After the deadline, every queued item becomes `dropped`, followed by one `mail_dropped reason=shutdown count=N`.

## Risks (accepted or residual)

- **An in-flight thread send can still deliver after shutdown** and show as `dropped`: up to 15 s per SMTP step. The ticket already documents this. Uvicorn's `timeout_graceful_shutdown` and the Docker grace period (10 s) must exceed 5 s plus margin. This is a deployment item (R8).
- **Duplicate delivery in the ambiguous post-DATA window** is still possible after Rec 7. A stable Message-ID only makes the mailbox merge the copies. The impact is a second copy of a valid one-time link to the same recipient, not disclosure to anyone else: Low.
- **Python cannot wipe strings.** Rendered bodies live until GC after the final state. During a MAIL-005 pause this is up to 1 h × 1000 mails. Removing references is the only control.
- **Staging callers learn allowlist membership** from `queued` versus `suppressed`. This is acceptable in staging.
- **A transient failure stalls the single worker for about 10 s** (inline retry). This is accepted in the Split proposal. A queue that is full as a result returns 503, which is visible to callers.

## Open questions (each with a proposed default)

1. **Allowlist for staging mailpit.** Require a non-empty `MAIL_RECIPIENT_ALLOWLIST` in staging for every non-console transport (this flips the existing `test_staging_mailpit_needs_no_allowlist`)?
   **Default: yes.** Both reviews asked for it, and staging `MAILPIT_HOST` is unrestricted. Reversible.

2. **Non-ASCII recipients in staging.** Refuse non-ASCII allowlist entries at startup, and treat non-ASCII recipients as non-matching (`suppressed`)?
   **Default: yes**, and compare with `.lower()` on ASCII instead of `casefold()`. This differs from the earlier "casefold" wording in the Split proposal, so record it as a D-entry.

3. **Per-message size cap.** Enforce it in the dispatcher's `submit` (512 KiB rendered), or leave it to MAIL-004 (request body limit)?
   **Default: a dispatcher cap of 512 KiB now**, plus a MAIL-004 body limit. It is cheap and keeps the memory bound self-contained.

4. **Message-ID and Date.** Set them in MAIL-003b at submit, from the `MAIL_FROM` domain (`localhost` when unset), to fix the `message.py` and `transports.py` gap and let Gmail dedupe retries?
   **Default: yes, in MAIL-003b** (touches `app/delivery/` only). Alternatively it becomes a MAIL-002 follow-up debt issue.

5. **Ambiguous post-DATA timeout.** Keep classifying it as `transient` (retry, possible duplicate), or classify a timeout or disconnect during the send step as `failed` with kind `unknown` (no retry, possible loss)?
   **Default: keep `transient`.** A duplicate to the right person beats a lost signup mail, and Rec 7 mitigates it. Revisit with MAIL-005.

6. **Status-store eviction.** May only final-state records be evicted, letting the cap be exceeded by at most 1001 live records?
   **Default: yes.**

7. **Error-tracker rule.** Add a one-line rule to `CLAUDE.md` or `decisions.md`: no error tracker in v1, and any later one must disable local-variable capture?
   **Default: yes, as a D-entry** (it changes no spec text).
