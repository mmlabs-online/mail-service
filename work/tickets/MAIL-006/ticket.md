# MAIL-006: Caller authentication via org-admin-api introspection, abuse rate limits

| Field | Value |
|---|---|
| State | BACKLOG |
| Priority | P1 |
| Size | M |
| Areas | auth, security, api |
| Gate | plan-approval |
| Depends on | MAIL-004, org-admin-api introspection ticket (mmlabs-online/spaceM#81, not created yet) |
| Needs Ming | M-4 |
| Attempts | 0 |
| Created | 2026-12-04 |
| Claimed by | — |
| PR | — |

## Goal
Only apps holding an org-admin-api `mail:send` credential can send, and only their own types; abuse is throttled before auth.

## Scope reference
docs/spec-v1.md §6.3, R3–R5 in §3; decision M5; CLAUDE.md R2.

## Scope
- `Authorization: Bearer mmak_…` on every `/v1/*` route; introspection client (`ORG_ADMIN_API_URL`, `ORG_ADMIN_CREDENTIAL`) with 60 s cache
- `active` + scope `mail:send` required; `app_key` decides the allowed type prefix
- org-admin-api down: cached keys work; unknown keys → 503 `auth_unavailable`
- Per-IP limit before auth, per-app limit after auth (abuse guard, not a quota) → 429 `rate_limited` + `Retry-After`
- Replace the MAIL-002/004 auth stub; app origins for link checks from org-admin-api if available, else config
- `/health/ready` includes introspection reachability

## Out of scope
- Changes in org-admin-api itself (its own ticket)

## Acceptance criteria
- [ ] Missing, malformed, inactive or wrong-scope key → 401 `unauthorized`, same body for each
- [ ] A valid key of app A sending a type of app B → 403 `type_not_allowed`
- [ ] A revoked key stops working within 60 s
- [ ] With org-admin-api unreachable, a cached key still sends and an uncached one gets 503 `auth_unavailable`
- [ ] Exceeding the per-IP limit returns 429 before any introspection call
- [ ] The raw key never appears in logs or errors
- [ ] `caller.app_key` comes only from the verified credential's app (never a header the caller sets); idempotency scoping (MAIL-004) and the 409 `details.id` (MAIL-013) rely on it — a test shows app B with its own valid key never receives app A's id (MAIL-013 appsec 💭1)

## Technical notes
- Blocked until org-admin-api ships the introspection endpoint and `mail:send` scope (spaceM#81)
- Cache by SHA-256 of the key, never the raw key

## Test plan
- API tests with a fake introspection server
- Manual: against a local org-admin-api once its ticket is merged

## Notes / answers from Ming
—

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the spec §10 plan (spaceM debt issue #82). Gate `plan-approval`: touches High paths (`app/**`).
- 2026-12-07 — claude — AC added from MAIL-013 appsec 💭1 (app identity must come from the verified credential).
