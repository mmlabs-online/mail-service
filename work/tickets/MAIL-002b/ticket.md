# MAIL-002b: /v1 router, GET /v1/types, POST /v1/preview and the caller auth stub

| Field | Value |
|---|---|
| State | DONE |
| Priority | P1 |
| Size | S |
| Areas | api, security |
| Gate | plan-approval |
| Depends on | MAIL-002 |
| Needs Ming | — |
| Attempts | 2 |
| Created | 2026-12-04 |
| Claimed by | claude@2026-12-04T14:46:54Z |
| PR | https://github.com/mmlabs-online/mail-service/pull/14 |

## Goal
Developers can list their app's mail types with JSON Schema and preview a rendered mail outside production.

## Scope reference
docs/spec-v1.md §6.2; split from MAIL-002 (`work/tickets/MAIL-002/plan.md` → Split proposal; AC5 of MAIL-002).

## Scope
- `/v1` router wiring in `app/main.py`
- `GET /v1/types`: the caller's own types, sorted, with `model_json_schema`
- `POST /v1/preview` `{type, data}` → subject, html, text; not mounted in production (envelope 404)
- Auth stub per the MAIL-002 plan (local/test only; refused in production); replaced by MAIL-006

## Out of scope
- Real key verification (MAIL-006)
- Request body size limit (`body.py`, MAIL-004)

## Acceptance criteria
- [ ] `/v1/types` lists only the caller app's types with a JSON Schema each
- [ ] `/v1/preview` returns subject, HTML and text for valid data; 422 codes as in MAIL-002
- [ ] `/v1/preview` and its OpenAPI entry are absent in production (404 envelope)
- [ ] The stub never authenticates anyone in production

## Technical notes
- Files: see MAIL-002 plan Split proposal (`app/api/`, `app/modules/types/`, `app/modules/preview/`, `app/main.py`)
- Known gap: no body-size limit until MAIL-004 (preview is not mounted in production)

## Test plan
- Unit/API: pytest with fake transport / test app
- Manual: —

## Notes / answers from Ming
Plan approved (2026-12-04, batch 2026-12-04-2) — "duyệt hết, mặc định": all plan questions take their defaults (batch Q1–Q11 for MAIL-002b, Q12–Q27 for MAIL-003b); decisions recorded as D4–D8 in work/decisions.md.
Split approved by Ming (2026-12-04, batch 2026-12-04-1). The design was already reviewed in the parent plan's Split proposal; it still gets its own plan and plan approval.

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the parent ticket's split proposal (batch 2026-12-04-1).
- 2026-12-04 — claude — IMPLEMENT attempt 1 done; state REVIEW. Three commits (C1 PlainText/#86, C2 endpoints, C3 records). `make check` green (294 passed); `docker build .` not run (no Docker daemon here). Details in impl-log.md.
- 2026-12-04 — claude — DONE. Review attempt 3 PASS after 2 reworks (appsec 🟡 fixes, then test-only pins + `Cn`); 336 passed; mutations killed. Delivered: `PlainText` (closes spaceM #86 on merge), registry default-deny leaf walker, `/v1` router, `GET /v1/types`, `POST /v1/preview` (auth before parse), caller auth stub (D4). Follow-ups: spaceM #89 (emoji VS16/ZWJ, Cn vs Python Unicode version, content-type and body cap for MAIL-004/006, template_guard docstring). PR https://github.com/mmlabs-online/mail-service/pull/14 waits for Ming (High tier).
