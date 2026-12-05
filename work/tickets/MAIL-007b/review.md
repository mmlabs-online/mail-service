

## Attempt 1 — 2026-12-05
Verdict: REWORK

Scope: MAIL-007b, branch `ticket/MAIL-007b` at `27867d3`. I ran `git fetch origin` and reviewed `git diff origin/main...HEAD`: 35 files, +1931/−15. Draft PR mmlabs-online/mail-service#20 (draft, open, mergeable). I wrote nothing in the worktree. `git status` shows one untracked file, `work/tickets/MAIL-007b/security-review.md`, which the appsec agent wrote, not me.

Both 🟡 issues below are small gaps in the tests; the code itself is correct. This project's convention (MAIL-007 Attempt 2) is that 🟡 issues alone mean REWORK, hence the verdict. Both fixes are tests only.

### Checks (run by reviewer)
- `make check` in the worktree: exit 0.
  - ruff: "All checks passed!", "103 files already formatted".
  - mypy: "Success: no issues found in 42 source files".
  - pytest: **956 passed, 1 xfailed**. This matches impl-log exactly.
- `docker build .`: not run locally (no Docker daemon). CI check-runs for `27867d3`: `check` success, `docker` success, `tier` success. The diff does not touch `Dockerfile`, `pyproject.toml` or `uv.lock`.
- TS reference reproduction:
  - The calechip checkout is at `47bbdd0b72714d59843e2589c412fb940a36f95d`, the same SHA as `SOURCE.txt`, and `send-event-email/` is clean (`git status --porcelain` is empty).
  - I extracted `mkcases.py` and `gen.mjs` verbatim from impl-log into `/tmp/claude-0/s/800010598047/scratchpad/gen7b/` and ran them with `/opt/node22/bin/node` v22.23.5 into an empty output dir.
  - **All 63 generated files match the committed files byte for byte (`cmp`):** `cases.json`, `verdicts.json`, `dates.json`, the old 16 cases × 3 = 48 files, and the new 4 invitation cases × 3 = 12 files. The generator's self-check (allowed diff 10) did not throw.
  - `SOURCE.txt` is the only file not generated; it is hand-edited as the plan says.
  - `git diff --name-status origin/main...HEAD -- tests/golden/calechip_ts` shows only `M SOURCE.txt / cases.json / verdicts.json` and 12 `A invitation_*` files. No existing output changed.
  - `verdicts.json`: 13 invitation cases `rejected`; 3 `accepted` (`guest_org_code_null`, `guest_recipient_name_null`, `member_guest_token_null`), which are the stricter-direction diffs. All 16 get a 422 here.
- I read the upstream TS port (`template.ts` l.502-588) against `calechip.py` and the guest templates. They match: `GUEST_TOKEN` regex, kind-dependent nullability, guest words, footer and `encodeURIComponent`, which becomes `quote(safe='')`.

### Mutation check
- Setup: a throwaway copy (`git archive HEAD | tar -x -C /tmp/claude-0/s/800010598047/scratchpad/rv7b2`, `git init`, venv symlinked). I confirmed `app` imports from the copy.
- Baseline in the copy: 956 passed, 1 xfailed.
- Method: one mutation at a time, full pytest suite, then reverted with `git checkout` and `git clean`. The worktree was never touched.
- Runner and mutation list: `/tmp/claude-0/s/800010598047/scratchpad/mutrun/{run.py,muts.py}`.

| # | Mutation | Result | Killing tests |
|---|---|---|---|
| P1 | Drop `exclude=True` | KILLED | `test_token_excluded_from_dump` |
| P2 | Drop `repr=False` | KILLED | `test_token_not_in_repr` |
| P3 | `guest_context` adds `profile_url` | KILLED | `test_guest_context_keys_exact` |
| P4a | Token not percent-encoded (`{data.guest_token}`) | KILLED | `test_guest_context_quotes_token` |
| P4b | `quote()` with default `safe` (keeps `/`) | KILLED | `test_guest_context_quotes_token` |
| P4c | Path `/guests/` | KILLED | `test_guest_button_url`, `test_golden[GUEST]`, `test_guest_context_quotes_token`, parity `invitation_guest_{baseline,escaping}` |
| P5 | Pattern `^[0-9a-fA-F]{64}$` | KILLED | `test_bad_guest_token_422[uppercase]`, `test_no_leak_bad_token_422`, `test_guest_token_metadata_pinned`, parity `guest_token_uppercase` |
| P6 | Pattern without `^`/`$` | KILLED | `RegistryError` at startup ("needs an anchored ASCII pattern"); collection fails |
| P7 | Remove the metadata allowlist | KILLED | `test_identifier_with_transforming_metadata_refused[after_validator, custom]` |
| P8 | Remove the field-validator check | KILLED | `test_identifier_field_validator_refused[after, star]` |
| P9 | Allowlist applied to every PlainText field | KILLED | `RegistryError` at startup (`IDENTITY_ORG_INVITATION … app_name`) |
| P10 | Guest subject `… {{ guest_token }}` | KILLED | `test_guest_subject_source_clean` + 12 guest render tests (`UndefinedError`) |
| P11 | `{{ guest_token }}` in `invitation_guest.html.j2` | KILLED | `test_templates_never_name_token` + guest render tests + parity |
| P12 | `compose` debug-logs `extra` | KILLED | `test_no_leak_compose` |
| P13 | `input` added to the 422 details (`include_input=True`) | KILLED | `test_no_leak_bad_token_422`, `test_422_details_have_no_values`, `test_compose.py::test_invalid_data_*` (+80 more) |
| P14 | `str(exc)` logged in `_log_unhandled` | KILLED | `test_no_leak_render_exception` |
| P15 | `ConsoleTransport` logs Subject + body | KILLED | `test_no_leak_console_transport`, `test_console_transport_logs_id_and_type_only` |
| P16a | Footer built as Python markup and rendered with `\|safe` | KILLED | `test_template_guard::test_no_escape_hatches_in_templates`, `test_guest_footer_escaped`, `test_guest_context_keys_exact`, parity `invitation_guest_escaping` |
| P16b | Footer wording `CaleChip` → `Calechip` | KILLED | `test_golden[GUEST]`, `test_guest_footer_escaped`, parity ×2 |
| P17 | Guest model gains `recipient_name: Name \| None = None` | KILLED | `test_guest_extra_keys_422[recipient_name-*]`, parity `guest_recipient_name_{set,null}` |
| P18 | `model_validator(before)` requires a `recipient_name` key | KILLED | `test_looser_than_ts_documented`, parity baselines, ~39 guest tests |
| P19a | Member greeting `Hi there,` | KILLED | `test_member_is_event_invited_word_for_word[×2]`, `test_golden[MEMBER]`, parity `invitation_member_*` |
| P19b | Guest uses `member_optout` | KILLED | `test_guest_has_no_member_links`, `test_golden[GUEST]`, parity ×2 |
| R1 | Token in subject (no `exclude` + `{{ guest_token }}` in the subject) | KILLED | `test_token_in_bodies_not_subject`, `test_no_leak_preview_200`, `test_guest_subject_source_clean`, `test_token_excluded_from_dump`, parity |
| R2 | Walker allowlist also accepts `AfterValidator` | KILLED | `test_identifier_with_transforming_metadata_refused[after_validator]` |
| R3 | Field-validator check only matches `"*"` | KILLED | `test_identifier_field_validator_refused[after]` |
| R4 | Field-validator check ignores `"*"` | KILLED | `test_identifier_field_validator_refused[star]` |
| R5 | Field-validator check refuses only `mode == "after"` (before-mode on an identifier allowed) | **SURVIVED** | none (Issue 1) |
| R6 | `identifiers.add(field_name)` removed | KILLED | `test_identifier_field_validator_refused[after, star]` |
| R7 | GuestToken pattern loosened to `[0-9a-z]` | KILLED | `test_guest_token_metadata_pinned` |
| R8 | GuestToken pattern `{1,64}` | KILLED | `test_bad_guest_token_422[63]`, `test_guest_token_metadata_pinned`, parity `guest_token_63` |
| R9 | GuestToken pattern `{64,}`, `max_length` 128 | KILLED | `test_bad_guest_token_422[65, 64_newline, 64_space, space_64]`, pinned, parity `guest_token_65` |
| R10 | `max_length` 64 → 128 (plan called it "equivalent") | KILLED | `test_bad_guest_token_422[65, …]` (the reason changes to `string_pattern_mismatch`), `test_guest_token_metadata_pinned` |
| R11 | Member button diverges from `event_invited` | KILLED | `test_member_is_event_invited_word_for_word[×2]`, `test_golden[MEMBER]`, parity ×2 |
| R12 | Member txt diverges | KILLED | same as R11 |
| R13 | Guest footer `{{ inviter_name\|safe }}` | KILLED | `test_guest_footer_escaped`, `test_template_guard`, parity `invitation_guest_escaping` |
| R14 | Guest txt footer dropped | KILLED | `test_golden[GUEST]`, `test_guest_footer_escaped`, parity ×2 |
| R15 | Guest type uses `event_context` (member links) | KILLED | `test_registered`, `test_guest_has_no_member_links`, `test_guest_button_url`, leak tests, parity |
| R16 | Guest button built from `event.id` instead of the token | KILLED | `test_guest_button_url`, `test_token_in_bodies_not_subject`, `test_guest_context_quotes_token`, `test_no_leak_preview_200`, parity |
| R17 | Guest txt greeting `Hello,` | KILLED | `test_golden[GUEST]`, parity ×2 |
| R18 | Guest `inviter_name` cap 200 → 1000 | **SURVIVED** | none (Issue 2) |
| R19 | Guest model `extra="ignore"` | KILLED | `RegistryError` at startup (walker) |
| R20 | Member `org_code` field dropped | KILLED | `test_member_org_code`, `test_member_is_event_invited_word_for_word`, parity `invitation_member_*`, 422 tests |

Totals:
- 43 mutants: 41 killed, 2 survived (R5, R18).
- All 19 plan mutations (P1–P19, with P4 and P16 split) are killed, including the 7 that impl-log marks "not run by hand" (6, 7, 8, 10, 16, 18, 19).
- The plan's "equivalent mutant" (`max_length` 128, R10) is in fact killed, because the tests pin the error reason.

### Walker probe (C1 scope)
I wrote a scratch probe (`/tmp/claude-0/s/800010598047/scratchpad/probe7b/probe.py`) that calls `build_registry` with fake types against the worktree code (`-B`, no bytecode written). Results:

| Case | Result | Judgement |
|---|---|---|
| After `field_validator` on a PlainText field, in a model that also has an identifier | registers | correct, no over-refusal |
| Before `field_validator` on a PlainText field next to an identifier | registers | correct |
| `model_validator(mode="after")` comparing two fields, in a model with an identifier | registers | correct (D10/Q26 allows it) |
| One validator naming both a PlainText field and an identifier | refused | correct |
| Before `field_validator` on an optional identifier (`CODE \| None`) | refused | correct (any mode, Optional unwrapped) |
| Identifier with `Field(max_length=…, min_length=…)` | registers | correct (`MaxLen`/`MinLen` are allow-listed) |
| Identifier with `Field(description, examples, repr=False, exclude=True)` | registers | correct (not metadata) |
| Identifier with `pydantic.types.Strict()` | refused | harmless over-refusal (Nit 2) |
| Parent `field_validator("inner", mode="after")` that returns `inner.model_copy(update={"code": "../EVIL/x"})` | **registers**; the value becomes `../EVIL/x` | Hole outside C1's per-model scope (Follow-up 1) |
| After `model_validator` that returns `self.model_copy(update={identifier: "../EVIL/x"})` | **registers**; the value becomes `../EVIL/x` | Hole; D10 allows after-mode model validators, so a static fix is not possible (Follow-up 1) |
| Every type in `ALL_TYPES` | 11/11 register | `EventInfo`'s after `model_validator` (`end_date >= start_date`) next to the `EventId` identifier still registers |

Conclusion on C1: the rule is scoped correctly. It refuses a field validator of any mode, or `"*"`, only when the validator targets an identifier field of the **same** model. It does not refuse validators on other fields or comparing `model_validator`s, and every registered type still registers. The `before`-mode branch is not tested (Issue 1). The two remaining bypasses need deliberate developer code: a parent validator on a nested model field, or an after `model_validator` returning a copy. Neither exists in any registered type, and the appsec review also rates them 🟢. Plan A4 wrongly says a model-level rewrite "is re-validated"; that is true for `before`, not for an after validator returning a `model_copy`. These go to follow-ups, not REWORK.

### Acceptance criteria
- [x] **AC1:** both types match `renderInvitationEmail`.
  - Evidence: `test_matches_ts_reference[invitation_member_org | invitation_member_org_null | invitation_guest_baseline | invitation_guest_escaping]` pass.
  - The TS outputs reproduce byte for byte (above), and the old 48 files are unchanged.
  - `test_member_is_event_invited_word_for_word[acme-test, None]` passes; mutants R11, R12 and P19a are killed.
- [x] **AC2:** data that TS rejects gets a 422, with the documented F7 exception.
  - Evidence: `test_we_reject_what_ts_rejects[16 invitation cases]` all get 422, and `test_bad_guest_token_422[12]` checks the exact reason per value.
  - Also: `test_guest_extra_keys_422[8]`, `test_member_guest_token_422[2]`, `test_blank_names_422[2]`, `test_missing_required_422[6]`.
  - `test_looser_than_ts_documented` pins the F7 direction (P18 killed), and the generator self-check proves it against the TS source.
- [x] **AC3:** the token is in the bodies, never in logs, details, `repr` or the subject.
  - Evidence: `test_guest_button_url`, `test_token_in_bodies_not_subject`, `test_token_not_in_repr` (model, `RenderedMail`, `OutboundMail`), `test_token_excluded_from_dump`.
  - Leak tests: `test_no_leak_{compose, preview_200, bad_token_422, render_exception, console_transport}`, run at DEBUG on root and `app` with a runtime `token_hex(32)`.
  - Static checks: `test_templates_never_name_token`, `test_guest_subject_source_clean`, `test_guest_context_keys_exact`, `test_guest_has_no_member_links`.
  - Mutants P1, P2, P10–P15, R1 and R16 are killed.
  - The `_debug` helper adaptation is correct: `create_app` pins `app` to INFO, and P12 only dies with it.
- [ ] **AC4:** allowed diffs 9–11 in the PR body. **Pending, for the orchestrator.** The PR #20 body is still the placeholder ("Full body after PASS"). Items 9–11 are ready in impl-log "Allowed diffs" and must be copied with 007a's items 1–8 before merge. This is the same handling as 007a.
- [ ] **AC5:** MAIL-004 note in the PR body. **Pending, for the orchestrator.** The text is in plan `## PR notes` (body hash of the raw request body, `exclude=True` caveat, MAIL-003c ordering).
- [x] **AC6:** an identifier field cannot carry an after-validator, foreign metadata or a field validator.
  - Evidence: `test_identifier_with_transforming_metadata_refused[after_validator, custom]`, `test_identifier_field_validator_refused[after, star]`, `test_field_validator_on_plain_text_still_allowed` and `test_guest_token_metadata_pinned` pass.
  - Code: `app/registry/model.py:90-95, 119-123, 141, 159, 178-182`.
  - Mutants P7, P8, P9 and R2–R6 are killed, except R5 (Issue 1).
- [x] **AC7:** R3, one registry entry and a golden per type.
  - Evidence: `test_registered` and `test_golden[GUEST, MEMBER]`. `test_calechip_types.py` compares against `NAMES + INVITATION_NAMES` in 3 assertions. `make check` is green.
  - The goldens use the `deadbeef` sentinel, and the guest golden has no `/profile` (checked: its hrefs are fonts, the `/guest/<sentinel>` link, mmlabs and the calechip root).

**Ming verification after merge** (for the PR body):
- Check both types in Mailpit against today's calechip invitations: guest shows "Hi there," and `View & register` and has no Profile link.
- calechip P6a contract items 1–4 from plan `## Ming verification after merge`. The key point: never send `org_code`/`recipient_name` on guest or `guest_token` on member, not even `null`; any of them gets a permanent 422, and calechip posts fire-and-forget.
- 007a's items still apply: production `APP_URL` must be a bare origin, and the Q3 measurement.

**Impl-log adaptations, judged one by one:**
1. A1 (MAIL-003c merged first; leak tests use `create_app(..., registry=)` and `ASGITransport`): OK. The preview path needs no dispatcher.
2. `_debug(caplog)` sets DEBUG on root and `app`: OK, and necessary. Without it, P12 survives.
3. The metadata allowlist runs after the pattern/`max_length` checks: OK. It keeps the existing "needs an anchored ASCII pattern" message for PlainText-as-identifier.
4. Third assertion in `test_calechip_types.py` (`for_app` sorted list): OK, a direct consequence of registering two types, and logged.
5. Extra tests (`test_data_models_are_the_registered_ones`, `test_golden_files_are_committed_and_use_the_sentinel`): OK.
6. Mutation 13 note (`include_input` alone is a no-op, because compose builds details from `loc`/`type` only): correct. P13 with `input` added is killed.

**Scope:** every changed file is in the plan's file list or logged. The High paths touched (`app/registry/{calechip,model}.py`) are both named in the plan. No unjustified out-of-plan change.

### Issues
#### Issue 1 — 🟡 should-fix — tests: the walker's "any mode" field-validator refusal has no test for `before`
- **Where**: `tests/test_identifier.py:188-198` (`test_identifier_field_validator_refused`) and `app/registry/model.py:178-182`.
- **Expected**: plan row for `model.py`: "any field validator **(any mode)** whose `info.fields` contains an identifier field name or `"*"` … → error". The before-mode refusal is part of the rule and should be pinned.
- **Actual**: the test is parametrised only over `fields` (`("v",)`, `("*",)`), always with `mode="after"`. Mutant R5 (`d.info.mode == "after" and (...)`) survives the full suite.
- **Fix instruction**: parametrise the test over mode as well: `@pytest.mark.parametrize(("fields", "mode"), [(("v",), "after"), (("*",), "after"), (("v",), "before")], ids=["after", "star", "before"])`, and pass `mode=mode` to `field_validator`. No code change. Re-run `make check`.

#### Issue 2 — 🟡 should-fix — tests: the 200-char caps on `inviter_name`/`recipient_name` are untested
- **Where**: `app/registry/calechip.py:70-71, 77`; nothing in `tests/test_calechip_invitations.py` tests length.
- **Expected**: the caps are part of the "stricter than TS" allowed diff that carries over from 007a. 007a pinned its caps after REWORK (MAIL-007 Attempt 1, Issue 3 → `test_length_caps_422`).
- **Actual**: mutant R18 (guest `inviter_name` `max_length` 200 → 1000) survives the full suite. The same gap applies to the member's `inviter_name` and `recipient_name`.
- **Fix instruction**: add to `tests/test_calechip_invitations.py`:
  ```python
  @pytest.mark.parametrize(("type_name", "field"), [(GUEST_TYPE, "inviter_name"), (MEMBER_TYPE, "inviter_name"), (MEMBER_TYPE, "recipient_name")])
  def test_name_caps_422(registry, type_name, field):
      assert _compose(registry, type_name, _with(DATA[type_name], **{field: "x" * 200})).subject
      reasons = _reasons(registry, type_name, _with(DATA[type_name], **{field: "x" * 201}))
      assert reasons[0] == (f"data.{field}", "string_too_long")
  ```
  Re-run `make check`.

### Rules (CLAUDE.md)
No violations found.
- R1: leak tests, `repr=False`, `exclude=True`, and 422 details carry paths only.
- R3: one entry and one golden for each of the 2 types.
- R4: the guest URL is built in Python with `quote(safe='')` from `app_url()`, not from data; `link_fields=()`; the footer is autoescaped with no `|safe` (P16a and R13 are killed).
- R8: calechip-side items are listed for the calechip ticket / spaceM#99.
- Commits use the `MAIL-007b:` prefix and carry attribution.

### Blockers from review agents
None. `security-review.md` (appsec, Attempt 1) gives PASS, with no 🔴 and no 🟡 (🟢 hardening only). The orchestrator fills this in.

### Nits (do not block)
1. `tests/test_calechip_invitations.py:247-250`: `_without(GUEST_DATA)` and `_without(MEMBER_DATA)` are called with no keys, so the body reads as a plain baseline render. Pass `GUEST_DATA`/`MEMBER_DATA` directly and say in the docstring that the fixtures deliberately omit `recipient_name`/`guest_token`. The test is not vacuous: P18 kills it.
2. `app/registry/model.py:90-95`: the allowlist refuses harmless metadata such as `pydantic.types.Strict()` on an identifier. This is acceptable default-deny, but the error text "must not carry a validator or other metadata" could name the offending class (class name only, never a value) to make debugging easier.
3. Plan A4 says a model-level rewrite "is re-validated". That holds for `before` but not for an after `model_validator` returning a `model_copy`. Correct the note when spaceM#96 is commented on (see Follow-up 1).

### Follow-ups (out of scope)
1. spaceM#96: when commenting on or closing it after merge, record the two remaining rewrite paths the probe confirmed:
   - (a) a parent `field_validator` on a nested `MailData` field that contains an identifier (e.g. on `event`, rewriting `event.id`);
   - (b) an after-mode `model_validator` returning a copy with a changed identifier.
   - (a) can be closed statically: have `_leaf_paths` report whether a nested subtree holds identifiers, and refuse parent field validators that target those fields (~6 lines).
   - (b) cannot be closed statically under D10/Q26 (comparing after-validators are allowed). A runtime re-check of identifier constraints after `model_validate` in `compose` would cover it.
   - Open a workspace `debt` issue (`project:mail-service`) rather than leaving #96 implying it is fully closed. The appsec review lists the same item as 🟢.
2. Q40 calechip token expiry/rotation: already spaceM#99.
3. MAIL-004: hash the raw request body for idempotency (`model_dump` drops the token), and extend `test_no_leak_*` to the enqueue path. This is in the PR notes.
