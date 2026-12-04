# Review — MAIL-010

## Attempt 1 — 2026-12-04
Verdict: PASS

### Checks (run by reviewer)
- `make check` (local, HEAD `40cc1f9`): exit=0. ruff "All checks passed!", "39 files already formatted", mypy "Success: no issues found in 9 source files", pytest "51 passed". Matches impl-log.
- `docker build .`: not runnable locally (no Docker daemon in the sandbox, same as impl-log). Evidence comes from the CI `docker` job on the same commit (below).
- CI on PR #6 (head `40cc1f90afd1e388c77e2a522ac732a32d6f0657` = local HEAD), check-runs for that commit: `check` completed/success, `docker` completed/success, `tier` completed/success, `.github/dependabot.yml` completed/success. All four were already complete at the first poll.
  - `check` job (145112011317) steps: checkout@11d5960, setup-uv@d4b2f3b, `uv version guard` success (log: `Dockerfile uv=0.5.31, setup-uv version=0.5.31`), `uv sync --frozen` success, `make check` success.
  - `docker` job (145112012026) steps: `build image` success, `assert non-root uid` success, `smoke test image` success.

### Acceptance criteria
- [x] AC1: no `uses:` in `ci.yml` references a tag or branch only. Evidence: the plan's grep (`uses:` lines not matching `@<40 hex> # vX.Y.Z`) prints nothing. `ci.yml:15,34` `actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4.4.0`; `ci.yml:18` `astral-sh/setup-uv@d4b2f3b6ecc6e67c4457f6d3e41ec42d3d0fcb86 # v5.4.2`. SHAs re-checked against upstream with `git ls-remote --tags` (`gh api repos/<owner>/<repo>/git/ref/tags/...` returns 403 for third-party repos in this session, which the plan anticipated):
  - `actions/checkout`: `11d5960a… refs/tags/v4.4.0` has no `^{}` line, so it is a lightweight tag and the SHA is the commit. v4.4.0 is the highest v4.
  - `astral-sh/setup-uv`: `d4b2f3b6… refs/tags/v5.4.2` is lightweight; `v5^{}` and `v5.4^{}` both peel to the same commit. v5.4.2 is the highest v5.
  - Both come from the upstream repos, not from forks. `persist-credentials: false` is set at `ci.yml:17,36`, `version: "0.5.31"` at `ci.yml:21`, and `permissions: contents: read` is kept (`ci.yml:8-9`).
- [x] AC2: both images carry an `@sha256:` digest. Evidence: `Dockerfile:1` `ghcr.io/astral-sh/uv:0.5.31@sha256:7bff3c37…ec2 AS uv`, `Dockerfile:2` `python:3.12.16-slim-trixie@sha256:5b5fe805…016`, `Dockerfile:4` `COPY --from=uv`, which names the stage rather than a registry ref. I re-checked the digests with anonymous registry HEAD requests (index media types):
  - `uv:0.5` and `uv:0.5.31` both return `sha256:7bff3c37…`.
  - `python:3.12.16-slim-trixie` returns `application/vnd.oci.image.index.v1+json` with `sha256:5b5fe805…`. This is the index digest, so multi-arch builds keep working.
  - `python:3.12-slim` got a 429 from Docker Hub on my run, so its equality to the new tag rests on the impl-log record.
- [x] AC3: CI `check` and `docker` stay green. Evidence: both are completed/success on the PR head commit, including the new `uv version guard` and `assert non-root uid` steps.
- [x] AC4: the container runs as UID 10001. Evidence: the CI `docker` › `assert non-root uid` step succeeded. It runs `test "$(docker run --rm --entrypoint id mail-service:ci -u)" = 10001` and the same check for `-g` (`ci.yml` docker job). `Dockerfile:12-13` has `useradd … --uid 10001 --user-group` and `USER 10001:10001`. I could not run a local `docker inspect` (no daemon); the CI assertion is stronger evidence in any case.
- [x] AC5: the Dependabot config is valid and covers actions, docker and Python deps. Evidence: GitHub's own `.github/dependabot.yml` check-run is completed/success, which validates the schema with `uv`, `cooldown`, `groups` and `ignore` all accepted. This replaces the one-off `check-jsonschema` that the implementer could not run. The file has three entries, `github-actions`, `docker` and `uv`, each with `directory: "/"` and weekly schedule (`.github/dependabot.yml:3,12,27`).
- [x] Ming's Q11 addition: `pyproject.toml:6` is `requires-python = ">=3.12.5"`, and the base image is 3.12.16 (≥ 3.12.5). The only `uv.lock` change is line 3 `requires-python`. Nothing re-resolved, and CI `uv sync --frozen` under uv 0.5.31 is green, so the Q13 tripwire did not fire.

### Ming verification after merge (from plan.md, not verified by reviewer)
- GitHub → Insights → Dependency graph → Dependabot: three ecosystems listed with "Last checked" and no config error.
- The first Dependabot run opens at most one grouped PR per ecosystem. Each one is High and needs your review.
- arm64 build (Mac / MAIL-001b release): the pinned index digests resolve.

### Scope
- All changed code and config files are in the plan's file list, except `pyproject.toml` and `uv.lock`. impl-log justifies those under "Out-of-plan files" (Ming's Q11 note in `ticket.md`), so they are justified, and Ming named these High paths himself.
- `work/tickets/MAIL-010/*` (ticket, plan, impl-log, consult) are loop bookkeeping.
- No unjustified or unnamed High-path change. `risk-tier.yml` (kit-owned) and `release.yml` are untouched, as the ticket's out-of-scope list requires.

### Overlap with other branches
- `ticket/MAIL-002` (adds `COPY templates ./templates` to `Dockerfile`, adds `jinja2` to `pyproject.toml`/`uv.lock`): `git merge-tree` with this branch reports a **clean merge**.
  - The merged Dockerfile keeps both the digest pins and `USER 10001:10001`, with `COPY templates` after `COPY app`.
  - On the merged tree, `uv lock --check` passes ("Resolved 40 packages", `requires-python = ">=3.12.5"`), so the lock stays consistent.
  - Whichever PR merges second still needs a rebase or re-run of CI. Low risk.
- `ticket/MAIL-003`: its branch currently touches none of `Dockerfile`, `pyproject.toml`, `uv.lock` or `.github/`, and `git merge-tree` reports a clean merge.
  - If MAIL-003 later adds a dependency, it will get a `pyproject.toml`/`uv.lock` merge like MAIL-002's. This is textual only, because line 3 of `uv.lock` is far from the package entries.
  - If MAIL-003 adds `docker-compose.yml` with a Mailpit image, that image is not digest-pinned by this ticket (out of scope; see Follow-ups).

### Issues
None.

### Rules (CLAUDE.md)
No violations found.
- R8: scope is respected (see Scope).
- R5: there is no real-mail path; the CI smoke test uses the console transport and has no secrets.
- R1, R4, R6 and R7 do not apply, because there are no `app/` changes.
- Stack "Python 3.12 … do not change without Ming's decision": the image stays on 3.12, and Dependabot ignores python minor/major updates.

### Blockers from review agents
Pending. `appsec-engineer` is triggered (Area `security`; `Dockerfile` and `.github/workflows/**` changed). The orchestrator copies its 🔴 findings here, if any.

### Nits (do not block)
- 💭 `ci.yml:25`: the guard's sed matches *any* `version: "…"` line in `ci.yml`. If a later step adds another `version:` input, `$ci` becomes multi-line and the guard fails. It fails safe, but the message would be confusing. Anchoring on the setup-uv step (or reading `version:` only after the `setup-uv@` line) would be more precise.
- 💭 uv 0.5.31 is the last 0.5.x release. The Dependabot docker `ignore` for uv semver-minor, together with the `version:` pin, means uv will never update through Dependabot. That is the intended behaviour (Q13), but the uv upgrade has to be its own ticket.
- 💭 `ticket.md` table shows `PR: —` and `Attempts: 0` although PR #6 exists. The orchestrator should update this bookkeeping.

### Follow-ups (out of scope)
- Kit `.github/workflows/risk-tier.yml:23` is still `actions/checkout@v4`. The orchestrator should confirm the spaceM `debt` issue exists and link it in the PR (plan step 7).
- `.python-version` is `3.12`. Local devs on Python 3.12.0–3.12.4 will hit the new `>=3.12.5` floor (impl-log follow-up).
- Ticket for the uv upgrade off 0.5.x (lockfile is revision 3, written by a newer uv).
- MAIL-003's `docker-compose.yml` (Mailpit) image: decide whether to pin it by digest when it lands. MAIL-001b `release.yml` already follows the same pinning rules.
