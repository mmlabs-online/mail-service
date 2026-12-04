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

## Attempt 2 — 2026-12-04 (rework)

Merged `origin/main` first (no conflicts).

### Files touched
| File | Required because |
|---|---|
| `app/render/message.py` | Security 🟡: catch `(ValueError, IndexError)`; accept only one plain address (no defects, no display name, non-empty username/domain, printable addr_spec); error never names the address |
| `tests/test_message.py` | Recipient cases (`a@`, `foo`, `<>`, `@b.com`, NUL, `a b@c.com`, quoted display name, RFC 2047 display name), sentinel/no-cause test, valid-address test; subject test now goes through `compose()` |
| `app/registry/model.py` | Nit: removed unreferenced `_resolve()` |
| `tests/test_template_guard.py` (new) | Hardening: fails on `\|safe`, `autoescape false`, `Markup` in `templates/**` and `tests/fixtures/templates/**` |

### Verification
- Mutation (throwaway copy via `git archive`, not the worktree): `env.py:50` collapse replaced by `subject.render(**context)` -> `test_subject_crlf_from_data_collapsed` FAILED (13 others passed).

### Checks
- `make check` exit 0: ruff `All checks passed!`, `59 files already formatted`, mypy `Success: no issues found in 19 source files`, pytest `121 passed`.
- build: not run (no Docker daemon); CI covers it.

### Out-of-plan files
`tests/test_template_guard.py` (requested by orchestrator, security 💭).

### Follow-ups
- `PlainText` free-text URL item deferred to a debt issue (orchestrator files it).

## Attempt 3 — 2026-12-04 (rework)

Fixed only Attempt 2 Issue 1 (recipient must be a bare addr_spec equal to the input).

### Files touched
| File | Required because |
|---|---|
| `app/render/message.py` | Issue 1: added `or to != addrs[0].addr_spec` to the rejection condition, so comment, angle-bracket, leading/trailing whitespace and U+2028 forms are refused |
| `tests/test_message.py` | Added to `test_bad_recipient_raises`: `a@b.com (comment)`, `<a@b.com>`, `a@b.com `, `a@b.com ` (trailing space), ` a@b.com` (leading space) |

### Checks
- `make check` exit 0: ruff `All checks passed!`, `59 files already formatted`, mypy `Success: no issues found in 19 source files`, pytest `126 passed` (121 + 5 new cases).

### Out-of-plan files
None.

### Follow-ups
- Domain-literal nit left for MAIL-004 (as instructed).

### Scope self-check
- Could the diff be smaller? No. Diff: +1 line in message.py, +5 test cases.
