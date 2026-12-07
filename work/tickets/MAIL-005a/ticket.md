# MAIL-005a: Zalo alert client, wiring, httpx token redaction, alert settings hardening

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P1 |
| Size | S |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | MAIL-005 |
| Needs Ming | M-3 (before P5, not before build) |
| Attempts | 0 |
| Created | 2026-12-07 |
| Claimed by | claude@2026-12-07T01:55:00Z |
| PR | [#26](https://github.com/mmlabs-online/mail-service/pull/26) |

## Goal
Ming gets one Zalo message when sending pauses and one when it resumes. The bot token never shows up in logs.

## Scope reference
MAIL-005 plan, section "B. Slice 2" (commits 5–6), on branch `ticket/MAIL-005` (`work/tickets/MAIL-005/plan.md`). Batch 2026-12-05-1 Q63, Q71–Q73 (approved 2026-12-07, defaults). D13.

## Scope
- `ZaloAlertClient` (plan B1): fixed host, `trust_env=False`, no redirects, 5 s timeout, no retry. Errors become `AlertDeliveryError(http_status|exc_type)` and never chain the URL.
- `build_alert_client(settings)`: returns `None` unless both keys are set (plan B2).
- Logging (plan B3): `httpx`/`httpcore` at WARNING, plus a `/bot***/` redaction filter.
- Config (plan B4): `alert_zalo_chat_id` is a `SecretStr`, and the token charset is checked at startup.
- Stuck-pause fix (MAIL-005 review attempt 3 🟡, `app/delivery/dispatcher.py:318-325`): an unexpected internal exception in `_process` during a probe marks the mail `failed` but leaves the pause set, so with an empty queue `submit` stays 503 `sending_paused` until restart (ready stays 200 degraded, so no auto-restart). Fix: `self._resume()` first inside the `contextlib.suppress(Exception)` block; test `[quota, RuntimeError]` → mail failed (internal), state `ok`, alerts `[paused, resumed]`, new submit `queued`.
- Shutdown: put a timeout on `_cancel_alerts` waiting (MAIL-005 appsec 💭3).
- Lifespan wiring (plan B5): the MAIL-005 no-op alert hook is replaced by the real client, which is closed on shutdown.

## Acceptance criteria
- [ ] With a mock transport, a pause sends exactly one alert and a resume sends one; the text is the approved fixed template (Q70).
- [ ] A Zalo failure (timeout, non-2xx, `ok: false`) logs `alert_failed` and never changes the pause or crashes the worker.
- [ ] No log record, exception or `repr` contains the token or chat id; a test covers the httpx log path.
- [ ] A probe that raises an internal exception ends the pause (no stuck 503).
- [ ] Unset keys outside production log `alert_skipped reason=not_configured` once.

## Notes / answers from Ming
- Merge approved (2026-12-07, Ming)
- 2026-12-07 — created from the approved MAIL-005 split (Q63). The plan for slice 2 is already approved; re-check it against MAIL-005's merged code before building (delta only).

## Handoff
- 2026-12-07 — claude — BACKLOG; starts after MAIL-005 merges.
- 2026-12-07 — claude — scope extended with the MAIL-005 review-3 stuck-pause 🟡 and appsec 💭3 (alert-cancel timeout).
- 2026-12-07 — claude — IN_PROGRESS; MAIL-005 merged. Plan = MAIL-005 plan section B (approved) plus the scope additions above; implementer dispatched in `ticket/MAIL-005a`.
- 2026-12-07 — claude — REVIEW; 3 code commits + impl-log (1249 passed). Draft PR #26; reviewer + appsec attempt 1 running.
- 2026-12-07 — claude — review attempt 1 REWORK (🔴 alert_failed exc_type, 🟡 traceback locals), appsec PASS; rework 1 running.
- 2026-12-07 — claude — review attempt 2 REWORK (🔴 stuck 503 re-opened by fix 5); decision: unconditional resume on internal error (a false resume self-corrects, a stuck pause does not); rework 2 running.
- 2026-12-07 — claude — DONE; review attempt 3 PASS, appsec PASS (attempt 1). CI green. PR #26 ready; High tier, Ming merges or instructs a merge (D19). Follow-up debt spaceM#106.
- 2026-12-07 — claude — MERGED (PR #26, squash by claude under D19, 688e63c).
