## Attempt 1 — 2026-12-04

### Files touched
| File | Required because |
|---|---|
| `.github/workflows/release.yml` | New release workflow (5 jobs: prepare, check, tag, image, deploy-pr), all ACs |
| `work/ming-todo.md` | Added open item M-6 (the missing-secret error points to it; plan Approach §4) |

### Tests added / changed
- None (plan: no pytest tests; one-off scripted checks below, scratch scripts in `$TMPDIR/v001b`, not committed).

### Checks (actual output summary)
- `make check`: exit 0; ruff + format clean, `mypy --strict`: "Success: no issues found in 9 source files", pytest: "51 passed".
- AC4 `uvx --with shellcheck-py --from actionlint-py actionlint .github/workflows/release.yml`: first run reported SC2034 (`i` unused in smoke loop); fixed (`for _ in`); re-run exit 0, shellcheck 0.11.0 on PATH, actionlint-py 1.7.12.
- AC1a: `on:` is only `push: branches: ['release/[0-9]*']` (PyYAML dump).
- AC1b: presence-check `run:` body extracted from the YAML. `HAS_DOCKERHUB_USERNAME=true HAS_DOCKERHUB_TOKEN=false HAS_DEPLOY_REPO_TOKEN=false` -> exit 1 and `::error::missing secret(s): DOCKERHUB_TOKEN DEPLOY_REPO_TOKEN. Add them to the GitHub environment 'release' (or as repository secrets): see work/ming-todo.md M-6`. All three `true` -> exit 0. Every other job `needs` prepare (directly or via check/tag/image).
- AC2: smoke loop body extracted from the YAML, run against `APP_VERSION=v9.9.9 uv run uvicorn app.main:app --port 8000`: `TAG=v9.9.9` -> `live ok`, exit 0; `TAG=v9.9.8` -> `::error::the pushed image did not answer /health/live with version v9.9.8`, exit 1. `docker build`/`docker run` NOT run (ghcr.io/Docker Hub not reachable from this sandbox; not worked around).
- AC3 grep `migrat|database|backup|healthz|readyz|ORG_ADMIN_API_|docs/deploy\.md`: no match.
- AC5: PyYAML: top `permissions: {}`; prepare `contents: read` + env release; check `contents: read`; tag `contents: write`; image `contents: read` + env release; deploy-pr `{}` + env release. `grep 'secrets\.'`: DOCKERHUB_* only in prepare (`!= ''` booleans) and image login; DEPLOY_REPO_TOKEN only in prepare (boolean) and deploy-pr.
- AC6: every `uses:` matches `@[0-9a-f]{40} # v` (grep -v returns nothing). SHAs resolved with `git ls-remote https://github.com/<owner>/<repo> refs/tags/<tag>` (all lightweight tags, so the SHA is the commit; no `^{}` line). Latest patch of each major as of 2026-12-04: actions/checkout v4.4.0 11d5960a..., docker/setup-buildx-action v3.12.0 8d2750c6..., docker/login-action v3.7.0 c94ce9fb..., docker/build-push-action v6.19.2 10e90e36..., astral-sh/setup-uv v5.4.2 d4b2f3b6.... MAIL-010 has not merged: `ci.yml` still uses `@v4`/`@v5` tags and no uv version, so no SHAs to reuse; uv pinned to `0.5.31` (latest 0.5.x tag in astral-sh/uv, matches `Dockerfile:3` `uv:0.5`).
- AC7: PyYAML walk (`uv run --no-project --with pyyaml python -I`): no step `run` contains `${{`.
- AC8: TAG/DIGEST regexes tested in bash: `v0.1.0` ok; `v01.0.0`, `v1.0`, `1.0.0`, `v1.0.0;x` rejected; 64-hex digest ok; 63-hex, uppercase, empty rejected. `grep 'x-access-token|gh pr merge|--auto|APP_ENV=|SMTP_'` matches only the PR-body prose line (allowed).
- AC9: `grep 'type=gha\|enable-cache: true'`: no match.
- build (`docker build .`): not run here (registry blocked); workflow code does not change the Dockerfile.

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- If MAIL-010 merges later: its reviewer should check `ci.yml` uses the same action SHAs as `release.yml` and the same uv version (`0.5.31`).
- Not verified here: `gh auth setup-git` with `GH_TOKEN` and `gh api .../git/refs` tag creation, buildx provenance/sbom push, `docker logout` smoke ordering. These only run on GitHub (needs M-6 secrets).

### Scope self-check
- Could the diff be smaller? No (about 220 lines YAML incl. comments, +1 todo line).
- Diff size: +219 / -0 workflow, +1 / -0 todo (approx).
