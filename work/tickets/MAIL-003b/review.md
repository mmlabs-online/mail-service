# Review — MAIL-003b (slice 1: dispatcher core)

## Attempt 1 — 2026-12-04
Verdict: PASS

Reviewed `git diff origin/main...HEAD` at `98dbf52` (= PR #15 head). Plan questions take their defaults (batch 2026-12-04-2, Q12–Q27; D6–D8). AC5 (staging allowlist) moved to MAIL-003c and is not reviewed here.

### Checks (run by reviewer)
- `make check` — exit 0: ruff `All checks passed!`, `71 files already formatted`; mypy `Success: no issues found in 26 source files`; pytest `262 passed in 5.93s`. Matches impl-log.
- `docker build .` — no local Docker daemon; CI `docker` job on `98dbf52`: `completed / success`.
- CI check runs on `98dbf52` (first poll): `tier` success, `check` success, `docker` success.
- Flakiness: `uv run pytest tests/test_delivery_dispatcher.py -q` × 5 → `45 passed` every run (2.4–3.1 s).
- Real sleeps: none over 1 s. Longest test `test_queue_full` 1.37 s is CPU (1 000 submits), not a sleep. Only real waits are the 0.2 s drain budgets in `test_aclose_drops_after_timeout` and `test_aclose_interrupts_backoff` (the 2 s real backoff is cancelled). No `time.sleep` in the new tests.
- `grep -nE "exc_info|logger\.exception|str\(exc|repr\(exc" app/delivery/dispatcher.py app/delivery/status.py` — no matches.
- Mutation check (throwaway copy from `git archive HEAD`, worktree untouched). Every mutant is killed:
  | Mutant | Killed by |
  |---|---|
  | `MAX_ATTEMPTS = 4` | `test_transient_three_times_fails` |
  | `_RANK` inverted | `test_high_priority_first` |
  | catch-all re-raises (`raise` in place of `failure = …`) | `test_worker_survives_unexpected_error`, `test_outbound_mail_released_after_final_state[internal]`, `test_sentinel_never_leaks[internal]`, `test_log_keys_whitelist` |
  | QUIT rule ignored (`transports.py` `if error is None and not delivered` → `if error is None`) | `test_quit_failure_after_delivery_is_sent` |
  | TTL prune drops queued records | `test_ttl_prunes_final_on_write` |
  | cap eviction drops queued records | `test_cap_evicts_oldest_final_only` |

### Acceptance criteria
- [x] AC1: a transient error gets at most 3 attempts in total (backoff 2 s / 8 s ±20 %); permanent/quota/auth are not retried and end `failed`. Evidence: `test_transient_retried_then_sent` (attempts 3, sleeps `[2.0, 8.0]`), `test_transient_three_times_fails` (3 calls, `failed`/`transient`), `test_backoff_jitter_bounds` (`[1.6, 6.4]` / `[2.4, 9.6]`), `test_not_retried[permanent|quota|auth]`; `app/delivery/dispatcher.py:185-213`. The mutation `MAX_ATTEMPTS = 4` is killed.
- [x] AC2: high priority is sent before normal mail queued earlier, FIFO within a priority, ≤ 1 transport call/s including retries. Evidence: `test_high_priority_first`, `test_pacing_one_per_second`, `test_pacing_counts_retries`; `dispatcher.py:35,92,187-190`. The inverted-rank mutation is killed.
- [x] AC3: logs carry only the whitelisted keys (D2 + D7), with no address, data, link or reply text on any path. Evidence: `test_sentinel_never_leaks[11 paths]` (sentinel in `to`, subject, body and the `__context__` of `MailDeliveryError`; checks `caplog`, record `repr`, raised exceptions' `str`/`repr`/`__cause__`/`__context__`, no `exc_info`), `test_log_keys_whitelist`; single `_log` path `dispatcher.py:215-241`; the grep is clean.
- [x] AC4 (dispatcher level): `aclose()` returns within its timeout (default 5.0), marks queued and in-flight mail `dropped`, logs one aggregate `mail_dropped reason=shutdown count=N`, and does not call the transport again. Evidence: `test_aclose_drops_after_timeout` (count=4, 1 transport call, < 0.7 s), `test_aclose_default_timeout_is_5s`, `test_aclose_drains_when_fast`, `test_aclose_interrupts_backoff`, `test_aclose_without_start`, `test_aclose_idempotent`, `test_submit_after_aclose_raises_closed`; `dispatcher.py:117-156`. Lifespan wiring is in MAIL-003c.
- [x] The worker never dies; `OutboundMail` is released at its final state. Evidence: `test_worker_survives_unexpected_error`, `test_outbound_mail_released_after_final_state[sent|failed|internal|dropped]`, `test_cancelled_error_propagates`; `dispatcher.py:158-179`. The re-raise mutation is killed.
- [x] "Delivered, then QUIT failed" stays `sent` through the dispatcher. Evidence: `test_quit_failure_after_delivery_is_sent`, which uses the real `MailpitTransport` and `FakeSMTP` with QUIT 421. The QUIT-rule mutation is killed.
- [x] Status store: 24 h, cap 10 000, evicts final records only, no recipient field. Evidence: `tests/test_delivery_status.py` (7 tests); `app/delivery/status.py:261-321`. Both eviction mutations are killed.
- [x] Whole slice: `make check` is green, and the CI `check` and `docker` jobs are green.
- [ ] ~~AC5 staging allowlist~~: moved to MAIL-003c (batch 2026-12-04-2). Not in this slice.

Ming verification after merge: none for slice 1 (the dispatcher is not wired into the app until MAIL-003c).

### Issues
None.

### Scope
Changed files: `app/delivery/{ids,status,dispatcher}.py`, `tests/test_delivery_{ids,status,dispatcher}.py` (all listed in the plan's file table), plus `work/tickets/MAIL-003b/*` (board artefacts). No existing app file, `pyproject.toml`, `uv.lock` or `Dockerfile` is touched. No High path outside the plan. Diff size matches impl-log (+341 app, +674 tests).

### Rules (CLAUDE.md)
No violations found.
- R1: one `_log` helper with typed non-personal arguments (`dispatcher.py:215`); fixed exception messages (`dispatcher.py:38-45`, `status.py:297`); `exc` is never stored or printed (`dispatcher.py:169-170,197-198`); `StatusRecord` has no recipient field.
- R5: nothing is wired yet, and tests use fake transports.
- R8: stays inside the plan.

### Blockers from review agents
None from this reviewer. `appsec-engineer` (`security-review.md`) is run by the orchestrator; copy any 🔴 here.

### Nits (do not block)
- 💭 `app/delivery/status.py:311,317`: `_prune` copies the whole `OrderedDict` (`list(items())`, up to ~11 000 entries) on every `add`/`update`, even when the first record is fresh. Cheap at ≤ 1 mail/s, but a burst of 1 000 submits does it 1 000 times on the event loop. Iterating with `next(iter(...))` and an early break would avoid the copy.
- 💭 `app/delivery/status.py:312`: TTL is measured from `created_at`, not from when the record reached a final state. A mail queued for a long time can be pruned soon after it ends. This is fine for v1 (queue ≤ 1 000 at 1/s ≈ 17 min).
- 💭 `app/delivery/dispatcher.py:117`: two concurrent `aclose()` calls are not serialised. The second one skips the drain and drops the queue while the first is still draining. The lifespan calls it once, so this has no effect today.
- 💭 `work/tickets/MAIL-003b/ticket.md`: the `PR` field is still `—` (PR #15 exists), `## Handoff` has no IMPLEMENT entry, and the title still lists "staging allowlist … lifespan" (now MAIL-003c). This is orchestrator bookkeeping.

### Follow-ups (out of scope)
- `app/render/message.py:10` docstring ("the transport sets Message-ID/Date") is now inaccurate. Per the plan, it goes to the MAIL-004 plan input.
- `uv run mypy app tests` shows 16 pre-existing errors in older test files (`make check` types `app` only). This was noted in impl-log. It should become a `debt` issue if one is not already open.

## Attempt 2 — 2026-12-04
Verdict: REWORK

Scope: `git diff 69dcd96..HEAD` (HEAD 8f95461). The rework covers the appsec 🟡 and the 💭 items from `security-review.md` Attempt 1.

### Checks (run by reviewer)
- `make check`: exit 0. `All checks passed!`, `71 files already formatted`, `Success: no issues found in 26 source files`, `269 passed`. This matches impl-log.
- `uv run pytest tests/test_delivery_dispatcher.py -q` x5: `49 passed` each time (2.55–3.28 s). No flakiness.
- CI on 8f95461 (PR #15): `check` success, `docker` success, `tier` success.
- Mutation check, run in a throwaway `git archive HEAD` copy, never in the worktree. Baseline in the copy: 62 passed.

  | Mutation | Result |
  |---|---|
  | M1: remove `add_done_callback` (`dispatcher.py:125`) | **killed**. `test_dead_worker_is_not_silent` and `test_dead_worker_without_mail_logs_dispatcher_stopped` fail, and asyncio logs `Task exception was never retrieved`. |
  | M2: `submit` checks only `self._closing` (`dispatcher.py:81`) | **survived**, 49 passed. See Issue 1. |
  | M3: `aclose` uses `suppress(CancelledError)` + `await worker` instead of `gather` (`dispatcher.py:170`) | **survived**, 49 passed. See Issue 2. |

### Acceptance criteria (Attempt 2 rework items)
- [x] Dead worker is visible. Evidence:
  - The callback is at `dispatcher.py:127-145`. It retrieves the exception, logs the type only, sets `_closing`, marks the in-flight mail `failed` and releases the task.
  - Tests at `test_delivery_dispatcher.py:567,588`: one line, no sentinel after `gc.collect()`, `exc_info is None`, `DispatcherClosed` on the next submit, and the weakref is released.
  - M1 is killed.
- [ ] `submit` refuses once the worker is done (`dispatcher.py:81`): the code is correct but no test pins it. FAILED, see Issue 1.
- [x] Post-failure bookkeeping cannot end the loop (`dispatcher.py:213`). The code is correct; no dedicated test (nit below).
- [x] `submit` serialisation error maps to `ValueError("message not serialisable")` with no `__context__` (`dispatcher.py:84-91`). Evidence: `test_submit_unserialisable_maps_to_value_error` (`:611`) checks `__context__ is None`, no sentinel and no status record.
- [x] msgid domain uses `parseaddr` plus a strict hostname regex (`ids.py:7,21-23`). Evidence: `test_delivery_ids.py:26-28`, which covers the display-name form, `a@localhost` and a backslash.
- [ ] `aclose` propagates caller cancellation and still drops (`dispatcher.py:156-173`): the code is correct, but the test does not cover the `gather` change. FAILED, see Issue 2.
- [x] Memory docstring (`dispatcher.py:3-6`) now states the serialised and resident worst case.

### Issues
#### Issue 1 — 🟡 should-fix — test gap (dead-worker check in `submit`)
- **Where**: `app/delivery/dispatcher.py:81`; `tests/test_delivery_dispatcher.py:567-607`.
- **Expected**: a test fails when the `self._worker.done()` check is removed from `submit`.
- **Actual**: M2 survives. Both dead-worker tests call `_spin()` before `submit`, and by then the done-callback has already set `_closing = True`. So the check is never what refuses the mail. The check matters when the callback returns early, which happens on a stray cancellation of the worker (`dispatcher.py:129`, `task.cancelled()` → return without `_closing`).
- **Fix instruction**: add a test like the one below. It passes on HEAD and fails under M2; verified in the scratch copy.
  ```python
  async def test_submit_refuses_after_stray_worker_cancel(h: Harness) -> None:
      d = h.make()
      d.start()
      await _spin()
      assert d._worker is not None
      d._worker.cancel()
      await _spin()
      with pytest.raises(DispatcherClosed):
          d.submit(_mail("x"))
  ```

#### Issue 2 — 🟡 should-fix — test gap (`aclose` cancellation while awaiting the worker)
- **Where**: `app/delivery/dispatcher.py:170`; `tests/test_delivery_dispatcher.py:625-640`.
- **Expected**: a test fails when `gather(worker, return_exceptions=True)` is replaced by `suppress(CancelledError)` + `await worker`. That was the original 💭 finding.
- **Actual**: M3 survives. `test_aclose_propagates_cancellation_and_still_drops` cancels the closer while it is in `wait_for(queue.join())` (`timeout=10`). That covers the try/finally drop step, but not the cancel that arrives while `aclose` awaits the worker.
- **Fix instruction**: add a test where the worker is slow to stop after `cancel()`, and the closer is cancelled during that wait. The one below passes on HEAD and fails under M3; verified in the scratch copy.
  ```python
  class _SlowCancel:
      def __init__(self) -> None:
          self.release = asyncio.Event()

      async def send(self, mail: OutboundMail) -> None:
          try:
              await asyncio.Event().wait()
          except asyncio.CancelledError:
              await self.release.wait()
              raise

  async def test_aclose_propagates_cancel_while_awaiting_worker(h: Harness) -> None:
      t = _SlowCancel()
      d = h.make(t)
      d.submit(_mail("a"))
      d.submit(_mail("b"))
      d.start()
      await _spin()
      closer = asyncio.create_task(d.aclose(timeout=0))
      await _spin(20)
      assert not closer.done()
      closer.cancel()
      await _spin(20)
      t.release.set()
      with pytest.raises(asyncio.CancelledError):
          await closer
      assert (h.status("a"), h.status("b")) == ("dropped", "dropped")
  ```

### Scope
- Changed files: `app/delivery/{dispatcher,ids}.py`, `tests/test_delivery_{dispatcher,ids}.py`, `work/tickets/MAIL-003b/{impl-log,ticket}.md`.
- Every change implements an appsec finding that the orchestrator folded in. No new High path outside the plan. Out-of-plan files: none.

### Rules (CLAUDE.md)
No violations found.
- R1 still holds:
  - No `exc_info`, `stack_info`, `str(exc)` or `repr(exc)` anywhere in `app/delivery/`.
  - The callback logs `type(exc).__qualname__` only, then runs `del exc` (`dispatcher.py:133-135`).
  - The in-flight reference is an `(id, type, app)` tuple, never the mail.
  - `ValueError("message not serialisable")` is raised outside the handler.
  - The sentinel, log-key, weakref and dead-worker tests pass (`-k` subset: 19 passed). `test_sentinel_never_leaks` and `test_log_keys_whitelist` pass.

### Blockers from review agents
None from this reviewer. `appsec-engineer` is run by the orchestrator; copy any 🔴 here.

### Nits (do not block)
- 💭 `dispatcher.py:129`: on a stray cancellation of the worker, the callback returns silently. Nothing is logged, `_closing` is not set (only the `submit` check protects), and the in-flight mail stays `queued`: `_in_flight` is still set, but the later `aclose` skips the drop for a done worker (`in_flight_id` is read only when `not worker.done()`). Consider treating "cancelled while `not self._closing`" like a death: log `dispatcher_stopped exc_type=CancelledError` and fail or drop the in-flight id.
- 💭 `dispatcher.py:213`: the `suppress(Exception)` around bookkeeping has no test. A mutation that removes it would survive.
- 💭 `dispatcher_stopped` is a new event name outside spec §7.4. The choice is recorded in impl-log, as appsec allowed. `test_log_keys_whitelist` asserts `line.startswith("mail_")` only for its own scenario, so this event is not covered by the allowlist test. Its fields (`exc_type` only) are within D7.
- 💭 `test_delivery_ids.py:27`: `a@localhost` → `localhost` passes whether or not the regex rejects single-label hosts, so the case does not show the rejection. `a@intranet` would.

### Follow-ups (out of scope)
- Unchanged from Attempt 1 and `security-review.md` Attempt 1 (MAIL-003c lifespan/handler, MAIL-004 limits and mapping, deployment R8).

## Attempt 3 — 2026-12-04
Verdict: PASS

Scope: `git diff 63564bd..HEAD` (HEAD d7bfe74). It touches only `tests/test_delivery_dispatcher.py`, `tests/test_delivery_ids.py`, `work/tickets/MAIL-003b/impl-log.md` and `ticket.md` (State REWORK → REVIEW). There is no production code. No `app/**` change since Attempt 2, so the appsec trigger does not fire again.

### Checks (run by reviewer)
- `make check`: exit 0. `All checks passed!`, `71 files already formatted`, `Success: no issues found in 26 source files`, `272 passed`. This matches impl-log Attempt 3.
- `uv run pytest tests/test_delivery_dispatcher.py -q` x5: `51 passed` each time (2.26–2.81 s). The new tests step the loop with `_spin()` (`asyncio.sleep(0)` counts) and `asyncio.Event`s, not wall-clock time, so they are deterministic.
- CI on d7bfe74 (PR #15): `check` success, `docker` success, `tier` success.
- Mutation check, run in a fresh throwaway `git archive HEAD` copy, never in the worktree. Baseline in the copy: 272 passed. The file was restored and diffed after each mutation.

  | Mutation | Result |
  |---|---|
  | M1: remove `add_done_callback` (`dispatcher.py:125`) | **killed**. 2 failed: `test_dead_worker_is_not_silent` and `test_dead_worker_without_mail_logs_dispatcher_stopped`. |
  | M2: `submit` checks only `self._closing` (`dispatcher.py:81`) | **killed**. 1 failed: `test_submit_refuses_after_stray_worker_cancel`. |
  | M3: `gather` → `suppress(CancelledError)` + `await worker` (`dispatcher.py:170`) | **killed**. 1 failed: `test_aclose_propagates_cancel_while_awaiting_worker`. |
  | M4 (extra): `_HOST` accepts single-label hosts (`ids.py:7`, `)+` → `)*`) | **killed**. `a@intranet-localhost` and `a@bad domain-localhost` fail. |

### Acceptance criteria (Attempt 2 open items)
- [x] `submit` refuses once the worker is done. Evidence: `test_submit_refuses_after_stray_worker_cancel` (`tests/test_delivery_dispatcher.py:607`); M2 is killed.
- [x] `aclose` propagates a caller cancel while it awaits the worker, and still drops. Evidence: `test_aclose_propagates_cancel_while_awaiting_worker` (`:667`). It asserts `CancelledError` and that `a` and `b` are `dropped`; M3 is killed.
- [x] The Attempt 1 and 2 criteria still hold: the full suite is green and M1 is still killed.

### Issues
None.

### Rules (CLAUDE.md)
No violations found. R1 still holds:
- No production code changed.
- `grep` over `app/delivery/` finds no `exc_info`, `stack_info`, `str(exc)` or `repr(exc)`.
- The deferred stray-cancel path (`dispatcher.py:129`) logs nothing at all, so it cannot leak exception text or mail content.
- `dispatcher_stopped` keys are now checked against `ALLOWED_KEYS` (`:601`).

### Blockers from review agents
None. `security-review.md` Attempt 1 had no 🔴, and its 🟡 was closed in Attempt 2. There is no `app/**` change since then.

### Whole-ticket sanity pass (`git diff origin/main...HEAD`)
- 13 files: `app/delivery/{dispatcher,ids,status}.py`, their tests, and the ticket work files.
- No High path outside the plan, and no out-of-plan files.
- I re-read all of `dispatcher.py` (logging, `_run`, `_process`, `aclose`, `_drop_all`) and found nothing new.

### Decision on the deferred stray-cancel logging
I accept it as a follow-up. It does not block, for these reasons:
- It was a 💭 nit in Attempt 2, not a rework item.
- R1 is safe because that path does not log.
- `submit` now refuses after a stray cancel, and the test pins it.
- Only the in-flight record stays `queued` (in memory, M8). The rest of the queue is still dropped by `aclose` → `_drop_all`.
- The only realistic trigger is event-loop teardown without `aclose`, which MAIL-003c's lifespan handles.
- The implementer's coupling argument is valid. Setting `_closing` in the `cancelled()` branch would make the `submit` dead-worker check unreachable, so it could not be pinned. Logging and failing the in-flight id without setting `_closing` would avoid this, and that needs a design choice.

Per spaceM §8 it must be tracked as a `debt` issue (`project:mail-service`), not only in impl-log.

### Nits (do not block)
- 💭 `tests/test_delivery_dispatcher.py:669`: `# type: ignore[arg-type]` is not needed. `Harness.make` takes `transport: Any`, and `mypy --strict tests/test_delivery_dispatcher.py` reports `Unused "type: ignore" comment [unused-ignore]`. It is harmless because `make typecheck` covers `app` only. Remove it.
- 💭 `mypy` on that test file also reports 5 other errors (`:356`, `:514-517`). They are outside the check scope; noted for whoever later adds tests to `typecheck`.
- 💭 Carried from Attempt 2: the `suppress(Exception)` around bookkeeping (`dispatcher.py:213`) is still untested.

### Follow-ups (out of scope)
- Stray worker cancel (`dispatcher.py:129`): when the worker is cancelled while `not self._closing`, log `dispatcher_stopped exc_type=CancelledError` and fail or drop the in-flight id. Keep the `submit` dead-worker check pinned. Fold it into MAIL-003c (lifespan) or a debt issue.
- Unchanged from Attempt 2 (MAIL-003c lifespan/handler, MAIL-004 limits and mapping, deployment R8).

### Ming verification after merge
- None for this slice (plan.md §Ming verification after merge): the dispatcher is not wired into the app until MAIL-003c, so nothing can send.
