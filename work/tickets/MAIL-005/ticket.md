# MAIL-005: Pause sending on Gmail quota/auth errors, GET /v1/status and Zalo alert to Ming

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P1 |
| Size | S |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | MAIL-003c |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-04 |
| Claimed by | claude@2026-12-06T02:47:38Z |
| PR | [#25](https://github.com/mmlabs-online/mail-service/pull/25) |

## Goal
When Gmail refuses for quota or login, stop sending for 1 h, keep the queue, tell callers and alert Ming once.

## Scope reference
docs/spec-v1.md §7.1 (pause), §7.3, §6.2 (`/v1/status`), §8 (`ALERT_ZALO_*`); decisions M7, M12.

## Scope
- Pause state: on `quota` or `auth`, pause all sending 1 h; queued mail stays queued
- While paused, `POST /v1/messages` returns 503 `sending_paused` with `Retry-After` and `details.reason` (`quota`|`auth`)
- `GET /v1/status` `{sending: ok|paused, reason?, paused_until?}`; `/health/ready` degraded while paused
- Zalo alert to Ming once per pause and once on resume (`ALERT_ZALO_BOT_TOKEN`, `ALERT_ZALO_CHAT_ID`); alert failure is logged, never blocks sending
- Log `mail_paused reason=…` / `mail_resumed`

## Out of scope
- Any per-app or daily cap (M7: none)

## Acceptance criteria
- [ ] A `quota` error pauses sending: no transport call for 1 h (fake clock), queued messages remain and are sent after
- [ ] During the pause, new sends get 503 `sending_paused` with `Retry-After`
- [ ] Exactly one alert per pause and one on resume, even with many queued messages
- [ ] The alert text contains no recipient, data or SMTP reply text
- [ ] A failing Zalo call does not crash the worker or change the pause

## Technical notes
- Zalo bot API host must be reachable from the production server; token only in the deploy env (ming-todo M-3)

## Technical notes (added 2026-12-05)
- The `/health/ready` 503 branch cannot be reached in a deployed app since MAIL-003c builds the transport at startup (fail fast); ready-degraded must cover it (batch 2026-12-05-1 Q33d).
- After a stray worker cancel the dispatcher is `_stopped` (MAIL-003c): ready/status must report it. If pause or cancel states are added, add a test for `_drop`'s `status != "queued"` guard (MAIL-003c review S4). A root log handler must reuse `_SafeFormatter` or set `propagate=False`.

## Test plan
- Unit with fake clock, fake transport and fake alert client
- Manual: force `quota` with a fake transport in local and watch `/v1/status`

## Notes / answers from Ming
- 2026-12-07 — plan approved, Q63–Q75 defaults (batch 2026-12-05-1). Split: this ticket is slice 1 (plan commits 1–4: pause, 503 `sending_paused`, `/v1/status`, ready degraded, with a no-op alert hook); the Zalo client is MAIL-005a. D13 covers the new log events.

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the spec §10 plan (spaceM debt issue #82). Gate `plan-approval`: touches High paths (`app/**`).
- 2026-12-06 — claude — PLANNING (batch 2026-12-05-1); claimed. MAIL-004 merged, hotspot clear.
- 2026-12-07 — claude — IN_PROGRESS; plan approved (Q63–Q75 defaults), slice 1 only; implementer dispatched in `ticket/MAIL-005`.
- 2026-12-07 — claude — REVIEW; slice 1 implemented (4 commits + impl-log, 1218 passed). Draft PR #25; reviewer + appsec attempt 1 running.
- 2026-12-07 — claude — review attempt 1 REWORK (🔴 transient probe ends pause), appsec PASS; rework 1 running.
- 2026-12-07 — claude — review attempt 2 REWORK (🔴 transient budget not reset per probe); rework 2 running (last before escalation).
- 2026-12-07 — claude — DONE; review attempt 3 PASS, appsec PASS (attempt 1). CI green. PR #25 ready; High tier, Ming merges or instructs a merge (D19). Follow-up 🟡 (stuck pause on internal exception) moved into MAIL-005a.
- 2026-12-07 — claude — MERGED (PR #25, by Ming, d82c3fa).
