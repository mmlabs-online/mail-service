# Security review — MAIL-012 (attempt 1)

Reviewer: appsec-engineer (claude), 2026-12-07. Reviewed `git diff origin/main...HEAD` at `fe15e3e`.
Read-only on code.

## Verdict: PASS

No 🔴 and no 🟡. The change closes the spaceM#94 key-name echo on both producers (central `RequestValidationError`
handler and `compose`), on both endpoints, top level and nested. I probed and found no caller-chosen key name in any
422 body, response header or log line. Other 4xx paths did not regress.

## Method

- Probes ran in-process (httpx `ASGITransport`, `running_app(make_settings(mail_app_origins=ORIGINS))`, null
  transport). The script is adapted from the security-architect consult probe. Sentinel:
  `leak.SENTINEL9f3c@example.com`, a fake address-shaped key/value with no real data.
- **The probes ran against a clean `git archive fe15e3e` export, not the shared worktree.** While I worked, another agent
  ran mutation tests in `/home/user/wt-MAIL-012`. One of my runs there caught a mutated `app/core/errors.py`, and its
  results were thrown away. Two runs on the clean export gave the same result.
- Check: the leak test is "sentinel in `r.text`, in any response header name or value, or in combined stdout/stderr"
  (the `app` logger propagates and logs at DEBUG to root).
- Checks on the clean export: `ruff check` passed, `ruff format --check` passed, `mypy app` passed,
  `pytest` gave 1280 passed and 1 xfailed. `docker build` was not run (no Dockerfile or dependency change).

## Probe results (75 requests, 0 leaks; logs: 0 leaks)

| Area | Cases (each on `/v1/preview` and `/v1/messages` unless noted) | Result |
|---|---|---|
| Unknown key, body top level | 1 key; several keys incl. case variants; a top-level key plus nested keys | `validation_error`, `loc:["body"]`, one entry |
| Unknown key in `data` / `data.device` / `data.event` | 1 key; key whose value is an object/list holding the sentinel; key next to a missing known field; key next to `Infinity` in a known field | `invalid_data`, `field` = parent container, one entry; known paths kept (`data.device.name missing` then `data.device extra_forbidden`) |
| Values carrying the sentinel | `type` (unknown, >64 chars), `data` scalar/list, `device` scalar, leaf as object/list, `locale` long/object, `event.start_date`, `event` replaced by `{S:S}`, guest `guest_token`, other app's type | fixed reasons/msgs only; 403/422 `unknown_type` fixed text |
| Malformed JSON with sentinel in a key | bad escape inside key, truncated after key, missing colon, NaN under unknown key, top-level array, duplicate `type` key | `json_invalid` msg has a position only; never a snippet |
| `/v1/messages` header/body fields | `Idempotency-Key` with bad chars / too long / missing; `to` invalid / object / too long; 202 then 409 with sentinel in the key | `loc:["header","Idempotency-Key"]` with the server regex; `Value error, invalid recipient`; 409 fixed text |
| Other 4xx | 401 (sentinel as `X-Mail-App`), 411 (chunked body with sentinel key), 413, 415 (plus a sentinel-named request header), 404 (sentinel path, sentinel message id), query string on `/v1/types` | fixed bodies; no header reflects input |

## Bypass analysis (helper scope, D5 dependency)

Checked against pydantic directly (`safe_loc` applied to `exc.errors()`):

| Shape | Error type | `loc` holds caller string? | Reachable today? |
|---|---|---|---|
| `extra_forbidden` (model, nested model, inside a union member) | `extra_forbidden` | yes, last segment; `safe_loc` drops it | yes; fixed |
| `dict[str, int]` value error | `int_parsing` etc. | **yes** (`("m", "<key>")`); `safe_loc` keeps it | **no**: registry refuses `dict`/`list`/model unions (`app/registry/model.py:272-277`, confirmed by calling `_leaf_paths`). Envelope `data` is `dict[str, Any]` (`app/api/schemas.py:9`), so its keys and values never fail |
| Discriminated union bad tag | `union_tag_invalid` | no (`loc=("u",)`), **but `msg` quotes the tag** | no union in the envelope or registry models |
| Smart union | member class names in `loc` | no (server-defined) | no |
| `list` | int index | no | no (D5) |
| pydantic dataclass / `validate_call` unknown kwarg | `unexpected_keyword_argument` | **yes** (`("<key>",)`); `safe_loc` keeps it | no: all request models are `BaseModel`, and registry models must subclass `MailData` |

Conclusion: today `extra_forbidden` is the only reachable type that puts a caller string in `loc`, as the docstring
says (`app/core/errors.py:207-213`). The guarantee depends on D5 and on request models staying `BaseModel`. See 🟢1.

## Dedupe (oracle check)

- The handler (`app/core/errors.py:223-229`) dedupes on `(type, safe_loc, msg)` and compose
  (`app/render/compose.py:45-48`) on `{field, reason}`. Both keys are built only from server-defined values.
- The output tells the caller which of its own containers held unknown keys. The caller already knows that, and the
  allowed fields are public in `/v1/types`.
- No server state, other caller's data or timing signal is involved. Dedupe removes the key-count signal the old
  per-key entries gave, so it is a net reduction.
- Cost: 9,000 unknown keys under `data.device` (about the 64 KiB cap) compose in about 23 ms into one detail. The list
  `in` check stays cheap because deduped details are bounded by the schema's containers and fields.

## Findings

🔴 none.

🟡 none.

🟢1 — **Helper is a deny-by-type rule tied to D5** (`app/core/errors.py:214`).
- Risk: if D5 is relaxed (dict/list fields), or a request model becomes a pydantic dataclass/`TypedDict`, other error
  types (`int_parsing` under a dict key, `unexpected_keyword_argument`) put a caller string in `loc`, and `safe_loc`
  passes it through. Not reachable today; the docstring records the dependency, and the plan rejected the regex
  fallback with reasons.
- Optional hardening, no rework needed: treat `unexpected_keyword_argument` like `extra_forbidden`
  (`if error_type in {"extra_forbidden", "unexpected_keyword_argument"}:`). Whoever relaxes D5 must also extend
  `safe_loc`; note that in the D5 entry when it is revisited.

🟢2 — **Path A still emits pydantic `msg`** (`app/core/errors.py:229`).
- All texts reachable today are fixed (verified above). A future discriminated union (`union_tag_invalid` quotes the
  tag) or a `ValueError(f"...{v}")` in an envelope validator would echo caller input through `msg`.
- Already tracked as spaceM#107 (pin `json_invalid` / `value_error` msg). Suggest widening #107 to "fixed `msg` per
  type, or drop `msg` for non-allowlisted types". Out of scope here.

🟢3 — **Tests are sound.**
- `tests/test_key_names_not_echoed.py` asserts exact details plus absence from body, every header name and value, and
  `caplog` at DEBUG. `caplog` is meaningful because `app` keeps `propagate` on (`app/main.py:76`).
- The test uses a fresh UUID sentinel per case and covers 2 endpoints × 4 locations × (1 key, 10 keys), plus the
  mixed known/unknown case.
- The implementer's mutations (helper removed or dedupe removed, in each producer) each fail a test.

## Follow-ups (out of scope)

- spaceM#107 (existing): see 🟢2.
- Process note for the orchestrator: reviewers mutation-testing in the shared worktree race with other reviewers'
  probes. Run mutations in a `git archive` copy or a separate worktree.
