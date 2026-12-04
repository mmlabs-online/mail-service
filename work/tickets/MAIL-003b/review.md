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
