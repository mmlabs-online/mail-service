Status: APPROVED (2026-12-07, Ming, Q83–Q85 defaults)

# Plan — MAIL-014: Record each release in the org-admin-api release log

Gate: plan-approval (`.github/workflows/**` is a High path). Q83–Q85 below are for the approval round; the plan is
written to their defaults, so "approve with defaults" needs no re-plan.

Reference (read-only): org-admin-api `origin/main` = `1ad5b1262e950cde04dddd483a888db06c1e0566`.
`.github/scripts/release_log.py` and `tests/test_release_log_script.py` were last changed there in
`6751dfe9b084b62524bc7ac8c0f7b48985814047` (ADM-065, includes ADM-064). Copy from `1ad5b126…` and record both SHAs
in impl-log.

## Scope summary
- Ticket goal: "Every mail-service release is recorded in the org-admin-api release log (git sha, image digest,
  merged PRs), so it appears with the other apps on the admin-pan Releases screen."
- Ticket scope: "`release-log` job in `.github/workflows/release.yml`: `needs: release`, Environment `release`,
  `continue-on-error: true`, app key `mail-service`." and "Copy `.github/scripts/release_log.py` (org-admin-api
  version, incl. ADM-064/065 fixes)."
- Ticket notes (Ming, 2026-12-07): "the app registration and `MMLABS_RELEASE_CREDENTIAL` become ming-todo M-12
  (before the first real release); the ticket is built now (a missing secret only logs `::notice::`)."
- Contract: org-admin-api `docs/release-log.md` §"App write" (:34-60): `PUT /api/v1/apps/{key}/releases/{environment}/{version}`,
  body fields `git_sha`, `images`, `changes`, `deployment_pr`, `has_migrations`; :6-8 "a failed report is a warning,
  never a failed job"; :20-30 key in an Environment limited to release branches, "Never put a key in a file in the
  repo, a log, an argument list or an issue"; :75-79 PII rule; :95-103 idempotent, `--retry 3 --max-time 15`.
- Spec: `docs/spec-v1.md` P1 (:364) "release workflow copied from org-admin-api"; CLAUDE.md R1 (no leaks).
- Correction from the consult (`consult-security-architect.md`, Findings): **there is no `release` job** in
  mail-service. The job hooks into `prepare` (tag, `release.yml:41-42`), `image` (digest, :127-128) and `deploy-pr`
  (:178-218), and `deploy-pr` must gain a `url` output. `needs: release` from the ticket is replaced by
  `needs: [prepare, image, deploy-pr]`.
- Out of scope (ticket): the deploy report (deployment repo, ADM-066).

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | The job sends `PUT /api/v1/apps/mail-service/releases/production/vX.Y.Z` with git sha, image digest, deployment PR URL and the PRs merged since the previous tag. | `tests/test_release_workflow.py › test_release_log_job_wiring` (needs, `APP_KEY: mail-service`, TAG/DIGEST/DEPLOYMENT_PR from `needs.prepare/image/deploy-pr` outputs, one `--image "$IMAGE@$DIGEST"`); `› test_deploy_pr_exposes_validated_url`; `› test_send_step_recorded` asserts the URL curl receives ends in `/apps/mail-service/releases/production/v1.2.3` and sends `--data @<body>`; `tests/test_release_log_script.py` (body shape, PR selection); one-off dry run of the script on this repo's history (Approach step 6) recorded in impl-log. |
| 2 | Missing secret → `::notice::`; non-2xx or body error → `::warning::`; the release never fails. | `› test_build_step_notice_without_credential`, `› test_build_step_warns_on_body_error`, `› test_send_step_warns_on_non_2xx` (401, 500, 000), `› test_send_step_closed_port` (real curl to `https://127.0.0.1:9`), `› test_send_step_invalid_tag`; every case exits 0. `› test_release_log_job_wiring` asserts job `continue-on-error: true` and that `MMLABS_RELEASE_CREDENTIAL` is **not** in `prepare`'s "secrets present" list. |
| 3 | The credential reaches curl only through a 0600 header file; only the HTTP status is printed (R1). | `› test_send_step_recorded`: the stub curl records its argv and the mode of the `-H @file` header (must be `0o600`, content `Authorization: Bearer <fake>`); the fake credential appears in no curl argument, not in stdout/stderr; header and body files are gone after the step. `› test_release_log_job_wiring`: no `${{ secrets.` inside any `run:` of the job; the credential is only in step B's `env`; step B has no `GH_TOKEN`, step A has no credential; curl has `--proto '=https'`, no `-L`, `-v`, `--trace`, `set -x`. |
| 4 | First real release logs `recorded (HTTP 201)`. | Not reviewer-verifiable (needs M-12 + a real release): see Ming verification. Locally covered by `test_send_step_recorded` (stub curl returns 201 → `recorded (HTTP 201)`). |

## Ming verification after merge
- After M-12 (app `mail-service` registered in org-admin-api, `MMLABS_RELEASE_CREDENTIAL` in Environment `release`):
  on the first real `release/X.Y.Z` push, the `release-log` job log shows
  `Release log: mail-service vX.Y.Z recorded (HTTP 201).` and the release appears on the admin-pan Releases screen
  with the deployment PR link and the merged PRs (no `chore: board|batch` PRs).
- Before M-12, any release shows `::notice::MMLABS_RELEASE_CREDENTIAL is not set: vX.Y.Z was not recorded…` and the
  workflow stays green.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `.github/workflows/release.yml` | (a) header comment :8-12: add `MMLABS_RELEASE_CREDENTIAL` "optional, M-12; without it the release-log job only logs a notice"; (b) `deploy-pr` (:178-218): `outputs: url: ${{ steps.pr.outputs.url }}`, step `id: pr`, capture `pr="$(gh pr create …)"`, validate, write `url=` to `GITHUB_OUTPUT`; (c) new job `release-log` after `deploy-pr` (≈60 lines). | AC 1–3; consult rec. 1–7, 9 | **High** |
| `.github/scripts/release_log.py` | New: verbatim copy of org-admin-api `1ad5b126:.github/scripts/release_log.py` (183 lines). No edits. | Ticket scope; AC 1 | no (Medium; ruff-excluded by `pyproject.toml:28`) |
| `tests/test_release_log_script.py` | New: copy of org-admin-api `1ad5b126:tests/test_release_log_script.py`, adapted only where it imports `ReleasePut` (see Tests) + one mail-service case. | Consult rec. 8 (nothing else checks the script: ruff excludes it, mypy covers only `app`) | no (Low) |
| `tests/test_release_workflow.py` | New: structure checks of `release.yml` and shell runs of the two release-log steps with stub `curl`/no network. | AC 2–3 without a real release | no (Low) |

No other file. `work/ming-todo.md` M-12 already exists (text matches). `docs/` unchanged (the header comment in
`release.yml` is the doc, as for the other secrets).

## Data model / migration
None. (`has_migrations` is not sent: no database in v1, CLAUDE.md "Queue … no database in v1"; no `--migrations-path`.)

## API contract
None in mail-service. Outbound call only (org-admin-api contract, unchanged):

| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| PUT | `https://api.mmlabs.online/api/v1/apps/mail-service/releases/production/{vX.Y.Z}` | JSON body from `release_log.py` (`git_sha`, `images[1]`, `changes`, `deployment_pr?`) | release record (ignored, `-o /dev/null`) | 201/200 → recorded; anything else → `::warning::` | `releases` app credential of app `mail-service` (M-12) |

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_release_log_script.py` › all 9 reference tests (`test_previous_tag_is_the_highest_strict_tag_below`, `test_pr_numbers_from_merge_and_squash_subjects`, `test_change_item_cleans_title_and_reads_ticket_and_risk`, `test_change_item_one_letter_ticket_ids`, `test_change_item_skips_unmerged_foreign_or_empty`, `test_body_is_accepted_by_the_release_write`, `test_body_drops_a_bad_deployment_pr_and_unknown_migrations`, `test_bookkeeping_prs_are_skipped`, `test_summary_line_reports_skipped`) | Script behaviour as in the reference. **Adaptation:** mail-service has no `app.modules.releases.write_schemas.ReleasePut`; replace each `ReleasePut.model_validate_json(json.dumps(body))` with a local `_assert_release_put(body)` that checks the `docs/release-log.md` :41-57 table (only allowed keys; `git_sha` 40 hex; `images` 1–10, unique `name`, `sha256:`+64 hex; `changes` ≤ 200, unique `pr_url`, URL regex, title 1–200, `ticket_id` regex, `risk` in low/medium/high; `deployment_pr` regex; `has_migrations` bool) and round-trips `json.dumps`. Docstring names the source commit and says "resync with ReleasePut when org-admin-api changes the contract". |
| `tests/test_release_log_script.py` › `test_mail_service_subjects_and_ticket_ids` | `pr_numbers(["chore: MAIL-013 MERGED (#29, D19)", "MAIL-013: 409 … (#29)", "Merge pull request #27 from mmlabs-online/ticket/MAIL-012"]) == [29, 27]` (the bookkeeping subject with `, D19` is ignored); `change_item` of title `MAIL-001b: release workflow` gives `ticket_id == "MAIL-001b"` (consult Findings: merge style, ADM-064). |
| `tests/test_release_workflow.py` › `test_release_log_job_wiring` | Parsed `release.yml` (PyYAML, locked via `uvicorn[standard]`): job `release-log` has `needs == ["prepare", "image", "deploy-pr"]`, `if: success()`, `environment: release`, `continue-on-error: true`, `timeout-minutes` ≤ 10, `permissions == {contents: read, pull-requests: read}`; checkout `uses` equals the SHA pin used by `prepare` with `fetch-depth: 0`, `persist-credentials: false`; step A env has `GH_TOKEN` and no `MMLABS_RELEASE_CREDENTIAL`; step B env has `MMLABS_RELEASE_CREDENTIAL: ${{ secrets.MMLABS_RELEASE_CREDENTIAL }}`, `APP_KEY: mail-service`, no `GH_TOKEN`; no `run:` in the job contains `${{ secrets.`; step B `run` contains `--proto '=https'` and none of ` -L`, `-v `, `--trace`, `set -x`; `prepare`'s secrets-present step does not mention `MMLABS_RELEASE_CREDENTIAL`. |
| `tests/test_release_workflow.py` › `test_deploy_pr_exposes_validated_url` | `deploy-pr.outputs.url == "${{ steps.pr.outputs.url }}"`; the `pr` step's `run` contains the regex `^https://github\.com/mmlabs-online/deployment/pull/[1-9][0-9]*$` before the `url=` write. Structural check only: the step needs `gh` and the real deployment repo. |
| `tests/test_release_workflow.py` › `test_build_step_notice_without_credential` | Run step A's `run` with `bash --noprofile --norc -eo pipefail` (GitHub's default shell), `HAS_CREDENTIAL=false`: exit 0, stdout has `::notice::MMLABS_RELEASE_CREDENTIAL is not set`, body file not created. |
| `tests/test_release_workflow.py` › `test_build_step_warns_on_body_error` | Step A with `HAS_CREDENTIAL=true`, `TAG=bad` (script returns 1 before any git/gh call), cwd = repo root: exit 0, `::warning::Release log: could not build the body`, body file absent. |
| `tests/test_release_workflow.py` › `test_send_step_recorded` | Step B with stub `curl` (tmp script first on `PATH`; records argv, the `-H @file` path's mode and content; prints `$STUB_CODE`=201), fake credential `mmak_test_NOTREAL…`, body file with `{}`: stdout `Release log: mail-service v1.2.3 recorded (HTTP 201).`; header mode `0o600`; credential not in argv, stdout or stderr; URL `…/apps/mail-service/releases/production/v1.2.3`; header + body files removed. Same with 200. |
| `tests/test_release_workflow.py` › `test_send_step_warns_on_non_2xx` (parametrized 401, 500, 000, empty) | `::warning::Release log write for mail-service v1.2.3 failed (HTTP …)`; exit 0; credential not in output. |
| `tests/test_release_workflow.py` › `test_send_step_closed_port` | Real `curl` (skip if not on PATH), `RELEASE_LOG_API=https://127.0.0.1:9/api/v1`: warning with `HTTP 000`, exit 0, finishes in < 20 s. |
| `tests/test_release_workflow.py` › `test_send_step_invalid_tag` and `› test_send_step_skips_silently` | `TAG='v1.2.3/../x'` → warning, stub curl never called; no credential or no/empty body file → exit 0, no curl call, no output (step A already annotated). |

## Approach
1. **Copy the script** verbatim: `git -C /home/user/mmlabs-online/org-admin-api show 1ad5b1262e950cde04dddd483a888db06c1e0566:.github/scripts/release_log.py > .github/scripts/release_log.py`; `diff` must be empty against that blob. Keep it executable-agnostic (called as `python3 -I`).
2. **`deploy-pr`** (`release.yml:178-218`): add `outputs: { url: ${{ steps.pr.outputs.url }} }`, `id: pr` on the step, and replace the bare `gh pr create …` (:216-218) with
   `pr="$(gh pr create … )"`, then `if [[ "$pr" =~ ^https://github\.com/mmlabs-online/deployment/pull/[1-9][0-9]*$ ]]; then echo "deployment PR: $pr"; echo "url=$pr" >> "$GITHUB_OUTPUT"; else echo "::warning::gh pr create did not return a deployment PR URL; the release log will have no deployment_pr"; fi`.
   A failing `gh pr create` still fails the job (bash `-e` on the assignment), as today. The regex blocks newline /
   `GITHUB_OUTPUT` injection (consult rec. 5).
3. **Header comment** :8-12: add `MMLABS_RELEASE_CREDENTIAL  optional; org-admin-api releases app credential for app
   mail-service (work/ming-todo.md M-12). Without it the release-log job only logs a notice.` Do **not** add it to the
   `prepare` "secrets present" check (:72-85) (ticket notes: missing secret → notice).
4. **New job `release-log`** after `deploy-pr`, with a comment block adapted from reference :149-154:
   - `needs: [prepare, image, deploy-pr]`, `if: success()`, `runs-on: ubuntu-latest`, `timeout-minutes: 10`,
     `environment: release`, `continue-on-error: true`, `permissions: { contents: read, pull-requests: read }`.
   - Checkout `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`, `fetch-depth: 0`, `persist-credentials: false`.
   - **Step A "build the release log body"** — env: `GH_TOKEN: ${{ github.token }}`,
     `HAS_CREDENTIAL: ${{ secrets.MMLABS_RELEASE_CREDENTIAL != '' }}` (a boolean, the pattern of `prepare` :74-76),
     `TAG: ${{ needs.prepare.outputs.tag }}`, `DIGEST: ${{ needs.image.outputs.digest }}`,
     `DEPLOYMENT_PR: ${{ needs.deploy-pr.outputs.url }}`, `BODY: ${{ runner.temp }}/release-log-body.json`. Run:
     no credential → `::notice::MMLABS_RELEASE_CREDENTIAL is not set: $TAG was not recorded in the release log.`, exit 0;
     else `umask 077`; `python3 -I .github/scripts/release_log.py --tag "$TAG" --sha "$GITHUB_SHA" --repo "$GITHUB_REPOSITORY" --image "$IMAGE@$DIGEST" --deployment-pr "$DEPLOYMENT_PR" --out "$BODY"`;
     on failure `rm -f -- "$BODY"`, `::warning::Release log: could not build the body; $TAG was not recorded.`, exit 0.
   - **Step B "send the release log write (warning only)"** — env: `MMLABS_RELEASE_CREDENTIAL: ${{ secrets.MMLABS_RELEASE_CREDENTIAL }}`,
     `TAG`, `BODY` (same as A), `APP_KEY: mail-service`, `RELEASE_LOG_API: https://api.mmlabs.online/api/v1`. No
     `GH_TOKEN`, runs no repo code (bash builtins + curl). Run: credential empty or `! -s "$BODY"` → exit 0 silently;
     `umask 077`; `hdr="$(mktemp)"; trap 'rm -f -- "$hdr" "$BODY"' EXIT`; re-check `TAG` with the regex of :191
     (mismatch → warning, exit 0); `printf 'Authorization: Bearer %s\n' "$MMLABS_RELEASE_CREDENTIAL" > "$hdr"`;
     `code="$(curl -sS --proto '=https' -o /dev/null -w '%{http_code}' --retry 3 --max-time 15 -X PUT -H @"$hdr" -H 'Content-Type: application/json' --data @"$BODY" "$RELEASE_LOG_API/apps/$APP_KEY/releases/production/$TAG" || true)"`;
     `case` 200|201 → `Release log: $APP_KEY $TAG recorded (HTTP $code).`, else
     `::warning::Release log write for $APP_KEY $TAG failed (HTTP ${code:-none}); the release is not affected.`
   - Rules met: R1 (only status/tag printed; titles only through `json.dump`; credential only via `env:` → `printf`
     builtin → 0600 file → `-H @file`; no `::add-mask::`, no `-L`/`-v`/`set -x`); R8 (nothing changed in org-admin-api).
5. **Tests** as listed. `tests/test_release_workflow.py` loads the step by `name`, writes its `run` to a tmp file and
   runs it with `subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", path], env=…, cwd=repo_root)`
   with a minimal env (`PATH`, `HOME`, the step env; never `os.environ` copied wholesale). The stub curl is a small
   `#!/bin/sh` or `python3 -I` script in `tmp_path`. Ruff: tests already ignore S101/S105/S106/S603.
6. **Verification without a real release** (record commands + output in impl-log):
   - `make check` (ruff, mypy, all pytest incl. the new tests) and `docker build .` (unchanged Dockerfile; loop check).
   - YAML parse: `.venv/bin/python -c "import yaml; yaml.safe_load(open('.github/workflows/release.yml'))"`.
   - `actionlint` if available; it is not installed here, so try `go run github.com/rhysd/actionlint/cmd/actionlint@latest .github/workflows/release.yml` (Go is present; needs the Go module proxy). If that is blocked, record "actionlint not run" — not a blocker.
   - `bash -n` on each extracted `run:` of `deploy-pr` and `release-log`.
   - **Dry run of the script on this repo's history** in the scratchpad, with a stub `gh` first on `PATH` (prints
     `{"html_url":"https://github.com/mmlabs-online/mail-service/pull/<N>","title":"<canned>","merged_at":"2026-12-01T00:00:00Z","labels":[{"name":"risk:low"}]}`; returns a `chore: batch …` title for one N), no real token:
     (a) first release: `python3 -I .github/scripts/release_log.py --tag v0.1.0 --sha "$(git rev-parse HEAD)" --repo mmlabs-online/mail-service --image "mingming21400/mail-service@sha256:$(printf '0%.0s' $(seq 64))" --deployment-pr https://github.com/mmlabs-online/deployment/pull/1 --out "$S/body.json"` → summary line with ~33 PR numbers' worth of changes minus the bookkeeping one; (b) in a scratch clone, `git tag v0.1.0 <older main commit>` then `--tag v0.2.0` → only PRs after that commit. Check each body with `_assert_release_put` (import from the test module) and that `deployment_pr` is present in (a) and dropped for `--deployment-pr 'https://github.com/x/y/pull/1'`.

## Specialist input used
`consult-security-architect.md`:
- Rec. 1 `needs: [prepare, image, deploy-pr]` + `success()` — **adopted** (replaces the ticket's `needs: release`, which does not exist).
- Rec. 2 least privilege, `GH_TOKEN: github.token`, never `DEPLOY_REPO_TOKEN` — adopted.
- Rec. 3 two-step split isolating the credential — adopted, pending Q83.
- Rec. 4 secret handling (`umask 077`, mktemp+trap, `printf`, `-H @file`, `--proto '=https'`, no `-L`, no `add-mask`, `env:` only) — adopted.
- Rec. 5 validated `deploy-pr` URL, TAG re-check in B, single `--image` — adopted.
- Rec. 6 SHA-pinned checkout — adopted.
- Rec. 7 explicit annotation for every outcome, `|| true` + `case`, no `-f` — adopted (and tested).
- Rec. 8 copy script verbatim + test — adopted; test adapted because `ReleasePut` does not exist here (Tests table).
- Rec. 9 divergences — listed in Assumptions; header comment entry adopted; not in `prepare` check (also Ming's note).
- Open questions: 2 (deploy-pr output in scope) and 4 (copy the test) folded as "yes" (required by AC 1 / rec. 8);
  5 folded as "no" (Ming's ticket note: missing secret only logs a notice); 1 → Q84; 3 → Q83.

## Assumptions
- **Divergences from the org-admin-api job** (all deliberate): SHA-pinned checkout; two steps instead of one; `needs`
  on three jobs instead of `release`; new `deploy-pr` `url` output; no `--migrations-path` / `has_migrations` (no
  database); app key `mail-service`; `python3 -I`; one `--image` instead of word-split `$IMAGES`; `--proto '=https'`;
  API base in a step env `RELEASE_LOG_API` (fixed value in the workflow; only so tests can point curl at a closed port).
- The step env `BODY` uses `runner.temp`, shared by the job's steps and wiped after the job; step A creates it under
  `umask 077`, step B deletes it.
- First release: there is no `v*` tag yet, so `changes` covers all PRs in history (script behaviour, capped at 200).
  Acceptable (consult Risks: "empty or partial `changes` … acceptable").
- PyYAML is importable in the dev env through `uvicorn[standard]` (`uv.lock:986`); no new dependency. If it ever
  disappears the workflow tests fail loudly (no silent skip).
- The PR's risk tier will be **High** (`.github/workflows/**`); the two test files are Low, the script Medium.
- Medium risk accepted as in the consult: a pushed `release/*` commit runs its own `release_log.py`; the control is the
  M-6 ruleset (open). With the split, that script no longer sees the credential.
- Hotspots: no other open ticket (`IN_PROGRESS`/`REVIEW`/`DONE`) edits `release.yml`; MAIL-001b and MAIL-010 are MERGED.
- After merge, the orchestrator opens a workspace `debt` issue (`project:mail-service`) to backport the two-step split
  to org-admin-api, admin-pan and simap if Q83 = yes (R8: not changed here).

## Blocking questions
For the approval round; the plan implements each default.
- **Q83 — Two-step split, unlike the reference.** The reference runs `release_log.py` (and its `git`/`gh` children)
  with the credential in the same step env (org-admin-api `release.yml:171-178`). Options: (a) split: step A builds the
  body with `GH_TOKEN` only, step B sends it with the credential only and runs no repo code; (b) copy the single step
  as-is for parity. **Default: (a)**, plus a `debt` issue to backport the split to org-admin-api, admin-pan, simap.
  Why: the credential never reaches repo code or third-party binaries; cost ≈ 15 lines.
- **Q84 — Record the release if `deploy-pr` fails after the image was pushed?** **Default: no** — `needs` includes
  `deploy-pr` with `success()` (as the reference); fix by "Re-run failed jobs" (PUT is idempotent). Alternative:
  `if: always() && needs.image.result == 'success'` and record without `deployment_pr`. Why: a release without a
  deployment PR was not shipped; recording it would show a phantom `pending` release.
- **Q85 — Test the release-log steps by running them from `release.yml` in pytest** (`tests/test_release_workflow.py`,
  stub curl, PyYAML via `uvicorn[standard]`) instead of only a one-off scripted check in impl-log? **Default: yes** —
  guards AC 2–3 against later edits of a High file at ≈ 150 Low-tier lines; the one-off dry run of the script is kept
  in impl-log either way.

## Split proposal
None. Changed lines ≈ 180 (script, verbatim copy) + ≈ 200 (reference test, near-verbatim) + ≈ 150 (workflow test) +
≈ 70 (`release.yml`). Above the ~400 guide, but ≈ 380 lines are copies the reviewer checks with one `diff` against
the reference blob; the reviewed new logic is ≈ 220 lines. If Q85 = no, drop `tests/test_release_workflow.py`.
