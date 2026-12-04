## Attempt 1 — 2026-12-04

### Files touched
| File | Required because |
|---|---|
| `pyproject.toml`, `uv.lock`, `.python-version` | uv project, ruff/mypy strict/pytest settings (plan). Deviation: ruff `extend-exclude` also has `docs` and `.github/scripts` (see Out-of-plan) |
| `Makefile` | `install dev lint format typecheck test check` |
| `app/__init__.py`, `app/core/__init__.py`, `app/modules/__init__.py`, `app/modules/health/__init__.py` | packages |
| `app/main.py` | `create_app(settings)`, middleware order, module-level `app` (fails at import in bad production config) |
| `app/core/config.py` | env-only settings, production gate, staging allowlist gate, `transport_configured`, `hide_input_in_errors` |
| `app/core/errors.py` | envelope, handlers, `UnhandledErrorMiddleware`, no-leak `_log_unhandled` (ported, DB parts dropped) |
| `app/core/request_id.py` | `X-Request-ID` on every response |
| `app/modules/health/router.py` | `/health/live`, `/health/ready` |
| `tests/__init__.py`, `tests/conftest.py`, `tests/test_config.py`, `tests/test_errors.py`, `tests/test_health.py`, `tests/test_request_id.py`, `tests/test_startup.py`, `tests/test_env_example.py` | tests listed in the plan |
| `.env.example` | names only (spec §8 + APP_*/API_DOCS_ENABLED) |
| `.gitignore`, `.dockerignore` | keep env files, venv, tickets out of git/image |
| `Dockerfile` | image, no alembic/migrations |
| `.github/workflows/ci.yml` | `check` and `docker` jobs, `permissions: contents: read` |
| `.claude/loop.config.md`, `CLAUDE.md` | Prepare/Checks and `## Commands` filled, TODO(P1) removed |

### Tests added / changed
- tests/test_config.py: defaults, production keys (parametrized x7), all-missing, names-not-values, non-gmail transport, complete ok, staging allowlist (+ hides entries), mailpit staging, allowlist JSON, invalid value hides input, SecretStr repr, docs defaults/override, transport_configured (parametrized)
- tests/test_errors.py: 404 (also /v1), 405, validation hides input, AppError + header, 500 no leak + request id, log without message, cancelled/started/non-http middleware cases, docs 404 in production
- tests/test_health.py: live, ready ok, ready 503, 503 body has no key names
- tests/test_request_id.py: generated/unique, inbound ignored
- tests/test_startup.py: production import fails naming key without sentinel; default import ok
- tests/test_env_example.py: spec keys without values; every Settings field listed

### Checks (actual output summary)
- typecheck: `uv run mypy app` -> Success: no issues found in 9 source files
- format:check: `ruff check .` -> All checks passed!; `ruff format --check .` -> 39 files already formatted
- test: `uv run pytest -q` -> 51 passed in 0.86s
- make check: exit=0
- build: `docker build .` NOT completed. dockerd started locally, but the build fails at `COPY --from=ghcr.io/astral-sh/uv:0.5`: "Forbidden (agent proxy: no rule or network setting allows this host)" (ghcr blobs host blocked). A variant installing uv with pip also failed (container does not trust the proxy CA). Not worked around. The Dockerfile is the ref one minus migrations lines.
- smoke (no container): `APP_VERSION=smoke uv run uvicorn app.main:app` -> `GET /health/live` 200 `{"status":"ok","version":"smoke"}` with `x-request-id`; `/nope` -> 404 envelope; `/health/ready` 200. The CI `docker` job will do the real build+curl.

### Out-of-plan files
- `pyproject.toml` ruff `extend-exclude` gained `docs` and `.github/scripts`: `make lint` scanned the kit-managed `.github/scripts/risk_tier.py` (S603/S607 errors) and ruff reformatted `docs/spec-v1.md` code blocks. I reverted both files (`git checkout`) and excluded them rather than edit kit/spec files. Needed for AC1.
- No other out-of-plan files.

### Follow-ups (noticed, not done)
- Docker build could not be verified here (ghcr.io blocked); reviewer/CI must confirm `docker build .` and the container `/health/live` check.
- Plan follow-ups still open: "M1–M10" -> "M1–M13" in CLAUDE.md line 8 and loop.config.md line 21; MAIL-001b release workflow.
- Production with a non-gmail transport reports only the `MAIL_TRANSPORT` error (not other missing keys at the same time).

### Scope self-check
- Could the diff be smaller? no
- Diff size: see `git show --stat` (new files only; uv.lock excluded from the ~350/300/120 estimate)

## CI evidence for AC4 (added by the orchestrator, 2026-12-04; no code change)
Draft PR https://github.com/mmlabs-online/mail-service/pull/2, head `2296253`:
- `CI / docker` success — https://github.com/mmlabs-online/mail-service/actions/runs/47341338873/job/145069677988
  - `docker build -t mail-service:ci .` → `naming to docker.io/library/mail-service:ci done`
  - `docker run … -e APP_VERSION=smoke mail-service:ci` + `curl /health/live | grep '"version":"smoke"'` → `live ok`
- `CI / check` success — https://github.com/mmlabs-online/mail-service/actions/runs/47341338873/job/145069677583
  - `All checks passed!` · `39 files already formatted` · `Success: no issues found in 9 source files` · `51 passed`
- `risk-tier / tier` success.
