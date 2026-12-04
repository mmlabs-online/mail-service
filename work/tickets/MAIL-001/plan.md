Status: READY

# Plan — MAIL-001: Skeleton: FastAPI app, config, error envelope, health, make check, CI, Dockerfile

## Scope summary
Sources, in precedence order: `docs/spec-v1.md` (M1–M13 in §0 win), `work/decisions.md` (empty, no entries), `CLAUDE.md`.

- Spec §0 **M4**: "Python / FastAPI (same stack as org-admin-api)." **M6**: "`templates/**` = Medium, everything else = High." **M11**: "No database in v1 (confirmed): mail-service creates no DB".
- Spec §4: "**Stack** (as org-admin-api): Python 3.12, FastAPI, Pydantic v2, pydantic-settings, Jinja2, httpx, `uv`, `ruff`, `mypy --strict`, `pytest`. No database in v1. One container".
- Spec §6: "Error shape is the org-admin-api one: `{"error": {"code", "message", "details"}}`. `details` never contains submitted values, only field paths."
- Spec §6.2: "`GET /health/live`, `/health/ready` | ready = transport configured and introspection reachable." Narrowed by the ticket: "ready = transport configured; auth check added by MAIL-006".
- Spec §8: "local | `console` … or `mailpit` | no credentials needed" · "staging | `mailpit` or `gmail` + `MAIL_RECIPIENT_ALLOWLIST`" · "production | `gmail` | refuses to start without every key below". Keys: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `MAIL_FROM`, `ORG_ADMIN_API_URL`, `ORG_ADMIN_CREDENTIAL`, `MAIL_TRANSPORT`, `MAIL_RECIPIENT_ALLOWLIST`, `ALERT_ZALO_BOT_TOKEN`, `ALERT_ZALO_CHAT_ID`.
- Spec §10 **P1**: "Skeleton: config, error envelope, health, CI (`make check`), Dockerfile, release workflow copied from org-admin-api". (Tier "Medium" there is overridden by M6 → High; gate `plan-approval` is correct.)
- CLAUDE.md **R5** "No real mail outside production … staging uses a recipient allowlist." **R6** "Config from env only, names listed in `.env.example` without values. Production refuses to start without SMTP and auth settings." **R7** "One error shape". **R1** "Never log, echo or put in an error `details` a recipient address, `data`, a link or token".
- Ticket scope bullets 1–6 and acceptance criteria 1–5 (quoted in the table below). Out of scope: mail logic, registry, transport (MAIL-002/003); deployment entry (P5).

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | "`make check` passes locally and in CI on a clean clone" | Fresh clone of the branch → `make install && make check` exits 0 (ruff check, ruff format --check, mypy strict on `app`, pytest). The PR's `CI / check` and `CI / docker` jobs are green. |
| 2 | "Unknown route and unexpected exception return the error envelope; no stack trace or input value in the body" | `tests/test_errors.py`: `test_unknown_route_envelope`, `test_method_not_allowed_envelope`, `test_validation_error_hides_input`, `test_unhandled_exception_envelope_no_leak`, `test_unhandled_exception_log_no_message`. Manually: `make dev` → `curl -i localhost:8000/nope` gives 404 `{"error":{"code":"not_found","message":"Not Found","details":null}}`. |
| 3 | "With `APP_ENV=production` and a missing required key, the app refuses to start and names the missing key (not its value)" | `tests/test_config.py`: `test_production_requires_keys` (parametrized per key), `test_production_error_names_not_values`, `test_production_refuses_non_gmail_transport`; `tests/test_startup.py::test_import_fails_in_production_without_keys` (subprocess `python -c "import app.main"` exits non-zero, stderr names the key, sentinel value absent). |
| 4 | "`docker build .` succeeds and the container answers `/health/live`" | Locally: `docker build -t mail-service:dev . && docker run --rm -d -p 127.0.0.1:8000:8000 -e APP_VERSION=smoke --name ms mail-service:dev` then `curl -fsS localhost:8000/health/live` → `{"status":"ok","version":"smoke"}`; `docker rm -f ms`. Same steps run in the CI `docker` job. |
| 5 | "`.env.example` lists every config key from spec §8 without values" | `tests/test_env_example.py::test_env_example_lists_spec_keys_without_values` and `::test_env_example_covers_every_setting`. |
| 6 | Ticket scope: `GET /health/ready` = transport configured | `tests/test_health.py`: `test_ready_console_ok`, `test_ready_gmail_missing_keys_503`, `test_ready_503_body_has_no_key_names`. |
| 7 | Ticket scope: "Fill `Prepare` and `Checks` in `.claude/loop.config.md`; update CLAUDE.md `## Commands`" | Diff review: the two `TODO(P1)` markers are replaced with `make install` / `make check` / `docker build .`. |
| 8 | Spec R10 / CLAUDE.md R5: staging with `gmail` needs a recipient allowlist | `tests/test_config.py::test_staging_gmail_requires_allowlist`, `::test_staging_mailpit_needs_no_allowlist`. |

## Ming verification after merge
None for this slice. (The release workflow, which needs `DOCKERHUB_*` and `DEPLOY_REPO_TOKEN`, moves to the follow-up slice; see Split proposal.)

## Files to create / modify
Reference = `/home/user/mmlabs-online/org-admin-api` (read-only). Line ranges point at what to copy.

| File | Change | Required because | High path? |
|---|---|---|---|
| `pyproject.toml` | Create. Copy ref `pyproject.toml` (whole file, 53 lines): name `mail-service`; runtime deps only `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `httpx`; dev group `pytest`, `pytest-asyncio`, `ruff`, `mypy`. Keep ruff (`extend-exclude=["work"]`, same select), mypy strict + `pydantic.mypy`, pytest asyncio settings. Drop `migrations` ignores/excludes. Tests per-file-ignores add `S603` (subprocess in `test_startup.py`). | Scope bullet 1 (uv, ruff, mypy strict, pytest) | **High** |
| `uv.lock` | Generate with `uv lock` / `uv sync`; commit. | `uv sync --frozen` in Dockerfile and CI | **High** |
| `.python-version` | Create: `3.12` (as ref). | Pins uv's interpreter | no |
| `Makefile` | Create from ref `Makefile` lines 1–7 and 39–56: targets `install dev lint format typecheck test check` only (no db/cli targets). `typecheck` = `uv run mypy app`. | Scope bullet 1 | no |
| `app/__init__.py` | Create (empty). | Package | **High** |
| `app/main.py` | Create. `create_app(settings: Settings \| None = None) -> FastAPI` modelled on ref `app/main.py` lines 52–62, 65–66, 83–84, 125–126, 141 and 146 only: title `mmlabs mail-service`, `version=settings.app_version`, docs/openapi URLs from `settings.docs_enabled`, `redoc_url=None`; `app.add_middleware(UnhandledErrorMiddleware)` first (innermost) then `RequestIdMiddleware` (outermost); `app.state.settings = settings`; `register_error_handlers(app)`; `include_router(health_router)`. Module-level `app = create_app()` so a bad production config fails at import (AC3). No CORS, no lifespan, no business routers. | Scope bullet 2 | **High** |
| `app/core/__init__.py` | Create (empty). | Package | **High** |
| `app/core/config.py` | Create (see Approach §2). Pattern from ref `app/core/config.py` lines 30–42, 209–221, 349–362, 405–407; **no `env_file`**. | Scope bullet 2, AC3, R6 | **High** |
| `app/core/errors.py` | Create by porting ref `app/core/errors.py` lines 1–72, 131–141, 158–161, 176–265, 267, 273–290 (minus DB branch), 305–365. Drop `sqlalchemy`, `etag`, `PreconditionFailedError`, `_db_fields`, `_SQLSTATE_RE`, `_CONSTRAINT_RE`, the admin/self-*/app-key/role/org errors, `DENIED_ERRORS`, 411/413/415 classes. `_log_unhandled` keeps request_id, method, route, exc_type, chain, frames (no sqlstate/constraint). Update the `ErrorBody.code` description to the codes actually produced. | Scope bullet 2, AC2, R7 | **High** |
| `app/core/request_id.py` | Create: copy ref `app/core/request_id.py` (32 lines) verbatim, fix docstring ticket refs. | Request id on every response incl. the 500 (consult, adopted) | **High** |
| `app/modules/__init__.py`, `app/modules/health/__init__.py` | Create (empty). | Package | **High** |
| `app/modules/health/router.py` | Create: `GET /health/live`, `GET /health/ready` (see API contract). Read settings from `request.app.state.settings`, not `get_settings()`, so `create_app(settings)` tests work. | Scope bullet 3, AC4 | **High** |
| `tests/__init__.py` | Create (empty). | Package | no |
| `tests/conftest.py` | Create: autouse fixture that `monkeypatch.delenv(..., raising=False)` for every config key name (so a developer's shell cannot change results) and sets `APP_ENV=test`; `make_settings(**overrides)` factory; `client` fixture = `httpx.AsyncClient(transport=ASGITransport(create_app(settings)), base_url="http://test")`. | Test isolation | no |
| `tests/test_config.py` | Create (cases in Tests to write). | AC3, AC8 | no |
| `tests/test_errors.py` | Create. | AC2 | no |
| `tests/test_health.py` | Create. | AC4, AC6 | no |
| `tests/test_request_id.py` | Create. | Request id behaviour | no |
| `tests/test_startup.py` | Create. | AC3 end to end | no |
| `tests/test_env_example.py` | Create. | AC5 | no |
| `.env.example` | Create: one `NAME=` line per key, no values, short `#` comments: `APP_ENV`, `APP_VERSION`, `API_DOCS_ENABLED`, `MAIL_TRANSPORT`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `MAIL_FROM`, `MAIL_RECIPIENT_ALLOWLIST`, `ORG_ADMIN_API_URL`, `ORG_ADMIN_CREDENTIAL`, `ALERT_ZALO_BOT_TOKEN`, `ALERT_ZALO_CHAT_ID`. | Scope bullet 4, AC5, R6 | no (review trigger `appsec-engineer`) |
| `.gitignore` | Create from ref `.gitignore` plus `.env.*` and `!.env.example`. | Repo has none; prevents committing `.env`/`.venv` (architect finding 2) | no |
| `.dockerignore` | Create from ref `.dockerignore`, with `.env*` instead of `.env`, plus `work`. | Keeps env files and tickets out of the image | no |
| `Dockerfile` | Create from ref `Dockerfile` (18 lines) without `alembic.ini`/`migrations` lines and the migrations comment; do not set `APP_ENV`; no `COPY templates` yet. CMD unchanged (`uvicorn app.main:app --host 0.0.0.0 --port 8000 --no-proxy-headers --ws none`). | Scope bullet 5, AC4 | **High** |
| `.github/workflows/ci.yml` | Create from ref `.github/workflows/ci.yml` minus postgres service, `TEST_DATABASE_URL` and alembic step. Add `permissions: contents: read`. Job `check`: checkout, `astral-sh/setup-uv@v5` (cache), `uv sync --frozen`, `make check`. Job `docker`: `docker build -t mail-service:ci .`, run with `-e APP_VERSION=smoke`, poll `curl -fsS http://127.0.0.1:8000/health/live` for `"version":"smoke"` (loop shape from ref `release.yml` lines 108–118), no push, no secrets. | Scope bullet 5, AC1, AC4 | **High** |
| `.claude/loop.config.md` | `## Prepare` → `make install` (`uv sync`); `## Checks` → `all: make check`, `build: docker build .`; remove the three `TODO(P1)` notes. | Scope bullet 6 | no |
| `CLAUDE.md` | `## Commands`: replace the TODO line with `make install`, `make dev` (local, `MAIL_TRANSPORT=console` default, docs at `/docs`), `make check`, `make format`, `docker build .`. | Scope bullet 6 | no |

Not touched in this slice: `.github/workflows/release.yml` (see Split proposal).

## Data model / migration
None (M11: no database).

## API contract
| Method | Path | Request | Response | Codes | Permission |
|---|---|---|---|---|---|
| GET | `/health/live` | — | 200 `{"status":"ok","version":"<APP_VERSION>"}` | 200 | none (unauthenticated) |
| GET | `/health/ready` | — | 200 `{"status":"ok","transport":"ok"}`; 503 `{"error":{"code":"service_unavailable","message":"Service Unavailable","details":null}}` (no key names) | 200, 503 | none |
| any | unknown path / wrong method | — | `{"error":{"code":"not_found"\|"method_not_allowed","message":<HTTP phrase>,"details":null}}` | 404, 405 | — |
| any | unexpected exception | — | `{"error":{"code":"internal_error","message":"Internal Server Error","details":null}}` | 500 | — |
| GET | `/docs`, `/openapi.json` | — | local/test/staging: served; production: 404 envelope unless `API_DOCS_ENABLED=true` | 200 / 404 | none |

Every response carries `X-Request-ID` (server-generated UUID4; an inbound value is ignored). The request id is never in the body. Health routes sit outside `/v1`, tagged `health`; the ready route declares `responses={503: {"model": ErrorEnvelope}}`. Framework request-validation errors use code `validation_error` with `details` = list of `{type, loc, msg}` (no `input`, no `ctx`).

## Tests to write
| Test (file › name) | Covers |
|---|---|
| `tests/test_config.py › test_defaults_local_console` | `Settings()` with no env: `app_env="local"`, `mail_transport="console"`, docs on, no required keys (Docker smoke runs this way) |
| `tests/test_config.py › test_production_requires_keys` (parametrized over `SMTP_USERNAME`, `SMTP_PASSWORD`, `MAIL_FROM`, `ORG_ADMIN_API_URL`, `ORG_ADMIN_CREDENTIAL`, `ALERT_ZALO_BOT_TOKEN`, `ALERT_ZALO_CHAT_ID`) | AC3: each missing key alone raises `ValidationError` whose text names it |
| `tests/test_config.py › test_production_lists_all_missing_keys` | One error names every missing key (comma-separated), not only the first |
| `tests/test_config.py › test_production_error_names_not_values` | AC3/R1: set `SMTP_PASSWORD`, `ORG_ADMIN_CREDENTIAL`, `ALERT_ZALO_BOT_TOKEN` and the allowlist to a sentinel via `monkeypatch.setenv`, leave `SMTP_USERNAME` unset; `str(exc)` contains `SMTP_USERNAME` and not the sentinel (same shape as ref `tests/test_config.py` lines 79–90) |
| `tests/test_config.py › test_production_refuses_non_gmail_transport` (parametrized `console`, `mailpit`) | Production with all keys but `MAIL_TRANSPORT≠gmail` refuses; message names `MAIL_TRANSPORT` |
| `tests/test_config.py › test_production_complete_ok` | All keys + `gmail` → valid; docs off by default |
| `tests/test_config.py › test_staging_gmail_requires_allowlist` | R5/R10: staging + gmail + empty allowlist refuses, names `MAIL_RECIPIENT_ALLOWLIST`, no allowlist entry in the message |
| `tests/test_config.py › test_staging_mailpit_needs_no_allowlist` | Staging with mailpit starts with no SMTP/auth/alert keys |
| `tests/test_config.py › test_allowlist_parses_json_list` | `MAIL_RECIPIENT_ALLOWLIST='["a@example.com"]'` → list |
| `tests/test_config.py › test_invalid_value_error_hides_input` | `MAIL_TRANSPORT=<sentinel>` (bad literal) → error names the field, not the sentinel (`hide_input_in_errors`) |
| `tests/test_config.py › test_secrets_are_secretstr` | `repr(settings)` does not contain the password/token/credential values |
| `tests/test_config.py › test_docs_enabled_defaults` / `› test_docs_enabled_override` | `docs_enabled` per env and `API_DOCS_ENABLED` override (ref lines 32–45) |
| `tests/test_config.py › test_transport_configured` (parametrized) | console → True; mailpit → True; gmail with/without `SMTP_USERNAME`/`SMTP_PASSWORD`/`MAIL_FROM` → True/False |
| `tests/test_errors.py › test_unknown_route_envelope` | AC2: `GET /nope` → 404 exact envelope; `GET /v1/nope` too |
| `tests/test_errors.py › test_method_not_allowed_envelope` | `POST /health/live` → 405 `method_not_allowed` envelope |
| `tests/test_errors.py › test_validation_error_hides_input` | Test-only app instance with a `POST /echo` route taking a Pydantic model; send a sentinel in a wrongly-typed field → 422 `validation_error`, `details` has `loc`/`msg`/`type` only, sentinel absent from body |
| `tests/test_errors.py › test_app_error_envelope` | A route raising `ServiceUnavailableError("x", headers={"Retry-After": "60"})` → 503 envelope + header |
| `tests/test_errors.py › test_unhandled_exception_envelope_no_leak` | AC2: test-only route raises `RuntimeError("<sentinel>")` → 500 exact envelope; body has no sentinel, no `Traceback`, no file path; `X-Request-ID` present |
| `tests/test_errors.py › test_unhandled_exception_log_no_message` | `caplog`: one `unhandled_exception` line with `exc_type=RuntimeError`, sentinel absent |
| `tests/test_errors.py › test_started_response_reraises`, `› test_cancelled_error_propagates`, `› test_non_http_scope_passes_through` | Middleware edge cases, ported from ref `tests/test_unhandled_errors.py` lines 210–260 |
| `tests/test_errors.py › test_docs_404_in_production` | Production settings: `/docs` and `/openapi.json` → 404 envelope; with `api_docs_enabled=True` → 200 |
| `tests/test_health.py › test_live` | 200 `{"status":"ok","version":"dev"}`; with `app_version="v1.2.3"` reports it |
| `tests/test_health.py › test_ready_console_ok` | 200 `{"status":"ok","transport":"ok"}` |
| `tests/test_health.py › test_ready_gmail_missing_keys_503` | staging + gmail + allowlist, no SMTP keys → 503 `service_unavailable` |
| `tests/test_health.py › test_ready_503_body_has_no_key_names` | 503 body contains no `SMTP_` / setting names |
| `tests/test_request_id.py › test_request_id_generated_and_unique`, `› test_inbound_request_id_ignored` | Port of ref `tests/test_request_id.py` |
| `tests/test_startup.py › test_import_fails_in_production_without_keys` | AC3 end to end: `subprocess.run([sys.executable, "-c", "import app.main"], env={"PATH": …, "APP_ENV": "production", "SMTP_PASSWORD": <sentinel>, …}, capture_output=True)` → returncode ≠ 0, stderr contains `SMTP_USERNAME`, not the sentinel |
| `tests/test_startup.py › test_import_ok_by_default` | Same subprocess with only `PATH` → returncode 0 |
| `tests/test_env_example.py › test_env_example_lists_spec_keys_without_values` | AC5: the 11 spec §8 names present; every non-comment line matches `^[A-Z][A-Z0-9_]*=$` |
| `tests/test_env_example.py › test_env_example_covers_every_setting` | Every `Settings.model_fields` name (upper-cased) is in `.env.example`, so a later key cannot be forgotten |

## Approach
1. **Tooling first**: `pyproject.toml`, `.python-version`, `Makefile`, `.gitignore`, then `uv lock` to create `uv.lock`. Never run `uv add` of anything beyond the listed deps.
2. **`app/core/config.py`** (R6, AC3):
   - `SettingsConfigDict(extra="ignore", env_ignore_empty=True, hide_input_in_errors=True)`; **no `env_file`** (env only, R6). `hide_input_in_errors=True` is mandatory: without it a pydantic error prints raw env input (architect finding 6).
   - Fields: `app_env: Literal["local","test","staging","production"] = "local"`; `app_version: str = "dev"`; `api_docs_enabled: bool | None = None` + `docs_enabled` property (ref lines 209–221); `mail_transport: Literal["console","mailpit","gmail"] = "console"`; `smtp_host: str = "smtp.gmail.com"`; `smtp_port: int = Field(587, ge=1, le=65535)`; `smtp_username: str | None`; `smtp_password: SecretStr | None`; `mail_from: str | None`; `mail_recipient_allowlist: list[str] = []` (JSON list from env); `org_admin_api_url: str | None`; `org_admin_credential: SecretStr | None`; `alert_zalo_bot_token: SecretStr | None`; `alert_zalo_chat_id: str | None`.
   - `transport_configured` property: console/mailpit → True; gmail → `smtp_username`, `smtp_password` and `mail_from` all set.
   - One `@model_validator(mode="after") _production_gate`: if `app_env == "production"`, collect missing names in a fixed order (`MAIL_TRANSPORT` when not `gmail`, then `SMTP_USERNAME`, `SMTP_PASSWORD`, `MAIL_FROM`, `ORG_ADMIN_API_URL`, `ORG_ADMIN_CREDENTIAL`, `ALERT_ZALO_BOT_TOKEN`, `ALERT_ZALO_CHAT_ID`) and raise `ValueError(f"{', '.join(missing)} must be set in production")` (for `MAIL_TRANSPORT`: "MAIL_TRANSPORT must be gmail in production"). The message is built from names only, never from values.
   - `_staging_allowlist_gate`: `app_env == "staging"` and `mail_transport == "gmail"` and empty allowlist → `ValueError("MAIL_RECIPIENT_ALLOWLIST must be set in staging when MAIL_TRANSPORT=gmail")`.
   - `get_settings()` with `@lru_cache` (ref lines 405–407).
3. **`app/core/errors.py`** (R7, AC2): port as listed in Files. `_exception_chain` follows only `__cause__` / `__context__` (respect `__suppress_context__`), max 8. `_log_unhandled` never formats `str(exc)`, headers, query or body (R1, spec §7.4).
4. **`app/core/request_id.py`**: verbatim copy.
5. **Health router**, then **`app/main.py`** as listed. Middleware order: `UnhandledErrorMiddleware` added first (innermost), `RequestIdMiddleware` last (outermost), so the 500 envelope carries `X-Request-ID`. No test-only route ships in `app/`.
6. **Tests** (table above). Tests that need production build `Settings(...)` with fake values (ruff `S105/S106` already ignored under `tests/**`). No test sends mail or opens a network socket (R5).
7. **`.env.example`, `.dockerignore`, `Dockerfile`**, then `docker build .` and a local `curl /health/live`.
8. **`.github/workflows/ci.yml`** with the two jobs; no secrets used.
9. **`.claude/loop.config.md`** `## Prepare` / `## Checks` and **`CLAUDE.md`** `## Commands`.
10. Run `make check` and the Docker smoke locally; record both in `impl-log.md`.

Rules applied: **R1** (no values in errors or logs: `hide_input_in_errors`, names-only validator messages, validation details without `input/ctx`, unhandled log without message), **R5** (default transport `console`; production forbids console/mailpit; staging+gmail needs allowlist; no transport code yet), **R6** (env only, `.env.example` names only, production refusal), **R7** (one envelope for 404/405/422/500/503), **R8** (no change to org-admin-api or deployment). M11: no DB code, no DB dependency.

## Specialist input used
- **software-architect**
  - Adopted: layout (`app/core/{config,errors,request_id}.py`, `app/modules/health/router.py`); config flags `extra="ignore"`, `env_ignore_empty`, `hide_input_in_errors`; no `env_file`; field list; one production validator collecting names; staging allowlist gate when gmail; `transport_configured` property for ready; errors port without DB/etag/domain parts; `create_app(settings=None)` + module-level `app`; docs off in production; raising route only in a test app; Dockerfile/`.dockerignore` changes; CI without postgres; `.gitignore` (finding 2, question 4: yes); AC3 test asserting name present and sentinel absent.
  - Adopted with change: CI `docker` job also runs the container and curls `/health/live` (not only build), so AC4 is checked in CI.
  - Rejected: empty `_lifespan` now — MAIL-003 adds it with the dispatcher drain; an empty one is dead code. Doc drift "M1–M10" in `CLAUDE.md`/`loop.config.md` — not in ticket scope; left as a follow-up (see Assumptions).
  - Deferred to the release slice: `release.yml` renames (`APP`, `IMAGE`, `MAIL_SERVICE_IMAGE/VERSION`), smoke on `/health/live`, PR body without "backup, migrations"; Docker Hub name question.
- **api-platform-engineer**
  - Adopted: R-A port of the envelope and `_frames`/`_log_unhandled`, tests for 404/405/validation/500 with no-leak asserts; R-B `RequestIdMiddleware` now, header only (question 4: yes); R-C health outside `/v1`, unauthenticated, tagged `health`, 503 `service_unavailable` envelope when not ready (question 2: 503 for "not configured"; the 200 `degraded` state for a pause belongs to MAIL-005); R-E docs/openapi off in production with test; R-H names-only refusal. Question 1: generic framework 422 code stays `validation_error`; spec §6.1 domain codes (`unknown_type`, `invalid_data`, `link_not_allowed`) are raised explicitly by MAIL-002/004.
  - Adopted partially: envelope in OpenAPI only for the ready route's 503; a global default error response waits for the first `/v1` route.
  - Rejected for this ticket (not in ticket scope; no route that reads a body exists yet): R-D `api_prefix` setting and empty `app/api/router.py` (MAIL-002 adds the first `/v1` router; a configurable prefix would make the public contract a config value); R-F `body.py` port and `MAX_BODY_BYTES` (belongs to MAIL-004 `POST /v1/messages`, with 411/413/415 and the auth-before-body order); R-G CLAUDE.md note on auth-before-body (MAIL-004/006). The tightening risk the consult raises does not apply because no body-reading endpoint ships before MAIL-004.
  - Also not ported: ref `access_log.py` (query-string filter) — no v1 endpoint takes a query string; revisit if one does.

## Assumptions
- **Split accepted by default** (see Split proposal): `release.yml` moves to a follow-up ticket. If Ming prefers it in MAIL-001, add it back as one extra file copied from ref `.github/workflows/release.yml` with the changes listed under Split proposal; nothing else in this plan changes.
- `SMTP_HOST`/`SMTP_PORT` keep the defaults `smtp.gmail.com`/`587` (CLAUDE.md stack table) and are therefore never "missing" in production; spec §8's "every key below" is met by the required set in Approach §2 plus these defaults.
- `MAIL_RECIPIENT_ALLOWLIST` is not required in production (spec §8 lists it for staging only) and is a JSON list (architect question 2 default).
- Production requires `ORG_ADMIN_*` and `ALERT_ZALO_*` now, so production cannot start until P3 and Ming's M-3 secrets exist. Intended: spec §8 "refuses to start without every key below", and P3 blocks public deployment anyway (spec §10).
- Staging does not require auth/alert keys (architect question 3 default); only the allowlist when `MAIL_TRANSPORT=gmail`.
- `APP_ENV` is not set in the image; a deployment that forgets `APP_ENV` runs as `local` with the `console` transport (no mail sent). Fail-safe for R5; P5's deployment entry must set `APP_ENV=production`.
- `MAIL_FROM` is required in production (no fallback to `SMTP_USERNAME`, unlike the ref's `email_from`), because spec §8 lists it as its own key.
- `.env.example` is names-only. If a permission rule blocks the implementer from writing `.env*` files, record it in `impl-log.md` and ask the orchestrator; do not work around it.
- Spec approval (`work/ming-todo.md` M-1) is still open; the `plan-approval` gate on this ticket covers it for MAIL-001.
- Hotspots: no other ticket is `IN_PROGRESS`/`REVIEW`/`DONE`. MAIL-002/003 (BACKLOG) will edit `app/main.py`, `app/core/config.py`, `app/core/errors.py`, `pyproject.toml`, `uv.lock` after this merges.
- Follow-ups for the orchestrator (debt, not done here): update "M1–M10" to "M1–M13" in `CLAUDE.md` line 8 and `.claude/loop.config.md` line 21; P5 deployment must use `/health/live` and `/health/ready`, not the ref's `/healthz`/`/readyz`.
- Size: ~350 lines of app code, ~300 of tests, ~120 of config files (excluding `uv.lock`). Above the ~400-line guide mainly because of tests and files copied from the reviewed reference; splitting further would break AC1 (`make check` needs code, tooling and CI together).

## Blocking questions
None.

Questions only Ming can answer (non-blocking; defaults applied):
1. Accept moving `release.yml` to a follow-up ticket (MAIL-001b)? Why: it cannot be verified until P5 secrets exist and adds ~140 lines to a large High PR. Default: yes, split.
2. Docker Hub image for the release slice? Default: `mingming21400/mail-service` (same account as org-admin-api).
3. Production requires `ORG_ADMIN_*` and `ALERT_ZALO_*` from day one (it cannot start before P3 + M-3). Default: yes, as spec §8 says.

## Split proposal
- **Slice 1 — this plan (MAIL-001):** everything except the release workflow. Covers all five ticket acceptance criteria.
- **Slice 2 — follow-up ticket "MAIL-001b: release workflow" (orchestrator creates it, P1, Size S, Gate plan-approval, depends on MAIL-001):** create `.github/workflows/release.yml` from ref `.github/workflows/release.yml` with `APP: mail-service`, `IMAGE: mingming21400/mail-service` (question 2), `MAIL_SERVICE_IMAGE` / `MAIL_SERVICE_VERSION` in `release.env`, smoke step on `/health/live` (fix the comments and error text that say `/healthz`), PR body without "backup, migrations", header comment without migrate/readyz. Risk carried over: the guard step fails until Ming adds `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`, `DEPLOY_REPO_TOKEN` (P5); harmless because it runs only on `release/*` pushes.
