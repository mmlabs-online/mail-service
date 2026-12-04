## Attempt 1 — 2026-12-04
Verdict: PASS

Scope: slice 1 only (plan Split proposal; slice 2 is MAIL-002b). Reviewed `git diff origin/main...HEAD` at `c6bbe37`.

### Checks (run by reviewer)
- all — `make check` exit 0: ruff `All checks passed!`, `58 files already formatted`, mypy (strict via `pyproject.toml:37-39`) `Success: no issues found in 19 source files`, pytest `111 passed in 0.83s`. Matches impl-log (111 passed, 19 source files).
- build — `docker build .` not runnable in the sandbox (no Docker daemon). Evidence from CI on PR #5 for HEAD `c6bbe374`: `docker completed success`, `check completed success`, `tier completed success` (first poll; all runs already completed).
- Golden sensitivity (AC6, plan row 6) — in a throwaway copy (`git archive HEAD`, not the worktree), one character added to `tests/fixtures/templates/example/notice.html.j2` → `test_golden_example_mmlabs` and `test_golden_example_calechip` FAILED, `test_golden_missing_snapshot_fails` passed.
- One-off scripted check (AC7) — `compose()` with `recipient_name="A\r\nBcc: e@example.com"` and a U+2028 in `note`, then `build_email()`: subject is one line, `Bcc` header is `None`.
- `.env.example` — not read (deny rule). `git diff --stat`: `1 +`, no deletions. `tests/test_env_example.py::test_env_example_covers_every_setting` passes, so `MAIL_APP_ORIGINS` is listed.

### Acceptance criteria
- [x] AC1 Duplicate name / unknown prefix fails at startup — `test_duplicate_name_rejected`, `test_unknown_prefix_rejected`, `test_create_app_fails_on_bad_registry` pass; `app/main.py:25` builds the registry in `create_app`; checks at `app/registry/model.py:99-120`.
- [x] AC2 422 `invalid_data`, field paths only — `test_invalid_data_details_paths_only` (sentinel absent, keys exactly `field`/`reason`, `__cause__ is None`), `test_invalid_data_via_http_envelope` pass; `app/render/compose.py:36-42` uses `include_url/input/context=False` and `from None`.
- [x] AC3 HTML escaped; Vietnamese diacritics — `test_html_in_data_escaped_in_html_part`, `test_subject_and_text_not_html_escaped`, `test_vietnamese_diacritics_render`, `test_vietnamese_subject_and_body_roundtrip` pass; golden `tests/golden/SIMAP_EXAMPLE_NOTICE.html:7` shows `&lt;script&gt;` and `Nguyễn Thị Ánh`.
- [x] AC4 Link outside origins → 422 `link_not_allowed` — `test_check_links` table (lookalike host, userinfo, port, scheme, empty origins, other app), `test_link_not_allowed_details_no_url` pass; exact scheme+host+port match at `app/render/links.py:259-282`, fail closed.
- [x] AC5 `/v1/preview` — moved to MAIL-002b by the approved split; slice-1 groundwork `test_compose_returns_rendered_mail` passes.
- [x] AC6 Golden fails on change — see Checks (reviewer mutation run).
- [x] AC7 `EmailMessage` with UTF-8 headers, refuses CR/LF — `test_build_email_parts`, `test_bad_recipient_raises` (CRLF, two addresses; message names no address) pass; reviewer one-off check above for the subject. See Issue 1 for the test gap.
- [x] AC8 Image contains templates — `Dockerfile` `COPY templates ./templates`; `test_templates_dir_has_layouts` passes; CI `docker` success.
- [x] Cross-ticket contract — `app/mail/types.py:7-19` matches plan Assumptions › Contract 1 exactly (`Priority` StrEnum `"high"`/`"normal"`, frozen slotted `RenderedMail`, `repr=False` on subject/html/text, stdlib imports only). `compose()` signature at `app/render/compose.py:19-26` matches Contract 2. `build_email(rendered, *, to) -> EmailMessage` at `app/render/message.py:9` matches Contract 3 (policy SMTP, text then html, UTF-8 QP, no `From`/`Date`/`Message-ID`, `ValueError` without the address). Nothing under `app/delivery/` touched, so MAIL-003 stays independent.

Ming verification after merge: none (plan says the browser preview moves to MAIL-002b).

### Issues
#### Issue 1 — 🟡 should-fix — test does not exercise production code
- **Where**: `tests/test_message.py:40-49` (`test_subject_crlf_from_data_collapsed`) vs `app/render/env.py:220`.
- **Expected**: The plan row for AC7 says data `"x\r\nBcc: …"` gives a one-line subject with no `Bcc` header. The test should go through `Renderer.render` (or `compose`), so it guards the collapse in `env.py:220`.
- **Actual**: The test re-implements the collapse (`" ".join(r.render(...).split())`) inline and never calls `Renderer.render`. Reviewer mutation in a throwaway copy: replacing `env.py:220` with `line = subject.render(**context)` leaves all 109 runnable tests green. The production code is correct today (one-off check above), but nothing stops a regression. Without the collapse, a CR/LF in data would become a 500 (the SMTP policy refuses it), not a header injection.
- **Fix instruction**: In `test_subject_crlf_from_data_collapsed`, call `compose(example_registry, caller_app="simap", type_name="SIMAP_EXAMPLE_NOTICE", data={**GOOD, "recipient_name": "x\r\nBcc: evil@example.com"}, origins=ORIGINS)`, then `build_email(...)`. Assert `"\r" not in r.subject and "\n" not in r.subject` and `msg["Bcc"] is None`. Fix this in the PR before merge or open it as `debt`.

### Rules (CLAUDE.md)
No violations found.
- R1: error details carry `loc`/`type` only; `AppError` details are not logged (`app/core/errors.py:226-236` logs only unhandled 500s, without the message). Config gate messages name the key only (`app/core/config.py:76-88`; `test_app_origins_error_hides_values`). `RenderedMail` repr hides content.
- R2: prefix↔app checked at registration (`model.py:103-108`) and in `compose` (`compose.py:31-32`).
- R3/R4/R6/R7: met (see ACs; `MAIL_APP_ORIGINS` covered by the env-example test; envelope via the existing handler).
- R8: every changed file is in the plan's file list. `ticket.md` and the `consult-*.md` files are loop workflow files.

**Implementer's open question: an extra key's name in `invalid_data` details.** Not a violation. Spec §6 (`docs/spec-v1.md:155-156`): "`details` never contains submitted values, only field paths". The plan's API contract defines `field = "data." + loc`, and for `extra_forbidden` the loc is the key itself. So the code follows spec and plan. The key's value never appears (sentinel test). The key name goes back only to the caller that sent it, and the 4xx path does not log details. Residual risks, all non-blocking: (a) the key length is unbounded until MAIL-004 adds the body-size cap (reviewer check: a 50-char key gives a 55-char `field`); (b) a caller could use an address as a key and get it echoed to itself, which is not a leak to another party; (c) any future code that logs `details` would carry caller text. Recommendation: keep the current behaviour (the caller needs the key name to fix its request). Under Follow-ups: MAIL-004 must not log `details`, and consider truncating `extra_forbidden` paths.

### Blockers from review agents
Pending: `appsec-engineer` → `security-review.md` (triggered by `app/**`, `Dockerfile`, `.env.example`). The orchestrator copies any 🔴 here.

### Nits (do not block)
- `app/registry/model.py:83-89`: `_resolve()` is dead code (never called). Remove it.
- `tests/test_message.py:52-58`: the plan names `test_to_with_crlf_raises` and `test_to_with_two_addresses_raises`; the implementation is one parametrized `test_bad_recipient_raises`. Coverage is equivalent.
- `pyproject.toml`: `jinja2>=3.1.6` instead of the plan's `>=3.1`. This is fine (3.1.6 carries the sandbox fix) and impl-log already discloses it.
- `app/registry/model.py:129-130`: `for … : raise` reports only the first path. That is acceptable, but `next(iter(sorted(...)), None)` would read more clearly.
- The branch is 2 commits behind `origin/main` (`48f790d`, `2b6b295`: board, decisions D1–D3). No code overlap, but rebase before merge.

### Follow-ups (out of scope)
- The registry only recognises fields typed exactly `HttpUrl` as links (`model.py:62-80`). A type author could use `AnyUrl`/`AnyHttpUrl`, or a plain `str` placed in `href`, and skip the origin check. Consider having the registry refuse any `AnyUrl` subclass that is not in `link_fields`, before MAIL-007/008/009 add real types.
- Nested data models are plain `BaseModel` (e.g. `tests/test_links.py:10`). `extra="forbid"` on `MailData` does not reach them, so unknown nested keys are silently ignored. Consider requiring nested models to subclass `MailData` at registration.
- MAIL-004: never log `InvalidDataError.details` (caller-controlled key names). Optionally cap or truncate `extra_forbidden` field paths. Its body-size cap bounds the key length.
