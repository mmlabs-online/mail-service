# MAIL-010: Pin CI actions by SHA and Docker base images by digest, Dependabot

| Field | Value |
|---|---|
| State | IN_PROGRESS |
| Priority | P2 |
| Size | S |
| Areas | security |
| Gate | plan-approval |
| Depends on | MAIL-001 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-04 |
| Claimed by | claude@2026-12-04T14:19:55Z |
| PR | — |

## Goal
CI and image builds cannot be changed by a moved or compromised upstream tag; updates arrive as reviewable PRs.

## Scope reference
MAIL-001 `security-review.md` 🟡 #2 and #3 and its follow-ups; CLAUDE.md risk tiers (workflows and Dockerfile are High).

## Scope
- `.github/workflows/ci.yml`: every `uses:` pinned to a full commit SHA with a `# vX.Y.Z` comment; `setup-uv` with an explicit uv version matching the Dockerfile; `actions/checkout` with `persist-credentials: false`
- `Dockerfile`: `python:3.12-slim` and `ghcr.io/astral-sh/uv` pinned by digest (`tag@sha256:…`); numeric UID (`--uid 10001`, `USER 10001`)
- `.github/dependabot.yml` for `github-actions`, `docker` and `pip`/uv (weekly)

## Out of scope
- `release.yml` (MAIL-001b applies the same rules)
- Dependency vulnerability scanning in CI (separate follow-up)

## Acceptance criteria
- [ ] No `uses:` in `.github/workflows/ci.yml` references a tag or branch only
- [ ] Both `FROM`/`COPY --from` images carry an `@sha256:` digest
- [ ] CI `check` and `docker` jobs stay green
- [ ] The container runs as UID 10001
- [ ] Dependabot config is valid and covers actions, docker and Python deps

## Technical notes
- Files: `.github/workflows/ci.yml`, `Dockerfile`, `.github/dependabot.yml`
- Risks / open questions: the kit-managed `.github/workflows/risk-tier.yml` is not changed here (kit-owned; pin it in the spaceM kit instead)

## Test plan
- Unit: —
- Manual: CI green on the PR; `docker inspect` user

## Notes / answers from Ming
Plan approved (2026-12-04, batch 2026-12-04-1). Q11 adds to this ticket: raise the Python floor to `requires-python = ">=3.12.5"` in `pyproject.toml` (CVE-2024-6923) and pick a Python base image tag ≥ 3.12.5. Q13–Q16 defaults: uv 0.5.31 (stop and ask if the lock re-resolves); current action majors; kit `risk-tier.yml` pin is a spaceM debt issue; Dependabot PRs accepted as High.
Created by default (MAIL-001 report question, unanswered 2026-12-04): pinning gets its own ticket; gmail-in-local gate moved into MAIL-003.

## Handoff
- 2026-12-04 — claude — BACKLOG; created from MAIL-001 security-review follow-ups.
