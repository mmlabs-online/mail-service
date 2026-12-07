# MAIL-014: Record each release in the org-admin-api release log

| Field | Value |
|---|---|
| State | MERGED |
| Priority | P2 |
| Size | XS |
| Areas | security |
| Gate | plan-approval |
| Depends on | MAIL-001b; org-admin-api ADM-034, ADM-037 (MERGED) |
| Needs Ming | — (M-12 before the first real release; not needed to build) |
| Attempts | 0 |
| Created | 2026-12-07 |
| Claimed by | claude@2026-12-07T03:33:29Z |
| PR | [#30](https://github.com/mmlabs-online/mail-service/pull/30) |

## Goal
Every mail-service release is recorded in the org-admin-api release log (git sha, image digest, merged PRs),
so it appears with the other apps on the admin-pan Releases screen.

## Scope reference
- org-admin-api `docs/release-log.md` (App write, changes from merged PRs, copy-paste workflow step).
- Same job as org-admin-api / admin-pan / simap `release.yml` → `release-log` + `.github/scripts/release_log.py`.

## Scope
- `release-log` job in `.github/workflows/release.yml`: `needs: release`, Environment `release`,
  `continue-on-error: true`, app key `mail-service`.
- Copy `.github/scripts/release_log.py` (org-admin-api version, incl. ADM-064/065 fixes).

## Out of scope
- The deploy report (deployment repo, org-admin-api ADM-066; needs `deploy-mail-service.yml` to exist).

## Acceptance criteria
- [ ] The job sends `PUT /api/v1/apps/mail-service/releases/production/vX.Y.Z` with git sha, image digest,
      deployment PR URL and the PRs merged since the previous tag.
- [ ] Missing secret → `::notice::`; non-2xx or body error → `::warning::`; the release never fails.
- [ ] The credential reaches curl only through a 0600 header file; only the HTTP status is printed (R1).
- [ ] First real release logs `recorded (HTTP 201)`.

## Technical notes
- Files: `.github/workflows/release.yml` (High path → plan approval), `.github/scripts/release_log.py`.

## Test plan
- Manual: first `release/X.Y.Z` push; read the `release-log` job log.

## Notes / answers from Ming
- Plan approved (2026-12-07, batch 2026-12-07-2); Q83–Q85 defaults.
- 2026-12-07 — Ming: default — the app registration and `MMLABS_RELEASE_CREDENTIAL` become ming-todo M-12 (before the first real release); the ticket is built now (a missing secret only logs `::notice::`).

## Handoff
- 2026-12-07 — claude — BACKLOG; created from the cross-app release-log audit.
- 2026-12-07 — claude — Needs Ming moved to M-12 (Ming, default).
- 2026-12-07 — claude — PLANNING (batch 2026-12-07-2); claimed.
- 2026-12-07 — claude — plan approved; implementer dispatched.
- 2026-12-07 — claude — REVIEW; 3 commits + impl-log (1308 passed). Draft PR #30; reviewer + appsec attempt 1 running.
- 2026-12-07 — claude — review 1 PASS + appsec PASS with should-fixes; rework 1 running (send moved to its own job for real isolation, which carries out Q83's intent).
- 2026-12-07 — claude — review 2 PASS, appsec 2 PASS; nit follow-up running.
- 2026-12-07 — claude — DONE; reviewer PASS, appsec PASS (attempt 2). PR #30 ready; High tier, Ming merges or instructs (D19). After merge: M-6 (a) then M-12; first release shows the notice (before M-12) or `recorded (HTTP 201)` in `release-log-send`.
- 2026-12-07 — claude — MERGED (PR #30, by Ming, f8d6aa1). Ming: M-6 (a), then M-12, then check the first release.
