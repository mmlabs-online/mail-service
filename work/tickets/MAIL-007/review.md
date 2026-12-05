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



## Attempt 2 — 2026-12-05
Verdict: REWORK

Scope: MAIL-007a, rework 1. Branch `ticket/MAIL-007` at `e95acd6`. After `git fetch origin` and `git pull` ("Already up to date"), HEAD is `e95acd6`, the same as `origin/ticket/MAIL-007`. I reviewed the rework commits `git log da3f9d5..HEAD` (`f5b34b4`, `19e51df`, `d7d13d6`, `6e59b88`, `08d94fe`, `ea8b7a5`, plus the merge `e95acd6`). I also re-checked the whole diff `origin/main...HEAD` (102 files, +4246/−38) for regressions. Draft PR mmlabs-online/mail-service#18.

**Summary.** All four Attempt-1 issues and appsec F1 and F2 are fixed in substance, and no regressions turned up. M39, M40 and M41 are now killed, and every walker escape is refused when the type registers. The verdict is still REWORK, for three reasons:
- The new `re.fullmatch` adds a crash path: a pattern that passes the walker can raise `re.error` on every request.
- The printable-character guard in the Identifier check has no test that fails without it.
- The guard that F1's fix list names explicitly (`origin == f"{scheme}://{netloc}"`) has no test that fails without it.

All three fixes are small (about 5 lines of code and 5 test params).

### Checks (run by reviewer)
- `make check` in the worktree: exit 0.
  - Ruff: "All checks passed!" and "99 files already formatted".
  - Mypy: "Success: no issues found in 41 source files".
  - Pytest: **`808 passed, 1 xfailed`**. This matches impl-log exactly. The xfail is the known MAIL-009 gap.
- `docker build .`: I could not run it here (no Docker daemon). The GitHub check-runs for `e95acd6` show `docker` success, `check` success and `tier` success.

### Attempt-1 issues and appsec findings

| Item | Status | Evidence |
|---|---|---|
| Issue 1 (🔴, D10/AC6) | Fixed, but there is a new defect (Issue 1 below) and a test gap (Issue 2 below) | Values are now ASCII-checked: `identifier.py:18-31`, `test_identifier_value_must_be_ascii`. The walker refuses `\|`, inline flags and `\$` (`model.py:95`, params `alternation`, `inline_flag` and `escaped_dollar`). Mutants W1, W2, W3, I1 and I5 are killed. |
| Issue 2 (🟡, `extra` collisions) | Fixed | `env.py:52-55`. `test_extra_key_collision_refused` has 3 params. E1, E2 and E3 are killed, and the test never sees the value (`SECRET-value` is asserted absent). |
| Issue 3 (🟡, caps untested) | Fixed | `test_length_caps_422` has 4 params. M40 and M41 are killed. |
| Issue 4 (🟡, vacuous test) | Fixed | The `CALECHIP_LEAKY` type and `UndefinedError` assertion: M39 is killed by `test_computed_not_in_subject`. |
| Appsec F1 (canonical origin) | Fixed, with one test gap (Issue 3 below) | `links.py:32-74`. `app_url` now builds the URL from the parsed key, never the raw string (P11 killed). Every string in F1's table is in `BAD_CANONICAL_ORIGINS` and is tested at both the config gate and `app_url`. |
| Appsec F2 (walker checks pattern text) | Fixed, as planned for this ticket | The marker carries its own after-mode check, so it is always present when the marker is. Inline flags, `\|` and `\$` are refused. The broad patterns `^.*$` and `^[^x]+$` still register by design (judging pattern tightness stays a review matter). Their values are now limited to printable ASCII without whitespace. See Follow-ups. |

### The marker-order caveat (`IDENTIFIER` before `StringConstraints`)
**Ruling: this is not a D10 gap. The walker does not need to enforce marker order.**

Evidence: a probe on `Annotated[str, IDENTIFIER, StringConstraints(pattern=r"^[a-z]+$", max_length=8)]`:
- It registers.
- The pattern is still enforced. Pydantic adds it as a chain step on the Rust-regex `str` schema, so `ABC` gives `string_pattern_mismatch`.
- The marker's check still runs: `abc\n`, `a b` and `١٢٣` give `identifier_invalid`.

Why the full match holds anyway:
- Rust `$` without the `m` flag matches only at the end of the input.
- The walker refuses `|`, inline flags and `\$`.
- So for an ASCII value with no whitespace, pydantic's own match already is the anchored full match that D10 requires, whichever order the markers are in.

The Python `re.fullmatch` is therefore redundant in **both** orders:
- Mutant I3 (fullmatch removed) and mutant I4 (`fullmatch` changed to `match`) both survive. They are equivalent mutants, not test gaps.
- Its only observable effects are bad ones, which is what Issue 1 is about.

### Mutation check
I ran this in a throwaway copy (`git archive HEAD` into `/tmp/claude-0/s/800010598047/scratchpad/rv7b`, then `git init`, with a symlink to the worktree's `.venv`; `app` imports from the copy). I applied one mutation at a time, ran the full pytest suite, and reverted with `git checkout`. The worktree was never touched. Baseline in the copy: 808 passed, 1 xfailed.
- Runner: `/tmp/claude-0/s/800010598047/scratchpad/probes7b/mut.py`
- Results: `/tmp/claude-0/s/800010598047/scratchpad/probes7b/mut.out`

| # | Mutation | Result | Killing tests |
|---|---|---|---|
| M39 | `extra` passed to the subject render | KILLED | `test_computed_not_in_subject`, `test_extra_key_collision_refused[name]` |
| M40 | `location` cap 500 → 1000 | KILLED | `test_length_caps_422[event__location-500]` |
| M41 | `recipient_name` cap 200 → 1000 | KILLED | `test_length_caps_422[recipient_name-200]` |
| M10 | `event.location` declared as `Identifier(^.*$, 256)` | KILLED (it still registers) | 51 tests: `test_matches_ts_reference[*]`, `test_plain_text_rejections_422`, … (values with spaces now give `identifier_invalid`) |
| M11 | `event.name` declared as `Identifier(^.*$)` | KILLED (registers) | 63 tests, including parity and `test_blank_names_422` |
| M12 | `actor_name` declared as `Identifier(^.*$)` | KILLED (registers) | 90 tests |
| M12b | `recipient_name` declared as `Identifier(^.*$)` | KILLED (registers) | 94 tests |
| M38 | `OrgCode` pattern `^…?\|.*$` | KILLED **by the walker** | `RegistryError` at import (collection fails) |
| M38b | `OrgCode` pattern `^(?i)…$` | KILLED by the walker | `RegistryError` at import |
| M38c | `OrgCode` pattern `^…\$` | KILLED by the walker | `RegistryError` at import |
| M38d | `OrgCode` pattern `^.+$` | KILLED (registers) | `test_bad_org_code_422[*]` ×6, `test_we_reject_what_ts_rejects[org_code_*]` ×3, `test_no_origin_is_503` |
| M38e | `OrgCode` pattern `^[^x]+$` | KILLED (registers) | same as M38d (9 tests) |
| I1 | Identifier check: `isascii` removed | KILLED | `test_identifier_value_must_be_ascii`, `test_identifier_loose_class_still_refuses_space_and_newline` |
| I2 | Identifier check: the whole printable/whitespace check removed | KILLED | `test_identifier_loose_class_still_refuses_space_and_newline` |
| I2a | Identifier check: only `not ch.isprintable()` removed (whitespace check kept) | **SURVIVED** | none (Issue 2) |
| I2b | Identifier check: only `ch.isspace()` removed | KILLED | `test_identifier_loose_class_still_refuses_space_and_newline` |
| I3 | Identifier check: fullmatch removed | SURVIVED (equivalent) | see the marker-order ruling above |
| I4 | Identifier check: `fullmatch` → `match` | SURVIVED (equivalent) | same |
| I5 | Marker returns the bare schema (no check at all) | KILLED | `test_identifier_value_must_be_ascii`, `test_identifier_loose_class_…` |
| W1 | Walker: `\|` refusal removed | KILLED | `test_identifier_misdefined_refused[alternation]` |
| W2 | Walker: `(?` refusal removed | KILLED | `test_identifier_misdefined_refused[inline_flag]` |
| W3 | Walker: `\$` refusal removed | KILLED | `test_identifier_misdefined_refused[escaped_dollar]` |
| P1 | `parse_origin`: `isascii` removed | SURVIVED (equivalent) | Non-ASCII hosts fail `_HOST_RE`. Python 3.12's `.port` refuses non-ASCII digits (`:٤٤٣` gives None). |
| P2 | `parse_origin`: whitespace/printable check removed | SURVIVED (equivalent) | `urlsplit` strips `\t\n` and leading spaces, so the `scheme://netloc` equality check (l.49) catches them. Other whitespace fails `_HOST_RE`. |
| P3 | `parse_origin`: `_valid_host` removed | KILLED | 12 tests: `test_app_origins_bad_origin_rejected[…\\.calechip…, -a…, …"onmouseover, <x>, trailing dot, %25eth0]`, `test_app_url[none_bad_0,6,7,13,14,15]` |
| P4 | `_valid_host`: `%` (IPv6 zone id) refusal removed | KILLED | `test_app_origins_bad_origin_rejected[https://[::1%25eth0]]`, `test_app_url[none_bad_15]` |
| P5 | `_valid_host`: `ip_address` check removed | SURVIVED (equivalent on Python 3.12) | `urlsplit` already raises on `[nope]`. Keep it as defence in depth. |
| P6 | `parse_origin`: `port == 0` refusal removed | KILLED | `…[https://calechip.example.test:0]`, `test_app_url[none_bad_10]` |
| P7 | `parse_origin`: `origin != f"{scheme}://{netloc}"` check removed | **SURVIVED** | none (Issue 3). `https://x.test?`, `https://x.test#` and `HTTPS://x.test` are then accepted. |
| P8 | `parse_origin`: `"@" in netloc` removed | SURVIVED (equivalent) | The username/password check already catches `@`. |
| P9 | `parse_origin`: empty-port refusal removed | KILLED | `…[https://calechip.example.test:]`, `test_app_url[none_bad_12]` |
| P10 | `parse_origin`: `.lower()` removed | SURVIVED (equivalent) | `urlsplit().hostname` is already lowercase. |
| P11 | `app_url` returns the raw input | KILLED | `test_app_url[canonical_lowercase_default_port]` |
| P12 | `app_url` always appends `:port` | KILLED | 28 tests (parity, goldens, `test_app_url`) |
| E1 | `env.py` collision check removed | KILLED | `test_extra_key_collision_refused[_subject, _content_template, name]` |
| E2 | Collision set without data keys | KILLED | `test_extra_key_collision_refused[name]` |
| E3 | Collision set without `_subject` | KILLED | `test_extra_key_collision_refused[_subject]` |

Totals:
- 37 mutants: 28 killed, 7 survived as equivalent (I3, I4, P1, P2, P5, P8, P10), and 2 survived as real test gaps (I2a, P7).
- Every walker escape (`|`, inline flag, `\$`) is now refused at registration.
- The free-text-as-`Identifier(^.*$)` swaps (M10 to M12b) still register. The anchored `^.*$` is allowed by design. The value check now refuses spaces, so text with spaces can no longer slip through this way.

### Acceptance criteria
- [x] AC1 to AC5, AC7 and AC8: no change since Attempt 1. The rework left goldens, templates and calechip models untouched. `test_matches_ts_reference` (16 cases), `test_golden[×5]`, `test_dates_match_ts_table`, `test_event_links_*` and `test_422_details_have_no_values` all pass, and the full suite is green (808 passed).
- [x] AC6: an identifier without an anchored ASCII pattern and a `max_length` is refused at registration.
  - Evidence: `test_identifier_misdefined_refused` (13 params), and M38, M38b and M38c are refused at import.
  - The value is ASCII-only (D10): `test_identifier_value_must_be_ascii`.
  - The criterion holds. Issue 1 is a robustness defect in the guard the rework added, not a hole in AC6.
- **Pending, for the orchestrator (from Attempt 1, still open):** copy the allowed-diff list into the PR #18 body. It must include "years 0001-0099 accepted".

**Ming verification after merge** (for the PR body):
- Open each of the 5 types in a real mail client via Mailpit and compare with a mail calechip sends today.
- Before calechip P6a: the production `APP_URL` bare-origin check and the Q3 measurement.
- **New:** `parse_origin` is now stricter, and the config gate uses it for **every** app (simap too). Before deploying, confirm that every staging and production `MAIL_APP_ORIGINS` entry is canonical: an ASCII DNS host, no `_`, no trailing dot, no `?` or `#`, no path. Otherwise the service refuses to start.

### Issues
#### Issue 1 — 🟡 should-fix — the D10 guard lets through patterns that crash at request time (introduced by this rework)
- **Where**: `app/mail/identifier.py:24` (`re.fullmatch(pattern, value)`) and `app/registry/model.py:89-98` (`_check_identifier`).
- **Expected**: R3/AC6 say a type is "checked when it is registered". A type that passes the walker should validate its values and return a 422 for bad ones, never crash.
- **Actual**: the field pattern is enforced twice:
  - by pydantic's Rust regex, which checks the pattern syntax when the model class is built;
  - by Python `re.fullmatch` in the marker check, which compiles the pattern lazily at the first request.

  A pattern that Rust accepts and Python refuses passes the walker. Every value then crashes inside validation. Probe: `/tmp/claude-0/s/800010598047/scratchpad/probes7b/engine.py`.
  - `^\p{Ll}+$` registers. `"abc"` and `"a"` then raise `re.error` ("bad escape \p"). `re.error` is not a `ValueError`, so pydantic does not turn it into a 422: it escapes as an unhandled exception (a 500).
  - `^[[:lower:]]+$` registers. Rust reads it as an ASCII class, Python as a different set, so every valid value gets `identifier_invalid`. This fails closed, but it shows that the two engines disagree.

  No current type is affected, because `OrgCode` and `EventId` use plain classes. Given the marker-order ruling above, the fullmatch adds no safety, only this risk.
- **Fix instruction**:
  1. In `_check_identifier`, refuse any pattern that Python `re` cannot compile. Add a helper next to it:
     ```python
     def _compiles(p: str) -> bool:
         try:
             re.compile(p)
         except re.error:
             return False
         return True
     ```
     Then add `or not all(_compiles(p) for p in patterns)` to the condition at `model.py:89-98`, and keep the error message as it is. `re` is already imported in `model.py`. The walker reads patterns from metadata whatever the marker order, so this covers both orders.
  2. Add the param `python_incompatible`, `Annotated[str, StringConstraints(pattern=r"^\p{Ll}+$", max_length=8), IDENTIFIER]`, to `tests/test_identifier.py::test_identifier_misdefined_refused`. It fails without step 1, because the type registers today.
  3. Correct the marker docstring (`identifier.py:39-41`). The fullmatch is defence in depth and is redundant with pydantic's Rust match. When `IDENTIFIER` comes before `StringConstraints`, the fullmatch is skipped, but pydantic still enforces the pattern. (Optional: drop the fullmatch entirely and say so. Either way is acceptable once step 1 is in.)

#### Issue 2 — 🟡 should-fix — tests: the Identifier check's printable-character guard is untested
- **Where**: `app/mail/identifier.py:23`; `tests/test_identifier.py:137-145`.
- **Expected**: F2 fix item 1 says to refuse any character with `not ch.isprintable() or ch.isspace()`. Each half needs a test that fails without it.
- **Actual**: mutant I2a, which drops `not ch.isprintable()`, survives the full suite. The test's values (`a b`, `a\nb`, `a\tb`, `aé`) are all caught by the whitespace or ASCII checks. With a loose pattern such as `^[^x]+$`, control characters like `\x00` and `\x7f` would then validate.
- **Fix instruction**: add `"a\x00b"` and `"a\x7fb"` to the value list in `test_identifier_loose_class_still_refuses_space_and_newline`. Optionally rename the test to `…_refuses_space_control_and_newline`. Both values must give `["identifier_invalid"]`.

#### Issue 3 — 🟡 should-fix — tests: F1's "anything `urlsplit` would strip" guard is untested
- **Where**: `app/render/links.py:49` (`origin != f"{parts.scheme}://{parts.netloc}"`); `tests/test_config.py:197-215` (`BAD_CANONICAL_ORIGINS`).
- **Expected**: F1's fix list names this check explicitly ("catches anything `urlsplit` stripped"). Before the rework, the code refused a trailing `?` or `#` with an explicit check (`origin.endswith(("?", "#"))`). This check now replaces that one.
- **Actual**: mutant P7 (check removed) survives. Without it, `https://x.test?`, `https://x.test#` and `HTTPS://x.test` all pass `parse_origin` and the config gate. The whitespace cases in the list never reach this line, because the earlier check at l.39 refuses them first.
- **Fix instruction**: add `"https://calechip.example.test?"`, `"https://calechip.example.test#"` and `"HTTPS://calechip.example.test"` to `BAD_CANONICAL_ORIGINS`. They then run in both `test_app_origins_bad_origin_rejected` and `test_app_url`. I checked that each one gives `None` with the fix and is accepted without it.

### Rules (CLAUDE.md)
- R1: no violations.
  - The Identifier error is fixed text (`identifier_invalid` / "Invalid identifier"), and `test_identifier_error_never_holds_the_value` covers `str(exc)`, `errors()` and `msg`.
  - The collision `ValueError` carries key names only (tested).
  - The config gate messages carry no origin value (existing sentinel test).
- R3: met. Issue 1 is a robustness gap in the registration check for a future type.
- R4: links are built from the canonical parsed origin only (P11 killed). Autoescape is unchanged.
- D10: met, see AC6 and the marker-order ruling.
- Scope:
  - Rework files: `identifier.py`, `model.py`, `env.py` and `links.py` are plan files. `tests/test_config.py` is not in the plan's file list, but the change is test-only and justified by F1 in the rework table.
  - `work/batches` and `work/backlog.md` diffs come from the merge with `main` or are state updates.
  - No out-of-plan `app/` file.

### Blockers from review agents
None. Appsec F1 and F2 were 🟡 and are addressed above. The orchestrator fills this in from `security-review.md`.

### Nits (do not block)
- impl-log says "No out-of-plan files". Name `tests/test_config.py` and the stricter `parse_origin`, which now affects the config gate for every app, under Out-of-plan files, and note the startup impact.
- `links.py:51`: `"@" in parts.netloc` is redundant with the userinfo check (P8). `links.py:46`: `.lower()` is redundant, because `urlsplit().hostname` is already lowercase (P10). Both are harmless; keep or drop them.
- `https://x.test:0443` is accepted and serialised as `https://x.test`. This is harmless, since the output is canonical.
- Attempt-1 nits are resolved: `ticket.md` now has the PR link and `Attempts 1`, and the belt-and-braces comment was added at `model.py:88`.

### Follow-ups (out of scope)
- F2 remainder, for MAIL-007b (`guest_token`):
  - The walker cannot judge pattern tightness. `^.*$` and `^[^x]+$` still register and accept `../?#@`.
  - Either give the token pattern an explicit class (for example `^[A-Za-z0-9_-]{64}$`) and percent-encode it in links, or decide with appsec whether `_check_identifier` should also refuse an unescaped `.`, `[^`, `\S`, `\W` and `\D`.
  - Record this in the MAIL-007b plan.
- The walker allows an `AfterValidator` placed after `IDENTIFIER` (or after PlainText). Such a validator can rewrite the value after the checks: the probe turned `abc` into `abc/../é\n`.
  - This is the existing design for after-mode validators, and it is trusted to code review.
  - Open a `debt` issue (label `project:mail-service`) to consider making the marker check run last, or restricting after-validators on Identifier fields.
- Carried over from Attempt 1, still open:
  - `/v1/preview` OpenAPI should list the 503.
  - The 422 echoes unknown key names (appsec F3).
  - Appsec F4 (log line and `Retry-After` for the 503), F5 (request body cap).
  - MAIL-006: keep the first origin as the app URL.

Scratch artifacts (not in the repo), all under `/tmp/claude-0/s/800010598047/scratchpad/`:
- `probes7b/mut.py` and `probes7b/mut.out`: the mutation runner and its results.
- `probes7b/order.py`: the marker-order and transforming-validator probe.
- `probes7b/engine.py`: the Rust/Python regex mismatch probe.
- `probes7b/origin.py`: the origin canonicalisation probe.
- `check2.log`: the `make check` log.

Nothing in the worktree was edited, committed or pushed. No `.env*` file or anything under `~/.config` was opened.



## Attempt 3 — 2026-12-05
Verdict: PASS

Scope: MAIL-007a, rework 2. Branch `ticket/MAIL-007`. After `git fetch origin` and `git pull`, HEAD is `dbaa08a`, the same as `origin/ticket/MAIL-007`. I reviewed `git log d14b0e0..HEAD`:
- `1394e58` (chore)
- `3d49898` (Issues 1 and 2)
- `e012d84` (Issue 3)
- `b28ce06` (impl-log, State REVIEW)
- the merge `dbaa08a`

I also re-checked the whole diff `origin/main...HEAD` for regressions: 102 files, +4463/−38, of which 95 are outside `work/`. Since Attempt 2, only 4 code or test files changed: `app/mail/identifier.py`, `app/registry/model.py`, `tests/test_config.py` and `tests/test_identifier.py`. The merge `dbaa08a` brought in no code from main. `origin/main` has since moved on to `bb4a62f`, which changes only `work/` files, and `git merge-tree` reports a clean merge. Draft PR mmlabs-online/mail-service#18.

**Summary.** All three Attempt-2 issues are fixed, and each fix has a test that fails without it: mutants C1, I2a and P7 are now killed. I found no regressions and no new blockers. The one test-coverage gap that showed up is minor and goes to Nits: the new `_compiles` refusal now hides the walker's `(?` refusal for global flags, so mutant W2 survives. It does not open a reachable hole.

### Checks (run by reviewer)
- `make check` in the worktree: exit 0.
  - Ruff: "All checks passed!" and "99 files already formatted".
  - Mypy: "Success: no issues found in 41 source files".
  - Pytest: **`815 passed, 1 xfailed`**. This matches impl-log exactly: 808 + 1 identifier param + 6 origin params (3 at the config gate and 3 in `test_app_url`). The xfail is the known MAIL-009 gap.
- `docker build .`: I could not run it here (no Docker daemon). The GitHub check-runs for `dbaa08a` show `docker` success, `check` success and `tier` success.

### Attempt-2 issues

| Item | Status | Evidence |
|---|---|---|
| Issue 1 (🟡, Python/Rust regex mismatch) | Fixed | `model.py:82-87` adds `_compiles`, and `model.py:104` adds `or not all(_compiles(p) for p in patterns)`. The error message is unchanged. The new test param `test_identifier_misdefined_refused[python_incompatible]` (`^\p{Ll}+$`) fails without the refusal (mutant C1 killed). The redundant `re.fullmatch` is gone (`identifier.py:17-21`), and the docstrings now say that pydantic enforces the pattern. The Attempt-2 ruling allowed this. My probe (`/tmp/claude-0/s/800010598047/scratchpad/probes7c/order.py`) confirms it: `^[[:lower:]]+$` now validates correctly, because only Rust matches; `^\p{Ll}+$` is refused at registration. In both marker orders, `ABC` gives `string_pattern_mismatch`, and `abc\n`, `a b` and `١٢٣` are refused. The request-time crash path no longer exists. |
| Issue 2 (🟡, printable guard untested) | Fixed | `tests/test_identifier.py:139-148`: the test is renamed to `…_refuses_space_control_and_newline` and adds the values `"a\x00b"` and `"a\x7fb"`. Mutant I2a is killed. |
| Issue 3 (🟡, `scheme://netloc` guard untested) | Fixed | `tests/test_config.py:215-217` adds `…?`, `…#` and `HTTPS://…`. Mutant P7 is killed by 6 tests: 3 in `test_app_origins_bad_origin_rejected` and `test_app_url[none_bad_17,18,19]`. |
| Nit: out-of-plan files | Fixed | impl-log `## Attempt 2 rework` → "Out-of-plan files" now justifies `tests/test_config.py` and records that `parse_origin` is stricter for every app. |

### Mutation check
I ran this in a throwaway copy: `git archive HEAD` into `/tmp/claude-0/s/800010598047/scratchpad/rv7c`, then `git init`, with a symlink to the worktree's `.venv`. `app` imports from the copy. I applied one mutation at a time, ran the full pytest suite, and reverted with `git checkout`. The worktree was never touched. Baseline in the copy: 815 passed, 1 xfailed.
- Runner: `/tmp/claude-0/s/800010598047/scratchpad/probes7c/mut.py` (adapted from `probes7b/mut.py` for the new `identifier.py`, plus C1).
- Results: `/tmp/claude-0/s/800010598047/scratchpad/probes7c/mut.out`

| # | Mutation | Result | Killing tests |
|---|---|---|---|
| **C1** | New `_compiles` refusal removed | KILLED | `test_identifier_misdefined_refused[python_incompatible]` |
| **I2a** | Only `not ch.isprintable()` removed | KILLED (was SURVIVED) | `test_identifier_loose_class_still_refuses_space_control_and_newline` |
| **P7** | `origin != f"{scheme}://{netloc}"` removed | KILLED (was SURVIVED) | `test_app_origins_bad_origin_rejected[…?, …#, HTTPS://…]`, `test_app_url[none_bad_17,18,19]` |
| I1 | `isascii` removed | KILLED | `test_identifier_value_must_be_ascii`, `…_refuses_space_control_and_newline` |
| I2 | Whole printable/whitespace check removed | KILLED | `…_refuses_space_control_and_newline` |
| I2b | Only `ch.isspace()` removed | KILLED | `…_refuses_space_control_and_newline` |
| I5 | Marker returns the bare schema | KILLED | `test_identifier_value_must_be_ascii`, `…_refuses_space_control_and_newline` |
| W1 | Walker: `\|` refusal removed | KILLED | `test_identifier_misdefined_refused[alternation]` |
| W2 | Walker: `(?` refusal removed | **SURVIVED** (see Nits) | none. `inline_flag` (`^(?m)…`) is now also refused by `_compiles`, because Python 3.12 refuses global flags that are not at the start. |
| W3 | Walker: `\$` refusal removed | KILLED | `test_identifier_misdefined_refused[escaped_dollar]` |
| P3 | `_valid_host` removed | KILLED | 12 tests (config gate and `test_app_url`) |
| P4 | `%` zone-id refusal removed | KILLED | 2 tests |
| P6 | `port == 0` refusal removed | KILLED | 2 tests |
| P9 | Empty-port refusal removed | KILLED | 2 tests |
| P11 | `app_url` returns the raw input | KILLED | `test_app_url[canonical_lowercase_default_port]` |
| P12 | `app_url` always appends `:port` | KILLED | 28 tests |
| P1, P2, P5, P8, P10 | (as in Attempt 2) | SURVIVED (equivalent, unchanged) | see Attempt 2 |
| E1 | `env.py` collision check removed | KILLED | `test_extra_key_collision_refused[_subject, _content_template, name]` |
| E2 / E3 | Collision set without data keys / without `_subject` | KILLED | `[name]` / `[_subject]` |
| M39 | `extra` passed to the subject render | KILLED | `test_computed_not_in_subject`, `test_extra_key_collision_refused[name]` |
| M40 | `location` cap 500 → 1000 | KILLED | `test_length_caps_422[event__location-500]` |
| M41 | `recipient_name` cap 200 → 1000 | KILLED | `test_length_caps_422[recipient_name-200]` |
| M10 / M11 / M12 / M12b | Free-text fields declared as `Identifier(^.*$)` | KILLED (they register) | 51 / 63 / 90 / 94 tests |
| M38 / M38b / M38c | `OrgCode` pattern with `\|.*` / `(?i)` / `\$` | KILLED by the walker | `RegistryError` at import |
| M38d / M38e | `OrgCode` pattern `^.+$` / `^[^x]+$` | KILLED (they register) | 10 / 9 tests (`test_bad_org_code_422`, `test_we_reject_what_ts_rejects[org_code_*]`, `test_no_origin_is_503`) |

Totals: 37 mutants.
- 31 killed.
- 5 survived as equivalent and are unchanged since Attempt 2: P1, P2, P5, P8, P10.
- W2 survived (a nit).
- I3 and I4 no longer apply, because the fullmatch was removed.

### Acceptance criteria
- [x] AC1 to AC5, AC7 and AC8: no change since Attempt 2. Goldens, templates and calechip models are untouched. `test_matches_ts_reference` (16), `test_golden[×5]`, `test_dates_match_ts_table`, `test_event_links_*` and `test_422_details_have_no_values` all pass in the green suite (815 passed).
- [x] AC6: an identifier without an anchored ASCII pattern and a `max_length` is refused at registration.
  - Evidence: `test_identifier_misdefined_refused` (14 params), and M38, M38b and M38c are refused at import.
  - The value is ASCII, printable and has no whitespace: `test_identifier_value_must_be_ascii` and `…_refuses_space_control_and_newline`.
  - The anchored full match holds in both marker orders: the probe above and the Attempt-2 ruling.
- **Pending, for the orchestrator (carried over):** copy the allowed-diff list into the PR #18 body. It must include "years 0001-0099 accepted".

**Ming verification after merge** (for the PR body):
- Open each of the 5 types in a real mail client via Mailpit and compare with a mail calechip sends today.
- Before calechip P6a: the production `APP_URL` bare-origin check and the Q3 measurement.
- Before deploying: the config gate now uses the stricter `parse_origin` for **every** app (simap too). Confirm that every staging and production `MAIL_APP_ORIGINS` entry is canonical: an ASCII DNS host, no `_`, no trailing dot, no `?` or `#`, no path, and a **lowercase scheme**. Otherwise the service refuses to start.

### Issues
None.

### Rules (CLAUDE.md)
No violations found in the rework commits. Scope is within the plan, plus the now-justified `tests/test_config.py`. No High path was added. Error messages are fixed text and never echo values (R1 is kept in `identifier.py:19`). Commit messages carry the ticket prefix.

### Nits (do not block)
- 💭 **W2 is now shadowed by `_compiles`.** `tests/test_identifier.py` `inline_flag` (`^(?m)[a-z]+$`) is also refused by Python's "global flags not at the start" error. So no test fails when the walker's `(?` refusal at `model.py:103` is removed. With that refusal gone, only **scoped** flags would register, such as `^(?i:[a-z]+)$`. Probe: `/tmp/claude-0/s/800010598047/scratchpad/probes7c/w2.py`.
  - With that pattern, `ABC` validates. This loosens how tight the pattern is, but it cannot defeat the anchors: the marker refuses newlines, and `(?m:$)` cannot end the pattern.
  - One-line fix, whenever the file is next touched: add the param `scoped_flag`, `Annotated[str, StringConstraints(pattern=r"^(?i:[a-z]+)$", max_length=8), IDENTIFIER]`, to `test_identifier_misdefined_refused`. It registers without the `(?` refusal and is refused with it.
- 💭 `re.compile` in `_compiles` emits a `FutureWarning` ("Possible nested set") at import for POSIX-class patterns like `^[[:lower:]]+$`. It is harmless, because no current type uses one.

### Follow-ups (carried over, for `debt` issues or MAIL-007b)
- Judging pattern tightness (the broad `^.*$` and `^[^x]+$`, and now scoped flags if the walker ever drops `(?`) stays a code-review matter. Record this in the MAIL-007b plan.
- An `AfterValidator` placed after `IDENTIFIER` can still rewrite the value after the checks. The probe still turns `abc` into `abc/../é\n`. Open a `debt` issue (label `project:mail-service`).
- The `/v1/preview` OpenAPI should list the 503. The 422 echoes unknown key names (appsec F3). Appsec F4 (log line and `Retry-After` for the 503) and F5 (request body cap) are still open. MAIL-006: keep the first origin as the app URL.

Scratch artifacts (not in the repo), all under `/tmp/claude-0/s/800010598047/scratchpad/`:
- `probes7c/mut.py` and `probes7c/mut.out`: the mutation runner and its results.
- `probes7c/order.py`: the marker-order and engine probe.
- `probes7c/w2.py`: the scoped-flag probe.
- `check3.log`: the `make check` log.
- `rv7c/`: the mutation copy.

Nothing in the worktree was edited, committed or pushed. No `.env*` file or anything under `~/.config` was opened.
