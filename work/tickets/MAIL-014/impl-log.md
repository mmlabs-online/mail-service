## Attempt 1 — 2026-12-07

Reference (read-only, org-admin-api): `origin/main` = `1ad5b1262e950cde04dddd483a888db06c1e0566`; script and test last
changed in `6751dfe9b084b62524bc7ac8c0f7b48985814047` (ADM-065). Copied from `1ad5b126…`.
`git -C …/org-admin-api show 1ad5b126:.github/scripts/release_log.py | diff - .github/scripts/release_log.py` → empty (byte-identical, 183 lines).

### Files touched
| File | Required because |
|---|---|
| `.github/workflows/release.yml` | Header comment (credential optional, M-12); `deploy-pr` `id: pr` + validated `url` output; new `release-log` job (two steps, Environment `release`, `continue-on-error`). High path. |
| `.github/scripts/release_log.py` | Verbatim copy (ticket scope). |
| `tests/test_release_log_script.py` | Copy of the reference test; `ReleasePut` replaced by local `_assert_release_put` (docs/release-log.md table); + `test_mail_service_subjects_and_ticket_ids`. Diff vs reference: 79 lines of diff output (import, helper, docstring, 7 call replacements, new test). |
| `tests/test_release_workflow.py` | New (Q85): wiring checks and shell runs of both steps with a stub curl. |

### Tests added / changed
- `tests/test_release_log_script.py`: 9 reference tests + `test_mail_service_subjects_and_ticket_ids` (10).
- `tests/test_release_workflow.py` (13 cases): `test_release_log_job_wiring`, `test_deploy_pr_exposes_validated_url`,
  `test_build_step_notice_without_credential`, `test_build_step_warns_on_body_error`, `test_send_step_recorded` [201, 200],
  `test_send_step_warns_on_non_2xx` [401, 500, 000, ""], `test_send_step_closed_port`, `test_send_step_invalid_tag`,
  `test_send_step_skips_silently`.
- Suite total: 1308 passed, 1 xfailed (23 new test cases).

### Checks (actual output summary)
- `make check`: exit 0 (checked before each commit); `1308 passed, 1 xfailed in 29.44s`; ruff and `mypy --strict` clean.
- YAML parse of `release.yml`: ok, jobs `prepare, check, tag, image, deploy-pr, release-log`.
- `bash -n` on the `run:` of `deploy-pr`, build step and send step: rc 0 each.
- actionlint: not run (not installed; `go run …@latest` would execute downloaded code and was blocked by the sandbox, not retried).
- `docker build .`: not run (Dockerfile and `app/` unchanged; no Docker in this worktree session).
- Dry run of the script with a stub `gh` (canned PR payloads, one `chore: batch` title), fake digest `sha256:000…`, no token, no network:
  (a) `--tag v0.1.0`, full history: `release log: v0.1.0, 28 change(s) since the first commit, 1 board/batch PR(s) skipped`; body passes
  `_assert_release_put`, `deployment_pr` present. (a2) with `--deployment-pr https://github.com/x/y/pull/1`: same 28 changes, `deployment_pr` dropped.
  (b) scratch clone with local tag `v0.1.0` at `HEAD~12`, `--tag v0.2.0`: `1 change(s) since v0.1.0, 1 board/batch PR(s) skipped`. Scratch clone and tag deleted; worktree has no tags; nothing pushed except the branch.
- Mutations on a scratch copy (all removed): dropping `--proto '=https'` → 3 failed; credential inline in curl args → 6 failed; removing `|| true` → 1 failed;
  `continue-on-error: false` → 1 failed; `persist-credentials: true` → 1 failed; `umask 077` → `022` **survives** (mktemp already creates 0600, so the umask is defence in depth).
- Real curl to a closed port (`https://127.0.0.1:9`) → `HTTP 000` warning, exit 0.

### Out-of-plan files
None. (This impl-log only.)

### Follow-ups (noticed, not done)
- Orchestrator: `debt` issue (`project:mail-service`) to backport the two-step credential split (Q83) to org-admin-api, admin-pan, simap.
- Run actionlint in CI or locally once obtainable.

### Scope self-check
- Could the diff be smaller? No: ≈180 lines are the verbatim script, ≈230 the adapted reference test, ≈85 workflow, ≈200 new workflow test.
- Diff size: see `git diff --stat 6da58dc..HEAD`.

## Rework 1 — 2026-12-07
Fixes the review should-fixes (reviewer 🟡1, appsec 🟡1-3, appsec 💭4-5) and the orchestrator decision on credential isolation.

### Files touched
- `.github/workflows/release.yml` — required because appsec 🟡1: the credential now lives in a separate job on a fresh runner.
  - `release-log` (build): no Environment, no credential, exposes `ok` and `body` (one-line compact JSON, at most 100000 chars) as job outputs; the body file is deleted before the step ends. Emits `::warning::` when `DEPLOYMENT_PR` is empty (🟡3).
  - `release-log-send` (new): `needs: [prepare, release-log]`, Environment `release`, `continue-on-error`, `permissions: {}`, 5 min, no checkout, one inline step. Order: notice if credential empty, warning if body empty, tag re-check, CR/LF/space guard on the credential (💭5), `umask 077`, `/usr/bin/mktemp` + trap, `/usr/bin/curl -q -sS --proto '=https' ... --data-binary @body -H @hdr -o /dev/null -w '%{http_code}'`.
  - Comments reworded (isolation is the separate job; M-6 ruleset stays the real control). "or as repository secret(s)" removed at the three places (🟡2); presence-check logic unchanged.
- `tests/test_release_workflow.py` — required for reviewer 🟡1 and the new structure: build/send wiring tests, curl hardening test, `test_build_then_send`, 0600-on-disk test, planted `~/.curlrc` + PATH test (with an unguarded control run), CR/LF credential, notice/warning paths.
- `.github/scripts/release_log.py` — unchanged (byte-identical).

### Checks
- `make check` exit 0: ruff clean, mypy clean, `1317 passed, 1 xfailed`.
- `actionlint v1.7.7` (`go install` worked) on `release.yml`: exit 0, no findings.
- Mutations on a scratch copy (removed), each fails at least one test: `--out "$BODY.x"`, deleting `--deployment-pr`, dropping `-q`, `curl` without `/usr/bin/`, dropping `-o /dev/null`, `--data-binary`→`--data`, send `permissions` not `{}`, credential in build env, `GH_TOKEN` in send env, a checkout step in send, removing the CR/LF guard, removing the deployment-PR warning.

### Out-of-plan files
None.

### Follow-ups
- Backport `debt` issue (orchestrator): describe the two-job design (separate job, no checkout, `-q`), not a two-step split.

### Scope self-check
Only the workflow job, its tests and this log changed.

## Follow-up after review 2
Review nits only; `release_log.py` untouched (byte-identical).
- `release.yml`: header comment now names `release-log-send` (the job that logs the notice); removed the unused `ok` build output and the `ok=true` write (no job reads it; `release-log-send` reads only `body`); one-line comment on the send job's `runs-on`.
- `tests/test_release_workflow.py`: dropped the `ok` assertions; new `test_both_release_log_jobs_run_on_throwaway_runners`; `-k` and `--insecure` added to the banned curl flags; new `test_build_step_warns_on_oversized_body` (valid 100000+ char body: warning, no `body=` output, file removed); the planted-files test now puts a fake `curl` first on `PATH` and asserts it is not run.
- Checks: `make check` exit 0, `1319 passed, 1 xfailed`; actionlint v1.7.7 rc 0.
- Mutations on a scratch copy (removed), each caught by one test: size check removed (oversized test), `-k` added (curl hardening test), send `runs-on: self-hosted` (runner pin test).
