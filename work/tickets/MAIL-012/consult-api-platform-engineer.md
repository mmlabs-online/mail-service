

## Findings

Unknown key names reach a 422 on exactly two paths. Both come from pydantic `extra="forbid"` putting the offending key at the end of `loc`.

1. **Top-level body**, for both `/v1/preview` and `/v1/messages`.
   - `read_json_body` (app/api/body.py:78-89) validates `MessageRequest` / the preview model. Both use `extra="forbid"` (app/modules/messages/schemas.py:14, app/modules/preview/router.py:18).
   - It re-raises as `RequestValidationError` with `loc = ("body", *e["loc"])`. For an unknown top-level key that is `["body", "<key>"]`, type `extra_forbidden`.
   - `_validation_error_handler` (app/core/errors.py:204-221) emits `{type, loc, msg}`. `input` and `ctx` are dropped, but `loc` is passed through. This is the leak. The `msg` ("Extra inputs are not permitted") has no key.
   - This path is pinned by `tests/test_preview_api.py:179` (`["body","evil"]`), by `tests/test_body.py:243-254` (extra key `x` on a fixture model, which only asserts `loc[0]=="body"`), and by `tests/test_errors.py:70`.
2. **Nested `data` via compose**, for both endpoints.
   - `data` is a free `dict[str, Any]` (app/api/schemas.py:7), so the request model never inspects its keys. They are checked in `compose()` (app/render/compose.py:40-45).
   - There the field is built as `".".join(["data", *map(str, e["loc"])])`. An unknown key becomes `data.<key>`, or `data.event.<key>` when nested. The shape is `[{field, reason}]` under code `invalid_data`.
   - The registry base model has `extra="forbid"` (app/registry/model.py:46).
   - The same path also exposes `loc` elements that come from caller input in other ways. Any future `dict[str, X]` field in a data model would put the dict key in `loc`. No registry model has one today (my grep found none in app/registry or app/mail). List indices are ints and harmless.

**Checked and not leaking:**
- Headers: the `Idempotency-Key` loc is the static `["header","Idempotency-Key"]`.
- `UnprocessableError` `body/incomplete` is fixed.
- `link_not_allowed` fields come from the registry's `link_fields`.
- The `to` error is `invalid_recipient` with a non-quoting `ValueError` (app/api/recipient.py:34-37).
- `json_invalid` has loc `["body"]` and a fixed msg (pinned at test_preview_api.py:168).
- The `msg` of pydantic built-in errors does not include the input. One residual risk: a registry `field_validator` with a custom message. That is already forbidden (registry/model.py:218-236) and `PlainText` has fixed messages.

**Tests pinning the old `loc` or `field`:**
- tests/test_calechip_types.py:162, 167, 257 (`data.<key>`).
- tests/test_calechip_invitations.py:190, 197.
- tests/test_simap_device_assign.py:159 (parametrized, `data.device.serial` and `data.note`).
- tests/test_identity.py:224 only checks the reason, so it is unaffected.
- tests/test_preview_api.py:179 and tests/test_body.py:253 (loose; will need an explicit sentinel check).
- The MAIL-004 plan said the fix touches test_calechip_types.py l.161/166/256 and deferred it because MAIL-007b was in flight. Check whether 007b has merged before editing those files.

## Recommendations

**1. One rule: the location of an `extra_forbidden` error is the parent container, never the key.** Truncate the path at the first `extra_forbidden` error, using the path to the object that held the key. Apply it in two places.

- **Compose** (app/render/compose.py:43). Build the detail through a helper, e.g. `_detail(loc, type)`:
  - For `extra_forbidden`, drop the last `loc` element: `data` for a top-level unknown key, `data.event` for a nested one. Reason stays `extra_forbidden`.
  - Ticket text says `field: "data"`. Apply "parent container" consistently: nested gives `data.event`, which is a schema-defined path and safe.
  - Dedupe, so ten unknown keys produce one detail rather than ten identical ones. Dedupe also avoids leaking the count. Do not sort by key.
- **Top-level body**, in `read_json_body` (app/api/body.py:83-86). Apply the same helper to `loc`:
  - `("body", "<key>")` becomes `("body",)`, type `extra_forbidden`.
  - Keep the `{type, loc, msg}` envelope shape for `validation_error`. Changing it to `{field, reason}` would be a bigger break.
- Put the helper in one place (e.g. `app/core/errors.py` or `app/api/body.py`) so both paths share it. Compose's `loc` has no `body` prefix; the helper takes any tuple.

**2. Defence in depth (cheap, closes the dict-key class).**
- Add a rule that any `loc` element that is a `str` is only emitted if it is a known model field name. Doing that generically needs the model. The simpler guard is a registry-time check (registry/model.py) that rejects `dict[...]` fields in data models. There are none today.
- Alternatively, add a test that walks every registry model's JSON Schema and fails on `additionalProperties` that is not `false` or on a free-form dict type. I recommend the registry check as a follow-up (debt issue), not in this S ticket.

**3. Callers can still act.** The reason `extra_forbidden` plus a location that names the container tells them "remove a key that is not in the schema at `data.event`". The schema is already discoverable through the types endpoint and OpenAPI. Known-field errors keep their full path (AC2). Missing, wrong-type and similar errors name schema-defined fields, never caller keys.

**4. Backward compatibility.**
- Status codes, error codes, envelope keys and shapes do not change. Only the last path segment of `extra_forbidden` details changes, and detail contents are not a documented stable contract. They are not documented as such in the spec.
- Callers that parse `loc` / `field` to find the stray key lose that ability by design. The only in-repo callers are tests.
- Dedupe changes the detail count for multi-key requests; mention it in the PR.

**5. Spec / OpenAPI changes.**
- docs/spec-v1.md:185 (§6.1 table). Add a sentence: "For unknown fields the 422 detail names the containing object (`body`, `data`, `data.event`), never the unknown key (R1)."
- Optionally add an equivalent note to §9 near the curl example.
- OpenAPI: no schema change is needed. Both endpoints already declare 422 with `ErrorEnvelope`. If the response `description` mentions details, update it, but keep it to wording.
- Add a one-line decision entry in work/decisions.md only if Ming wants it (it is not a log-event change, so D2/D7/D11 are not extended). Those decisions govern log fields. The same principle applies here (no caller-chosen text out), but they need no edit.

**6. Tests for the AC.**
- Sentinel key at top level and nested (`data.<sentinel>`, `data.event.<sentinel>`) on both `/v1/preview` and `/v1/messages`. Assert the sentinel is absent from `r.text` and from `r.headers.items()`, and assert the exact fixed detail.
- Update the six pinned tests listed above to the new container paths.
- Assert known-field errors (e.g. `data.event.id`, `data.member_name` missing) keep their path.
- Assert that `Idempotency-Key` and `to` errors are unchanged.

## Risks

- **High-path ticket.** It touches `app/**` and is High tier, so it needs plan approval and Ming's merge or D19 instruction. The change is small, but it sits in the error path that every caller hits.
- **Debuggability for integrators.** A caller with a typo such as `devise` instead of `device` now sees only `data` / `extra_forbidden`. With several typos it cannot tell which one. This is the intended trade-off for R1, and the schema is the remedy. Optional mitigation: say in the docs that the schema is authoritative.
- **Truncation helper bugs.** Truncating to the parent also affects `loc` for list items. For example, `data.guests.0.<key>` becomes `data.guests.0`, which is fine. A path that holds a caller string before the key is impossible without dict fields (see Findings).
- **MAIL-007b collision** on test files (see above). Rebase risk only.
- **Dedupe hides how many unknown keys were sent.** That is intentional.
- Other leaks of a similar kind are not covered by this ticket (for example caller-chosen values in `msg` from future custom validators). The registry rules already forbid those validators.

## Open questions

1. **Container location for nested unknown keys: `data.event` or always plain `data`?** Default: parent container (`data.event`), since it is schema-defined and more useful. The ticket's example says `data` for the top level only.
2. **Top-level body: should the detail stay `{type, loc, msg}` with `loc ["body"]`, or move to `{field, reason}`?** Default: keep `{type, loc, msg}`. Unifying the two shapes is a separate breaking change and belongs in its own ticket, or a debt issue.
3. **Dedupe repeated `extra_forbidden` details?** Default: yes, one per container.
4. **Add the registry check that forbids free-form `dict[str, ...]` data fields as defence in depth?** Default: file it as a debt issue; do not include it here (S size).
5. **Should the spec note go in §6.1 only, or also be recorded in work/decisions.md?** Default: §6.1 only.
6. **Are the 007b test files free to edit now?** Default: yes if 007b has merged or been rebased. Otherwise coordinate through the Handoff.
