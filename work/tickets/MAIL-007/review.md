# Review — MAIL-007

## Attempt 1 — 2026-12-05
Verdict: REWORK

Scope: MAIL-007a (5 calechip event types). Branch `ticket/MAIL-007` at `2f6a251`, reviewed with `git diff origin/main...HEAD` after `git fetch origin` (99 files, +3625/−30). Draft PR mmlabs-online/mail-service#18.

### Checks (run by reviewer)
- `make check` (ruff check, `ruff format --check`, `mypy app`, pytest), run in the worktree with its `.venv`: exit 0. Ruff: "All checks passed!", "99 files already formatted". Mypy: "Success: no issues found in 41 source files". Pytest: **`755 passed, 1 xfailed`**. This matches impl-log exactly. The xfail is MAIL-009's known gap (spaceM#91).
- `docker build .`: I could not run it locally because this environment has no Docker daemon (`docker info` exit 1). CI ran it on the same SHA: GitHub check-runs for `2f6a251` show `docker` success, `check` success and `tier` success. The diff does not touch `Dockerfile`, `pyproject.toml` or `uv.lock`, and `COPY templates ./templates` picks up the new templates.
- TS reference reproduction:
  - I extracted `mkcases.py` and `gen.mjs` verbatim from impl-log into a scratch dir and ran them against a scratch copy of `template.ts`. The calechip checkout is at `47bbdd0b72714d59843e2589c412fb940a36f95d` with a clean tree, the same SHA as `SOURCE.txt`. Node is v22.23.5.
  - `mkcases.py` reproduces `cases.json` byte-for-byte.
  - `gen.mjs` reproduces all 51 generated files byte-for-byte (`cmp`): 16 cases × 3 files, plus `verdicts.json` and `dates.json`. `SOURCE.txt` is hand-written, as the log says.
  - `verdicts.json` has 11 `rejected` and 4 `accepted` cases (`id_not_uuid`, `location_domain`, `name_with_domain`, `location_meeting_link`). All 15 get a 422 here.

### Mutation check
I ran this in a throwaway copy (`git archive HEAD | tar -x -C /tmp/claude-0/s/800010598047/scratchpad/rv7`, `git init`, worktree `.venv`). I applied one mutation at a time, ran the full pytest suite, and reverted with `git checkout`. The worktree was never touched. Baseline in the copy: 755 passed, 1 xfailed.

| # | Mutation | Result | Killing tests |
|---|---|---|---|
| M1 | Walker: `^` anchor no longer required | KILLED | `test_identifier.py::test_identifier_misdefined_refused[unanchored_start]` |
| M2 | Walker: `$` anchor no longer required | KILLED | `test_identifier_misdefined_refused[unanchored_end]` |
| M3 | Walker: `max_length` no longer required | KILLED | `test_identifier_misdefined_refused[without_max_length]` |
| M4 | Walker identifier branch accepts with no checks | KILLED | `test_identifier_misdefined_refused` (10 params) |
| M5 | Walker: PlainText + Identifier combination allowed | SURVIVED (equivalent) | PlainText always carries `strip_whitespace=True`, so the strip rule refuses it anyway (`[plain_text_marker]` still passes) |
| M6 | Walker: `strip_whitespace` allowed | KILLED | `test_identifier_misdefined_refused[strip_whitespace]` |
| M7 | Walker: non-ASCII pattern allowed | KILLED | `test_identifier_misdefined_refused[non_ascii_pattern]` |
| M8 | `EventId` pattern accepts uppercase hex | KILLED | `test_calechip_types.py::test_bad_event_id_422` |
| M9 | `OrgCode` pattern allows `.` and `/` | KILLED | `test_bad_org_code_422`, `test_calechip_parity.py::test_we_reject_what_ts_rejects` |
| M10 | `event.location` swapped from PlainText to a permissive Identifier (`^.*$`, 256) | KILLED | `test_plain_text_rejections_422`, `test_location_blank_or_absent_no_row`, `test_matches_ts_reference`, `test_we_reject_what_ts_rejects` |
| M11 | `event.name` swapped from PlainText to a permissive Identifier | KILLED | `test_plain_text_rejections_422`, `test_blank_names_422`, `test_we_reject_what_ts_rejects` |
| M12 | `actor_name` swapped from PlainText to a permissive Identifier | KILLED | `test_plain_text_rejections_422`, `test_blank_names_422` |
| M12b | `recipient_name` swapped from PlainText to a permissive Identifier | KILLED | `test_plain_text_rejections_422`, `test_blank_names_422`, `test_we_reject_what_ts_rejects` |
| M13 | `Name` blank check (`_not_blank`) removed | KILLED | `test_blank_names_422`, `test_we_reject_what_ts_rejects` |
| M14 | `=?` removed from `_LINKISH` | KILLED | `test_calechip_types.py::test_plain_text_rejections_422` (`=?utf-8?…` ×2), plus `test_plain_text.py`, `test_simap_device_assign.py` |
| M15 | `app_url` picks the last origin instead of the first | KILLED | `test_render_context.py::test_app_url[only_first_entry, none_when_first_is_bad]` |
| M16 | `app_url` skips `parse_origin` | KILLED | `test_app_url` (4 params: no scheme / path / userinfo / empty) |
| M17 | `app_url` keeps the trailing `/` | KILLED | `test_app_url[strips_slash]` |
| M18 | No 503 when no origin (renders with `None`) | KILLED | `test_no_origin_is_503`, `test_preview_503_without_origin`, `test_no_origin_is_503_after_validation` |
| M19 | Context hook gets a different URL than the configured origin | KILLED | `test_matches_ts_reference`, `test_golden`, `test_app_url_never_from_data`, `test_links_without_org`, `test_context_hook_gets_validated_model_and_url` |
| M20 | `org_code` not percent-encoded | KILLED | `test_calechip_format.py::test_event_links_encode_segments` |
| M21 | `event_id` not percent-encoded | KILLED | `test_event_links_encode_segments` |
| M22 | `profile_url` ignores the org base | KILLED | `test_event_links_with_org`, `test_matches_ts_reference`, `test_golden` |
| M23 | `quote(event_id)` keeps `/` (default `safe`) | KILLED | `test_event_links_encode_segments` |
| M24 | Cross-year separator unspaced | KILLED | `test_format_dates_branches`, `test_dates_match_ts_table`, `test_matches_ts_reference` |
| M25 | Same-month range uses the wrong month | KILLED | `test_format_dates_branches`, `test_dates_match_ts_table`, `test_matches_ts_reference`, `test_golden` |
| M26 | Weekday index is Monday = 0 | KILLED | `test_weekdays`, `test_dates_match_ts_table`, `test_matches_ts_reference`, `test_golden` |
| M27 | Day is zero-padded | KILLED | `test_format_dates_branches`, `test_dates_match_ts_table`, `test_matches_ts_reference` |
| M28 | Subject constant changed (`declined` to `rejected`) | KILLED | `test_matches_ts_reference`, `test_golden` |
| M29 | Subject whitespace not collapsed | KILLED | `test_message.py::test_subject_crlf_backstop_collapsed` |
| M31 | `MailData` `extra="ignore"` | KILLED | `RegistryError` at import (walker: "must keep extra='forbid'"), so the whole suite fails |
| M36 | `CalechipEventData` overrides `extra="ignore"` | KILLED | `RegistryError` at import (walker) |
| M37 | `EventInfo` overrides `extra="ignore"` | KILLED | `RegistryError` at import (walker) |
| M38 | `OrgCode` pattern becomes `^…?|.*$` (top-level alternation) | KILLED | `test_bad_org_code_422`, `test_we_reject_what_ts_rejects`, `test_no_origin_is_503`. The value tests catch it, but the **walker accepted it** (see Issue 1). |
| M32 | `end_before_start` uses `<=` | KILLED | `test_matches_ts_reference` (12 cases) |
| M33 | `end_before_start` removed | KILLED | `test_end_before_start_422`, `test_we_reject_what_ts_rejects` |
| M34 | HTML `Where` row shown when location is blank | KILLED | `test_location_blank_or_absent_no_row`, `test_matches_ts_reference` |
| M35 | Text location line shown when location is blank | KILLED | `test_location_blank_or_absent_no_row`, `test_matches_ts_reference` |
| M39 | `_computed` (extra) also passed to the subject render | **SURVIVED** | none (Issue 4) |
| M40 | `location` cap 500 → 1000 | **SURVIVED** | none (Issue 3) |
| M41 | `recipient_name` cap 200 → 1000 | **SURVIVED** | none (Issue 3) |

Totals:
- 40 mutants: 36 killed, 1 equivalent (M5), 3 survived (M39, M40, M41).
- M30 was a malformed duplicate of M39 and is discarded.
- About M10 to M12b: these swaps **pass registration**. A free-text field declared as `Identifier` with `^.*$` bypasses PlainText at the walker. Only the value tests catch it (Issue 1).

### Acceptance criteria
- [x] **AC1:** each of the 5 types matches `renderEventEmail` (subject and text byte-equal, HTML after the 2-rule normaliser).
  - Evidence: `test_calechip_parity.py::test_matches_ts_reference` passes for all 16 valid cases.
  - The TS outputs reproduce byte-for-byte (above).
  - `test_normalise_html_rules` pins the two rules: a space-only gap and text containing a newline are not normalised.
  - **Pending, for the orchestrator:** the PR #18 body does not yet contain the allowed-diff list ("Full body after PASS"). It must be copied from impl-log "Allowed diffs (copy into the PR)" before merge.
- [x] **AC2:** data `template.ts` rejects gets a 422.
  - Evidence: `test_we_reject_what_ts_rejects` covers all 15 invalid cases (11 TS-rejected and 4 stricter here), with `status_code == 422`.
  - `test_ts_verdicts_cover_every_invalid_case` and the schema tests in `test_calechip_types.py` (missing, blank, dates, org_code, event id, location type, extra keys) also pass.
- [x] **AC3:** dates match.
  - Evidence: `test_dates_match_ts_table` passes with 38 TS-generated pairs (I regenerated and diffed them), plus `test_format_dates_branches` and `test_weekdays`.
  - The pure functions are in `app/registry/calechip_format.py:31-56`, and mutants M24 to M27 are killed.
- [x] **AC4:** links come from the app URL and `org_code`.
  - Evidence: `test_event_links_with_org`, `test_event_links_without_org`, `test_event_links_encode_segments`, `test_links_without_org`, `test_app_url_never_from_data`, `test_no_origin_is_503`, `test_preview_503_without_origin`, and the parity cases `created_no_org` and `created_org_null`.
  - Code: `app/render/links.py:29-37` and `app/render/compose.py:46-52`.
- [x] **AC5:** R3, five registry entries with goldens under the default-deny walker.
  - Evidence: `test_registered_in_all_types` and `test_golden[×5]`. `tests/test_startup.py` is green, and `app/registry/__init__.py` changes by one import and one tuple entry.
- [ ] **AC6:** the identifier leaf type is default-deny ("an identifier without an anchored ASCII pattern and a max_length is refused at registration"). **FAILED**, see Issue 1: an unanchored alternation (`^a|.*$`) registers, and identifier values are not ASCII-checked (D10 "ASCII only").
- [x] **AC7:** R1, a 422 carries field paths only.
  - Evidence: `test_422_details_have_no_values` puts a sentinel in every field and checks `details`, `str(exc)` and caplog at DEBUG.
  - `ServiceUnavailableError("Mail type is not configured")` carries no details (`test_no_origin_is_503_after_validation` asserts `details is None`).
- [x] **AC8:** existing behaviour stays green. Evidence: `make check` passes (755 passed, 1 xfailed), and CI `docker` succeeded on `2f6a251`. `CALECHIP_EXAMPLE_NOTICE.html` was regenerated for the new shell, and its escaping is intact (`&lt;script&gt;`, `&#34;`).

**Ming verification after merge** (for the PR body):
- Open each of the 5 types in a real mail client via Mailpit (`MAIL_TRANSPORT=mailpit`, `/v1/preview` or a send) and compare with a mail calechip sends today.
- Before calechip P6a: confirm calechip's production `APP_URL` is a bare origin, and run the plan Q3 read-only measurement (names and locations that PlainText or the caps refuse).

**Plan adaptations (impl-log):**
1. `_subject` from MAIL-008: OK.
2. No inline assets for the calechip layout: OK.
3. Fixture not moved to `mmlabs`: OK. The calechip shell uses only `_subject`; the diff is smaller and documented.
4. `__init__` tuple: OK.
5. `Name = Annotated[PlainText, AfterValidator(_not_blank)]`: correct and necessary, since `min_length` runs before the strip. The after-mode validator is allowed by the walker, and M13 is killed.
6. `event_context` lives in `calechip.py`: OK.
7. `=?` comes from main: OK, and M14 is killed by calechip tests.
8. OpenAPI 503 not listed: acceptable as a follow-up.
9. Template whitespace: OK, parity proves it.
10. 38 date pairs: OK.

**Allowed diffs, judged one by one:**
- 1, 2: HTML `&#34;` and newlines between tags. Accepted. They are semantically identical, and the normaliser is minimal and pinned by tests.
- 3: subject whitespace collapse. Accepted. It is header safety from MAIL-008.
- 4: NFKC and strip. Accepted. D5 requires it.
- 5: stricter than TS (PlainText, caps, lowercase UUID, Identifier no-normalise, `extra="forbid"`). Accepted per D5, D10 and plan Q4/Q5. The caps are untested (Issue 3).
- 6: looser than TS.
  - Absent `location`: accepted (spec §5 `location?`).
  - Lax `date` (unix int, `T00:00:00`): accepted (plan Q8).
  - Years 0001-0099 are accepted where TS refuses them. This one is new, not in the approved plan. It is harmless (the date renders as `1 Jan 1`, there is no injection surface, and calechip's DB never sends it), but it must be in the PR list. It is in the impl-log list, so the orchestrator should carry it over.
- 7: 503 when no origin. Accepted per the plan and security F7.
- 8: request mapping. Accepted.

### Issues
#### Issue 1 — 🔴 blocker — security / D10 default-deny (AC6)
- **Where**: `app/registry/model.py:82-98` (`_check_identifier`, check at l.92) and `app/mail/identifier.py:16-32`.
- **Expected**: D10 says: "`Identifier`: ASCII only, an anchored full-match pattern and `max_length` are both required … The registry walker refuses an `Identifier` without a pattern." AC6: "An identifier without an anchored ASCII pattern and a `max_length` is refused at registration." This is the guard that MAIL-007b's `guest_token` will rely on.
- **Actual**: I verified both gaps with a scratch probe that called `build_registry` with a fake type.
  1. Anchoring is only `p.startswith("^") and p.endswith("$")`. A top-level alternation such as `^a|.*$` passes and **registers**, and the field then accepts `../x/évil`. The anchors do not span the alternation, so the pattern is not a full match.
  2. Only the **pattern text** must be ASCII. The value is never checked. With `^\d+$` or `^\w+$` (ASCII pattern text, but Unicode classes in pydantic's Rust regex) the type registers and accepts `١٢٣` and `ＡＢ`. With `^.+$` it accepts anything on one line, including non-ASCII text.

  Together these make `Identifier` an escape hatch from PlainText: mutants M10 to M12b, which declare free-text fields as `Identifier(^.*$)`, all pass registration. The calechip patterns themselves are correct and safe today (explicit ASCII classes, no `|`), so this is a guard defect, not a live leak.
- **Fix instruction**:
  1. In `app/mail/identifier.py`, add a `__get_pydantic_core_schema__(self, source, handler)` to `_IdentifierMarker`. It returns `core_schema.no_info_after_validator_function(_ascii_only, handler(source))`. `_ascii_only(value: str) -> str` raises `PydanticCustomError("identifier_not_ascii", "Must be ASCII")` when `not value.isascii()` and otherwise returns the value. Keep the existing JSON-schema hook. This is an after-mode check, so the walker's validator rule is unaffected.
  2. In `_check_identifier`, also refuse a pattern that:
     - contains `|`;
     - contains `(?` that is not immediately followed by `:` (inline flags such as `(?m)` would let `$` match before a newline);
     - ends with an escaped `\$`.

     The calechip patterns and a 64-char token pattern have none of these. Keep the error message unchanged.
  3. Add params to `tests/test_identifier.py::test_identifier_misdefined_refused`: `alternation` (`^a|.*$`), `inline_flag` (`^(?m)[a-z]+$`) and `escaped_dollar` (`^[a-z]+\$`).
  4. Add a test `test_identifier_value_must_be_ascii`: a model with `Annotated[str, StringConstraints(pattern=r"^\w+$", max_length=8), IDENTIFIER]` registers, `"abc"` validates, and `"١٢٣"` and `"ＡＢ"` raise `ValidationError` with type `identifier_not_ascii`.
  5. Re-run `make check`.

#### Issue 2 — 🟡 should-fix — plan deviation, not logged (render engine, MAIL-008 hotspot)
- **Where**: `app/render/env.py:53`.
- **Expected**: plan row for `app/render/env.py`: "Assert that no `extra` key collides with a data key or `_subject`."
- **Actual**: there is no assertion, and impl-log does not mention it. `body = {"_subject": line, **(extra or {})}` lets an `extra` key `_subject` silently override the `<title>` value. A collision with a data key or `_content_template` surfaces only as a bare `TypeError` from duplicate kwargs.
- **Fix instruction**: before building `body`, add `if extra and (clash := set(extra) & (set(context) | {"_subject", "_content_template"})): raise ValueError(f"extra keys collide: {sorted(clash)}")`. This prints key names only, never values. Then build `body = {**(extra or {}), "_subject": line}`. Add `test_render_context.py::test_extra_key_collision_refused`: call `Renderer.render(..., extra={"_subject": "x"})` directly and expect `ValueError`.

#### Issue 3 — 🟡 should-fix — tests, allowed diff 5 (length caps) untested
- **Where**: `app/registry/calechip.py:45,49,58-59`; `tests/test_calechip_types.py` has no length test.
- **Expected**: the Q4 caps (names 200, event name 500, location 500) are a listed "stricter than TS" allowed diff, so a test should pin them.
- **Actual**: mutants M40 (location 500 → 1000) and M41 (recipient 200 → 1000) survive the full suite. The caps work today (probe: location 501 gives `too_long`, event name 501 and recipient 201 give `string_too_long`), but nothing guards them.
- **Fix instruction**: add `test_length_caps_422`, parametrized over (`recipient_name`, 200), (`actor_name`, 200), (`event__name`, 500), (`event__location`, 500). For each, `"x" * cap` renders, and `"x" * (cap + 1)` gives a 422 whose first reason is in `{"string_too_long", "too_long"}` and whose field is the matching `data.…` path.

#### Issue 4 — 🟡 should-fix — vacuous test
- **Where**: `tests/test_render_context.py:104-105` (`test_computed_not_in_subject`).
- **Expected**: the test proves `_computed` never reaches the subject context. That is the design property in `env.py`'s docstring and the plan.
- **Actual**: the fake subject is `"Hi {{ name }}"`, which never references `_computed`, so passing `extra` into the subject render (mutant M39) survives.
- **Fix instruction**: add a third fake type to the `ctx_registry` fixture with `subject="Hi {{ _computed.link }}"` and `context=_context`. Assert that composing it raises `jinja2.exceptions.UndefinedError` (StrictUndefined), and keep the existing assertion.

### Rules (CLAUDE.md)
- R1: no violations. Details carry field paths only (tested), the 503 has no details, and compose adds no logging.
- R3: met (5 entries, 5 Python goldens and 16 TS-reference cases).
- R4: autoescape is on for HTML, and the subject and text are unescaped as designed. Links are built in Python with `quote(safe="")` from the configured origin only. There is no `|safe` or `Markup` (`test_template_guard.py` is green), and `<title>` is escaped (`test_subject_not_html_escaped_html_title_escaped`).
- R6: no new config key (Q1 default).
- R8: calechip-side items are listed as follow-ups, not changed here.
- D10: violated, see Issue 1.

### Blockers from review agents
None reported to me (the orchestrator fills this in from `security-review.md`).

### Nits (do not block)
- The test is named `test_we_reject_what_ts_rejects`; the plan says `test_ts_rejects_we_reject`. Its content is stronger than planned (it covers all 15 invalid cases), so keep it and note the rename in impl-log.
- In `_check_identifier` (`model.py:89`), the `is_plain_text(metadata)` check is redundant: PlainText's `strip_whitespace=True` already trips the strip rule (mutant M5 is equivalent). Keeping it as belt and braces is fine, but a one-line comment would explain why it can never be the deciding condition.
- `ticket.md`: `PR` still reads `—` although draft PR #18 exists, and `Attempts` is `0`. Update both at the next state change.
- impl-log "Allowed diffs" item 6 adds "years 0001-0099 accepted", which is not in the approved plan's list. Make sure the PR body carries it.

### Follow-ups (out of scope)
- `/v1/preview` OpenAPI `responses` should list 503 `service_unavailable` (router not in this plan). Open a `debt` issue with label `project:mail-service`.
- A 422 `details[].field` echoes an unknown key name sent by the caller. This is existing engine behaviour, but it is caller-controlled text in an error body; check it against R1 in a separate ticket. Open a `debt` issue.
- MAIL-006: keep "first `MAIL_APP_ORIGINS["calechip"]` entry = canonical app URL" if the origins source changes (A5).
- Before calechip P6a: production `APP_URL` bare-origin check and the Q3 measurement (Ming).
- MAIL-007b: reuse the hardened `Identifier` (after Issue 1) for `guest_token`.
- MAIL-004 note (plan, for 007b): the idempotency store keeps a body hash, never the body.

Scratch artifacts (not in the repo): the mutation runner and its results are in `/tmp/claude-0/s/800010598047/scratchpad/mut/run.py` and `/tmp/claude-0/s/800010598047/scratchpad/mut/out.tsv`. The TS regeneration is in `/tmp/claude-0/s/800010598047/scratchpad/tsgen/`, and the walker probe is `/tmp/claude-0/s/800010598047/scratchpad/probe.py`. Nothing in the worktree was edited, committed or pushed.
