Status: READY

# Plan — MAIL-001b: Release workflow: release/X.Y.Z → image → deployment PR

## Scope summary
- `docs/spec-v1.md` §10, row P1: "Skeleton: config, error envelope, health, CI (`make check`), Dockerfile, **release workflow copied from org-admin-api**".
- `work/tickets/MAIL-001/plan.md` → Split proposal, Slice 2: "create `.github/workflows/release.yml` from ref `.github/workflows/release.yml` with `APP: mail-service`, `IMAGE: mingming21400/mail-service` (question 2), `MAIL_SERVICE_IMAGE` / `MAIL_SERVICE_VERSION` in `release.env`, smoke step on `/health/live` (fix the comments and error text that say `/healthz`), PR body without 'backup, migrations', header comment without migrate/readyz." Ming approved that plan with its question defaults (`work/ming-todo.md`, ticked 2026-12-04).
- `work/tickets/MAIL-001/security-review.md` follow-up: "MAIL-001b (release workflow): apply the same SHA pinning, least-privilege `permissions`, and secrets only in the release job." MAIL-010 ticket, Out of scope: "`release.yml` (MAIL-001b applies the same rules)".
- `docs/spec-v1.md` M11 "No database in v1"; §8 "production | `gmail` | refuses to start without every key below"; §10 "P3 (auth) blocks any public deployment."
- `work/decisions.md`: no entries.
- Ticket Out of scope (kept out): the deployment entry in `mmlabs-online/deployment` (P5); adding Actions secrets (Ming).

## Acceptance criteria → verification
Rows 1–4 are the ticket's criteria. Rows 5–9 are the security rules this ticket must apply (security-review follow-up above, consults adopted below).

| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1a | Runs only on `release/*` pushes | Read `on:`: exactly `push: branches: ['release/[0-9]*']`; no `pull_request`, `workflow_dispatch`, `schedule` or tag trigger. |
| 1b | Fails early with a clear message when `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` or `DEPLOY_REPO_TOKEN` is missing | Read: the presence check is in job `prepare`, and every other job `needs:` it (directly or transitively), so nothing is tagged, built or pushed before it. Scripted check (record in impl-log): copy the presence-check `run:` body into a scratch script and run it with `HAS_DOCKERHUB_USERNAME=true HAS_DOCKERHUB_TOKEN=false HAS_DEPLOY_REPO_TOKEN=false bash script.sh`. It must exit 1 and print one `::error::` line naming `DOCKERHUB_TOKEN` and `DEPLOY_REPO_TOKEN` and pointing to `work/ming-todo.md`. With all three `true`, it must exit 0. |
| 2 | Smoke starts the built image and checks `/health/live` reports the release version | Read: the smoke step runs `"$IMAGE@$DIGEST"` with `-e APP_VERSION="$TAG"` and `grep -F "\"version\":\"$TAG\""` on `curl -fsS http://127.0.0.1:8000/health/live`. Scripted check: run the smoke loop body against a local server (`docker build` if it works here; otherwise `APP_VERSION=v9.9.9 uv run uvicorn app.main:app --port 8000`, because ghcr.io is blocked, see MAIL-001 impl-log line 34) with `TAG=v9.9.9` (must pass) and `TAG=v9.9.8` (must fail with `::error::`). Record both in impl-log. |
| 3 | No reference to migrations, a database or `/healthz`/`/readyz` remains | `grep -nEi 'migrat|database|backup|healthz|readyz|ORG_ADMIN_API_|docs/deploy\.md' .github/workflows/release.yml` returns nothing. |
| 4 | `actionlint` passes | `uvx --from actionlint-py actionlint .github/workflows/release.yml` (fallbacks: the `rhysd/actionlint` Docker image, or the release binary) exits 0, with shellcheck on `PATH` (e.g. `uvx --from shellcheck-py shellcheck --version` first, or `apt`). Paste the command and output into impl-log. If no actionlint can be fetched here, the implementer records that and the reviewer runs it. |
| 5 | Least privilege: `permissions: {}` at the top; `contents: write` only in job `tag`; secrets only in the jobs that use them | Read the `permissions:` and `environment:` of every job against the job table in Approach §2. `grep -n 'secrets\.' release.yml` shows `DOCKERHUB_*` only in `prepare` (as `!= ''` booleans) and `image`, and `DEPLOY_REPO_TOKEN` only in `prepare` (boolean) and `deploy-pr`. |
| 6 | Every action pinned to a full commit SHA | `grep -nE '^\s*-?\s*uses:' release.yml`: every line matches `@[0-9a-f]{40} # v`. The implementer records in impl-log how each SHA was resolved (command and tag). |
| 7 | No `${{ }}` inside any `run:` script; values reach scripts through `env:` only | Scripted check with PyYAML (`uvx --with pyyaml python -I -c …`, recorded in impl-log): for every step with `run`, `'${{' not in step['run']`. |
| 8 | The deployment PR is minimal and validated | Read job `deploy-pr`: it validates `TAG` (`^v(0\|[1-9][0-9]*)\.(0\|[1-9][0-9]*)\.(0\|[1-9][0-9]*)$`) and `DIGEST` (`^sha256:[0-9a-f]{64}$`) before writing; it writes only `apps/mail-service/release.env` with header, `MAIL_SERVICE_IMAGE=$IMAGE:$TAG@$DIGEST` and `MAIL_SERVICE_VERSION=$TAG`; it asserts `git diff --cached --name-only` equals that one path; it authenticates with `gh auth setup-git` (no token in a URL). `grep -nE 'x-access-token\|gh pr merge\|--auto\|APP_ENV=\|SMTP_' release.yml` returns nothing except the PR body's prose line about `APP_ENV=production` (allowed: text, not a written key). |
| 9 | No GitHub Actions cache in the release build | `grep -n 'type=gha\|enable-cache: true' release.yml` returns nothing. |

## Ming verification after merge
- Before the secrets exist (optional, burns no version): push `release/0.1.0` from `main`. Job `prepare` fails with the `::error::` naming the missing secrets, and no `v0.1.0` tag is created. Then delete the branch.
- After P5 secrets exist (`work/ming-todo.md` M-6, added by this ticket): push `release/0.1.0`. The run is green; tag `v0.1.0` exists; `mingming21400/mail-service:v0.1.0` is on Docker Hub; one PR `release/mail-service-v0.1.0` is open on `mmlabs-online/deployment` that changes only `apps/mail-service/release.env`. Do **not** merge it before P3 and P5 (production deploy, irreversible).

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `.github/workflows/release.yml` | Create, from ref `/home/user/mmlabs-online/org-admin-api/.github/workflows/release.yml` (138 lines), restructured into 5 jobs (Approach §2). Copy verbatim: trigger (16–18), concurrency (23–25), guard script (48–66), smoke loop shape (105–113), commit identity (131–132). Change: header (1–12), `env` (27–29), the secret check (67–71), tag push (74–80), build options (89–98), smoke URL and version (100–113), PR step (115–138). | Ticket scope, all ACs | **High** (`.github/workflows/**`) |
| `work/ming-todo.md` | Append one open item `M-6` (text in Approach §4). No values. | The missing-secret error points here (AC1b); architect R2 | no |

Nothing else changes: no `ci.yml`, `Dockerfile`, `dependabot.yml` (MAIL-010), no `docs/deploy.md`, no app code.

## Data model / migration
None (M11: no database).

## API contract
None. The workflow only reads the existing `GET /health/live` → 200 `{"status":"ok","version":"<APP_VERSION>"}` (`app/modules/health/router.py:12-14`).

## Tests to write
No pytest tests. The workflow is not Python, and a repo test would need PyYAML as a new dev dependency (`pyproject.toml`/`uv.lock`, High path and a MAIL-010 hotspot). The verification is the set of one-off scripted checks in the table above, recorded in `impl-log.md`:

| Check (impl-log) | Covers |
|---|---|
| `actionlint` (+ shellcheck) on `release.yml` | AC4 |
| presence-check script with missing / all-present booleans | AC1b |
| smoke loop against a local server, right and wrong `TAG` | AC2 |
| `grep` for forbidden words | AC3, AC8, AC9 |
| PyYAML walk: every `uses` SHA-pinned, no `${{` in `run`, per-job `permissions` as in the job table | AC5, AC6, AC7 |
| `TAG`/`DIGEST` regex script: `v0.1.0` ok; `v01.0.0`, `v1.0`, `1.0.0`, `v1.0.0;x` rejected; a 64-hex `sha256:` ok; a 63-hex, uppercase or empty digest rejected | AC8 |

## Approach
1. **Header comment** (replaces ref 1–12). It says: a push of `release/X.Y.Z` whose commit is on `main` releases `vX.Y.Z`. The workflow runs `make check`, reserves the tag, builds and pushes `mingming21400/mail-service:vX.Y.Z`, smoke-tests `/health/live`, and opens PR `release/mail-service-vX.Y.Z` on `mmlabs-online/deployment` that changes only `apps/mail-service/release.env` (image pinned by digest). Merging that PR runs `deploy-mail-service` once the deployment entry exists (P5). It also lists the secrets by name with their scope (DOCKERHUB_TOKEN Read & Write, not Admin; DEPLOY_REPO_TOKEN fine-grained on `mmlabs-online/deployment` only, Contents RW and Pull requests RW, with an expiry), says they live in environment `release` (or as repository secrets), and points setup to `work/ming-todo.md` M-6. It must not contain the words in the AC3 grep.

2. **Structure.** Top level: `name: release`, the same trigger, `permissions: {}`, the same `concurrency`, `env: APP: mail-service`, `IMAGE: mingming21400/mail-service`. Every job has `runs-on: ubuntu-latest` and a `timeout-minutes`.

   | Job | needs | permissions | environment | Steps |
   |---|---|---|---|---|
   | `prepare` | — | `contents: read` | `release` | checkout (`fetch-depth: 0`, `persist-credentials: false`); **guards** = ref 48–66 verbatim (on main, not already released, branch regex, tag not existing, higher than last), output `tag`; **secrets present**: env `HAS_DOCKERHUB_USERNAME: ${{ secrets.DOCKERHUB_USERNAME != '' }}` (and the same for the other two). The script collects every name whose flag is not `true` and fails once: `::error::missing secret(s): <names>. Add them to the GitHub environment 'release' (or as repository secrets): see work/ming-todo.md M-6`. It executes no repo code and never sees a value. |
   | `check` | `prepare` | `contents: read` | — | checkout (`persist-credentials: false`); `astral-sh/setup-uv` pinned, `enable-cache: false`, `version:` = the exact uv version MAIL-010 pins in `ci.yml` if it has merged, else the latest `0.5.x` patch (matches `Dockerfile:3`); `uv sync --frozen`; `make check`. No secrets. This closes the gap where a red `main` can be released (repo write mode `direct`). |
   | `tag` | `prepare`, `check` | `contents: write` | — | No checkout. Reserve the version before any push: `gh api --method POST "repos/$GITHUB_REPOSITORY/git/refs" -f ref="refs/tags/$TAG" -f sha="$GITHUB_SHA"` with `GH_TOKEN: ${{ github.token }}` and `TAG: ${{ needs.prepare.outputs.tag }}` in `env`. This is the same lightweight tag as ref 79–80, and it fails if the tag exists. Keep the ref 73 comment ("a failed run never reuses it"). |
   | `image` | `prepare`, `tag` | `contents: read` | `release` | checkout (`persist-credentials: false`); `docker/setup-buildx-action`; `docker/login-action` (DOCKERHUB_*); `docker/build-push-action` with `push: true`, `platforms: linux/amd64` (keep the ref 95 comment), `tags: ${{ env.IMAGE }}:${{ needs.prepare.outputs.tag }}`, `provenance: mode=max`, `sbom: true`, **no** `cache-from`/`cache-to`; **validate digest** (`DIGEST =~ ^sha256:[0-9a-f]{64}$`, else `::error::`); **smoke**: `docker pull "$REF"`, then `docker logout`, then `docker run -d --name smoke -p 127.0.0.1:8000:8000 -e APP_VERSION="$TAG" "$REF"`, then a 30×1 s loop on `curl -fsS http://127.0.0.1:8000/health/live \| grep -F "\"version\":\"$TAG\""`, with the ref 111–113 failure tail and the error text "the pushed image did not answer /health/live with version $TAG". Do not set `APP_ENV`: the default `local` + console transport needs no secret (both consults). Output `digest`. |
   | `deploy-pr` | `prepare`, `image` | `{}` | `release` | No checkout and no repo code. env: `GH_TOKEN: ${{ secrets.DEPLOY_REPO_TOKEN }}`, `TAG`, `DIGEST` (from `needs`). Steps: validate `TAG` and `DIGEST` (AC8 regexes); `gh auth setup-git`; `git clone --depth 1 https://github.com/mmlabs-online/deployment.git deployment`; `git switch -c "release/$APP-$TAG"`; write `apps/$APP/release.env` with exactly 3 lines: the ref 127 header, `MAIL_SERVICE_IMAGE=$IMAGE:$TAG@$DIGEST`, `MAIL_SERVICE_VERSION=$TAG`; set the ref 131–132 identity; `git add`; assert `[ "$(git diff --cached --name-only)" = "apps/$APP/release.env" ]`, else `::error::`; commit `"$APP $TAG"`; push; `gh pr create` (title `"$APP $TAG"`). |

   PR body (one `--body` string, no forbidden words): "Deploys `$IMAGE:$TAG@$DIGEST` (commit link as ref 138). Merging runs deploy-$APP once the mail-service deployment entry exists (P5). The container needs APP_ENV=production and the deploy-env secrets listed in docs/spec-v1.md §8. Do not merge before P3 (auth) and P5 are done." Never `gh pr merge`, never auto-merge.

3. **Pinning.** Every `uses:` is `owner/action@<40-hex SHA> # vX.Y.Z`. Use the major versions of the ref (`actions/checkout` v4, `docker/setup-buildx-action` v3, `docker/login-action` v3, `docker/build-push-action` v6) and `astral-sh/setup-uv` (same major as `ci.yml`, v5). If MAIL-010 has merged first, reuse its SHAs for `checkout` and `setup-uv`. Otherwise take the latest patch tag of that major: resolve it with `gh api repos/<owner>/<action>/git/ref/tags/<tag>`, and for an annotated tag dereference `object.url` to the commit. Record each command in impl-log. The MAIL-010 Dependabot `github-actions` entry (directory `/`) will cover this file; nothing is added here.

4. **`work/ming-todo.md`**: append under `## Open`:
   `- [ ] M-6 mail-service release (MAIL-001b): in mmlabs-online/mail-service create GitHub environment \`release\` (deployment branches: \`release/*\`) with secrets DOCKERHUB_USERNAME, DOCKERHUB_TOKEN (Docker Hub access token, Read & Write, not Admin) and DEPLOY_REPO_TOKEN (fine-grained PAT on mmlabs-online/deployment only: Contents RW, Pull requests RW, with expiry). Recommended: a ruleset so only Ming can create \`release/*\` branches and \`v*\` tags. Needed by P5.`

5. **CLAUDE.md rules.** R5: smoke runs console transport, no real mail. R6: no runtime config is written to the deployment repo. R8: nothing is changed in `mmlabs-online/deployment` by this PR (the workflow opens PRs there only at release time; the entry itself is P5). spaceM §3: secrets are referenced by name only; the presence check never puts a value in a step. The PR is High-tier (`.github/workflows/**`), and Ming reviews it.

6. Run the checks in the verification table and `make check` (unchanged code, must stay green). Size: about 190 lines of YAML and 3 lines of markdown.

## Specialist input used
- **Adopted, software-architect**: R1 (`APP_VERSION=$TAG`, `grep -F`, no `APP_ENV`); R2 (guards verbatim; error points to `work/ming-todo.md`, not the missing `docs/deploy.md`); R3 (header rewrite + grep check); R4 (`MAIL_SERVICE_*` lines; PR body with APP_ENV/§8 and "do not merge before P3/P5"); R5 (actionlint run once, no CI job); R6 (only the workflow, runtime `APP_VERSION`, no build-arg); Q1 `make check` before reserving the tag (as its own secret-free job); Q2 no `/health/ready` smoke; Q4 the "do not merge" line.
- **Adopted, security-architect**: R1 job split with per-job permissions and boolean presence check; R2 SHA pinning + `persist-credentials: false` (Dependabot via MAIL-010); R3 TAG/DIGEST validation, one-file assertion, no token in URL, no merge; R4 environment `release` (the workflow works with repository secrets too, because a job with an environment also reads repository secrets); R5 provenance/SBOM, no gha cache (and `setup-uv` cache off); R6 token scopes and ruleset go to Ming as M-6.
- **Resolved conflict, single job (architect "ports unchanged") vs split (security R1)**: split, because the MAIL-001 security-review follow-up asks for least privilege and it is reversible. Tag creation moved to its own `tag` job using the REST API, so `contents: write` sits in a job that runs no repo code. Without that, the architect's `make check` would run with a write token in `prepare`.
- **Added, small**: `docker logout` between pull and run, so the smoke container starts after the Docker Hub credential is removed (security finding 1).
- **Rejected / deferred**: security Q5 Dockerfile digests, which belong to MAIL-010 (already a ticket, not new debt). Architect Q3 `docs/deploy.md` runbook: the orchestrator files a `debt` issue (`project:mail-service`, P5).

## Assumptions
- MAIL-001 is MERGED; `/health/live` and `APP_VERSION` behave as in `app/modules/health/router.py:12-14`.
- Hotspots: no open ticket edits `release.yml`. MAIL-010 (PLANNING) edits `ci.yml`/`Dockerfile`/`dependabot.yml` only. Coupling: reuse its action SHAs and uv version if it merges first. If it merges later, MAIL-010's reviewer should check that the two files use the same SHAs. `work/ming-todo.md` is also appended by the orchestrator (plan-approval items), so expect a trivial rebase.
- GitHub creates environment `release` on the first run if Ming has not created it yet. It then has no branch rule, so the security benefit only appears once Ming configures M-6. The workflow works either way.
- A tag pushed to Docker Hub whose smoke failed is left without a PR; that is acceptable, because a deploy only uses a digest from a merged PR (security risk 3). A run that fails after `tag` burns the version; release the next patch.
- If `deploy-pr` fails after `git push` and is re-run, the push of an existing branch fails. Recovery is manual (delete the branch on deployment, re-run the job). This is rare and accepted.
- `provenance`/`sbom` make the pushed digest an OCI image index; `docker pull IMAGE@digest` on the amd64 home server resolves it normally.
- The orchestrator files `debt` issues for: the mail-service `docs/deploy.md` runbook (P5), and the deployment entry having to map `MAIL_SERVICE_VERSION` to `APP_VERSION` and use `/health/live` + `/health/ready` (P5, deployment repo ticket).

## Blocking questions
None.

Questions only Ming can answer (non-blocking; defaults applied, all reversible):
1. Split the reference's single job into 5 least-privilege jobs (`prepare`, `check`, `tag`, `image`, `deploy-pr`)? Why: one job currently sees all three secrets plus a write token while it runs the freshly built image. Default: **yes, split**.
2. Run `make check` in the release before reserving the tag? Why: the repo is `direct` write, so a red `main` could be released. It costs about 1 min. Default: **yes**.
3. Store the release secrets in a GitHub environment `release` (deployment branches `release/*`) instead of repository secrets, plus a ruleset so only you create `release/*` and `v*`? Why: then only the jobs that declare the environment can read them. Default: **environment + ruleset** (M-6; the workflow also works with repository secrets).
4. Add SBOM and provenance attestations and drop the GitHub Actions build cache for releases? Why: this avoids cache poisoning from main/PR runs and records how the image was built. The cost is a slower build (no cache). Default: **yes**.
5. Should the deployment PR body say "do not merge before P3 and P5" until P5 lands? Default: **yes** (removed in P5).

## Split proposal
None (about 190 lines, one workflow file + one to-do line).
