# Backlog

States: BACKLOG → PLANNING → IN_PROGRESS → REVIEW → DONE → MERGED · plus REWORK, BLOCKED, ESCALATED.
**Row order is run order.** `/run` with no ID picks the first runnable row: every `Depends on` ticket is `MERGED`,
every `Needs Ming` item is ticked in `work/ming-todo.md`, and nobody holds a claim (S1 bugs first).
Gate `plan-approval` = the loop stops after PLAN until Ming approves (see `.claude/loop.config.md`).
This board is changed only on `main`; each ticket's `ticket.md` is the source of truth for its state.

| ID | Title | State | Priority | Size | Areas | Depends on | Gate | Attempts | Updated |
|---|---|---|---|---|---|---|---|---|---|
| MAIL-001 | Skeleton: FastAPI app, config, error envelope, health, make check, CI, Dockerfile | MERGED | P1 | M | architecture, api, security | — | plan-approval | 0 | 2026-12-04 |
| MAIL-001b | Release workflow: release/X.Y.Z → image → deployment PR (from org-admin-api) | MERGED | P1 | S | architecture, security | MAIL-001 | plan-approval | 0 | 2026-12-04 |
| MAIL-002 | Mail type registry, Jinja2 renderer, /v1/types and /v1/preview | MERGED | P1 | M | architecture, api, security | MAIL-001 | plan-approval | 2 | 2026-12-04 |
| MAIL-002b | /v1 router, GET /v1/types, POST /v1/preview and the caller auth stub | MERGED | P1 | S | api, security | MAIL-002 | plan-approval | 2 | 2026-12-04 |
| MAIL-003 | In-memory priority queue and worker, Gmail SMTP transport, console and Mailpit transports | MERGED | P1 | M | architecture, security | MAIL-001 | plan-approval | 1 | 2026-12-04 |
| MAIL-003b | Dispatcher: priority queue, pacing, retry, drain, staging allowlist, status store, lifespan | MERGED | P1 | M | architecture, security | MAIL-003 | plan-approval | 2 | 2026-12-04 |
| MAIL-003c | Dispatcher slice 2: staging allowlist, production refusal, lifespan and wiring, app logging | MERGED | P1 | S | architecture, security | MAIL-003b | plan-approval | 1 | 2026-12-05 |
| MAIL-004a | Request body limits (411/413/415) for /v1/preview, preview OpenAPI 503, Retry-After and mail_type_unconfigured log | MERGED | P1 | S | api, security | MAIL-003c | plan-approval | 0 | 2026-12-06 |
| MAIL-004 | POST /v1/messages and GET /v1/messages/{id} with in-memory idempotency | MERGED | P1 | M | api, security | MAIL-002b, MAIL-003c, MAIL-004a | plan-approval | 0 | 2026-12-06 |
| MAIL-005 | Pause sending on Gmail quota/auth errors, GET /v1/status and Zalo alert to Ming | MERGED | P1 | S | api, security | MAIL-003c | plan-approval | 0 | 2026-12-06 |
| MAIL-005a | Zalo alert client, wiring, httpx token redaction, alert settings hardening | MERGED | P1 | S | api, security | MAIL-005 | plan-approval | 0 | 2026-12-07 |
| MAIL-006 | Caller authentication via org-admin-api introspection, abuse rate limits | BACKLOG | P1 | M | auth, security, api | MAIL-004, org-admin-api introspection ticket (spaceM#81) | plan-approval | 0 | 2026-12-04 |
| MAIL-007 | Port the 7 calechip mail types with golden tests | MERGED | P2 | M | api, security | MAIL-002b | plan-approval | 2 | 2026-12-05 |
| MAIL-007b | Port the 2 calechip invitation mail types with the guest token | MERGED | P2 | S | api, security | MAIL-007 | plan-approval | 0 | 2026-12-05 |
| MAIL-007c | Identifier hardening and test gaps left from MAIL-007b | MERGED | P2 | S | security | MAIL-007b | plan-approval | 1 | 2026-12-06 |
| MAIL-012 | 422 details never echo caller-chosen key names (spaceM#94) | IN_PROGRESS | P2 | S | api, security | MAIL-004 | plan-approval | 0 | 2026-12-06 |
| MAIL-013 | 409 idempotency_conflict returns the original message id | PLANNING | P3 | XS | api | MAIL-004 | plan-approval | 0 | 2026-12-06 |
| MAIL-014 | Record each release in the org-admin-api release log | BACKLOG | P2 | XS | security | MAIL-001b | plan-approval | 0 | 2026-12-07 |
| MAIL-008 | Port the 3 identity mail types from org-admin-api with golden tests | MERGED | P2 | S | api, security | MAIL-002b | plan-approval | 1 | 2026-12-05 |
| MAIL-009 | SIMAP_DEVICE_ASSIGN mail type | MERGED | P2 | S | api | MAIL-002b | plan-approval | 1 | 2026-12-05 |
| MAIL-010 | Pin CI actions by SHA and Docker base images by digest, Dependabot | MERGED | P2 | S | security | MAIL-001 | plan-approval | 0 | 2026-12-04 |
