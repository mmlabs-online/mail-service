# MAIL-001: Skeleton: FastAPI app, config, error envelope, health, make check, CI, Dockerfile

| Field | Value |
|---|---|
| State | PLANNING |
| Priority | P1 |
| Size | M |
| Areas | architecture, api, security |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-04 |
| Claimed by | claude@2026-12-04T10:56:26Z |
| PR | — |

## Goal
Stand up the service skeleton with the org-admin-api stack and tooling, so every later ticket has config, errors, checks and a buildable image.

## Scope reference
docs/spec-v1.md §4 (stack), §6 (error shape), §8 (environments, config keys), §10 P1; CLAUDE.md R5–R7.

## Scope
- `pyproject.toml` (uv), `Makefile` (`install`, `dev`, `check`), ruff, `mypy --strict`, pytest
- `app/main.py` `create_app()`, `app/core/config.py` (pydantic-settings; env only), `app/core/errors.py` (`{"error": {code, message, details}}`, 500 `internal_error` with fixed message)
- `GET /health/live`, `GET /health/ready` (ready = transport configured; auth check added by MAIL-006)
- `.env.example` with names only (spec §8), production refuses to start without SMTP/auth/alert keys
- `Dockerfile` (uvicorn), `.github/workflows/ci.yml` (`make check`), `release.yml` copied from org-admin-api (release/X.Y.Z → image → deployment PR)
- Fill `Prepare` and `Checks` in `.claude/loop.config.md`; update CLAUDE.md `## Commands`

## Out of scope
- Any mail logic, registry or transport (MAIL-002/003)
- Deployment entry in `mmlabs-online/deployment` (P5)

## Acceptance criteria
- [ ] `make check` passes locally and in CI on a clean clone
- [ ] Unknown route and unexpected exception return the error envelope; no stack trace or input value in the body
- [ ] With `APP_ENV=production` and a missing required key, the app refuses to start and names the missing key (not its value)
- [ ] `docker build .` succeeds and the container answers `/health/live`
- [ ] `.env.example` lists every config key from spec §8 without values

## Technical notes
- Copy shapes from org-admin-api `app/core/` and its `Makefile`/workflows; drop DB parts (M11: no database)
- Risk: release workflow needs `DOCKERHUB_*`, `DEPLOY_REPO_TOKEN` Actions secrets (Ming, at P5)

## Test plan
- Unit: config validation (production gate), error handlers
- Manual: `make dev`, open `/docs`, `/health/ready`

## Notes / answers from Ming
—

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the spec §10 plan (spaceM debt issue #82). Gate `plan-approval`: touches High paths (`app/**`).
