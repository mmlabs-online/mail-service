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
None. `security-review.md` Attempt 1: no 🔴; 🟡 recipient validation fixed in attempts 2–3; 🟡 free-text URL deferred to spaceM#86 (blocks MAIL-007/008/009).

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

## Attempt 2 — 2026-12-04
Verdict: REWORK

Scope: rework of Attempt 1 Issue 1, the appsec 🟡 on recipient validation (`security-review.md` Attempt 1), nit `_resolve()`, template guard test, merge of `origin/main`. `PlainText` is deferred to spaceM debt #86 and is not reviewed here. Reviewed `git diff c6bbe37 HEAD` and `git diff origin/main...HEAD` at `a9b3402`.

### Checks (run by reviewer)
- all — `make check` exit 0: ruff `All checks passed!`, `59 files already formatted`, mypy `Success: no issues found in 19 source files`, pytest `121 passed in 1.02s`. Matches impl-log Attempt 2.
- build — `docker build .` not runnable in the sandbox (no Docker daemon). CI on PR #5 for HEAD `a9b34024`: `check completed success`, `docker completed success`, `tier completed success` (first poll).
- Mutation 1 (throwaway copy via `git archive HEAD`, not the worktree): `app/render/env.py:50` replaced by `line = subject.render(**context)` → `test_subject_crlf_from_data_collapsed` FAILED, 13 others passed.
- Mutation 2 (same copy, restored): deleted `or addrs[0].display_name` in `app/render/message.py` → `test_bad_recipient_raises["x@y.com" <a@b.com>]` and `[=?utf-8?q?x=40y=2Ecom?= <a@b.com>]` FAILED, 12 passed.
- Merge `3101c90`: it changes only `work/backlog.md`, `work/batches/2026-12-04-1.md`, `work/decisions.md`, `work/tickets/{MAIL-002b,MAIL-003b,MAIL-004,MAIL-005}/ticket.md`. `git diff origin/main 3101c90` on those paths is empty, so they are identical to `origin/main`. `origin/main` (`2b6b295`) is an ancestor of HEAD. The merge brought in no code and no unrelated changes.
- Probe (`python -I`, scratch copy): valid plain addresses `a@b.co`, `x_y-z@mail.example.vn`, `UPPER@Example.COM`, `first.last+tag@sub.example.com`, `o'neil@example.com` build OK with `To` equal to the input. `a@`, `""`, `" "`, `a@b.com;c@d.com` raise `ValueError("invalid recipient")` with `__cause__ None`. See Issue 1 for inputs that are still accepted.

### Acceptance criteria (items of this rework)
- [x] Attempt 1 Issue 1: the subject test exercises production code. `tests/test_message.py:44` goes through `compose()` then `build_email()`. Mutation 1 shows that it guards `env.py:50`.
- [x] `IndexError` no longer escapes. `message.py:28` catches `(ValueError, IndexError)`, and `a@` is in the test table (`test_bad_recipient_raises`, `tests/test_message.py:73`).
- [x] Display name rejected. `message.py:22` has the check, two tests cover it, and Mutation 2 proves they guard it.
- [ ] "Accept only one plain address" (impl-log Attempt 2; appsec fix intent): FAILED, see Issue 1.
- [x] Valid plain address still works. `test_valid_recipient_ok` (`tests/test_message.py:80`) plus the probe above.
- [x] `_resolve()` removed (`app/registry/model.py`, −9 lines). mypy and ruff are clean, so nothing referenced it.
- [x] Template guard. `tests/test_template_guard.py` scans `templates/**/*.j2` and `tests/fixtures/templates/**/*.j2`, asserts the file list is non-empty, and passes.

### Issues
#### Issue 1 — 🟡 should-fix (blocks this rework item) — recipient validation still lets arbitrary text into `To:`
- **Where**: `app/render/message.py:19-27`
- **Expected**: Only one plain address is accepted, and the serialized `To:` equals that addr_spec. This is the point of the appsec 🟡: a caller must not be able to put arbitrary visible text in `To:`.
- **Actual**: The checks look only at the parsed `addresses[0]`, never at the raw input. Probe on HEAD, showing the `To:` line from `as_bytes()`:
  - `"a@b.com (comment)"` gives `To: a@b.com (comment)`. RFC 5322 comments survive, so arbitrary visible text is still possible, e.g. `a@b.com (Your account is locked, call …)`.
  - `"<a@b.com>"` gives `To: <a@b.com>`. Accepted.
  - `"a@b.com "` gives `To: a@b.=?utf-8?q?com=E2=80=A8?=`. The domain is mangled, yet the `isprintable()` check passes because `addr_spec` hides the U+2028.
  - `"a@example.com "` (trailing space) is accepted.
- **Fix instruction**: In `build_email`, add `or to != addrs[0].addr_spec` to the condition at `message.py:19-26`. Add `"a@b.com (comment)"`, `"<a@b.com>"` and `"a@b.com "` to the `test_bad_recipient_raises` parametrize list. Reviewer trial in the scratch copy: with that one line, all 121 tests pass, the five valid addresses above still build, and all four inputs above raise `ValueError("invalid recipient")`. Optionally drop the now-redundant `.isprintable()` check, or keep it as belt-and-braces.

### Rules (CLAUDE.md)
No violations found. R8: every changed code file is in the plan or in impl-log Attempt 2's `Out-of-plan files` (`tests/test_template_guard.py`). `work/**` changes are loop/board files, and those from the merge are identical to `origin/main`.

### Blockers from review agents
None from the review agents (appsec Attempt 1 has no 🔴). The appsec 🟡 that this attempt targets is only partly closed (Issue 1).

### Nits (do not block)
- `a@[127.0.0.1]` (domain literal) is accepted. It is harmless here. Let MAIL-004's `EmailStr` at the API edge reject it.
- `tests/test_message.py` imports `GOOD` from `tests.test_compose`. Importing between test modules works, but a shared fixture in `conftest.py` would be cleaner.

### Follow-ups (out of scope)
- `PlainText` for free-text fields: spaceM debt #86.
- MAIL-004/006: `EmailStr` at the API edge. R10 allowlist compares `addr_spec.lower()`.

## Attempt 3 — 2026-12-04
Verdict: PASS

Scope: only the fix for Attempt 2 Issue 1, plus a check that nothing regressed. Reviewed `git diff c4657b5..HEAD` at `99340e4`. It changes `app/render/message.py` (+1), `tests/test_message.py` (+5 cases) and `work/tickets/MAIL-002/impl-log.md`.

### Checks (run by reviewer)
- all: `make check` in the worktree exited 0. ruff `All checks passed!`, `59 files already formatted`, mypy `Success: no issues found in 19 source files`, pytest `126 passed in 1.21s`. This matches impl-log Attempt 3 (121 + 5).
- build: I could not run `docker build .` in the sandbox. CI on PR #5 for HEAD `99340e4d` showed `check completed success`, `docker completed success` and `tier completed success` on the first poll.
- Mutation, done in a throwaway copy from `git archive HEAD`, not in the worktree: I deleted `or to != addrs[0].addr_spec`. All 5 new cases then FAILED with `DID NOT RAISE`: `test_bad_recipient_raises[a@b.com (comment)]`, `[<a@b.com>]`, `[a@b.com ]`, `[a@b.com ]` and `[ a@b.com]`. The other 14 tests in `tests/test_message.py` passed. The new tests therefore guard the new line.
- Probe, with `python -I` against the HEAD code in the scratch copy:
  - Valid addresses build, and the `To:` line equals the input: `a@b.co`, `x_y-z@mail.example.vn`, `UPPER@Example.COM`, `first.last+tag@sub.example.com`, `o'neil@example.com`.
  - These inputs raise `ValueError("invalid recipient")` with `__cause__ None`: `a@b.com (comment)`, `<a@b.com>`, `a@b.com `, `a@b.com `, ` a@b.com`, `a@b.com\r\nBcc: x@y.com`, `a@b.com\t`, `a@`, `""`, `a@b.com;c@d.com` and `"x@y.com" <a@b.com>`.

### Acceptance criteria (items of this rework)
- [x] Attempt 2 Issue 1: only one plain address is accepted, and `To:` equals its addr_spec. Evidence: `app/render/message.py:26`, the 5 new cases in `tests/test_message.py:71-75`, the mutation above, and the probe.
- [x] No regression. All 126 tests pass, the valid-address probe passes, and the earlier rejections still hold (display name, `a@`, multiple addresses).

### Issues
None.

### Rules (CLAUDE.md)
No violations found. Both changed code files are in Attempt 3's file table and are named in Attempt 2's fix instruction. There are no out-of-plan files.

### Blockers from review agents
None.

### Nits (do not block)
- The `impl-log.md` Attempt 3 file table lists `a@b.com ` twice. One of them is meant to be the U+2028 case, but that character does not appear in the text. The test file itself is correct (`"a@b.com "`).
- `.isprintable()` at `message.py:25` is now redundant because the `to != addr_spec` check already covers it. Keeping it as belt-and-braces is fine.

### Follow-ups (out of scope)
- Domain literal `a@[127.0.0.1]` is still accepted. MAIL-004 should reject it with `EmailStr` at the API edge (carried over from Attempt 2).
