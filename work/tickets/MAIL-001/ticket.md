# MAIL-001: Skeleton: FastAPI app, config, error envelope, health, make check, CI, Dockerfile

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P1 |
| Size | M |
| Areas | architecture, api, security |
| Gate | plan-approval |
| Depends on | — |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-04 |
| Claimed by | — |
| PR | https://github.com/mmlabs-online/mail-service/pull/2 |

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
- [x] `make check` passes locally and in CI on a clean clone
- [x] Unknown route and unexpected exception return the error envelope; no stack trace or input value in the body
- [x] With `APP_ENV=production` and a missing required key, the app refuses to start and names the missing key (not its value)
- [x] `docker build .` succeeds and the container answers `/health/live`
- [x] `.env.example` lists every config key from spec §8 without values

## Technical notes
- Copy shapes from org-admin-api `app/core/` and its `Makefile`/workflows; drop DB parts (M11: no database)
- Risk: release workflow needs `DOCKERHUB_*`, `DEPLOY_REPO_TOKEN` Actions secrets (Ming, at P5)

## Test plan
- Unit: config validation (production gate), error handlers
- Manual: `make dev`, open `/docs`, `/health/ready`

## Notes / answers from Ming
Waiting for Ming: plan approval (High tier) — `work/tickets/MAIL-001/plan.md`.
Plan approved (2026-12-04) by Ming, with the defaults for the 3 non-blocking questions: release.yml split to MAIL-001b; image `mingming21400/mail-service`; production requires `ORG_ADMIN_*` and `ALERT_ZALO_*` from day one.


## Handoff
- 2026-12-04 — claude — BACKLOG; created from the spec §10 plan (spaceM debt issue #82). Gate `plan-approval`: touches High paths (`app/**`).

### 2026-12-04 — claude — BLOCKED
- Agent calls: 3, tokens ~363k total (software-architect×1 opus 125k; api-platform-engineer×1 sonnet 98k; planner×1 opus 140k; in/out split not reported)
- Done: consult (software-architect, api-platform-engineer; max 2), plan.md `Status: READY`.
- In progress / next: Ming approves plan → `/run MAIL-001` resumes at IMPLEMENT. Planner split `release.yml` into MAIL-001b.
- Gotchas: health paths are `/health/live` and `/health/ready` (not org-admin-api's `/healthz`/`/readyz`); `hide_input_in_errors=True` is mandatory; PR is ~770 lines (over the ~400 guide, split would break AC1).

### 2026-12-04 — claude — DONE
- Agent calls: 4 since plan approval, tokens ~441k total (implementer×1 sonnet 128k; reviewer×2 opus 117k + 87k; appsec-engineer×1 opus 111k; in/out split not reported)
- Done: skeleton implemented (attempt 1); review 1 REWORK only for missing `docker build` evidence (sandbox proxy blocks ghcr.io; not counted as a rework, no code change); CI on PR #2 green (check, docker, tier); review 2 PASS; appsec no 🔴.
- In progress / next: Ming reviews and merges PR #2. Next runnable after merge: MAIL-001b, MAIL-002, MAIL-003.
- Gotchas: branch updated by merging origin/main (a rebase + force-push was refused by the session's permission classifier). Security 🟡 follow-ups (gmail in local/test → MAIL-003; SHA/digest pinning) listed in security-review.md.
