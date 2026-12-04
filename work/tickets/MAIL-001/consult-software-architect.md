# Consult: software-architect — MAIL-001 (2026-12-04, read-only)

### Findings
1. **Tier conflict.** Spec §10 marks P1 as "Medium", but M6 and `.github/risk-tiers.yml` make `app/**`, workflows, `Dockerfile` and `pyproject.toml`/`uv.lock` High. M6 wins, so the plan-approval gate is correct. Small doc drift: `CLAUDE.md` and `loop.config.md` still say "M1–M10"; the spec now has M1–M13.
2. **The repo has no `.gitignore`.** This ticket adds `.env.example`, `uv sync` will create `.venv/`, and developers will create `.env`. Without ignore rules, secrets and the venv can be committed.
3. **Health paths differ from org-admin-api.** org-admin-api serves `/healthz` and `/readyz`, and its `release.yml` smoke test greps `/healthz` for `"version":"smoke"`. Spec §6.2 uses `/health/live` and `/health/ready`, so a verbatim copy of `release.yml` fails its smoke step.
4. **Production key list (spec §8) needs splitting.** "Refuses to start without every key below" includes `MAIL_RECIPIENT_ALLOWLIST`, which only applies to staging. It also includes `ORG_ADMIN_*`, which nothing uses until P3/P3b.
5. **Parts of org-admin-api `errors.py` are tied to its database or its own domain:** `DBAPIError`, `_db_fields`, SQLSTATE handling, `etag`, `PreconditionFailedError`, and the self-assignment and app-key errors.
6. **`config.py` in org-admin-api sets `env_file=".env"` and `hide_input_in_errors=True`.** The second one is critical. Without it, a pydantic `ValidationError` prints the raw env input, which would include `SMTP_PASSWORD` (R1, R6).

### Recommendations
- **Layout** (mirrors org-admin-api, without DB parts):
  - `app/__init__.py`, `app/main.py`
  - `app/core/{__init__,config,errors,request_id}.py`
  - `app/modules/health/router.py`
  - `tests/{conftest,test_config,test_errors,test_health}.py`
  - Leave out CORS (server-to-server only), etag, pagination, rate_limit (P3b) and jwt.
- **`config.py`:**
  - Keep `extra="ignore"`, `env_ignore_empty=True` and `hide_input_in_errors=True`.
  - Drop `env_file`, so config comes from the environment only (R6). Tests build `Settings(_env_file=None, …)`.
  - Fields:
    - `app_env: Literal["local","test","staging","production"]`, `app_version`, `api_docs_enabled` and the `docs_enabled` property.
    - `mail_transport: Literal["console","mailpit","gmail"] = "console"`.
    - `smtp_*` and `mail_from`.
    - `org_admin_api_url`; `org_admin_credential: SecretStr`.
    - `alert_zalo_bot_token: SecretStr`, `alert_zalo_chat_id`.
    - `mail_recipient_allowlist: list[str]` (a JSON list, as `TRUSTED_PROXY_CIDRS` is).
  - **Production gate:** one `model_validator` that collects the missing names and raises `"<NAMES> must be set in production"`. Required set: `MAIL_TRANSPORT=gmail` (refuse `console`/`mailpit`), `SMTP_USERNAME`, `SMTP_PASSWORD`, `MAIL_FROM`, `ORG_ADMIN_API_URL`, `ORG_ADMIN_CREDENTIAL`, `ALERT_ZALO_BOT_TOKEN`, `ALERT_ZALO_CHAT_ID` (AC3, R6).
  - **Staging gate:** with `gmail` in staging, a non-empty allowlist is required (R5, spec R10).
  - **Test (AC3):** assert that the key name is in `str(exc)` and that a sentinel secret value is not.
- **`errors.py`:**
  - Keep `AppError` plus NotFound, Conflict, Unprocessable, Unauthorized, PermissionDenied, RateLimited and ServiceUnavailable.
  - Keep `ErrorBody`/`ErrorEnvelope`, the three handlers, `_HTTP_CODES`, `UnhandledErrorMiddleware`, and `_log_unhandled` with `_frames`.
  - Simplify `_exception_chain` to `__cause__`/`__context__` only; there is no DB branch.
  - Domain codes (`unknown_type`, `invalid_data`, …) come later, in MAIL-003 (AC2, R7).
- **`main.py`:**
  - `create_app(settings=None)`, with an empty `_lifespan` that leaves room for the dispatcher drain.
  - Middleware: `UnhandledErrorMiddleware` innermost, `RequestIdMiddleware` outermost.
  - Keep `app = create_app()` at module level (as in org-admin-api), so a misconfigured production exits at import (AC3).
  - Docs are off in production unless `API_DOCS_ENABLED` is set.
  - The AC2 test adds a raising route to a test app instance only. No `/boom` route ships.
- **Health:**
  - `/health/live` returns `{"status":"ok","version":…}`.
  - `/health/ready` returns 200, or 503 `service_unavailable` with no key names in the body. Base it on a pure `Settings.transport_configured` property for now: `console` is always ready; `gmail` is ready when its keys are present. MAIL-002 can swap this for the transport object.
- **Tooling:**
  - `pyproject.toml`: copy the ruff (`extend-exclude=["work"]`), mypy strict + pydantic plugin, and pytest sections.
  - Runtime dependencies: only `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `httpx`. Jinja2 comes with MAIL-002.
  - `Makefile`: `install dev lint format typecheck test check`, without the db targets.
- **Docker:**
  - Use org-admin-api's `Dockerfile` without the alembic/migrations lines, and do not set `APP_ENV` in the image (the smoke test runs as local).
  - Do not `COPY templates` until that folder exists.
  - `.dockerignore`: change `.env` to `.env*`, and add `work`.
- **CI:**
  - Drop the postgres service and the alembic step.
  - Run `uv sync --frozen` then `make check`, with `permissions: contents: read`.
  - Add a second job that runs `docker build .` without pushing (AC4).
- **`release.yml`:**
  - Set `APP=mail-service` and `IMAGE=<hub>/mail-service`, and rename the variables to `MAIL_SERVICE_IMAGE` and `MAIL_SERVICE_VERSION`.
  - Point the smoke step at `/health/live`.
  - Remove "backup, migrations" from the PR body.
- **Also add:**
  - A `.gitignore` (`.env`, `.env.*`, `!.env.example`, `.venv/`, caches).
  - `.env.example` with the §8 keys plus `APP_ENV`, `APP_VERSION`, `API_DOCS_ENABLED`, all without values (AC5).

### Risks
- If `hide_input_in_errors` is dropped, or if `RequestValidationError` details ever include `input`/`ctx`, secrets or recipients leak. The reviewer must check this.
- `loc` in validation details can contain key names the caller chose inside `data`. That is acceptable, but MAIL-003 should confirm it.
- The deployment repo may expect `/readyz`. If P5 copies the org-admin-api deploy script, health checks will fail.
- `release.yml` fails at its guard step until Ming adds `DOCKERHUB_*` and `DEPLOY_REPO_TOKEN`. That is harmless now, because it only runs on a `release/*` push.
- Requiring `ORG_ADMIN_*` and `ALERT_*` in production before P3 and P2 exist means production cannot start until they are configured. This is intended, but it should be stated.

### Open questions (with defaults)
1. Docker Hub image name? Default: `mingming21400/mail-service`.
2. `MAIL_RECIPIENT_ALLOWLIST` format? Default: a JSON list, as in org-admin-api.
3. Should staging also require the auth and alert keys? Default: no, only the transport gate plus the allowlist when using gmail.
4. Should `.gitignore` be added to this ticket's scope? Default: yes.
