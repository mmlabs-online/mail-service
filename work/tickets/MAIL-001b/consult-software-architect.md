# Consult: software-architect — MAIL-001b (2026-12-04, read-only)

## Findings
1. The reference `release.yml` is app-agnostic apart from: header comment (migrate, backup, `/readyz`, `docs/deploy.md`), `env.APP`/`env.IMAGE`, smoke URL `/healthz`, the two `ORG_ADMIN_API_*` lines in `release.env`, and the PR body ("backup, migrations"). Everything else (guards, tag reservation before push, digest pinning, concurrency, `linux/amd64`) ports unchanged.
2. The image needs no secrets to start: no `APP_ENV` in the Dockerfile gives `local` + `console` transport, so the smoke run is safe (R5) and `/health/live` returns `{"status":"ok","version":<APP_VERSION>}` (`app/modules/health/router.py:14`).
3. `docs/deploy.md` does not exist in mail-service (only `docs/spec-v1.md`), but the ref's error text and header point to it.
4. `ci.yml` already has an identical `/health/live` smoke loop, so the logic is proven.
5. The repo's write mode is `direct`, so `main` can hold a commit whose CI failed. The ref release job never runs `make check`.
6. `actionlint` is not in `make check` or CI.

## Recommendations
- R1 (AC2): smoke with `-e APP_VERSION="$TAG"` and `grep -F "\"version\":\"$TAG\""`. This checks the release version, not `smoke`. Do not set `APP_ENV`.
- R2 (AC1): keep the guard block verbatim. Change the empty-secret message to point to an existing file, `work/ming-todo.md` ("Actions secrets, P5"), not `docs/deploy.md`.
- R3 (AC3): rewrite the header so it says: merging the deployment PR runs `deploy-mail-service` (added by P5, not yet present). Use "replace → /health/ready" wording, or none at all. Text with no migration, database, `/healthz` or `/readyz` is safer. Check with `grep -nE -i 'migrat|database|backup|healthz|readyz'`, which must return nothing.
- R4: write `MAIL_SERVICE_IMAGE=$IMAGE:$TAG@$DIGEST` and `MAIL_SERVICE_VERSION=$TAG`. The PR body should say the container needs `APP_ENV=production` and the deploy-env secrets (spec §8), and that the PR must not be merged before P3/P5.
- R5 (AC4): run `actionlint` once (it includes shellcheck) via the `rhysd/actionlint` Docker image or a binary, and record the output in impl-log. Do not add a CI job in this ticket (it touches a High path and is scope creep).
- R6: touch only `.github/workflows/release.yml`. Do not bake the version into the Dockerfile with a build-arg; runtime `APP_VERSION` matches org-admin-api, and P5 maps `MAIL_SERVICE_VERSION` to `APP_VERSION`.
- Accept the duplicated smoke loop (ci.yml and release.yml). Extracting it into a composite action is not worth it for 10 lines.

## Risks
- The first real run fails at the guards until Ming adds `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN` and `DEPLOY_REPO_TOKEN`. This is harmless (it runs only on `release/*` pushes), and end-to-end proof waits for P5.
- A release before P5 opens a deployment PR whose `apps/mail-service/release.env` nothing consumes yet. If merged early, it is inert; if P5's deploy job exists, it starts a container that refuses to start before P3 secrets exist (production gate). That is fail-safe, but it is noise.
- Release from a red `main` (Finding 5): it can tag and push an untested image.
- The version tag is reserved before the image push, so a failed run burns that version. This is intended, but Ming should know (pick the next patch version).
- Actions are pinned by tag, not SHA, and `contents: write` is set at workflow level (as in the ref). The security consult should say whether to tighten this.

## Open questions (defaults)
1. Run `uv sync --frozen && make check` in the release job before tag reservation (Finding 5)? Default: **yes**. It costs about 1 min and closes the direct-push gap at the price of a small departure from the ref.
2. Also smoke `/health/ready` (expect 200 with console)? Default: **no**, because AC2 names only `/health/live`.
3. Where the missing-secret error points to: default **`work/ming-todo.md`**. Add a `debt` issue for a mail-service `docs/deploy.md` runbook in P5.
4. Should the deployment PR body include a "do not merge before P3/P5" line until P5 lands? Default: **yes**. Remove it in P5.
