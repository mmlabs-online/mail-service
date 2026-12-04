# MAIL-002: Mail type registry, Jinja2 renderer, /v1/types and /v1/preview

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P1 |
| Size | M |
| Areas | architecture, api, security |
| Gate | plan-approval |
| Depends on | MAIL-001 |
| Needs Ming | — |
| Attempts | 2 |
| Created | 2026-12-04 |
| Claimed by | — |
| PR | https://github.com/mmlabs-online/mail-service/pull/5 |

## Goal
Define how a mail type is declared (data model, templates, link fields, priority, owner app) and render it safely, so templates can be added one PR at a time.

## Scope reference
docs/spec-v1.md §5 (registry), §6.2 (`/v1/types`, `/v1/preview`); CLAUDE.md R3, R4.

## Scope
- `MailType` + `register()`; registry keyed by type name; name ↔ owner app key (`<PREFIX>_*`)
- Jinja2 environment with autoescape, HTML + plain-text template per type, layouts `templates/_layouts/{mmlabs,calechip}.html.j2`
- Subject rendering; `EmailMessage` built with UTF-8 headers (refuses CR/LF)
- Link-field check: link fields must start with an allowed origin of the owner app (origins from config until MAIL-006 provides them)
- `GET /v1/types` (JSON Schema per type), `POST /v1/preview` (404 in production); temporary auth stub until MAIL-006
- Golden-test helper (fixed input → snapshot under `tests/golden/`); one example type used by tests only

## Out of scope
- Real templates (MAIL-007/008/009)
- Sending and queue (MAIL-003/004)

## Acceptance criteria
- [ ] Registering two types with the same name, or a name whose prefix maps to no app, fails at startup
- [ ] Invalid data returns 422 `invalid_data` with field paths only, never values
- [ ] HTML in a data field is escaped in the HTML part; Vietnamese diacritics render correctly in subject and body
- [ ] A link outside the app's allowed origins returns 422 `link_not_allowed`
- [ ] `/v1/preview` returns subject, HTML and text; it answers 404 when `APP_ENV=production`
- [ ] Golden test fails when the rendered output of the example type changes

## Technical notes
- Files: `app/registry/`, `app/render/`, `templates/`
- Risk: link check needs app origins; keep a config map now, switch to org-admin-api data in MAIL-006

## Test plan
- Unit: registry validation, escaping, link check, golden snapshot
- Manual: preview the example type in a browser

## Notes / answers from Ming
Plan approved (2026-12-04, batch 2026-12-04-1). Split approved (slice 1 here, rest in MAIL-002b). Q7 default: `MAIL_APP_ORIGINS` as D3 (already recorded in `work/decisions.md` on main — do not edit decisions.md on this branch).

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the spec §10 plan (spaceM debt issue #82). Gate `plan-approval`: touches High paths (`app/**`).

### 2026-12-04 — claude — DONE
- Agent calls: implementer×3 sonnet, reviewer×3 opus, appsec-engineer×1 opus (batch 2026-12-04-1)
- Done: slice 1 — mail type registry (startup fails on duplicate/unknown prefix/broken template), Jinja2 renderer (autoescape, StrictUndefined, subject collapsed), link origin check (`MAIL_APP_ORIGINS`, fail closed), `compose()`, `build_email()` with strict single-recipient validation, 4 error codes, golden tests, template guard test. Attempt 1 PASS + appsec 🟡 folded in; attempt 2 REWORK (recipient comment/brackets/U+2028 still accepted); attempt 3 PASS.
- In progress / next: Ming merges PR #5 (High). Then MAIL-002b (/v1 router, /v1/types, /v1/preview, auth stub) — AC5 moves there.
- Gotchas: free-text `str` fields can carry phishing URLs → spaceM#86 must land before MAIL-007/008/009. MAIL-004: `EmailStr` at the API edge (domain literals still accepted here), never log `InvalidDataError.details`. Overlaps MAIL-010 in Dockerfile/pyproject/uv.lock (merge-tree clean).
