# Security review — MAIL-014 (appsec-engineer)

## Attempt 1

Scope: `git diff origin/main...HEAD` on `ticket/MAIL-014` (head `1075125`): `.github/workflows/release.yml`
(`deploy-pr` `url` output, new `release-log` job), `.github/scripts/release_log.py`, the two new test files.
Compared with org-admin-api `1ad5b126`. Inputs: ticket, `plan.md`, `consult-security-architect.md`, `impl-log.md`,
`work/ming-todo.md` M-6 and M-12.

**Verdict: PASS — no 🔴 blockers.** Three 🟡 should-fix: the cheap one (🟡 1, `curl -q`) should land in this
ticket because Ming approved Q83 on the premise that it holds.

### What was checked and holds
- **Script:** `.github/scripts/release_log.py` is byte-identical to org-admin-api
  `1ad5b126:.github/scripts/release_log.py`. It uses the stdlib only. `subprocess.run` gets a fixed argv with
  `capture_output` and no shell (:111-113). The `gh` stderr is swallowed. Titles are written only through `json.dump`
  (:173-174), which gives one line with `ensure_ascii`. stdout and stderr carry only the tag, counts and integer PR
  numbers. The tag, SHA, digest and deployment PR are regex-validated (:22-25, :104, :125-129, :143). It runs with
  `python3 -I`, so a planted module next to the script is not imported.
- **Credential path in step B** (`release.yml:276-299`):
  - The credential arrives only through `env:`. No `run:` in the diff contains `${{ }}`; every expression is in an
    `env:` block (checked with grep).
  - `printf` is a bash builtin, so the credential never appears in argv. It goes into a `mktemp` file under
    `umask 077`, and curl reads it with `-H @file`.
  - A `trap` removes both the header file and the body file.
  - There is no `set -x`, `-v`, `--trace`, `-L` or `::add-mask::`, and nothing is written to the step summary.
  - curl output: `-o /dev/null` and `-w '%{http_code}'`. `-sS` errors show only the host.
  - The release-log job has no artifacts and no cache.
- **SSRF and redirects:** the base URL is fixed (`RELEASE_LOG_API`, :282). Step B checks `TAG` again with the strict
  regex (:289) before building the path. The curl call has `--proto '=https'` and no `-L`. `--retry 3` on an idempotent
  PUT is safe.
- **Injection:**
  - `TAG` comes from `prepare`, which validates it with a regex.
  - The `deploy-pr` URL regex (:224) was probed with a smuggled newline (`…/pull/12\nfoo=bar`), a leading line, a
    trailing `\r`, `#x`, `pull/0` and a non-dot host. All were rejected.
  - Because of `$(…)`, the trailing newline from `gh` is stripped, so a valid URL still matches.
  - A failing `gh pr create` still fails `deploy-pr`, because `-e` applies to the assignment.
  - Nothing untrusted reaches `GITHUB_OUTPUT`, `GITHUB_ENV` or `GITHUB_STEP_SUMMARY`.
- **Permissions:**
  - The workflow sets `permissions: {}` at the top level.
  - The job sets `contents: read` and `pull-requests: read`, which is the minimum for `gh api …/pulls/N`.
  - `GH_TOKEN` is `github.token` and is never `DEPLOY_REPO_TOKEN`.
  - Checkout uses the same SHA pin as `prepare` with `persist-credentials: false`.
  - The credential is not in `prepare`'s presence check, so a missing key only produces a notice.
- **`continue-on-error: true`** is set at job level, as the contract asks. Every outcome still ends in an explicit
  annotation: notice, warning, or `recorded (HTTP …)`. A failure is visible in the job log but raises no alert (see
  the follow-up).
- **Tests:** `pytest tests/test_release_workflow.py tests/test_release_log_script.py` gives 23 passed. The step tests
  run with a minimal environment and a fake credential.

### Findings

- 🟡 **1. release.yml:255-299 (+ the comment at :236-238): running the two steps in the same job does not isolate the
  credential from step A.**
  - **The problem:** Step A runs repo code (`release_log.py`, `git`, `gh`) on the same runner VM as step B. Anything
    it leaves behind is inherited by step B, which then runs external binaries (`mktemp`, `curl`, `rm`):
    - `~/.curlrc` (curl reads it unless `-q` is its first argument),
    - `$GITHUB_PATH` (to put a fake `curl` first on `PATH`),
    - `$GITHUB_ENV` with `BASH_ENV` (the runner's `bash --noprofile --norc` still sources it).
  - **Probe on a scratch copy with a fake credential:**
    - A `~/.curlrc` holding `connect-to = "::127.0.0.1:18444"` and `insecure` made step B send
      `Authorization: Bearer mmak_test_NOTREAL_fake123` to a local TLS listener (`Host: api.mmlabs.online`). The job
      then printed `Release log: mail-service v1.2.3 recorded (HTTP 201).`
    - With `curl -q …`, the config was ignored.
    - `BASH_ENV=<file>` ran that file before the step's script, with the credential in the environment.
  - **Why only 🟡:** whoever controls step A's code today (a pushed `release/*` commit) also controls the workflow, so
    the M-6 ruleset is still the real control. The split is no worse than the reference.
  - **What is wrong now:**
    - The comment ("the second holds the credential and runs no repo code") overstates what the split does.
    - Q83's premise ("the credential never reaches repo code") is overstated in the same way.
    - The planned backport `debt` issue would spread the same false assurance to org-admin-api, admin-pan and simap.
  - **Fix (minimum, in this ticket):**
    - In step B, call `/usr/bin/curl -q -sS --proto '=https' …`. `-q` must be the first argument.
    - Use `/usr/bin/mktemp`.
    - Reword the comment at :236-238 to: "the second step holds the credential and runs no repo code; same runner, so
      this is defence in depth, not isolation".
    - Add a test assertion that the curl argv starts with `-q`.
  - **Fix (real isolation, optional):** move the send into its own job, e.g. `release-log-send`, with
    `needs: release-log`, `environment: release`, `permissions: {}`, no checkout, and the same `continue-on-error`.
    Pass the body as a job output; it is one line from `json.dump`, well under 1 MB. That job gets a fresh VM, so
    step A can leave nothing behind for it. Then only the send job needs Environment `release`, and the build job
    can drop it.
  - Either way, update the backport `debt` issue to match.

- 🟡 **2. work/ming-todo.md:24 (M-12) + release.yml:235: the credential can reach `release/*` pushes before the M-6
  ruleset exists, and the comment allows a repository secret.**
  - **M-12 has no precondition.** M-6 says its rulesets are "Required before adding the secrets", but M-12 adds a new
    secret to the same Environment `release` without that condition. M-6 is still open. Until its `refs/heads/release/*`
    ruleset exists, anyone with write access, including an agent, can push `release/9.9.9` at a commit whose workflow
    prints or exfiltrates `MMLABS_RELEASE_CREDENTIAL`.
  - **Blast radius:** forged or overwritten release records for app `mail-service`. The PUT is idempotent and has no
    PII, but it does write to the admin-pan Releases screen.
  - **The repository-secret option is worse.** The new comment says "or as a repository secret". A repository secret
    is readable by any workflow on any same-repo branch or PR. `ci.yml` runs on `pull_request`, so a PR that edits
    `ci.yml` could read it, with no ruleset involved.
  - **Fix:**
    - Reword M-12 to: "**only after M-6 (a) (the `release/*` ruleset) is in place**; Environment `release` only, never
      a repository secret".
    - In `release.yml:235`, drop "or as a repository secret" for this credential.
    - The same wording for the M-6 secrets at :9 and :86 predates this ticket; that is a follow-up.

- 🟡 **3. release.yml:269-270: step A's deployment PR value has no fallback.** This finding is about failure
  visibility, not a leak. If `deploy-pr` hit the warning branch, `DEPLOYMENT_PR` is empty and the script drops it.
  That is correct, but the only signal is the earlier `deploy-pr` warning. **Fix (optional, cheap):** in step A, when
  `DEPLOYMENT_PR` is empty, emit `::warning::no deployment PR URL; recorded without deployment_pr`. This way the
  release-log job, which carries `continue-on-error`, shows on its own that the record is incomplete.

- 💭 **4. release.yml:295: use `--data-binary @"$BODY"` instead of `--data @"$BODY"`.** `-d @file` strips CR and LF.
  This is harmless today, because `json.dump` writes one line and escapes newlines inside strings, but it is brittle if
  the script ever writes with `indent`.
- 💭 **5. release.yml:293: a credential value containing CR/LF would add extra headers.** The value is Ming-controlled
  (an `mmak_…` key), so this is not attacker-reachable. If you want a guard, add
  `case "$MMLABS_RELEASE_CREDENTIAL" in *[![:graph:]]*) warn; exit 0;; esac` before the `printf`.
- 💭 **6. Silent decay.** With `continue-on-error` and warning-only outcomes, an expired or revoked key makes every
  release unrecorded, with nothing beyond a yellow annotation. Detection belongs on the org-admin-api side, e.g. an
  admin-pan "last release seen" per app.

### Follow-ups (out of scope)
- If 🟡 1 is fixed with the separate job, write the backport `debt` issue for org-admin-api, admin-pan and simap
  against that design. If only `-q` is added, describe it as hardening in the issue, not isolation.
- `release.yml:9` and `:86` offer "or as repository secrets" for `DOCKERHUB_*` and `DEPLOY_REPO_TOKEN`; reword them
  to Environment-only (MAIL-001b scope; same reasoning as 🟡 2).
- First real release after M-6 and M-12: confirm the log shows `recorded (HTTP 201)` and that no header file is left
  in `/tmp`, which the trap handles.

Probes ran on a scratch worktree with fake credentials, which was removed afterwards. No tags were created or pushed.

## Attempt 2

Scope: rework 1, commit `e2ab62f` (`.github/workflows/release.yml`, `tests/test_release_workflow.py`, `impl-log.md`
"Rework 1"); `work/ming-todo.md` M-12 on `origin/main` (`97f76b5`). The probes ran on a scratch copy in the
scratchpad, with a fake credential, a hostile `gh` stub and the real `/usr/bin/curl`. The copy was removed
afterwards. No tags were created or pushed.

**Verdict: PASS — no 🔴, no 🟡.** Attempt 1's 🟡 1 is fixed by real isolation, not just hardening. 🟡 2, 🟡 3,
💭 4 and 💭 5 are fixed. Three new 💭 notes follow; none blocks the merge.

### Re-probe: can the build job influence the send job?
- **Separate runner:** both jobs are `runs-on: ubuntu-latest` (:245, :292). On a GitHub-hosted runner each job gets
  a fresh VM, so `~/.curlrc`, `GITHUB_PATH`, `GITHUB_ENV`/`BASH_ENV`, `/tmp` and background processes from
  `release-log` cannot reach `release-log-send`. Neither job uses `actions/cache`, `upload-artifact` or
  `download-artifact`, and the send job uses no `uses:` actions, so there is no shared tool cache either.
  `/usr/bin/curl -q` and `/usr/bin/mktemp` (:324, :327) remain as defence in depth. For the self-hosted caveat, see
  💭 7.
- **Only data crosses:** the send job reads `needs.release-log.outputs.body` only through `env: BODY_JSON` (:302).
  - No `run:` block in the file contains `${{ }}`; checked by parsing the YAML. `needs` outputs therefore never become
    script text.
  - The value is written with the `printf '%s'` builtin into a 0600 temp file and sent with `--data-binary`. It is
    never echoed, `eval`ed or expanded as a pattern.
  - The `ok` output is unused (💭 9).
- **`GITHUB_OUTPUT` injection (probed):** a `gh` stub returned PR titles containing `\n`, `\r\n`, `body<<EOF`,
  `ok=false`, U+2028, U+0085, NUL, `::add-mask::` and `${{ secrets.X }}`, plus a label `risk:low\nfoo=bar`.
  - `GITHUB_OUTPUT` received exactly two lines, `ok=true` and `body={…}`.
  - A runner-style parser found only the keys `ok` and `body`. In both lines the `=` comes before any `<<`, so neither
    was read as a heredoc.
  - The body contained no raw CR, LF, U+2028, U+0085 or NUL. The script strips control characters in titles, and
    `json.dumps` escapes the rest with `ensure_ascii`.
  - Whoever could change what the build job writes to `GITHUB_OUTPUT` (repo code on a `release/*` commit) already
    controls the workflow file. The M-6 (a) ruleset therefore remains the control, as the comment at :241-242 says.
- **Oversized output (probed):** a 200 KB body produced the warning "not valid JSON or is too large", no output and
  exit 0 (:280-285). The 100000-character cap is below Linux `MAX_ARG_STRLEN` (131072), so `BODY_JSON` cannot break
  `execve`. It is also far below the 1 MB job-output limit.
- **Body file:** it is created under `umask 077`, deleted on every path, and gone before the job ends (probe:
  `ls` showed no file).

### Does the send job leak the credential?
- **Guards:** the "empty", "no body", "bad tag" and CR/LF/space checks (:306-321) print only fixed text and `$TAG`.
  - Probe: a credential `…\r\nX-Evil: 1` and a credential containing a space each gave one warning line, with no
    credential text and no curl call.
- **curl errors and retries (real curl, fake key `mmak_FAKE_SENTINEL_x`):**
  - Tested against connection refused, DNS failure (4 attempts) and a silent listener (4 timeouts with `--retry 3`).
  - stderr held only `curl: (7|6|28) …host/port…` and stdout only the `HTTP 000` warning. `grep SENTINEL` over both
    found 0 matches.
  - `-sS` prints no retry banner, and no request header is ever printed.
  - The worst case is 4 × 15 s plus backoff, under the 5-minute timeout.
- **argv and log display:** the credential reaches curl only as `-H @file`, and the header file is written by the
  `printf` builtin. GitHub masks the Environment secret in the step's env display.
- **Permissions:** `permissions: {}` (:296) gives the send job no `GITHUB_TOKEN` scopes. It has no checkout and no
  `GH_TOKEN`.

### Visibility of the body output
- **Where it is visible:** job outputs have no REST endpoint, but the step header in the send-job log shows
  `BODY_JSON` in full. Anyone with read access to the repository can see it there.
- **Content:** the git SHA, the image name and digest, the deployment PR URL, and per PR the URL, title and risk.
  There are no authors, logins, emails or user IDs (`release_log.py` has no such fields; checked with grep). The same
  facts are already in git history and on the admin-pan Releases screen. **No PII.**

### Attempt 1 findings: status
- 🟡 1 → **fixed** (:233-242, :289-335). The separate job has a fresh runner, no checkout, `permissions: {}` and
  Environment `release`. The build job dropped `environment: release`, so it no longer sees any `release` secret. The
  comment states the isolation correctly and keeps the M-6 caveat. Tests pin the wiring and `-q`, and run a planted
  `~/.curlrc` plus `PATH` with a control run.
- 🟡 2 → **fixed.**
  - "or as repository secret(s)" was removed at :9, :86 and :235 (the latter two by the old line numbers).
  - M-12 on `origin/main` (`work/ming-todo.md:24`) now reads "**only after M-6 (a)**" and "Environment `release`
    **only, never as a repository secret**", with the reason given.
  - The branch does not touch `work/ming-todo.md` (`git diff origin/main...HEAD` is empty), so main's M-12 stands
    after the merge.
- 🟡 3 → **fixed** (:267-269): the deployment-PR warning is emitted in the build job.
- 💭 4 → **fixed** (`--data-binary`, :328). 💭 5 → **fixed** (:318-321). 💭 6 is unchanged (org-admin-api side).
- **Tests:** `pytest tests/test_release_workflow.py tests/test_release_log_script.py` gave 32 passed.

### New notes
- 💭 **7. release.yml:245, :292: the isolation holds only on ephemeral runners.**
  - **The risk:** on a persistent self-hosted runner (line 38 mentions a home server), the build job could leave
    state behind for the send job. Examples: a `~/.bashrc`/profile or `/tmp` plant, a background process, or, with
    sudo, a replaced `/usr/bin/curl`.
  - **Fix (cheap):** in `test_release_log_send_job_wiring`, assert `runs-on == "ubuntu-latest"` for both jobs.
    Changing the runner should then be a deliberate act.
- 💭 **8. Output dropped if a known secret value appears in the body.**
  - **The risk:** the runner skips a job output that contains any secret value it holds ("Skip output 'body' since it
    may contain secret"). The body contains the image name `mingming21400/mail-service`. If `DOCKERHUB_USERNAME` (or
    any other value in the body) were ever stored as a repository or organization secret, every release would end in
    "no body from the build job". This fails safe (nothing leaks; the release log is just not recorded), and M-6
    keeps the secret Environment-only today.
  - **Fix (follow-up, MAIL-001b scope):** make the Docker Hub username a `vars.` variable; it is not a secret, since
    it is already public in `IMAGE`.
- 💭 **9. Wording and dead output.**
  - `release.yml:14` still says "the release-log job only logs a notice"; the notice now comes from
    `release-log-send`. `work/ming-todo.md:24` on main says the same.
  - The `ok` output (:252, :287) is never read.
  - Fix these when the file is next touched.

### Follow-ups
- The backport `debt` issue (org-admin-api, admin-pan, simap) should describe the two-job design: a separate job, no
  checkout, `permissions: {}`, `-q`. It should also carry 💭 7 and 💭 8.
