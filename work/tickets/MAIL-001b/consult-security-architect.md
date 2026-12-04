# Consult: security-architect — MAIL-001b (2026-12-04, read-only)

## Findings
1. **One job sees every secret (Medium).** In the reference, `release` is a single job: the `guards` step reads all three secrets, `contents: write` covers every step, and the freshly built image runs (smoke) in the same job as the Docker Hub login and the deploy PAT. If a step or action is compromised, it gets everything.
2. **Actions on floating tags (Medium, same as the MAIL-001 finding).** `checkout@v4`, `docker/setup-buildx-action@v3`, `login-action@v3` and `build-push-action@v6` run with write tokens. `Dockerfile` base images are still floating too, so release images are not reproducible.
3. **Trigger is safe if the guards stay.** Because of the "SHA on main" guard, the workflow that runs is main's own code. `GITHUB_REF_NAME` and the step outputs reach `run:` through `env:` only (no `${{ }}` in scripts). Keep both.
4. **What goes into the deployment PR is not validated.** `TAG` is checked by regex. `DIGEST` is written to `release.env` without a check. The PAT is embedded in the clone URL, so it sits in `deployment/.git/config`.
5. **Smoke is secret-free.** It runs with the default `APP_ENV=local` and console transport, bound to 127.0.0.1. Good: no SMTP or alert credential is needed.

## Recommendations
- **R1 (AC "fails early") Split into jobs with per-job `permissions`.** Use `permissions: {}` at the top.
  - `prepare`: guards + tag, `contents: write`, no secrets. Check presence with booleans only: `HAS_DH_TOKEN: ${{ secrets.DOCKERHUB_TOKEN != '' }}`. The step never sees a value.
  - `image`: build, push, smoke. `contents: read` and DOCKERHUB_* only.
  - `deploy-pr`: `permissions: {}` and DEPLOY_REPO_TOKEN only. It runs no repo code and needs no checkout.
- **R2 (AC actionlint) Pin by SHA.** Pin every `uses:` to a full commit SHA with a `# vX` comment. Keep `persist-credentials: false`, and add Dependabot for github-actions.
- **R3 Keep the deployment PR minimal.**
  - Validate before writing: `DIGEST =~ ^sha256:[0-9a-f]{64}$` and `TAG =~ ^v[0-9]+\.[0-9]+\.[0-9]+$`.
  - Write exactly one file, `apps/mail-service/release.env`, with the header, `MAIL_SERVICE_IMAGE=…:TAG@DIGEST` and `MAIL_SERVICE_VERSION=TAG`.
  - Assert `git diff --cached --name-only` equals that one path.
  - Never write runtime config (APP_ENV, SMTP_*, credentials).
  - Never call `gh pr merge` or enable auto-merge.
  - Authenticate with `gh auth setup-git` or `http.extraheader`, not a URL with the token in it.
- **R4 Use a GitHub Environment `release`** for DOCKERHUB_* and DEPLOY_REPO_TOKEN, with deployment branches set to `release/*`. Then only jobs that declare it can read them.
- **R5 Build hardening.** Set `provenance: mode=max` and `sbom: true`. Do not use `cache-from/to: type=gha` for releases (risk of cache poisoning from main and PR runs). If caching is wanted, use `scope=release`.
- **R6 Token scope (Ming, P5).**
  - DEPLOY_REPO_TOKEN: a fine-grained PAT on `mmlabs-online/deployment` only, with Contents RW and Pull requests RW, and an expiry.
  - DOCKERHUB_TOKEN: Read & Write, never Admin.
  - Add a ruleset so only Ming can create `release/*` branches and `v*` tags.

## Risks
- The PR is High-tier (`.github/workflows/**`), so Ming reviews it. The plan-approval gate applies (P1).
- Merging the deployment PR is a production deploy (irreversible). It stays Ming's click.
- If the smoke step fails after a push, a tag is left on Docker Hub with no PR. This is acceptable: a deploy only consumes a digest that is in a merged PR.
- Floating Dockerfile bases remain until the MAIL-001 follow-up is done. Log this as `debt` if it is not in scope.
- Nothing can be verified end to end until the secrets exist.

## Open questions (with defaults)
1. Split into three jobs or keep the single job from the reference? **Default: split (R1).** It is reversible.
2. Environment secrets or repository secrets? **Default: environment `release` (R4).** Ming adds them in P5 either way.
3. Drop the gha cache for release builds? **Default: drop it.**
4. Should smoke set `APP_VERSION=$TAG` and check for that value, rather than `smoke`? **Default: `$TAG`.** This matches the AC "reports the release version".
5. Pin the Dockerfile bases by digest in this ticket? **Default: no.** Keep this ticket to the workflow and file `debt`.
