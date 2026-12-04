Verdict: PASS
## Attempt 1 — 2026-12-04
Verdict: REWORK

Summary: the code, tests and scope are sound, and nothing in the diff needs to change. The verdict is REWORK
for one reason only: the `build` check (`docker build .`) has not run anywhere yet, so AC4 has no evidence.
The fix is to get build evidence, not to change code (see Issue 1).

### Checks (run by reviewer)
- all: `make check` — exit 0. `ruff check .` All checks passed; `ruff format --check .` 39 files already formatted;
  `mypy app` Success: no issues found in 9 source files; `pytest -q` 51 passed in 0.82s. Matches impl-log.md.
- build: `docker build .` — NOT RUN. No Docker daemon in the reviewer sandbox (`/var/run/docker.sock` missing).
  The implementer's attempt failed at `COPY --from=ghcr.io/astral-sh/uv:0.5` because the agent proxy blocks ghcr.io
  (impl-log.md "Checks"). The build is unverified, not failed.
- Extra (reviewer): the image CMD flags run locally on the project venv
  (`uvicorn app.main:app --no-proxy-headers --ws none`, clean env, `APP_VERSION=smoke`):
  `/health/live` 200 `{"status":"ok","version":"smoke"}` with `x-request-id`; `/nope` 404
  `{"error":{"code":"not_found","message":"Not Found","details":null}}`; `/health/ready` 200. This shows the app
  serves under the image's command. It does not show that the image builds.

### Acceptance criteria
- [x] AC1 `make check` passes locally — evidence: reviewer run above (exit 0). The "in CI on a clean clone" part is
  covered by the `CI / check` job (`.github/workflows/ci.yml:12-20`: `uv sync --frozen` + `make check`). It must be
  green on the PR; the PR does not exist yet.
- [x] AC2 error envelope, no stack trace or input — evidence: `tests/test_errors.py` `test_unknown_route_envelope`,
  `test_method_not_allowed_envelope`, `test_validation_error_hides_input`, `test_unhandled_exception_envelope_no_leak`,
  `test_unhandled_exception_log_no_message` (pass); `app/core/errors.py:121-134` drops `input`/`ctx`,
  `:153-168` never echoes `exc.detail`, `:196-206` logs no `str(exc)`; manual 404 curl above.
- [x] AC3 production refuses to start, names the key and not the value — evidence: `tests/test_config.py`
  `test_production_requires_keys` (x7), `test_production_error_names_not_values`,
  `test_production_refuses_non_gmail_transport`; `tests/test_startup.py::test_import_fails_in_production_without_keys`
  (pass). Reviewer re-ran it by hand: `APP_ENV=production MAIL_TRANSPORT=gmail SMTP_PASSWORD=<sentinel>
  ORG_ADMIN_CREDENTIAL=<sentinel> python -c "import app.main"` exits 1, and stderr names
  `SMTP_USERNAME, MAIL_FROM, ORG_ADMIN_API_URL, ALERT_ZALO_BOT_TOKEN, ALERT_ZALO_CHAT_ID`. The sentinel is not in
  stderr. With `MAIL_TRANSPORT=<sentinel>`, the sentinel is not in stderr either.
- [ ] AC4 `docker build .` succeeds and the container answers `/health/live`: NOT MET (no evidence). See Issue 1.
- [x] AC5 `.env.example` lists every spec §8 key without values — evidence:
  `tests/test_env_example.py::test_env_example_lists_spec_keys_without_values`, `::test_env_example_covers_every_setting`
  (pass); `.env.example` has 14 `NAME=` lines, no values.
- [x] Plan #6 ready = transport configured — `tests/test_health.py` `test_ready_console_ok`,
  `test_ready_gmail_missing_keys_503`, `test_ready_503_body_has_no_key_names` (pass); `app/modules/health/router.py:16-21`.
- [x] Plan #7 loop.config / CLAUDE.md commands — diff: `.claude/loop.config.md` Prepare/Checks filled, TODO(P1) removed;
  `CLAUDE.md` `## Commands` filled.
- [x] Plan #8 staging + gmail needs an allowlist — `test_staging_gmail_requires_allowlist`,
  `test_staging_mailpit_needs_no_allowlist` (pass); `app/core/config.py:70-80`.

Ming verification after merge: none (plan).

### Issues
#### Issue 1 — 🔴 blocker — missing check evidence (AC4, `build` check)
- **Where**: `Dockerfile:1-14`, `.github/workflows/ci.yml:22-38`. The check is `build: docker build .` in `.claude/loop.config.md`.
- **Expected**: the reviewer rules say "PASS only if all checks green, every acceptance criterion has evidence".
  AC4 needs a successful `docker build .`, and the built container must answer `/health/live` (plan verification row 4).
- **Actual**: the build has never run. The implementer's sandbox blocks ghcr.io; the reviewer's sandbox has no Docker
  daemon. The local uvicorn smoke shows the app serves under the image's CMD. It does not show that the image builds:
  the `COPY --from=ghcr.io/astral-sh/uv:0.5` step, `uv sync --frozen --no-dev --no-install-project` in the image, or
  the `appuser` runtime. Static read: the Dockerfile matches the plan (ref Dockerfile minus migrations, no `APP_ENV`,
  CMD unchanged). I found no defect in it.
- **Fix instruction**: **no code change.** The orchestrator, not the implementer, gets the build evidence with one of:
  (a) push `ticket/MAIL-001` and open the PR as a **draft**, then wait for the `CI / docker` job (build + run +
  `/health/live` poll with `"version":"smoke"`) and the `CI / check` job; or (b) Ming runs the plan row 4 commands on a
  machine with Docker. Record the job URL or the command output in impl-log.md (attempt 2, evidence only) and send the
  ticket back to REVIEW. If the job is green and nothing else changed, the next review can PASS on that evidence alone.
  If the build fails, fix the `Dockerfile` (or `.dockerignore`) as the log says. Do not change the Dockerfile only to
  get around the sandbox proxy, for example by installing uv with pip.

### Rules (CLAUDE.md)
No violations found.
- R1: names-only validator messages (`app/core/config.py:54-67`); `hide_input_in_errors=True` (`:14`); secrets are
  `SecretStr`; validation `details` drop `input`/`ctx`; the unhandled-error log has types and frames only.
- R5: default transport `console`; production refuses non-gmail; staging + gmail needs an allowlist. No transport code
  or test sends mail.
- R6: no `env_file`; `.env.example` names only; production refusal.
- R7: one envelope for 404/405/422/500/503.
- R8: no other repo touched.
- Scope: every changed file is in the plan's file list. `work/ming-todo.md` is the orchestrator's gate record. The ruff
  `extend-exclude` addition of `docs` and `.github/scripts` (`pyproject.toml:26`) is justified under Out-of-plan files
  (needed for AC1 without editing kit/spec files). No unplanned High path.

### Blockers from review agents
None (orchestrator to fill in from `security-review.md` if `appsec-engineer` reports a 🔴).

### Nits (do not block)
- `app/core/config.py:54-55`: production with a non-gmail transport raises before it collects the other missing keys.
  The plan's Approach §2 lists `MAIL_TRANSPORT` first in one collected list. An operator therefore sees one error per
  restart. AC3 is still met, and the impl-log already notes this.
- `app/core/errors.py:43-75`, `:85-91`: `ConflictError`, `UnauthorizedError`, `PermissionDeniedError`,
  `RateLimitedError` and `UnprocessableError` are unused in this slice. The `ErrorBody.code` description lists codes
  nothing produces yet. The plan said "update the `ErrorBody.code` description to the codes actually produced". These
  classes are harmless and will be used by MAIL-004/006.
- `uv` prints "`UV_NATIVE_TLS` is deprecated" on every command in this sandbox. This comes from the environment, not
  the repo.

### Follow-ups (out of scope)
- MAIL-001b: release workflow (`release.yml`), as split in the plan.
- "M1–M10" to "M1–M13" in `CLAUDE.md` line 8 and `.claude/loop.config.md` line 21 (plan follow-up, still open).
- P5 deployment entry must set `APP_ENV=production` and probe `/health/live` / `/health/ready`, not `/healthz`/`/readyz`.
- Consider pinning the `ghcr.io/astral-sh/uv` image by digest (the ref uses the floating `0.5` tag). Do it in the same
  ticket that changes org-admin-api's Dockerfile, so the two stay aligned.

## Attempt 2 — 2026-12-04
Verdict: PASS

Summary: the only attempt-1 blocker (no evidence for AC4 / the `build` check) is resolved by CI on draft PR #2.
No code changed since attempt 1, and the merge of origin/main brought only doc and board changes.

### What changed since attempt 1 (`git diff ca4f19b HEAD`)
- `e8b427f` merge of origin/main: `.claude/loop.config.md` and `CLAUDE.md` (one line each, "M1–M10" → "M1–M13"),
  `work/backlog.md` (MAIL-001 state, new MAIL-001b row), `work/tickets/MAIL-001b/ticket.md` (new). Clean merge
  (`git show --cc e8b427f` is empty: no manual resolution). After the merge, `git diff origin/main HEAD` on
  `work/backlog.md` and `work/tickets/MAIL-001b/` is empty, so the board is not edited on this branch.
  This also closes my attempt-1 follow-up "M1–M10 → M1–M13".
- `2296253`, `28569d0`: `work/tickets/MAIL-001/ticket.md` (PR link) and `impl-log.md` ("CI evidence for AC4") only.
- `git diff --stat ca4f19b HEAD -- . ':!work' ':!CLAUDE.md' ':!.claude/loop.config.md'` is empty: no code,
  Dockerfile, workflow, test or config change. Attempt-1 code findings stand unchanged.

### Checks
- all: `make check` (reviewer, at `28569d0`) — exit 0. `All checks passed!`; `39 files already formatted`;
  `Success: no issues found in 9 source files`; `51 passed in 0.74s`.
- build: `docker build .` — verified in CI, not in the reviewer sandbox (still no Docker daemon). Reviewer fetched
  the logs with `gh api .../actions/jobs/<id>/logs`:
  - `CI / docker` job 145069677988: conclusion `success`, head_sha `2296253` (checkout of `pull/2/merge`).
    Log: `FROM python:3.12-slim@sha256:5b5fe8…`, `COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /bin/uv` DONE,
    `RUN uv sync --frozen --no-dev --no-install-project` DONE, `naming to docker.io/library/mail-service:ci done`;
    then `docker run -d … -e APP_VERSION=smoke mail-service:ci` and the `/health/live` poll prints `live ok` (grep
    for `"version":"smoke"`; one `Connection reset by peer` retry during startup before it, which is expected).
  - `CI / check` job 145069677583: conclusion `success`, head_sha `2296253`. `uv sync --frozen` + `make check`:
    `All checks passed!`, `39 files already formatted`, `Success: no issues found in 9 source files`, `51 passed`.
  - The impl-log.md "CI evidence for AC4" summary matches the logs.
  - CI ran at `2296253`; the PR head is now `28569d0`, which differs only in `impl-log.md` and `ticket.md`, so the
    evidence applies to the current head.

### Acceptance criteria
- [x] AC1 `make check` passes locally and in CI on a clean clone — reviewer run above + `CI / check` job 145069677583.
- [x] AC2 error envelope — unchanged since attempt 1 (evidence there).
- [x] AC3 production refuses to start, names keys not values — unchanged since attempt 1 (evidence there).
- [x] AC4 `docker build .` succeeds and the container answers `/health/live` — `CI / docker` job 145069677988
  (build steps DONE, `live ok` with `"version":"smoke"`).
- [x] AC5 `.env.example` — unchanged since attempt 1 (evidence there).
- [x] Plan #6–#8 — unchanged since attempt 1 (evidence there).

Ming verification after merge: none (plan).

### Issues
None. Attempt-1 Issue 1 is resolved by the CI evidence above; no code change was needed or made.

### Rules (CLAUDE.md)
No violations. Scope unchanged from attempt 1; the merge added no file outside the plan except the main-branch
board/ticket docs, which come from origin/main verbatim.

### Blockers from review agents
None. `security-review.md` (appsec, attempt 1) has no 🔴 findings, and no code changed since.

### Nits (do not block)
- Attempt-1 nits still apply (`config.py:54-55` one-error-per-restart for non-gmail production; unused error classes
  in `errors.py`).
- The CI checkout is the `pull/2/merge` ref, i.e. the head merged into main. Here that is identical in code to the
  head because the branch already contains origin/main.

### Follow-ups (out of scope)
- MAIL-001b release workflow; P5 deployment probes `/health/live` / `/health/ready` with `APP_ENV=production`;
  pin `ghcr.io/astral-sh/uv` by digest together with org-admin-api (all carried from attempt 1).
- The "M1–M10 → M1–M13" follow-up from attempt 1 is done (via the origin/main merge).
