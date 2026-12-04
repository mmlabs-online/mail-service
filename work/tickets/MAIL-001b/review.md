## Attempt 1 — 2026-12-04
Verdict: PASS

### Checks (run by reviewer)
- `make check` — exit 0: ruff lint + format clean ("39 files already formatted"), `mypy --strict` "Success: no issues found in 9 source files", pytest "51 passed".
- `docker build .` — not runnable in this sandbox (registry blocked). Covered by CI instead: PR #4 head `cb018dc` (= local HEAD) check-runs `check: success`, `docker: success` (build + `/health/live` smoke), `tier: success`.
- `uvx --with shellcheck-py --from actionlint-py actionlint .github/workflows/release.yml` — exit 0, no findings (shellcheck 0.11.0 on PATH).
- Action pins re-resolved by the reviewer. `gh api repos/<action>/git/ref/tags/<tag>` was refused for third-party repos in this session (HTTP 403, session policy), so `git ls-remote --tags <repo> refs/tags/<tag> refs/tags/<tag>^{}` was used instead, which shows a `^{}` line for annotated tags. All five tags are lightweight, all SHAs MATCH, and each is the latest patch of its major: checkout v4.4.0 `11d5960a…`, setup-buildx v3.12.0 `8d2750c6…`, login v3.7.0 `c94ce9fb…`, build-push v6.19.2 `10e90e36…`, setup-uv v5.4.2 `d4b2f3b6…`. uv `0.5.31` is the latest `0.5.x` tag of astral-sh/uv.

### Acceptance criteria
- [x] 1a Runs only on `release/*` pushes — evidence: PyYAML `on: {'push': {'branches': ['release/[0-9]*']}}` (release.yml:16-18); no other trigger.
- [x] 1b Fails early with a clear message on missing secrets — evidence: the check is in `prepare` (release.yml:69-82); `check`/`tag`/`image`/`deploy-pr` all `needs` prepare directly or transitively (PyYAML walk). Reviewer ran the extracted step: USERNAME=true, others false → exit 1 and `::error::missing secret(s): DOCKERHUB_TOKEN DEPLOY_REPO_TOKEN. … see work/ming-todo.md M-6`; all true → exit 0; all unset → exit 1 naming all three. Only `!= ''` booleans reach the script.
- [x] 2 Smoke starts the built image and checks `/health/live` reports the release version — evidence: release.yml:159-173 (`docker run … -e APP_VERSION="$TAG" "$REF"`, `grep -qF "\"version\":\"$TAG\""`). Reviewer ran the extracted step with `docker` stubbed against `APP_VERSION=v9.9.9 uv run uvicorn app.main:app`: `TAG=v9.9.9` → `live ok`, exit 0; `TAG=v9.9.8` → `::error::the pushed image did not answer /health/live with version v9.9.8`, exit 1.
- [x] 3 No migrations / database / `/healthz` / `/readyz` — evidence: `grep -nEi 'migrat|database|backup|healthz|readyz|ORG_ADMIN_API_|docs/deploy\.md'` → no match.
- [x] 4 actionlint passes — evidence: see Checks.
- [x] 5 Least privilege — evidence: top `permissions: {}` (:20); prepare/check/image `contents: read`, tag `contents: write` (:108, no checkout, no repo code), deploy-pr `{}`; `secrets.` appears only at :71-73 (booleans), :135-136 (image login), :184 (deploy-pr).
- [x] 6 Every action SHA-pinned — evidence: `grep uses: | grep -vE '@[0-9a-f]{40} # v'` → empty; SHAs verified above.
- [x] 7 No `${{` inside `run:` — evidence: PyYAML walk over every step → no hit.
- [x] 8 Deployment PR minimal and validated — evidence: TAG/DIGEST regexes at :188-193 (reviewer run: `v0.1.0` valid; `v01.0.0`, `v1.0`, `1.0.0`, `v1.0.0;x`, `v1.0.0\nx` rejected; 64-hex digest valid; 63-hex, uppercase, empty rejected); 3-line `release.env` at :200-204; one-file assertion :208-210; `gh auth setup-git` with no token in a URL (:195-196); the `x-access-token|gh pr merge|--auto|APP_ENV=|SMTP_` grep matches only the PR-body prose at :215 (allowed by the plan).
- [x] 9 No Actions cache — evidence: the `type=gha|enable-cache: true` grep → empty; setup-uv `enable-cache: false` (:98).

Ming verification after merge (not verified here; carry into the PR):
- Before secrets exist: push `release/0.1.0` from `main` → `prepare` fails with the `::error::` naming the missing secrets, no `v0.1.0` tag. Delete the branch.
- After M-6: push `release/0.1.0` → green run, tag `v0.1.0`, `mingming21400/mail-service:v0.1.0` on Docker Hub, one PR `release/mail-service-v0.1.0` on `mmlabs-online/deployment` touching only `apps/mail-service/release.env`. Do **not** merge it before P3 and P5.

### Scope
Changed: `.github/workflows/release.yml` and `work/ming-todo.md` (both in the plan), plus the ticket's own loop files under `work/tickets/MAIL-001b/`. No unplanned High path. No `ci.yml`, Dockerfile, dependency or app change.

### Issues
#### Issue 1 — 🟡 should-fix — M-6 ruleset advice would break the `tag` job
- **Where**: `work/ming-todo.md` M-6 line ("a ruleset so only Ming can create `release/*` branches and `v*` tags"); the same idea is in plan Q3.
- **Expected**: Following M-6 leaves the workflow able to create `v*` tags.
- **Actual**: The `tag` job (release.yml:103-115) creates `refs/tags/vX.Y.Z` with `GITHUB_TOKEN` (the GitHub Actions app). A tag ruleset that allows only Ming would reject that API call (422 rule violation) after `make check`, and every release would fail at `tag`.
- **Fix instruction**: In the M-6 line, change the ruleset clause to: "Recommended: a ruleset so only Ming can create `release/*` branches; if `v*` tags are also restricted, add the GitHub Actions app (github-actions) to that rule's bypass list, since the release workflow creates the tag." No workflow change is needed.

### Rules (CLAUDE.md)
No violations found. R1: no recipient/data in the workflow. R5: the smoke run uses the default `app_env=local` / `mail_transport=console` (`app/core/config.py:17,23`), so it sends no real mail. R6: no runtime config written to the deployment repo except image and version. R8: nothing changes in `mmlabs-online/deployment` from this PR. spaceM §3: secrets by name only.

### Blockers from review agents
None. `security-review.md` Attempt 1: no 🔴; its three 🟡 (all M-6 wording) and Issue 1 above were fixed by the orchestrator after PASS in `work/ming-todo.md` M-6 and the `release.yml` header comment (comment-only change; `make check` green).

### Nits (do not block)
- `gh auth setup-git` with only `GH_TOKEN` set (release.yml:195) and the REST tag creation (:115) can only be proven on GitHub. Watch these two steps on Ming's first post-M-6 run.
- Three jobs declare `environment: release`. If Ming ever adds "required reviewers" to that environment, one release asks for approval three times. Mention this in M-6, or keep the environment to branch rules only.
- The guards run before the secret-presence step in `prepare`. With missing secrets and a bad branch name, Ming sees the branch error first. This is fine.

### Follow-ups (out of scope)
- MAIL-010: when it pins `ci.yml`, reuse the SHAs and uv `0.5.31` above (the implementer already noted this).
- P5: deployment entry must map `MAIL_SERVICE_VERSION` → `APP_VERSION` and probe `/health/live` + `/health/ready`; `docs/deploy.md` runbook (orchestrator debt issues per plan).
