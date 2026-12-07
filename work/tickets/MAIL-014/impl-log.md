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
