# MAIL-001b: Release workflow: release/X.Y.Z → image → deployment PR

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P1 |
| Size | S |
| Areas | architecture, security |
| Gate | plan-approval |
| Depends on | MAIL-001 |
| Needs Ming | — |
| Attempts | 0 |
| Created | 2026-12-04 |
| Claimed by | — |
| PR | https://github.com/mmlabs-online/mail-service/pull/4 |

## Goal
A push of `release/X.Y.Z` builds and pushes the mail-service image and opens a deployment PR, like org-admin-api.

## Scope reference
docs/spec-v1.md §10 P1; split from MAIL-001 (`work/tickets/MAIL-001/plan.md` → Split proposal).

## Scope
- `.github/workflows/release.yml` from org-admin-api's, with `APP: mail-service`, `IMAGE: mingming21400/mail-service` (default; MAIL-001 plan question 2)
- `MAIL_SERVICE_IMAGE` / `MAIL_SERVICE_VERSION` in `release.env`
- Smoke step on `/health/live` (not `/healthz`); comments and error text updated
- PR body and header comment without migrations, backup or `/readyz`

## Out of scope
- The deployment entry in `mmlabs-online/deployment` (P5)
- Adding Actions secrets (Ming)

## Acceptance criteria
- [ ] The workflow runs only on `release/*` pushes and fails early with a clear message when `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` or `DEPLOY_REPO_TOKEN` is missing
- [ ] The smoke step starts the built image and checks `/health/live` reports the release version
- [ ] No reference to migrations, a database or `/healthz`/`/readyz` remains
- [ ] `actionlint` (or an equivalent YAML check) passes

## Technical notes
- Files: `.github/workflows/release.yml`
- Risks / open questions: cannot run end to end until Ming adds the Actions secrets (P5)

## Test plan
- Unit: —
- Manual: workflow lint; a dry run on a fork branch once secrets exist

## Notes / answers from Ming
Plan approved (2026-12-04, batch 2026-12-04-1). Questions 1–5 take their defaults (5 least-privilege jobs; `make check` before the tag; environment `release` + ruleset, M-6; SBOM + provenance, no cache; "do not merge before P3/P5" line).

## Handoff
- 2026-12-04 — claude — BACKLOG; created from the MAIL-001 planner's split proposal.

### 2026-12-04 — claude — DONE
- Agent calls: implementer×1 sonnet, reviewer×1 opus, appsec-engineer×1 opus (batch 2026-12-04-1)
- Done: release.yml (5 jobs, SHA-pinned, least privilege), M-6 in ming-todo. Review PASS attempt 1; appsec no 🔴. After PASS the orchestrator reworded M-6 (release/* ruleset required, v* tag ruleset restricts update/delete only, deployment main protection) and added a header note that the on-main guard is not a security boundary (reviewer issue 1 + appsec 🟡 1-3).
- In progress / next: Ming reviews and merges PR #4 (High tier).
- Gotchas: gh auth setup-git and REST tag creation only provable on GitHub: watch the first real run after M-6.
