## Attempt 1 — 2026-12-04

Slice 1 only (registry, renderer, link check, compose, build_email, golden). Slice 2 is MAIL-002b.

### Files touched
| File | Required because |
|---|---|
| `app/mail/{__init__,types,apps}.py` | Contract (`Priority`, `RenderedMail`) and prefix map (plan) |
| `app/registry/{__init__,model}.py` | `MailData`, `MailType`, `Registry`, `RegistryError`, `build_registry` (AC1, R3) |
| `app/render/{__init__,env,links,compose,message}.py` | Renderer, link check, compose pipeline, `build_email` (AC2-4, 7) |
| `app/core/errors.py` | Four error classes, `ErrorBody` descriptions (R7) |
| `app/core/config.py` | `mail_app_origins` + `_origins_gate` |
| `app/main.py` | `create_app(settings, registry)`; `app.state.registry` built at startup |
| `pyproject.toml`, `uv.lock` | `uv add jinja2` (resolved `jinja2>=3.1.6`) |
| `Dockerfile` | `COPY templates ./templates` |
| `.env.example` | Appended `MAIL_APP_ORIGINS=` blindly via printf (file not read) |
| `templates/_layouts/{mmlabs,calechip}.html.j2` | Scope bullet 2 |
| `tests/conftest.py` | `MAIL_APP_ORIGINS` in `CONFIG_KEYS`; `test_renderer`, `example_registry`, `ORIGINS` |
| `tests/fixtures/{__init__,example_type}.py`, `tests/fixtures/templates/example/notice.{html,txt}.j2` | Test-only example types |
| `tests/golden_helper.py`, `tests/golden/*` (6 files) | Golden helper and snapshots (generated with `UPDATE_GOLDEN=1`, reviewed by eye) |
| `tests/test_{registry,render,links,compose,message,golden}.py`, `tests/test_config.py` | Plan test list |

### Tests added / changed
- test_registry: duplicate, unknown prefix, bad name (x4), app/prefix, link-field rules, nested link ok, URL in list, missing template, bad subject, MailData base, create_app fails, for_app, schema cached
- test_render: escaping, subject/text unescaped, diacritics, None branch, no `settings` in context, compose result, layouts exist
- test_links: parametrized origin table, None skipped, nested
- test_compose: unknown 422, foreign 403, invalid_data paths only, HTTP envelope, link_not_allowed no URL, repr hides content
- test_message: parts, roundtrip, subject CRLF collapsed, bad recipient (CRLF, two addresses)
- test_golden: two goldens, missing snapshot fails
- test_config: origins parsed, unknown app, bad origins (x6), http only local/test, error hides values

### Checks (actual output summary)
- typecheck: `Success: no issues found in 19 source files`
- format:check: `All checks passed!` (ruff lint + format)
- test: `111 passed in 1.15s` (`make check` exit 0)
- build: NOT RUN. `docker build .` failed: no Docker daemon in this sandbox (`failed to connect to the docker API at unix:///var/run/docker.sock`). Reviewer/CI must run it.
- Golden sensitivity: editing one string in the example HTML template made both golden tests fail; reverted.

### Out-of-plan files
None.

### Follow-ups (noticed, not done)
- An extra (unknown) key submitted in `data` appears by name in `invalid_data` details (`data.<key>`). It is a field path as the spec allows, but the name is caller-controlled text; consider whether to collapse extra-key paths.
- `uv add jinja2` wrote `jinja2>=3.1.6` instead of the plan's `>=3.1`.

### Scope self-check
- Could the diff be smaller? No (every file is in the plan list).
- Diff size: tracked +255/-3 (incl. uv.lock) plus new files.
