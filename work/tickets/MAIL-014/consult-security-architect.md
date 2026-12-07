

## Security-architect consult: MAIL-014 (release-log job)

### Findings

**How the reference works** (org-admin-api `origin/main`)
- `.github/workflows/release.yml:155-201`: the `release-log` job has `needs: release`, `if: success()`, `environment: release`, `continue-on-error: true`, `permissions: contents: read, pull-requests: read`, and checks out with `fetch-depth: 0` and `persist-credentials: false`. If the secret is empty it logs `::notice::` and exits 0 (:181-184). Otherwise, under `umask 077`, it uses mktemp header and body files with a `trap rm` (:185-186). It runs `release_log.py` and logs `::warning::` if that fails (:189-193), writes `Authorization: Bearer` into the header file with `printf` (:194), then runs `curl -sS -o /dev/null -w '%{http_code}' --retry 3 --max-time 15 -X PUT -H @"$hdr" --data @"$body"` (:195-197). It prints only the status: 200 or 201 means recorded, anything else is a `::warning::` (:198-201).
- `.github/scripts/release_log.py`:
  - Uses only the stdlib and builds its argv for git and gh without a shell (:111-113).
  - Validates the tag, SHA and digest (:22-24, :125-129, :143-145).
  - Drops `deployment_pr` unless it fully matches the regex (:104-105).
  - Takes PR numbers only from first-parent subjects `Merge pull request #N` or `... (#N)` (:29, :49-58), then reads each PR with `gh api`.
  - Cleans titles: NFC, strips Cc/Cf/Zl/Zp/Co/Cs/Cn, max 200 chars (:61-66). The ticket regex allows a letter suffix (ADM-064, :30, which matches `MAIL-001b`). `chore: board|batch` PRs are skipped (ADM-065, :31, :69-71).
  - Writes the body with `json.dump` (:173-174), so a PR title can never reach a shell or JSON syntax. Its stdout and stderr carry only counts, tags and integer PR numbers.
- `docs/release-log.md`:
  - :6-8: a failed write is a warning and never a failed job.
  - :20-29: the key goes in an Environment limited to release branches and never in an argument list or a log.
  - :75-79: PII rule, only public facts.
  - :97-103: the PUT is idempotent, so retry is safe. There is a rate limit of 30 per minute per IP.
- ADR-0021 §7 (:138-150) agrees with this.

**What the job must hook into in mail-service** (`/home/user/wt-MAIL-014/.github/workflows/release.yml`)
- **There is no `release` job.** The jobs are `prepare` (outputs `tag`, :41-42), `check`, `tag`, `image` (outputs `digest`, :127-128) and `deploy-pr` (:178-218). The ticket's `needs: release` (Scope) cannot be copied as written.
- **`deploy-pr` has no output for the PR URL.** At :216-218 the `gh pr create` result is thrown away. To meet the "deployment PR URL" acceptance criterion, `deploy-pr` must add `id:` and `outputs: url` and capture stdout, like the reference at :143-147. This touches an existing High job in the same file; that is in scope but should be named in the plan.
- Top-level `permissions: {}` (:23): the new job must declare its own permissions.
- Actions are pinned by SHA, e.g. checkout `3d3c42e5…` v7.0.1 (:44). The reference uses `@v4`.
- There is no database, so no `--migrations-path` (`has_migrations` is left out).
- Environment `release` is limited to `release/*` branches (ming-todo M-6, M-12). The real control is the M-6 ruleset on `release/*` (:14-15): a pushed release commit runs its own copy of the workflow, including `release_log.py`.
- Merge style: 33 of 115 first-parent subjects on main carry `(#N)` or `Merge pull request #N`. The `chore: … (#29, D19)` subjects do not match `\(#N\)$`, so they are correctly ignored.
- Repo conventions:
  - `python3 -I` (`.github/workflows/risk-tier.yml:32`).
  - `.github/scripts` is excluded from ruff (`pyproject.toml:28`); mypy covers only `app` (`Makefile:18`).
  - `.github/workflows/**` is High (`.github/risk-tiers.yml:14`).
  - The reference has `tests/test_release_log_script.py` and mail-service has no copy.

### Recommendations
1. **`needs: [prepare, image, deploy-pr]`**, with the default `if: success()`.
   - TAG: `needs.prepare.outputs.tag`.
   - DIGEST: `needs.image.outputs.digest`.
   - DEPLOYMENT_PR: `needs.deploy-pr.outputs.url`.
   - Covers acceptance criterion 1.
2. **Least privilege.**
   - `permissions: { contents: read, pull-requests: read }`, `environment: release`, `timeout-minutes: 5` to 10.
   - `GH_TOKEN: ${{ github.token }}` for reading PRs. Never use `DEPLOY_REPO_TOKEN` here.
3. **Split the work into two steps (diverge from the reference).**
   - In the reference, the credential sits in the env of the same step that runs `release_log.py` and its `git`/`gh` children (:173-174). That is repo code plus third-party binaries inheriting the secret.
   - Step A builds the body with `GH_TOKEN` only, using `python3 -I .github/scripts/release_log.py`, and writes it to `$RUNNER_TEMP`.
   - Step B has `MMLABS_RELEASE_CREDENTIAL` only, no `GH_TOKEN`, and runs no repo code: just the notice check, `printf` and `curl`.
   - A step-level `continue-on-error: true` on A, or a body-file check in B, keeps "body error → `::warning::`".
   - Covers acceptance criteria 2 and 3 and rule R1.
4. **Secret handling.**
   - Keep `umask 077`, mktemp and the trap, and `printf … > "$hdr"`. The `printf` builtin keeps the credential out of argv.
   - Keep `-H @"$hdr"`, `-o /dev/null`, `-w '%{http_code}'`, `-sS`. No `-v` or `--trace`, and no `set -x` (GitHub's default `bash -e` does not trace).
   - Do **not** use `::add-mask::`. Secrets are already masked, and echoing the value to mask it would itself leak it.
   - Add `--proto '=https'`. Keep no `-L`, so a redirect can never resend the bearer header.
   - Pass the credential only through `env:`, never as `${{ secrets.* }}` inline inside `run:`.
5. **Untrusted input (PR titles and bodies, gh output).**
   - Keep the stance that titles go only through `json.dump`; never interpolate them into shell, `GITHUB_OUTPUT` or `GITHUB_STEP_SUMMARY`. PR bodies are never read; keep it that way.
   - In `deploy-pr`, validate the captured URL against `^https://github\.com/mmlabs-online/deployment/pull/[1-9][0-9]*$` before `echo "url=$pr" >> "$GITHUB_OUTPUT"`. This blocks newline or `GITHUB_OUTPUT` injection from gh output, and on a mismatch it writes a warning with no output. The script re-validates anyway (:104).
   - In step B, re-check `TAG` against the same regex used at `release.yml:191` before building the URL.
   - Pass a single `--image "$IMAGE@$DIGEST"` (one image) instead of the reference's word-split `for image in $IMAGES` (:188).
6. **Pin by SHA.** Use the exact checkout pin already in the file (`3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`), with `fetch-depth: 0` and `persist-credentials: false`.
7. **How `continue-on-error: true` behaves.** At job level it keeps the workflow green when this job fails, but the job still shows as failed and nothing alerts. That is why every outcome must end in an explicit annotation: notice, warning, or "recorded (HTTP 201)". Keep the reference's `|| true` on curl and the `case` on the code. Do not add `-f`, because `-w` already captures the code.
8. **Copy `release_log.py` as-is from `origin/main`** (it includes ADM-064/065), and copy `tests/test_release_log_script.py` too (`tests/**` is Low). Without the test, nothing checks the script, because ruff excludes it and mypy does not cover it. Record the source commit SHA in the impl-log.
9. **Divergences to note in the plan:**
   - SHA-pinned actions.
   - The two-step split.
   - `needs` on three jobs.
   - The new `deploy-pr` output.
   - No migrations path.
   - App key `mail-service`.
   - `python3 -I`.
   - Optionally, add `MMLABS_RELEASE_CREDENTIAL` to the header comment's secrets list at :8-12, marked "optional, M-12". Do **not** add it to the `prepare` "secrets present" check (:72-85), or a missing key would fail releases.

### Risks
- **Medium:** a pushed `release/*` commit runs its own `release_log.py` with an Environment secret. The control is the M-6 ruleset (still open). Blast radius: a `releases` key that works on one route for one app (forged release metadata, no PII).
- **Low:** forged or misleading PR titles appear on the admin-pan Releases screen. Mitigated by the cleanup, text-only rendering and the PII rule.
- **Low:** under `if: success()`, if `deploy-pr` fails after the image is pushed, nothing is recorded. A re-run of failed jobs fixes it, and the PUT is idempotent.
- **Low:** a release made outside PRs (direct-mode pushes) gives an empty or partial `changes`. That is acceptable, since the body is still valid.
- **Info:** `curl --retry 3` on PUT is safe (idempotent); the rate limit is 30 per minute.

### Open questions (proposed defaults)
1. Should we record the release when `deploy-pr` fails but the image was pushed? **Default: no.** Keep `needs: [prepare, image, deploy-pr]` with `success()`, matching the reference; fix by re-running failed jobs.
2. Is changing `deploy-pr` to emit `url` inside MAIL-014's scope? **Default: yes.** Same file, required by acceptance criterion 1; name it in the plan.
3. Split into two steps (credential isolated from repo code and gh), unlike the reference? **Default: yes.** Then open a `debt` issue to backport the split to org-admin-api, admin-pan and simap (R8: not done here).
4. Copy the reference test into `tests/`? **Default: yes.**
5. Add the credential to the `prepare` presence check? **Default: no.** It is optional by design, so a missing key logs `::notice::`.
