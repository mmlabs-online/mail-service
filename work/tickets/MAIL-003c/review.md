# Review — MAIL-003c

## Attempt 1 — 2026-12-05
Verdict: REWORK

Reviewed: branch `ticket/MAIL-003c` at HEAD `a28ccb0` (same SHA as `origin/ticket/MAIL-003c`), draft PR #19, compared with `git diff origin/main...HEAD`. The branch is 1 commit behind `origin/main` (`55b54e7 chore: MAIL-003c to REVIEW`, a board-only change). `git merge-tree` shows it merges cleanly.

**Summary.** The app code is correct and does what the plan says. All checks are green and every acceptance criterion has evidence. Of the plan's 26 mutations, 25 are killed. The 26th (M25) survives in a full-suite run because its killing test depends on test order. I also found three more test gaps that leave security properties unpinned: the validator's `isascii()` step, the production-refusal sentinel checks, and a missing `stray_cancel` sentinel row. All four fixes are test-only. No app change is requested.

### Checks (run by reviewer)
- `make check` (worktree): exit 0. ruff `All checks passed!`, `ruff format --check` `94 files already formatted`, `mypy app` `Success: no issues found in 39 source files`, pytest **`646 passed, 1 xfailed in 11.14s`**. This matches impl-log (646 passed, 1 xfailed).
- `docker build .`: not run locally (no Docker daemon). CI check-runs for `a28ccb055477e606a3aee38bd041c8197b85f573`: `tier` completed/success, `check` completed/success, `docker` completed/success.
- `grep -rnE "exc_info=|logger\.exception|str\(exc|repr\(exc|stack_info=True" app/` finds no new hits. The only hit is an existing docstring at `app/core/errors.py:227`.
- Leak spot-check of startup errors: `MAIL_RECIPIENT_ALLOWLIST='"zzsent@x.com"'` and `'{"a":"zzsent@x.com"}'` with `APP_ENV=staging MAIL_TRANSPORT=mailpit` show the sentinel 0 times in the output (`hide_input_in_errors=True` holds).

### Mutation check
Run in a throwaway copy at `/tmp/claude-0/s/800010598047/scratchpad/rv3c`, made with `git archive HEAD`, `git init` and the worktree `.venv` (imports resolve to the copy). Each mutation ran the full suite. The worktree was never modified.

| # | Mutation | Result | Killing tests |
|---|---|---|---|
| M1 | `recipient_allowed`: `to.lower().isascii()` | killed | `test_recipient_allowed[kelvin]` |
| M2 | validator: `lower()` before `isascii()` | killed | `test_allowlist_bad_entry_refused[kelvin]` |
| M2b (added) | validator: drop the `isascii()` check | **SURVIVED** | — (see Issue 1) |
| M2c (added) | validator: parse first, `isascii()` on the parsed addr-spec | **SURVIVED** | — (see Issue 1) |
| M3 | validator: drop `strip()` | killed | `test_allowlist_normalised` |
| M4 | remove the allowlist step in `submit` | killed | `test_suppressed_at_submit`, `test_suppressed_check_after_duplicate_and_size`, `test_sentinel_never_leaks[suppressed_submit]`, `test_create_app_wires_allowlist_in_staging`, `test_allowlist_fail_closed_when_settings_mutated` |
| M5 | do not wrap the transport | killed | `test_suppressed_in_worker`, `test_sentinel_never_leaks[suppressed_worker]`, `test_outbound_mail_released_after_final_state[suppressed]` |
| M4+M5 | both | killed | 8 tests (the union of the two rows above) |
| M6 | remove `except RecipientNotAllowed` | killed | `test_suppressed_in_worker`, `test_outbound_mail_released_after_final_state[suppressed]` |
| M7 | `RecipientNotAllowed(MailDeliveryError)` | killed | `test_recipient_not_allowed_shape`, `test_suppressed_in_worker`, `…released…[suppressed]` |
| M8 | staging gate back to `== "gmail"` | killed | `test_staging_requires_allowlist[mailpit]`, `test_import_fails_staging_mailpit_without_allowlist` |
| M9 | remove the production refusal | killed | `test_allowlist_refused_in_production`, `test_import_fails_production_with_allowlist` |
| M10 | `recipient_allowlist` returns `None` when empty | killed | `test_recipient_allowlist_fail_closed`, `test_allowlist_fail_closed_when_settings_mutated` |
| M11 | `create_app` does not pass `allowlist=` | killed | `test_create_app_wires_allowlist_in_staging`, `test_allowlist_fail_closed_when_settings_mutated` |
| M12 | stray-cancel branch keeps `_worker` | killed | `test_stray_cancel_logs_and_drops_in_flight`, `test_start_refused_after_stray_cancel` |
| M13 | `submit` ignores `_stopped` | killed | `test_submit_refuses_after_stray_worker_cancel`, `test_stray_cancel_logs_and_drops_in_flight` |
| M14 | stray branch sets `_closing` instead of `_stopped` | killed | `test_stray_cancel_logs_and_drops_in_flight` |
| M15 | `start()` ignores `_stopped` | killed | `test_start_refused_after_stray_cancel` |
| M16 | `aclose` reads `_in_flight` only while the worker is alive (old code) | killed | `test_stray_cancel_during_aclose_drain_drops_in_flight` |
| M17 | remove `suppress(Exception)` in `_run` | killed | `test_bookkeeping_error_does_not_end_worker` |
| M18a | lifespan without `start()` | killed | `test_lifespan_starts_and_stops_worker`, `test_create_app_wires_allowlist_in_staging`, `test_create_app_msgid_domain_from_mail_from` |
| M18b | lifespan without `aclose` | killed | `test_lifespan_starts_and_stops_worker`, `test_lifespan_shutdown_drops_and_logs`, `test_lifespan_uses_default_drain` |
| M19 | `aclose()` with no argument | killed | `test_lifespan_shutdown_drops_and_logs`, `test_lifespan_uses_default_drain` |
| M20 | `msgid_domain="localhost"` | killed | `test_create_app_msgid_domain_from_mail_from` |
| M21 | `create_app` swallows the `build_transport` error | killed | `test_create_app_fails_fast_on_transport_error`, `test_import_fails_staging_gmail_without_credentials` |
| M22 | no handler-name check | killed | `test_logging_handler_idempotent` (+2) |
| M23 | handler bound to `sys.stdout` at creation | killed | `test_logging_handler_uses_current_stdout` |
| M24a | formatter keeps `exc_info`/`stack_info` | killed | `test_log_formatter_strips_exc_info` |
| M24b (added) | formatter keeps `stack_info` only | killed | `test_log_formatter_strips_exc_info` |
| M24c (added) | formatter mutates the record instead of a copy | killed | `test_log_formatter_strips_exc_info` |
| M25a | asyncio handler logs `context["message"]` | killed | `test_asyncio_handler_logs_type_only` |
| M25b | asyncio handler not restored on exit | **SURVIVED in full suite** (killed when the test runs alone) | — (see Issue 2) |
| M25c (added) | also calls `loop.default_exception_handler` | killed | `test_asyncio_handler_logs_type_only` |
| M25d (added) | handler never installed | killed | `test_asyncio_handler_logs_type_only` |
| M26a | handler on the root logger | killed | `test_logging_handler_idempotent` (+2) |
| M26b | handler writes to stderr | killed | `test_logging_handler_uses_current_stdout`, `test_app_info_logs_reach_stdout` |
| X1 | worker suppression sets `attempts=attempt` | killed | `test_suppressed_in_worker` |
| X2 | worker suppression retries (`continue`) | killed | `test_suppressed_in_worker` |
| X3 | worker suppression marks `failed/internal` | killed | `test_suppressed_in_worker`, `…released…[suppressed]` |
| X4 | submit suppression `attempts=1` | killed | `test_suppressed_at_submit` |
| X5 | submit suppression returns `"queued"` | killed | 5 tests |
| X6 | submit suppression does not log | killed | `test_suppressed_at_submit` |
| X7 | allowlist check before the duplicate check | killed | `test_suppressed_check_after_duplicate_and_size`, `test_suppressed_at_submit` |
| X8 | formatter drops the ` exc_type=` suffix | killed | `test_log_formatter_strips_exc_info` |
| X9 | stray branch does not drop the in-flight mail | killed | `test_stray_cancel_logs_and_drops_in_flight`, `test_cancelled_error_propagates` |
| X10 | stray branch does not log | killed | `test_stray_cancel_logs_and_drops_in_flight` |
| X11 | `_on_worker_done` ignores `_closing` | killed | `test_aclose_drops_after_timeout`, `test_log_keys_whitelist`, `test_lifespan_shutdown_drops_and_logs` |
| X12 | stray branch does not clear `_in_flight` | killed | `test_stray_cancel_logs_and_drops_in_flight` |
| X13–X15 | `repr=False` removed from allowlist / `smtp_username` / `mail_from` | killed (each) | `test_settings_repr_hides_addresses` |
| X16 | production allowlist check after the missing-keys check | killed | `test_allowlist_refused_in_production` |
| X17 | production refusal message includes the entries | **SURVIVED** | — (see Issue 3) |
| X18 | validator error includes the entry | killed | `test_allowlist_bad_entry_refused[*]` (8) |
| X19 | no `log.setLevel(INFO)` | killed | `test_logging_handler_idempotent`, `…current_stdout`, `test_app_info_logs_reach_stdout` |
| X20 | `propagate = False` | killed | `test_logging_handler_idempotent` |
| X21 | wrapper sends, then checks | killed | `test_allowlist_transport_blocks_before_inner` (+2) |
| X22 | dispatcher keeps a reference to the suppressed mail | killed | `test_outbound_mail_released_after_final_state[suppressed]` |
| X23 | submit check between the duplicate and size checks | killed | `test_suppressed_check_after_duplicate_and_size` |
| X24 | staging gate applies to console too | killed | 9 tests |
| X25 | property fails closed for staging console too | killed | `test_recipient_allowlist_property[staging_console]`, `test_staging_console_needs_no_allowlist` |
| X26 | handler level WARNING | killed | 3 tests |
| X27 | lifespan restores the handler before `aclose` without `try/finally` | survived | — (nit only, see Nits) |

### Acceptance criteria
- [x] AC1: in staging, a recipient outside the allowlist ends `suppressed` and the transport is never called, on both the submit path and the worker path.
  - Submit path: `test_suppressed_at_submit` (status `suppressed`, attempts 0, queue 0, 0 calls, one log line, no Message-ID).
  - Worker path: `test_suppressed_in_worker` (`("suppressed", 0, None)` for 2 mails, 0 calls, worker alive, so not `failed/internal` and not retried; X2 and X3 are killed).
  - Positive case: `test_allowlisted_recipient_is_sent`.
  - End to end: `test_create_app_wires_allowlist_in_staging`.
  - Fail closed: `test_allowlist_fail_closed_when_settings_mutated` and `test_recipient_allowlist_fail_closed`.
  - Code: `app/delivery/dispatcher.py:101-115` (submit), `:272-277` (worker), `app/delivery/allowlist.py:29-31`.
  - Gap: the validator's `isascii()` step is not pinned (Issue 1).
- [x] AC2: staging with a non-console transport and no allowlist refuses to start. Production with an allowlist refuses to start. Errors name keys only.
  - Evidence: `test_staging_requires_allowlist[mailpit/gmail]`, `test_staging_console_needs_no_allowlist`, `test_allowlist_refused_in_production`, `test_allowlist_bad_entry_refused[8]`, `test_allowlist_non_json_refused_hides_value`, and 4 subprocess tests in `tests/test_startup.py:48-79`.
  - Code: `app/core/config.py:106-107`, `:136-146`.
  - Gap: the production sentinel assertions are vacuous (Issue 3).
- [x] AC3: shutdown with a non-empty queue returns in about 5 s through the lifespan and logs the dropped count.
  - Evidence: `test_lifespan_shutdown_drops_and_logs` (< 1 s with a 0.05 s budget, 3 `dropped`, exactly `mail_dropped reason=shutdown count=3`), `test_lifespan_uses_default_drain` (`[5.0]`), `test_lifespan_starts_and_stops_worker`.
  - Code: `app/main.py:73-87`.
- [x] AC4: `app.*` INFO log lines reach stdout.
  - Evidence: `test_app_info_logs_reach_stdout` (stdout yes, stderr no), `test_logging_handler_idempotent`, `test_logging_handler_uses_current_stdout`, `test_log_formatter_strips_exc_info`.
  - Code: `app/main.py:27-63`.
  - The optional `docker run` probe was not run (no daemon). The CI `docker` build is green.
- [x] AC5 (carried item): a stray cancel logs `dispatcher_stopped exc_type=CancelledError`, drops the in-flight id and releases the mail, without setting `_closing`. The `suppress(Exception)` bookkeeping is tested.
  - Evidence: `test_stray_cancel_logs_and_drops_in_flight` (weakref dead, `_closing is False`, `_worker is None`, `_in_flight is None`), `test_submit_refuses_after_stray_worker_cancel` (unchanged), `test_start_refused_after_stray_cancel`, `test_stray_cancel_during_aclose_drain_drops_in_flight`, `test_bookkeeping_error_does_not_end_worker`.
  - Code: `app/delivery/dispatcher.py:150-160`, `:195-203`.
- [x] Message-ID domain comes from `MAIL_FROM`: `test_create_app_msgid_domain_from_mail_from` (M20 killed).
- [ ] No leaks (R1, D7, D8, D11): the `test_sentinel_never_leaks[stray_cancel]` row named in the plan's AC table is missing (Issue 4). The production-refusal sentinel checks are vacuous (Issue 3). The other new rows (`suppressed_submit`, `suppressed_worker`) and `test_asyncio_handler_logs_type_only` pass.
- [x] Whole ticket: `make check` green; CI `docker` green.

**Impl-log adaptations, judged one by one:**
1. `_process` suppression leaves `attempts` alone. **Accepted.** The wrapper always refuses on attempt 1 (the allowlist is an immutable frozenset), so attempts stay 0. X1 pins this.
2. `aclose` reads `_in_flight` once, in the final `finally`. **Accepted, and better than the plan.** It covers both a normal cancel and a stray cancel during the drain, and nothing is dropped twice: the stray branch clears `_in_flight` first, and `_drop` skips records that are not `queued`. M16 is killed.
3. `test_cancelled_error_propagates` now expects `dropped`. **Accepted.** This is the behaviour the plan intended. The plan's "unchanged" note referred to `test_submit_refuses_after_stray_worker_cancel`, which is unchanged.
4. `tests/test_health.py` `_client` injects `FakeTransport()` for every row. **Accepted.** The non-gmail rows lose nothing; health does not depend on the transport instance.
5. The default-drain spy takes `drain` with no default. **Accepted.** It kills M19.
6. `# type: ignore[type-arg]` on `_StdoutHandler`. **Accepted.** The generic base is typeshed-only.
7. **Not declared:** the `stray_cancel` sentinel row was dropped (Issue 4). Impl-log's "Tests added" lists only `suppressed_submit` and `suppressed_worker`.

**Scope:** every changed file is in the plan's file list, plus the ticket's own `work/tickets/MAIL-003c/*` artifacts. No out-of-plan file. No High path the plan did not name.

### Issues

#### Issue 1 — 🟡 should-fix — test gap: the validator's ASCII check is not pinned (D6)
- **Where**: `tests/test_config.py:146-182` (`test_allowlist_bad_entry_refused`); code `app/core/config.py:82-85`.
- **Expected**: removing `if not entry.isascii(): raise ValueError` from `_normalise_allowlist`, or moving the ASCII check after `parse_single_recipient`, fails at least one test. D6 says entries "must be ASCII", and the plan requires the order strip → isascii → parse → lower.
- **Actual**: both mutations survive the full suite (M2b, M2c). Every non-ASCII row puts the non-ASCII character in the local part, and `parse_single_recipient` already rejects that on its own. It accepts a non-ASCII domain (`a@exämple.com` is accepted). It also accepts a non-ASCII comment and normalises it away: `a(é)@x.com` becomes `a@x.com`, so an ASCII check on the parsed value would let it through.
- **Fix instruction**: add two rows to the `entry` parametrize and its `ids`:
  - `"a@exämple.com"`, id `non_ascii_domain` (kills M2b);
  - `"a(é)@example.com"`, id `non_ascii_comment` (kills M2b and M2c).
  
  No app change. Re-run both mutations to confirm.

#### Issue 2 — 🟡 should-fix — test gap: asyncio handler restore is order-dependent (plan M25)
- **Where**: `tests/test_main.py:174-186` (`test_asyncio_handler_logs_type_only`); code `app/main.py:85-87`.
- **Expected**: the plan says M25 ("does not restore the previous handler") is killed by this test.
- **Actual**: with `loop.set_exception_handler(previous)` replaced by `pass`, the full suite passes: 646 passed. The test loop is session-scoped. Earlier lifespan tests in `tests/test_main.py` leave `_asyncio_exception_handler` installed, so the `previous` captured at line 177 already is the app handler, and `is previous` holds. Run alone, the test fails as it should.
- **Fix instruction**: before `running_app`, install a handler unique to this test and save the original one. After exit, assert the unique handler was restored, then put the original back. For example:
  ```python
  original = loop.get_exception_handler()
  def marker(lp, ctx): pass
  loop.set_exception_handler(marker)
  try:
      async with running_app(...): ...
      assert loop.get_exception_handler() is marker
  finally:
      loop.set_exception_handler(original)
  ```
  Re-run M25b on the full suite to confirm it is killed.

#### Issue 3 — 🟡 should-fix — vacuous sentinel checks on the production allowlist refusal (R1, AC2)
- **Where**:
  - `tests/test_config.py:121-135` (`test_allowlist_refused_in_production`, the asserts at lines 126 and 135);
  - `tests/test_startup.py:54-58` (`test_import_fails_production_with_allowlist`).
- **Expected**: these tests fail if the production refusal message ever includes the allowlist entries.
- **Actual**: the field validator runs before `_production_gate` and lowercases entries, so `SENTINEL-do-not-leak-9f3a@example.com` becomes `sentinel-do-not-leak-9f3a@example.com`. The case-sensitive `SENTINEL not in …` check can then never fire. I changed the message to `f"MAIL_RECIPIENT_ALLOWLIST must not be set in production {self.mail_recipient_allowlist}"` and the suite still passed (X17 survives).
- **Fix instruction**: in both tests, compare case-insensitively: `assert SENTINEL.lower() not in str(exc.value).lower()` and `assert SENTINEL.lower() not in result.stderr.lower()`. This is the pattern `test_settings_repr_hides_addresses` already uses. Re-run X17 to confirm it is killed.

#### Issue 4 — 🟡 should-fix — plan deviation: missing `test_sentinel_never_leaks[stray_cancel]` row (R1)
- **Where**: `tests/test_delivery_dispatcher.py:481-503` (`_scenario`) and `:537-553` (parametrize).
- **Expected**: the plan's AC table ("No leaks") and test list name a `stray_cancel` row. If a row is dropped, impl-log must record it under adaptations.
- **Actual**: only `suppressed_submit` and `suppressed_worker` were added, and impl-log does not mention the omission. `test_stray_cancel_logs_and_drops_in_flight` checks `caplog.text` for the sentinel. Nothing checks that the `dispatcher_stopped` path emits no record with `exc_info`, or that the records' `repr` holds no sentinel, which the shared sentinel test asserts.
- **Fix instruction**: add a `stray_cancel` branch to `_scenario`:
  1. `d = h.make(FakeTransport(["block"]))`, submit `m1` and `m2`, `d.start()`, `await _spin()`;
  2. `d._worker.cancel()`, `await _spin()`;
  3. `await d.aclose(timeout=0)`, `return [d]`.
  
  Add `"stray_cancel"` to the parametrize list.

### Rules (CLAUDE.md)
No violations found.
- R1: new log lines carry only event + id/type/app or `exc_type` (`app/delivery/dispatcher.py:113,158,276`, `app/main.py:70`). Config errors are fixed strings and not chained (`app/core/config.py:87-90`). `repr=False` is on the three address fields. The formatter drops tracebacks.
- R5: staging gates every non-console transport, the allowlist is enforced at submit and in the wrapper, and it fails closed when emptied.
- R6: no new key. Production refuses an allowlist, and messages name keys only.
- R8: only planned files changed.
- D11 fields are respected.

### Blockers from review agents
<filled in by the orchestrator from `security-review.md`>

### Nits (do not block)
- `app/main.py:79`: `dispatcher.start()` runs after `set_exception_handler` but outside the `try`. If `start()` ever raised, the app handler would stay installed on the loop. Move `start()` inside the `try`, or install the handler just before the `try`. Restore ordering is also not pinned (X27 survives); a test with an `aclose` that raises would pin it.
- `tests/test_delivery_allowlist.py:35,50`: `inner = FakeTransport()` is never used, so `assert inner.calls == []` is dead. Remove both lines.
- `tests/test_delivery_dispatcher.py` (stray-cancel test): `KEY_RE.findall("dispatcher_stopped exc_type=CancelledError")` runs on a literal string. Run it on the captured line (`_lines(caplog, "dispatcher_stopped")[0]`) instead.
- `tests/test_config.py:86-91`: `test_staging_gmail_requires_allowlist` duplicates the new `test_staging_requires_allowlist[gmail]` row.
- `_SafeFormatter.format` would raise `TypeError` on a hand-built `LogRecord` with `exc_info=True`, which the logging API never produces. Optionally guard with `isinstance(r.exc_info, tuple)`.

### Ming verification after merge (carried from plan.md, not verified by the reviewer)
- Before deploying (M-7): set `MAIL_RECIPIENT_ALLOWLIST` in the staging deploy env as a JSON list of plain ASCII addresses, and make sure it is **not** set in production. Without it, staging with mailpit or gmail refuses to start.
- After the deploy: the staging container starts and its INFO lines (`mail_queued` …) appear on stdout. The "stranger → `mail_suppressed`, nothing in Mailpit/Gmail" check moves to MAIL-004.
- Production (P5): the container starts with no `MAIL_RECIPIENT_ALLOWLIST`.

### Follow-ups (out of scope)
- After a stray cancel, the dispatcher is `_stopped`, but queued mail stays `queued` until shutdown and nothing outside the log line shows it. MAIL-005's `/health/ready` degraded / `/v1/status` should report `_stopped` (together with the now-unreachable 503 branch already noted under Q33d).
- Q33 items belong to the orchestrator: the spaceM#88 comment (graceful-shutdown timing), the MAIL-004 plan line (build `OutboundMail` only from registry-validated `type`/`app`), MAIL-005 `/health/ready`, and debt spaceM#97 (`MAIL_FROM` validation).
- If a root handler is ever added (uvicorn `--log-config`), `app.*` lines print twice, and the root handler would print `exc_info` tracebacks because `_SafeFormatter` only guards our handler. Any such change must reuse `_SafeFormatter` or set `propagate=False`.


## Attempt 2 — 2026-12-05
Verdict: PASS

Reviewed: branch `ticket/MAIL-003c` at HEAD `27fb5e3` (`27fb5e37fc7219b533cf20c1e612144b38be9002`, same as origin), draft PR #19. Rework range `git log e83acfe..HEAD`: 4396274, 8ca1490, 11513d6, 475e10b, ebccefa (chore), ee5996e (impl-log), 27fb5e3 (merge of origin/main). I re-checked the whole `origin/main...HEAD` diff. The branch is 0 commits behind `origin/main`. The merge commit brings in board-only lines (`work/backlog.md`, `work/batches/2026-12-05-1.md`).

**Summary.** All four Attempt 1 issues are fixed with test-only changes, and I confirmed each fix by mutation on the full suite. The security 🟢-1 app change is correct:
- In the stray-cancel branch of `_on_worker_done`, `_drop_all` now drops the in-flight mail and drains the queue.
- It logs one line, sets `_stopped=True`, leaves `_closing=False` and releases the mails.
- It cannot double-drop or double-log with a later `aclose`.

The other app change since Attempt 1 is two nit fixes in `app/main.py`: `start()` moved inside the lifespan `try`, and the `isinstance(r.exc_info, tuple)` guard. No regressions in the 7 earlier killed mutants I re-ran. Checks are green locally and in CI.

### Checks (run by reviewer)
- `make check` (worktree): exit 0.
  - ruff `All checks passed!`
  - `ruff format --check`: `94 files already formatted`
  - `mypy app`: `Success: no issues found in 39 source files`
  - pytest: **`648 passed, 1 xfailed in 11.78s`**. This matches impl-log (648 passed, 1 xfailed = 646 + 2 bad-entry rows + `stray_cancel` row − 1 removed duplicate).
- `docker build .`: not run locally (no daemon).
- CI check-runs for `27fb5e37…`: `check` completed/success, `tier` completed/success, `docker` completed/success.

### Review of the stray-cancel drain (`app/delivery/dispatcher.py:150-160`, `_drop_all` `:199-212`, `_drop` `:214-219`)
- **No double drop or double log with a later `aclose`.**
  - The stray branch clears `_in_flight` (`ref, self._in_flight = self._in_flight, None`) and sets `_worker = None`.
  - `_drop_all` empties the queue, calling `task_done()` once per `get_nowait()`. `_run`'s own `finally` has already called `task_done()` for the in-flight item, so the `join()` count stays balanced.
  - A later `aclose()` then finds `worker is None`, `_in_flight is None` and an empty queue, so `dropped == 0` and it logs nothing.
  - `_drop` also skips any record that is not `queued`, a second guard.
  - Nothing can refill the queue: `submit` raises `DispatcherClosed` on `_stopped` (`:88`), and `start()` refuses on `_stopped` (`:145`).
  - Evidence: `test_stray_cancel_logs_and_drops_in_flight` asserts exactly one `mail_dropped reason=shutdown count=2` line before **and** after `aclose(timeout=0)`.
  - Mutation S3 (call `_drop_all` twice in the stray branch) survives. It is an equivalent mutant: the second call is a no-op, which is the property we want.
- **Flags.** The branch runs only when `not self._closing` and never sets `_closing`. A stray cancel during the `aclose` drain takes the `_closing` early return, and `aclose`'s final `finally` handles it (M16 is covered by `test_stray_cancel_during_aclose_drain_drops_in_flight`). The test asserts `_closing is False` and `_stopped is True`.
- **D7 `reason=shutdown`.** Acceptable. D7 allows only `shutdown | queue_full`, and a new value would need Ming. The stray path is the dispatcher shutting down for good, and the following `dispatcher_stopped exc_type=CancelledError` line (D11) tells it apart from an orderly close.
- **Mails released.** `_drop_all` `del`s each queue item. The worker task (whose traceback holds the in-flight mail) is released by `_worker = None`. `StatusRecord` holds no mail reference. The test asserts that both weakrefs (`m1` in flight, `m2` queued) are dead after `gc.collect()`.
- **Queued mail is dropped at once rather than at shutdown.** This is correct, because `start()` can never resume after `_stopped`. The old behaviour left them `queued` until shutdown, which was the 🟢-1 finding.

### Mutation check
Run in a throwaway copy at `/tmp/claude-0/s/800010598047/scratchpad/rv3c2` (`git archive HEAD`, `git init`, symlinked worktree `.venv`; `app.__file__` resolves to the copy; baseline 648 passed, 1 xfailed). Each mutation ran the **full suite**, then the copy was reset. The worktree was never modified. The runner is `/tmp/claude-0/s/800010598047/scratchpad/mut/run.py`.

| # | Mutation | Result | Killing tests |
|---|---|---|---|
| M2b | validator: drop the `isascii()` check | killed | `test_allowlist_bad_entry_refused[non_ascii_domain]`, `[non_ascii_comment]` |
| M2c | validator: `isascii()` on the parsed addr-spec | killed | `test_allowlist_bad_entry_refused[non_ascii_comment]` |
| M25b | asyncio handler not restored on exit (full suite) | killed | `test_asyncio_handler_logs_type_only` |
| X17 | production refusal message includes the entries | killed | `test_allowlist_refused_in_production`, `test_import_fails_production_with_allowlist` |
| S1 | stray branch back to `_drop(in_flight)` only | killed | `test_stray_cancel_logs_and_drops_in_flight` |
| S2 | stray branch drains but skips the drop log | killed | `test_stray_cancel_logs_and_drops_in_flight` |
| S3 | stray branch calls `_drop_all` twice | survived, **equivalent** (2nd call is a no-op: empty queue, records no longer `queued`, `dropped == 0` means no log) | — |
| S5 | stray branch does not clear `_in_flight` | killed | `test_stray_cancel_logs_and_drops_in_flight` |
| S4 (extra) | `_drop` without the `status != "queued"` guard | survived, pre-existing code from `origin/main`, unreachable today | — (see Follow-ups) |
| M4 | remove the allowlist step in `submit` | killed | `test_suppressed_at_submit`, `test_suppressed_check_after_duplicate_and_size`, `test_sentinel_never_leaks[suppressed_submit]`, `test_create_app_wires_allowlist_in_staging`, `test_allowlist_fail_closed_when_settings_mutated` |
| M5 | do not wrap the transport | killed | `test_suppressed_in_worker`, `test_sentinel_never_leaks[suppressed_worker]`, `test_outbound_mail_released_after_final_state[suppressed]` |
| M6 | remove `except RecipientNotAllowed` | killed | `test_suppressed_in_worker`, `…released…[suppressed]` |
| M10 | property returns `None` instead of the fail-closed empty frozenset | killed | `test_recipient_allowlist_fail_closed`, `test_allowlist_fail_closed_when_settings_mutated` |
| M12 | stray branch keeps `_worker` | killed | `test_stray_cancel_logs_and_drops_in_flight`, `test_start_refused_after_stray_cancel` |
| M13 | `submit` ignores `_stopped` | killed | `test_submit_refuses_after_stray_worker_cancel`, `test_stray_cancel_logs_and_drops_in_flight` |
| M24a | formatter keeps `exc_info`/`stack_info` | killed | `test_log_formatter_strips_exc_info` |

### Acceptance criteria
- [x] AC1 (staging allowlist, submit and worker paths): unchanged since Attempt 1. Validator ASCII step now pinned (M2b, M2c killed); M4, M5, M6, M10 still killed.
- [x] AC2 (staging refusal, production refusal, key-only errors): production sentinel checks are now case-insensitive (`tests/test_config.py:118,127`, `tests/test_startup.py:58`); X17 killed.
- [x] AC3 (shutdown drain about 5 s via lifespan, dropped count logged): unchanged; `start()` now inside the `try` (`app/main.py:79-80`), lifespan tests green.
- [x] AC4 (`app.*` INFO to stdout): unchanged; M24a killed; `isinstance` guard added (`app/main.py:43`).
- [x] AC5 (stray cancel): logs `dispatcher_stopped exc_type=CancelledError`, drops in-flight and queued mails, releases both, `_closing` False, `_stopped` True (`tests/test_delivery_dispatcher.py:770-801`); M12, M13, S1, S2, S5 killed.
- [x] Message-ID domain from `MAIL_FROM`: unchanged (M20 killed in Attempt 1; `create_app` untouched).
- [x] No leaks (R1, D7, D8, D11): `test_sentinel_never_leaks[stray_cancel]` added (`tests/test_delivery_dispatcher.py:503-513`, `:564`). The production-refusal sentinel checks are effective now.
- [x] Whole ticket: `make check` green; CI `check`/`tier`/`docker` green.

**Attempt 1 issues:**
- Issue 1: fixed (8ca1490).
- Issue 2: fixed (11513d6). A unique `marker` handler is installed first and its restore asserted; the original is restored in `finally`.
- Issue 3: fixed (8ca1490).
- Issue 4: fixed (4396274).

**Nits from Attempt 1:**
- Fixed: `start()` inside the `try`, the `isinstance` guard, the dead `inner` lines removed, `KEY_RE` run on the captured line, the duplicate `test_staging_gmail_requires_allowlist` removed.
- Still open: X27 (restore ordering not pinned), as declared in impl-log.

**Impl-log adaptation (🟢-1, approved by the orchestrator): accepted.** It is a High path (`app/**`) change, but the plan already names the file, and the behaviour is as reviewed above.

**Scope:** rework files are `app/delivery/dispatcher.py`, `app/main.py`, 5 test files, and the ticket and board artifacts. All are in the plan's file list or are the ticket's own artifacts. No out-of-plan file. No High path the plan did not name.

### Issues
None.

### Rules (CLAUDE.md)
No violations found.
- R1/D7/D11: the new drain reuses the existing `mail_dropped reason=shutdown count=N` line, with no id, address or message.
- R8: only planned files changed.

### Blockers from review agents
None. `security-review.md` (attempt 1) is PASS with no 🔴/🟡. Its 🟢-1 is now implemented. The appsec review predates this app change; the orchestrator decides whether a security re-check is wanted.

### Nits (do not block)
- `app/delivery/dispatcher.py:157-158`: on a stray cancel, `mail_dropped reason=shutdown` is logged **before** `dispatcher_stopped`. Swapping the two lines would put the cause first in the log. Cosmetic.
- X27 (lifespan handler-restore ordering when `aclose` raises) is still unpinned, carried from Attempt 1.

### Ming verification after merge (carried from plan.md, not verified by the reviewer)
- Before deploying (M-7): set `MAIL_RECIPIENT_ALLOWLIST` in the staging deploy env as a JSON list of plain ASCII addresses, and make sure it is **not** set in production. Without it, staging with mailpit or gmail refuses to start.
- After the deploy: the staging container starts and its INFO lines (`mail_queued` …) appear on stdout. The "stranger → `mail_suppressed`, nothing in Mailpit/Gmail" check moves to MAIL-004.
- Production (P5): the container starts with no `MAIL_RECIPIENT_ALLOWLIST`.

### Follow-ups (out of scope)
- After a stray cancel, the dispatcher is `_stopped` and the queue is now dropped at once, but nothing outside the log shows it. MAIL-005's `/health/ready` degraded and `/v1/status` should report `_stopped`, together with the 503 branch noted under Q33d.
- `_drop`'s `status != "queued"` guard (pre-existing, from `origin/main`) is not pinned (S4 survives). It is unreachable today: a cancel can only land at an await, and every terminal status update in `_process` is followed by `_in_flight = None` with no await in between. If MAIL-005 adds pause or cancel states, add a test where a non-`queued` record is in flight or queued at drop time.
- Carried from Attempt 1: the Q33 orchestrator items (spaceM#88 comment, MAIL-004 plan line, MAIL-005 `/health/ready`, debt spaceM#97). A future root log handler must reuse `_SafeFormatter` or keep `propagate=False`.

