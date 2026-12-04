Status: READY

# Plan — MAIL-010: Pin CI actions by SHA and Docker base images by digest, Dependabot

## Scope summary
Ticket `MAIL-010/ticket.md` (Scope reference: "MAIL-001 `security-review.md` 🟡 #2 and #3 and its follow-ups; CLAUDE.md
risk tiers (workflows and Dockerfile are High)"). Scope, quoted:
- "`.github/workflows/ci.yml`: every `uses:` pinned to a full commit SHA with a `# vX.Y.Z` comment; `setup-uv` with an
  explicit uv version matching the Dockerfile; `actions/checkout` with `persist-credentials: false`"
- "`Dockerfile`: `python:3.12-slim` and `ghcr.io/astral-sh/uv` pinned by digest (`tag@sha256:…`); numeric UID
  (`--uid 10001`, `USER 10001`)"
- "`.github/dependabot.yml` for `github-actions`, `docker` and `pip`/uv (weekly)"

Source findings (`work/tickets/MAIL-001/security-review.md`):
- line 20–21 (🟡): "`actions/checkout@v4` and the third-party `astral-sh/setup-uv@v5` … pin each action as
  `uses: owner/action@<full-sha> # vX.Y.Z` and set `with: version: "0.5.x"` to match the Dockerfile. Let Dependabot
  (github-actions ecosystem) bump the SHAs."
- line 23–24 (🟡): "pin by digest, e.g. `FROM python:3.12-slim@sha256:<digest>` and
  `COPY --from=ghcr.io/astral-sh/uv:0.5.<patch>@sha256:<digest>`. Bump them with Dependabot (docker ecosystem)."
- line 26–27 (💭): "`RUN useradd --create-home --uid 10001 appuser` and `USER 10001`."

Out of scope (ticket): `release.yml` (MAIL-001b, planned in parallel), dependency vulnerability scanning in CI, and the
kit-owned `.github/workflows/risk-tier.yml` ("kit-owned; pin it in the spaceM kit instead").
`work/decisions.md`: no entries. Spec `docs/spec-v1.md`: no pinning/Dependabot text; CLAUDE.md Stack: "Python 3.12 …
(do not change without Ming's decision)".

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | No `uses:` in `.github/workflows/ci.yml` references a tag or branch only | `grep -nE 'uses:' .github/workflows/ci.yml \| grep -vE 'uses: [a-z0-9-]+/[a-z0-9-]+@[0-9a-f]{40} # v[0-9]+\.[0-9]+\.[0-9]+$'` prints nothing. Each SHA re-checked against upstream with the `git ls-remote` commands recorded in `impl-log.md` (peeled `^{}` commit for annotated tags; the SHA must come from `github.com/actions/checkout` / `github.com/astral-sh/setup-uv`, not a fork). Both checkouts show `persist-credentials: false`; setup-uv shows `version: "<X.Y.Z>"`. |
| 2 | Both `FROM`/`COPY --from` images carry an `@sha256:` digest | `grep -nE '^FROM ' Dockerfile` shows two lines, each matching `@sha256:[0-9a-f]{64}`; `COPY --from=` names the `uv` stage, not a registry ref. Digests re-checked with the recorded registry command (index digest, not a per-platform one). |
| 3 | CI `check` and `docker` jobs stay green | Both jobs green on the PR's last commit (`gh pr checks`); new `uv version guard` step and UID assertion step present and green. Locally: `make check` and `docker build .` pass. |
| 4 | The container runs as UID 10001 | CI `docker` job step asserts `docker run --rm --entrypoint id mail-service:ci -u` = `10001` (and `-g` = `10001`); locally `docker inspect -f '{{.Config.User}}' <image>` = `10001:10001`. |
| 5 | Dependabot config is valid and covers actions, docker and Python deps | `uvx check-jsonschema --builtin-schema vendor.dependabot .github/dependabot.yml` passes (one-off, output in impl-log); file has three `updates` entries: `github-actions`, `docker`, `uv`, each `directory: "/"`, `schedule.interval: weekly`. Live validation is under Ming verification. |

## Ming verification after merge
- GitHub → Insights → Dependency graph → Dependabot (or Security → Dependabot): three ecosystems listed with "Last
  checked" and no config error. A config error here means AC5 failed.
- The first Dependabot run opens at most one grouped PR per ecosystem; each is High (workflows/Dockerfile/lock) and
  needs your review — expected, not a bug.
- If you build the image on an arm64 Mac (or MAIL-001b's release builds arm64): the build still resolves the pinned
  index digests.

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `.github/workflows/ci.yml` | Lines 15 and 25: `actions/checkout@<sha> # v4.x.y` with `with: persist-credentials: false`. Line 16: `astral-sh/setup-uv@<sha> # v5.x.y`, add `version: "<UV>"` beside `enable-cache: true`. New step in `check` after setup-uv: `uv version guard` (shell: extract the tag from the Dockerfile's `ghcr.io/astral-sh/uv:<tag>@` line and the `version:` of setup-uv in this file; fail with `::error::` if they differ). New step in `docker` after `build image`: `assert non-root uid` (`id -u` and `id -g` = 10001). Keep `permissions: contents: read`, triggers and the smoke test unchanged. | Scope bullet 1, AC1, AC3, AC4; consult rec. 3, 5, 6 | **High** (`.github/workflows/**`) |
| `Dockerfile` | Line 1 → `FROM python:<3.12.N>-slim-<distro>@sha256:<index digest>`. Line 3 → add a stage on line 1: `FROM ghcr.io/astral-sh/uv:<UV>@sha256:<index digest> AS uv` (before the python `FROM`), and `COPY --from=uv /uv /bin/uv`. Lines 11–12 → `RUN useradd --create-home --no-log-init --uid 10001 --user-group appuser` and `USER 10001:10001`. Nothing else changes (ENV, WORKDIR, `uv sync --frozen`, CMD). `/app` stays root-owned. | Scope bullet 2, AC2, AC4; consult rec. 2, 5 | **High** (`Dockerfile`) |
| `.github/dependabot.yml` | Create. `version: 2`; three `updates` entries (`github-actions`, `docker`, `uv`), all `directory: "/"`, `schedule: interval: weekly`, `cooldown: default-days: 7`, one `groups` entry per ecosystem (`update-types: [minor, patch]`); docker `ignore` for `python` (`version-update:semver-major`, `version-update:semver-minor`) so the image stays on 3.12, and for the uv image (`version-update:semver-minor`, see Assumptions Q1). No `registries` (all public). | Scope bullet 3, AC5; consult rec. 4 | No (Medium) |
| `work/tickets/MAIL-010/impl-log.md` | Record the exact commands and outputs that produced every SHA and digest (reviewer re-runs them). | Consult rec. 1, 2 | No |

## Data model / migration
None.

## API contract
None.

## Tests to write
No pytest change (no `app/` code). Checks instead:
| Test (file › name) | Covers |
|---|---|
| `.github/workflows/ci.yml` › job `check` › step `uv version guard` | Scope bullet 1 "uv version matching the Dockerfile"; fails a Dependabot PR that bumps only one side |
| `.github/workflows/ci.yml` › job `docker` › step `assert non-root uid` | AC4 |
| `.github/workflows/ci.yml` › job `docker` › existing `smoke test image` | AC3: image still starts as UID 10001 and answers `/health/live` |
| one-off: `uvx check-jsonschema --builtin-schema vendor.dependabot .github/dependabot.yml` (impl-log) | AC5 |
| one-off: the AC1/AC2 grep commands above (impl-log) | AC1, AC2 |
| one-off (optional): `uvx --from actionlint-py actionlint .github/workflows/ci.yml` (impl-log) | workflow syntax before pushing |

## Approach
1. **Action SHAs** (no `gh api` needed; `git ls-remote` to github.com works in the sandbox, `gh api` on third-party
   repos does not):
   - `git ls-remote --tags https://github.com/actions/checkout 'refs/tags/v4.*'` → highest `v4.X.Y`; use the peeled
     `^{}` line if present, else the tag line (lightweight tag = commit).
   - same for `https://github.com/astral-sh/setup-uv 'refs/tags/v5.*'` → highest `v5.X.Y`.
   - Stay on the current majors (v4, v5); Dependabot proposes majors as separate reviewable PRs. Before pinning, check
     the setup-uv `v5.X.Y` README/`action.yml` at that SHA still has `version` and `enable-cache` inputs
     (`git clone --depth 1 --branch v5.X.Y https://github.com/astral-sh/setup-uv` into the scratchpad, read
     `action.yml`; do not run anything from it).
   - Paste commands + output in `impl-log.md`.
2. **Image digests** (multi-arch **index** digest, never a per-platform one):
   - Choose tags that are byte-identical to today's floating tags so this PR changes no image content: get the index
     digest of `python:3.12-slim`, then of `python:3.12-slim-trixie` / `-slim-bookworm` and of
     `python:3.12.<N>-slim-<distro>`; pick the full tag whose digest equals `3.12-slim`'s. Same for
     `ghcr.io/astral-sh/uv:0.5` vs `0.5.<N>` (highest 0.5 tag in `git ls-remote --tags https://github.com/astral-sh/uv`
     is `0.5.31`; confirm its digest equals `0.5`'s).
   - Method A (sandbox, no secrets): anonymous registry token + `HEAD` manifest with `Accept:
     application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json`, read
     `docker-content-digest`. Verified at planning: ghcr.io answers (200) — use it for uv. Docker Hub answered 429
     (anonymous rate limit on the shared IP); retry later once.
   - Method B (if Docker Hub still 429): a **temporary** job `digests` in `ci.yml` on the PR branch running
     `docker buildx imagetools inspect <image:tag>` for each candidate tag; read the log with `gh run view --log`;
     remove the job in the next commit before review (squash merge drops it). Record run URL + output in impl-log.
   - Method C (fallback): `work/ming-todo.md` is not in this plan's files, so if A and B both fail, the implementer
     stops and asks the orchestrator to put the two `docker buildx imagetools inspect` commands to Ming.
   - Never guess or copy a digest from a blog/README.
3. **Dockerfile** edit as in the table. Named stage `uv` (not a direct `COPY --from=<ref>`) because Dependabot's docker
   updater reliably rewrites `FROM` lines; keeps AC2's "both images carry a digest". Local `docker build .` if Docker
   is available in the sandbox; otherwise CI is the build check (AC3).
4. **ci.yml** edit as in the table. The guard is ~6 lines of POSIX shell using `grep`/`sed` only; it prints both
   versions. The UID step: `test "$(docker run --rm --entrypoint id mail-service:ci -u)" = 10001` and the same for
   `-g`.
5. **dependabot.yml**, then the one-off schema check. If the bundled schema rejects `uv` or `cooldown` (older schema),
   record that in impl-log and rely on Ming verification for the live check; do not drop the keys.
6. `make check`, push, confirm both CI jobs green (AC3). Rules: R8 (only the files above); CLAUDE.md §3 (no secret, no
   token in any command — registry tokens here are anonymous pull tokens, still never written to a file or log);
   guardrails (no `.env*`, no real mail — nothing here sends mail).
7. Orchestrator (not the implementer, no repo file): open the workspace `debt` issue "pin actions in kit
   `risk-tier.yml`" (consult Findings, ticket Technical notes), link it in the PR.

## Specialist input used
`consult-security-architect.md`:
- Rec. 1 (ls-remote, peeled SHA, exact release, record in impl-log): adopted.
- Rec. 2 (index digest, full patch tags, no guessing): adopted; distro suffix chosen to equal today's `3.12-slim`
  (consult said `bookworm`; `3.12-slim` may now resolve to `trixie` — switching Debian release is out of scope).
- Rec. 3 (same uv patch both places + CI guard): adopted. Optional `[tool.uv] required-version` in `pyproject.toml`:
  rejected (extra High file, not in ticket scope).
- Rec. 4 (version 2, three entries, `uv` not `pip`, weekly, groups, cooldown 7): adopted. Ticket says "`pip`/uv";
  `uv` reads `uv.lock`, `pip` would not.
- Rec. 5 (useradd flags, `USER 10001:10001`, root-owned `/app`, `id -u` assertion): adopted.
- Rec. 6 (`persist-credentials: false`, keep `contents: read`): adopted.
- Open questions 1–3: defaults taken (see Assumptions).

## Assumptions
- **Q1 (for Ming at plan approval; default applied): uv stays on 0.5.x (`0.5.31`).** Critique: `uv.lock` has
  `revision = 3` and `upload-time` fields, so it was written by a much newer uv (sandbox has 0.11.x). The image's uv 0.5
  already builds it with `--frozen` (MAIL-001 CI green), but CI's `uv run` under 0.5.31 might re-resolve the lock.
  Tripwire: if `check` fails or `uv run` rewrites the lock under 0.5.31, the implementer stops and records it
  (REWORK → Ming), and does not bump uv in this ticket. Alternative (b): pin the current uv in both places now.
- **Q2 (default applied):** stay on current action majors (checkout v4.x, setup-uv v5.x); majors come later as
  Dependabot PRs.
- **Q3 (default applied):** no setup-uv `checksum:` (consult Q2).
- Dependabot's `github-actions` entry also scans the kit-owned `risk-tier.yml` (unpinned `@v4`) and MAIL-001b's
  `release.yml`. A Dependabot PR may touch `risk-tier.yml`; close it with a link to the kit `debt` issue. Not
  excluded here (`exclude-paths` support is not certain; adding it could make the config invalid).
- MAIL-003 adds `docker-compose.yml` (Mailpit). Dependabot `docker` with `directory: "/"` may or may not pick it up;
  not this ticket's concern.
- Hotspots: `ci.yml` and `Dockerfile` are not in the scope of MAIL-001b/002/003 tickets (no plans exist yet to
  compare). MAIL-001b's `release.yml` builds this `Dockerfile`, so its image inherits the pins and UID — expected.
  `.github/dependabot.yml` is new; no conflict.
- Every future Dependabot PR is High (workflows/Dockerfile/`uv.lock`) and needs Ming's review; grouping + weekly +
  cooldown limit the volume (consult Risks).
- `.github/dependabot.yml` is not a High path in `loop.config.md`; this PR is High anyway because of `ci.yml` and
  `Dockerfile`.

## Blocking questions
None.

## Split proposal
None (estimated ~70 changed lines across 3 files).
