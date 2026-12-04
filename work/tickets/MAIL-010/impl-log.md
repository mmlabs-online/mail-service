## Attempt 1 — 2026-12-04

### Files touched
| File | Required because |
|---|---|
| `.github/workflows/ci.yml` | SHA-pin both actions, `persist-credentials: false` on both checkouts, setup-uv `version: "0.5.31"`, `uv version guard` step, `assert non-root uid` step (AC1, AC3, AC4) |
| `Dockerfile` | `uv` stage and python base pinned by index digest, `COPY --from=uv`, `--uid 10001`, `USER 10001:10001` (AC2, AC4) |
| `.github/dependabot.yml` | New: github-actions, docker, uv; weekly, cooldown 7, grouped (AC5) |
| `pyproject.toml` | Ming's addition (ticket Notes, Q11): `requires-python = ">=3.12.5"` (CVE-2024-6923) |
| `uv.lock` | Re-lock after the floor change: only line 3 `requires-python` changed (see below) |
| `work/tickets/MAIL-010/impl-log.md` | This log |

### Tests added / changed
- `ci.yml` › `check` › `uv version guard` (logic verified locally with the same sed commands: prints `0.5.31|0.5.31`)
- `ci.yml` › `docker` › `assert non-root uid`
- No pytest change.

### Provenance of every SHA and digest (commands and output)
```
$ git ls-remote --tags https://github.com/actions/checkout 'refs/tags/v4.*'   (sorted -V, tail)
34e114876b0b11c390a56381ad16ebd13914f8d5	refs/tags/v4.3.1
11d5960a326750d5838078e36cf38b85af677262	refs/tags/v4.4.0
$ git ls-remote --tags https://github.com/actions/checkout 'refs/tags/v4.4.0*'
11d5960a326750d5838078e36cf38b85af677262	refs/tags/v4.4.0        (no ^{} line: lightweight tag = commit)
  -> actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4.4.0

$ git ls-remote --tags https://github.com/astral-sh/setup-uv 'refs/tags/v5.*'
f94ec6bed...	refs/tags/v5.3^{}
0c5e2b8115b80b4c7c5ddf6ffdd634974642d182	refs/tags/v5.4.1
d4b2f3b6ecc6e67c4457f6d3e41ec42d3d0fcb86	refs/tags/v5.4.2
$ git ls-remote --tags https://github.com/astral-sh/setup-uv 'refs/tags/v5.4.2*'
d4b2f3b6ecc6e67c4457f6d3e41ec42d3d0fcb86	refs/tags/v5.4.2        (lightweight)
  -> astral-sh/setup-uv@d4b2f3b6ecc6e67c4457f6d3e41ec42d3d0fcb86 # v5.4.2
$ git clone --depth 1 --branch v5.4.2 https://github.com/astral-sh/setup-uv ; git rev-parse HEAD
d4b2f3b6ecc6e67c4457f6d3e41ec42d3d0fcb86
$ grep -nE '^  (version|enable-cache|checksum):' action.yml
6:  version:   18:  checksum:   26:  enable-cache:        (inputs exist; nothing executed from the clone)

$ git ls-remote --tags https://github.com/astral-sh/uv 'refs/tags/0.5.*' (tail)
e38ac4900d50c85ccff72be2a0b9e2b41554f2da	refs/tags/0.5.31       (highest 0.5.x)

# uv image, Method A (anonymous ghcr.io pull token, HEAD manifest, Accept: oci.image.index + docker manifest.list)
uv:0.5     HTTP/2 200  content-type: application/vnd.oci.image.index.v1+json  docker-content-digest: sha256:7bff3c3776ec467fc1437960f2c469d8beb30f536a6465a3350c647ccd260ec2
uv:0.5.31  HTTP/2 200  content-type: application/vnd.oci.image.index.v1+json  docker-content-digest: sha256:7bff3c3776ec467fc1437960f2c469d8beb30f536a6465a3350c647ccd260ec2   (identical)

# python image, Method A (anonymous auth.docker.io token for library/python, HEAD registry-1.docker.io manifest, same Accept; intermittent 429 retried)
$ git ls-remote --tags https://github.com/python/cpython 'refs/tags/v3.12.*'  -> highest v3.12.16
python:3.12-slim            sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
python:3.12-slim-trixie     sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
python:3.12-slim-bookworm   sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
python:3.12.16-slim         sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
python:3.12.16-slim-trixie  sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
python:3.12.15-slim-trixie  sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704   (older, not used)
```
Chosen: `python:3.12.16-slim-trixie@sha256:5b5fe805...` (byte-identical to today's `3.12-slim`, and >= 3.12.5) and `uv:0.5.31@sha256:7bff3c37...` (identical to `0.5`). No image content changes in this PR beyond the pin.

### Python floor and lock
- `pyproject.toml`: `>=3.12` -> `>=3.12.5`. Sandbox system python3.12 is 3.12.3, so `uv python install 3.12` (3.12.13) was needed for `uv lock`.
- `uv lock` (uv 0.11.32): `uv.lock` diff is one line, `requires-python = ">=3.12"` -> `">=3.12.5"`; nothing else re-resolved.
- Tripwire check under uv 0.5.31 (`uvx uv@0.5.31 lock --check` and `uv run --frozen true`): "Resolved 38 packages", lock byte-identical afterwards, no re-resolve.

### Checks (actual output summary)
- make check (ruff, ruff format --check, mypy --strict, pytest): exit=0; "39 files already formatted", "Success: no issues found in 9 source files", "51 passed".
- AC1 grep (`uses:` not matching SHA + `# vX.Y.Z`): prints nothing.
- AC2: `FROM` lines 1-2 both carry `@sha256:<64 hex>`; `COPY --from=uv /uv /bin/uv`.
- YAML parse (python yaml) of dependabot.yml and ci.yml: ok; dependabot ecosystems `['github-actions', 'docker', 'uv']`.
- NOT RUN: `uvx check-jsonschema --builtin-schema vendor.dependabot` and `uvx actionlint-py` (the sandbox permission classifier denied running them; not worked around). `docker build .` NOT RUN: docker daemon unavailable (`docker info` fails). CI is the build check.

### Out-of-plan files
`uv.lock` and `pyproject.toml`: added by Ming's approval note (Q11), not in plan.md's file list.

### Follow-ups (noticed, not done)
- `.python-version` is `3.12` and untracked-by-plan; fine for CI (setup-uv/uv picks >=3.12.5), but devs on system Python 3.12.0-3.12.4 get an error until they update.
- Kit `risk-tier.yml` still unpinned (spaceM debt issue, orchestrator).

### Scope self-check
- Could the diff be smaller? No.
- Diff size: +25 / -9 lines excluding new dependabot.yml and this log.
