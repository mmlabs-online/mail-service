## Attempt 1 — 2026-12-07
Verdict: PASS

Reviewed `git diff origin/main...HEAD` at `1075125` (reviewer: claude, opus).

### Checks (run by reviewer)
- `make check` — exit 0: ruff `All checks passed!`, `123 files already formatted`, mypy `Success: no issues found in 51 source files`, pytest `1308 passed, 1 xfailed in 28.09s` (matches impl-log).
- New tests alone: `tests/test_release_workflow.py tests/test_release_log_script.py` — `23 passed`.
- `docker build .` — not run locally (no Docker here; Dockerfile and `app/` unchanged). CI `docker` check on head `1075125`: success.
- CI on head `1075125` (PR #30, draft, label `risk:high`): `check` success, `docker` success, `tier` success.
- actionlint v1.7.7 (built from source with `go install`, not a downloaded binary): `.github/workflows/release.yml` → rc 0, no findings (it resolves `needs.deploy-pr.outputs.url`, `steps.pr.outputs.url` and the job/step output names). shellcheck is not installed, so actionlint's shell checks of `run:` blocks were skipped.
- `.github/scripts/release_log.py` vs org-admin-api `1ad5b126:.github/scripts/release_log.py` — `cmp` identical.
- End-to-end run (scratch worktree, since removed): step A and step B `run:` blocks extracted from the YAML, `bash --noprofile --norc -eo pipefail`, stub `gh` (canned PR JSON, one `chore: batch` title) and stub `curl`, real git history, fake credential: A → `release log: v0.1.0, 28 change(s) since the first commit, 1 board/batch PR(s) skipped`, body mode `600`, keys `changes, deployment_pr, git_sha, images`, `deployment_pr` = the passed URL, one image `mingming21400/mail-service@sha256:…`; B → `Release log: mail-service v0.1.0 recorded (HTTP 201).`, URL `https://api.mmlabs.online/api/v1/apps/mail-service/releases/production/v0.1.0`, credential not in curl argv, header and body files gone afterwards.
- Mutations on the scratch copy (workflow tests): caught — drop `$BODY` from the trap (8 failed), drop the TAG re-check in B (1), unanchored deploy-pr regex (1), `if: always()` (1), header echoed in output (2). Survived — see Issue 1 and Nits.

### Acceptance criteria
- [x] 1. PUT `…/apps/mail-service/releases/production/vX.Y.Z` with git sha, image digest, deployment PR URL, merged PRs — evidence: `release.yml:239-300`; `test_release_log_job_wiring` (needs, env wiring from `needs.prepare/image/deploy-pr` outputs, one `--image`), `test_deploy_pr_exposes_validated_url`, `test_send_step_recorded` (URL ends `/apps/mail-service/releases/production/v1.2.3`, `--data @body`), 10 script tests; reviewer's end-to-end run above (body has `deployment_pr`, image digest, 28 changes). actionlint confirms the output wiring resolves.
- [x] 2. Missing secret → `::notice::`; non-2xx/body error → `::warning::`; never fails — evidence: `release.yml:264-273`, `:297-299`, job `continue-on-error: true` (`:245`); `test_build_step_notice_without_credential`, `test_build_step_warns_on_body_error`, `test_send_step_warns_on_non_2xx` [401, 500, 000, ""], `test_send_step_closed_port` (real curl, HTTP 000), `test_send_step_invalid_tag`; all exit 0. Not in `prepare`'s secrets-present check (`release.yml:74-87`, asserted).
- [x] 3. Credential only through a 0600 header file; only HTTP status printed (R1) — evidence: `release.yml:278` (env only), `:287-296` (`umask 077`, `mktemp`, `printf` builtin, `-H @"$hdr"`, `--proto '=https'`, no `-L`/`-v`/`--trace`/`set -x`); `test_send_step_recorded` (mode `0o600`, content, credential absent from argv/stdout/stderr, files removed); step A has no credential, step B has no `GH_TOKEN` and runs no repo code (asserted).
- [ ] 4. First real release logs `recorded (HTTP 201)` — not reviewer-verifiable (needs M-12 + a real release); listed under Ming verification. Locally covered by `test_send_step_recorded` and the end-to-end run.

Ming verification after merge (carry into the PR):
- After M-12 (app `mail-service` registered, `MMLABS_RELEASE_CREDENTIAL` in Environment `release`): the first real `release/X.Y.Z` push shows `Release log: mail-service vX.Y.Z recorded (HTTP 201).` in the `release-log` job, and the release appears on the admin-pan Releases screen with the deployment PR link and the merged PRs (no `chore: board|batch` PRs).
- Before M-12: `::notice::MMLABS_RELEASE_CREDENTIAL is not set: vX.Y.Z was not recorded…` and the workflow stays green.

Scope: changed files = the four in the plan's file list + `work/tickets/MAIL-014/*`. `prepare`, `check`, `tag`, `image` unchanged; `deploy-pr` changed only by `outputs.url`, `id: pr` and the captured/validated URL (`release.yml:186-190`, `:221-229`); header comment `:13-14`. No unplanned High path.

Workflow points checked: `needs: [prepare, image, deploy-pr]` with `if: success()` (Q84 default) — job-level `continue-on-error` keeps the run green and nothing depends on `release-log`; `permissions` `contents: read, pull-requests: read` under top-level `permissions: {}`; `environment: release`; checkout SHA pin identical to `prepare`, `fetch-depth: 0`, `persist-credentials: false`; no `${{ }}` inside any `run:` (all values via `env:`; `HAS_CREDENTIAL` is a boolean expression); `pr="$(gh pr create …)"` still fails the job under `bash -e` when gh fails; bash `=~` anchors make a multi-line `$pr` fail the match, so no `GITHUB_OUTPUT` injection; curl `-sS -o /dev/null -w '%{http_code}' --retry 3 --max-time 15 … || true` + `case`, no `-f`.

Test adaptation (`tests/test_release_log_script.py`): diff vs reference is only the docstring, `import re`, the `ReleasePut` import replaced by `_assert_release_put` (3 call sites) and `test_mail_service_subjects_and_ticket_ids`. `tests/test_release_workflow.py` does execute the `run:` text parsed from `release.yml` (`_Env.run` writes `step["run"]` to a file, `:106-130`), not a copy.

### Issues
#### Issue 1 — 🟡 should-fix — test gap: step A's success path is never executed
- **Where**: `tests/test_release_workflow.py:151-164` (only `TAG=bad`); `.github/workflows/release.yml:269-270`.
- **Expected**: a regression in how step A calls the script fails a test, because step B then exits 0 **silently** (`release.yml:284-286`) and the release goes unrecorded with no annotation.
- **Actual**: mutations `--out "$BODY"` → `--out "$BODY.x"` and deleting ` --deployment-pr "$DEPLOYMENT_PR"` both leave `13 passed`. The code is correct today (reviewer's end-to-end run above), but nothing guards it.
- **Fix instruction**: add `test_build_then_send` to `tests/test_release_workflow.py`: put a stub `gh` in `sandbox.bin` that prints a canned PR JSON (`html_url` `https://github.com/mmlabs-online/mail-service/pull/<n>`, a title, `merged_at`, `labels`), run `_BUILD` with `HAS_CREDENTIAL=true`, `TAG=v1.2.3`, `DIGEST=sha256:`+64 zeros, `DEPLOYMENT_PR=https://github.com/mmlabs-online/deployment/pull/7`, `IMAGE`, `GITHUB_SHA` = `git rev-parse HEAD`, `GITHUB_REPOSITORY`, cwd `_ROOT`; assert exit 0, body exists with mode `0o600`, `deployment_pr` and one image `IMAGE`/`DIGEST` in the JSON; then run `_SEND` and assert `recorded (HTTP 201)` and `@<body>` in the curl args. (Works on a shallow CI checkout: fewer changes, same assertions.)

### Rules (CLAUDE.md)
No violations found. R1: only tag/app key/HTTP status/counts printed; credential only via `env:` → `printf` → 0600 file. R8: nothing changed in org-admin-api (the Q83 backport is a follow-up).

### Blockers from review agents
<Filled by the orchestrator from `security-review.md`.>

### Nits (do not block)
- `tests/test_release_workflow.py:61-68`: curl flags `-o /dev/null`, `-w '%{http_code}'`, `--retry 3`, `--max-time 15` are not asserted (each removal survives). Dropping `-o /dev/null` would put the response body into `$code` and into the warning line. Add them to the `send_run` assertions.
- `release.yml:221-229`: the deploy-pr URL check is structural only (plan accepted this); a mutation adding an unconditional `echo "url=$pr"` survives. The script re-validates `deployment_pr` (`release_log.py:104`), so impact is low.
- `release.yml:284-286`: B exits silently when the credential is set but the body is missing; only reachable after A's warning or a wiring bug (Issue 1). A `::warning::` there would make every path annotated even under a regression (adjust `test_send_step_skips_silently`).
- `release.yml:271`: removing `rm -f -- "$BODY"` survives because the `TAG=bad` case fails before the body is written.
- `tests/test_release_log_script.py:41-65`: `_assert_release_put` is looser than `ReleasePut` (no image-name regex, no `.`/`..` repo check, `has_migrations` accepts `0`/`1`, no strict types). Adequate for this script's output; keep the resync note.

### Follow-ups (out of scope)
- Orchestrator: workspace `debt` issue (`project:mail-service`) to backport the Q83 two-step credential split to org-admin-api, admin-pan, simap.
- Run actionlint with shellcheck in CI (both workflows), so `run:` blocks get shell linting.
