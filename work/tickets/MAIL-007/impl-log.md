## Attempt 1 — 2026-12-05 (MAIL-007a)

Commits: C1 `aceeb46` Identifier + walker, C2 `20760a7` render context hook + `app_url`, C3 `b65465c` calechip layout + date/link functions (+ `dates.json`), merge `c8dc4ef` (origin/main, MAIL-009), C4 `505bde3` five types, templates, TS reference, goldens.
Source of the TS reference: calechip `47bbdd0b72714d59843e2589c412fb940a36f95d`, `supabase/functions/send-event-email/template.ts`, Node v22.23.5. Only `template.ts` is imported, never `index.ts`.

### Adaptations from the plan (the plan predates MAIL-008 / MAIL-009 merging)
1. **`_subject`**: MAIL-008's `Renderer.render` already renders the subject first and passes `_subject` to HTML and text. Used as is (`<title>{{ _subject }}</title>`). `extra` is merged next to it: `{"_subject": line, **extra}` goes to both bodies, never to the subject.
2. **Inline assets**: `LAYOUT_INLINE` has only `mmlabs`; calechip has no entry (the logo stays remote `{url}/logo.png?v=2`), so `inline_parts("calechip", ...)` is `()`.
3. **`CALECHIP_EXAMPLE_NOTICE` fixture is NOT moved to the mmlabs layout** (plan Q7 default). The calechip layout shell only needs `_subject`, not `_computed` (the computed links are used by the content templates), so the fixture still renders through it. This keeps `tests/fixtures/example_type.py` and `test_message.py::test_inline_part_only_when_cid_referenced` unchanged; only `tests/golden/CALECHIP_EXAMPLE_NOTICE.html` is regenerated. Smaller diff than planned.
4. **`app/registry/__init__.py`**: after the MAIL-009 merge it is `(*identity.TYPES, *_simap.TYPES, *_calechip.TYPES)` (one import, one tuple entry).
5. **Blank names**: `Field(min_length=1)` on a `PlainText` is checked before the strip, so `"   "` passed. Added `Name = Annotated[PlainText, AfterValidator(_not_blank)]` (reason `blank_text`, fixed message). After-mode only, so the walker accepts it. `min_length=1` stays for the JSON schema.
6. **Event context lives in `app/registry/calechip.py`** (`event_context`), not in `calechip_format.py`: it needs the model type, and the format module stays free of model imports. `calechip_format.py` has the dates, weekdays and `event_links`.
7. **MAIL-009 `=?` rule** (RFC 2047 encoded words): merged from main, not re-implemented. Negative fixtures `event.name` and `actor_name` = `=?utf-8?b?QQ==?=` / `=?utf-8?q?x?=` give `plain_text_link` (`test_plain_text_rejections_422`).
8. `app/modules/preview/router.py` was not touched, so OpenAPI `responses` for `/v1/preview` do not list 503 (see follow-ups).
9. Template whitespace: the layout and the per-type files end without a trailing newline (`-%}` strips it). Inline runs in the footer strip stay on one line, so only block-tag boundaries have newlines (rendering identical to TS).
10. `dates.json` has 38 pairs (plan said about 40); the test asserts at least 35.

### Files touched
| File | Required because |
|---|---|
| `app/mail/identifier.py` (new) | D10 `Identifier` marker, `is_identifier` |
| `app/registry/model.py` | walker branch `_check_identifier`; `MailType.context` |
| `app/render/links.py` | `app_url()` |
| `app/render/env.py` | `render(..., extra)` |
| `app/render/compose.py` | context hook; 503 when no usable origin |
| `app/registry/calechip.py` (new) | models, `event_context`, 5 types |
| `app/registry/calechip_format.py` (new) | pure date, weekday, link functions |
| `app/registry/__init__.py` | one import + one tuple entry |
| `templates/_layouts/calechip.html.j2` | document shell, `<title>` from `_subject` |
| `templates/calechip/_card.html.j2`, `_text.txt.j2`, 5 x `.html.j2`, 5 x `.txt.j2` | card macros and per-type words |
| `tests/golden/CALECHIP_EXAMPLE_NOTICE.html` | regenerated for the new layout shell |
| `tests/golden/CALECHIP_EVENT_*` etc. (15 files) | R3 Python goldens |
| `tests/golden/calechip_ts/*` | TS reference outputs, `cases.json`, `verdicts.json`, `dates.json`, `SOURCE.txt` |
| `tests/test_identifier.py`, `test_render_context.py`, `test_calechip_format.py`, `test_calechip_types.py`, `test_calechip_parity.py` (new) | tests |

### Tests added / changed
- `test_identifier.py` (23), `test_render_context.py` (13), `test_calechip_format.py` (15), `test_calechip_types.py` (83), `test_calechip_parity.py` (34). Total new: 168.
- Parity: 16 valid cases (5 baselines + 11 variants) compare subject and text byte-for-byte and HTML after the two-rule normaliser; 15 invalid cases (11 rejected by TS, 4 accepted by TS but stricter here) all give 422.
- The parity HTML matched on the first run with no normaliser rule beyond the two.

### Checks (actual output summary)
- `make check` (ruff check, `ruff format --check`, `mypy --strict`, pytest): exit 0, `755 passed, 1 xfailed` (the xfail is MAIL-009's `test_assigned_at_numeric_timestamp_known_gap`, spaceM#91).
- build: `docker build .` NOT run: no Docker daemon in this environment.

### Allowed diffs (copy into the PR)
1. HTML `"` is `&#34;` (markupsafe) where TS writes `&quot;` (normaliser rule 1).
2. Line breaks between tags in the HTML, only where whitespace containing a newline sits between `>` and `<` (normaliser rule 2). A space-only gap is not allowed.
3. Subject whitespace is collapsed (`env.py`), TS keeps inner runs of spaces.
4. Input normalisation by `PlainText`: NFKC and strip on names, event name, location.
5. Stricter than TS:
   - `PlainText` refuses links, domains (`TP.HCM`, `P.Bến Nghé`, `Node.js meetup`, meeting links), e-mail addresses, control characters, newlines and `=?` (D5, MAIL-009; spaceM#91);
   - caps: names 200, event name and location 500;
   - `event.id` must be a lowercase UUID;
   - `org_code` and `event.id` are never normalised (`Identifier`, D10);
   - unknown keys refused (`extra="forbid"`), including `event.description`, `app_url`, `to`, `kind`, `notification_id`.
6. Looser than TS:
   - `location` key may be absent (spec §5 `location?`);
   - `date` in lax mode also accepts a unix int and `YYYY-MM-DDT00:00:00`;
   - years 0001-0099 are accepted (TS refuses them because `Date.UTC` maps them to 19xx).
7. Error mode: no usable `MAIL_APP_ORIGINS["calechip"]` first entry gives 503 `service_unavailable` (TS had its own `APP_URL`).
8. Request mapping for calechip's P6a ticket: `notificationId` -> `Idempotency-Key`; `kind` -> type `CALECHIP_<KIND>`; `to` top level; `recipientName`/`actorName`/`orgCode` -> snake_case; `event.startDate`/`endDate` -> `start_date`/`end_date`. The Contact footer item has no href, as in TS.

### Out-of-plan files
None. (One plan file is not touched: `tests/fixtures/example_type.py`, see adaptation 3.)

### Follow-ups (noticed, not done)
- `/v1/preview` OpenAPI `responses` do not list 503 (router is outside this plan).
- A 422 `details[].field` echoes an unknown extra key name sent by the caller (existing engine behaviour, field path only). Not changed here.
- Before calechip's P6a: confirm calechip production `APP_URL` is a bare origin and run the read-only measurement from plan Q3 (names, locations that `PlainText` or the caps refuse).
- MAIL-006: keep "first origin of the calechip app = canonical app URL" if the origins source changes.
- MAIL-007b (invitations) not started, per Ming's split.

### Scope self-check
- Could the diff be smaller? No: the engine hook, the identifier type and the first consumer ship together (plan Split proposal); the fixture move was dropped to shrink it.
- Diff size: about +1436 / -18 lines in `app`, `templates`, `tests` excluding goldens (about 300 of `app`, 250 of templates, rest tests).

### Generator source (scratch, not in the repo)
Run: `python3 mkcases.py <repo>/tests/golden/calechip_ts/cases.json && /opt/node22/bin/node gen.mjs <repo>/tests/golden/calechip_ts`; `SOURCE.txt` was written by hand with the SHA above.

#### gen.mjs
```js
// Generates tests/golden/calechip_ts/* from calechip's template.ts (never index.ts).
// Usage: node gen.mjs <output dir>   (cases.json must already be in that dir)
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const TEMPLATE = "/home/user/mmlabs-online/calechip/supabase/functions/send-event-email/template.ts";
const APP_URL = "https://calechip.example.test";
const out = process.argv[2];
const t = await import(TEMPLATE);
const cases = JSON.parse(readFileSync(join(out, "cases.json"), "utf8"));

// snake_case (mail-service) -> camelCase (calechip request). Absent keys stay absent, except
// `location`, which the TS parser requires as string-or-null.
function toRequest(kind, data, forValid) {
  const ev = data.event;
  const req = {
    notificationId: "00000000-0000-4000-8000-0000000000ff",
    kind,
    to: "recipient@example.test",
    recipientName: data.recipient_name,
    actorName: data.actor_name,
  };
  if ("org_code" in data) req.orgCode = data.org_code;
  if (ev !== undefined) {
    req.event = {
      id: ev.id,
      name: ev.name,
      startDate: ev.start_date,
      endDate: ev.end_date,
      location: "location" in ev ? ev.location : forValid ? null : undefined,
    };
  }
  return req;
}

for (const c of cases.valid) {
  const req = toRequest(c.kind, c.data, true);
  const parsed = t.parseEventEmailRequest(req);
  if (parsed === null) throw new Error(`valid case rejected by TS: ${c.name}`);
  const r = t.renderEventEmail(parsed, APP_URL);
  writeFileSync(join(out, `${c.name}.subject.txt`), r.subject);
  writeFileSync(join(out, `${c.name}.html`), r.html);
  writeFileSync(join(out, `${c.name}.txt`), r.text);
}

const verdicts = {};
for (const c of cases.invalid) {
  const parsed = t.parseEventEmailRequest(toRequest(c.kind, c.data, false));
  verdicts[c.name] = parsed === null ? "rejected" : "accepted";
}
writeFileSync(join(out, "verdicts.json"), JSON.stringify(verdicts, null, 1) + "\n");

const pairs = [];
const iso = (d) => d.toISOString().slice(0, 10);
const plus = (s, n) => iso(new Date(Date.parse(s) + n * 86400000));
for (let i = 0; i < 7; i++) pairs.push(["2026-10-11", "2026-10-11"].map((s) => plus(s, i))); // each weekday
for (let i = 0; i < 7; i++) pairs.push([plus("2026-10-11", i), plus("2026-10-11", i + 3)]); // ranges
for (let m = 1; m <= 12; m++) {
  const mm = String(m).padStart(2, "0");
  pairs.push([`2026-${mm}-01`, `2026-${mm}-28`]); // every month name
}
pairs.push(
  ["2026-10-12", "2026-10-14"],
  ["2026-10-30", "2026-11-02"],
  ["2026-12-30", "2027-01-02"],
  ["2026-01-31", "2026-02-01"],
  ["2028-02-28", "2028-03-01"],
  ["2028-02-29", "2028-02-29"],
  ["2028-02-28", "2028-02-29"],
  ["2026-12-31", "2027-12-31"],
  ["2026-01-01", "2026-01-01"],
  ["2026-12-31", "2026-12-31"],
  ["2026-12-06", "2026-12-06"],
  ["2026-12-05", "2026-12-06"],
);
const dates = pairs.map(([start, end]) => ({
  start,
  end,
  dates: t.formatEventDates(start, end),
  weekdays: t.formatEventWeekdays(start, end),
}));
writeFileSync(join(out, "dates.json"), JSON.stringify(dates, null, 1) + "\n");
```

#### mkcases.py
```python
import json, sys
UUID = lambda n: f"00000000-0000-4000-8000-{n:012d}"
def ev(n, name="Họp nhóm quý 4", s="2026-10-12", e="2026-10-12", loc="Phòng 3.1, Quận 1, Hồ Chí Minh"):
    d = {"id": UUID(n), "name": name, "start_date": s, "end_date": e}
    if loc is not ...:
        d["location"] = loc
    return d
def base(n, **kw):
    d = {"recipient_name": "Nguyễn Thị Ánh", "actor_name": "Trần Văn Bình", "org_code": "acme-test", "event": ev(n)}
    d.update(kw)
    return d
kinds = ["event_created","event_invited","attendance_approved","attendance_rejected","attendance_removed"]
valid = []
for i, k in enumerate(kinds, 1):
    valid.append({"name": f"{k}_baseline", "kind": k, "data": base(i)})
c = "event_created"
valid += [
 {"name": "created_range_same_month", "kind": c, "data": base(6, event=ev(6, s="2026-10-12", e="2026-10-14"))},
 {"name": "created_range_cross_month", "kind": c, "data": base(7, event=ev(7, s="2026-10-30", e="2026-11-02"))},
 {"name": "created_range_cross_year", "kind": c, "data": base(8, event=ev(8, s="2026-12-30", e="2027-01-02"))},
 {"name": "created_no_org", "kind": c, "data": {k: v for k, v in base(9).items() if k != "org_code"}},
 {"name": "created_org_null", "kind": c, "data": base(10, org_code=None)},
 {"name": "created_location_null", "kind": c, "data": base(11, event=ev(11, loc=None))},
 {"name": "created_location_blank", "kind": c, "data": base(12, event=ev(12, loc="   "))},
 {"name": "created_location_absent", "kind": c, "data": base(13, event=ev(13, loc=...))},
 {"name": "created_escaping", "kind": c, "data": base(14, recipient_name="<b>x</b> & \"q\" 'a'", actor_name="<i>y</i> & \"r\" 'b'", event=ev(14, name="<b>x</b> & \"q\" 'a'", loc="<u>z</u> & \"s\" 'c'"))},
 {"name": "created_sunday_single", "kind": c, "data": base(15, event=ev(15, s="2026-12-06", e="2026-12-06"))},
 {"name": "invited_range_org_null", "kind": "event_invited", "data": base(16, org_code=None, event=ev(16, s="2026-10-12", e="2026-10-14"))},
]
invalid = [
 {"name": "blank_recipient_name", "kind": c, "data": base(20, recipient_name="   ")},
 {"name": "blank_actor_name", "kind": c, "data": base(21, actor_name="")},
 {"name": "blank_event_name", "kind": c, "data": base(22, event=ev(22, name="  "))},
 {"name": "date_feb_30", "kind": c, "data": base(23, event=ev(23, s="2026-02-30", e="2026-02-30"))},
 {"name": "date_slashes", "kind": c, "data": base(24, event=ev(24, s="2026/12/01", e="2026/12/01"))},
 {"name": "end_before_start", "kind": c, "data": base(25, event=ev(25, s="2026-10-14", e="2026-10-12"))},
 {"name": "org_code_uppercase", "kind": c, "data": base(26, org_code="Acme")},
 {"name": "org_code_slash", "kind": c, "data": base(27, org_code="a/b")},
 {"name": "org_code_trailing_dash", "kind": c, "data": base(28, org_code="acme-")},
 {"name": "missing_event", "kind": c, "data": {k: v for k, v in base(29).items() if k != "event"}},
 {"name": "location_number", "kind": c, "data": base(30, event=ev(30, loc=123))},
 {"name": "id_not_uuid", "kind": c, "data": base(31, event={**ev(31), "id": "42"})},
 {"name": "location_domain", "kind": c, "data": base(32, event=ev(32, loc="Q.1, TP.HCM"))},
 {"name": "name_with_domain", "kind": c, "data": base(33, event=ev(33, name="Node.js meetup"))},
 {"name": "location_meeting_link", "kind": c, "data": base(34, event=ev(34, loc="meet.google.com/abc-defg"))},
]
json.dump({"valid": valid, "invalid": invalid}, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
open(sys.argv[1], "a").write("\n")
```

## Attempt 1 rework — 2026-12-05 (MAIL-007a)

| Issue | Commit | Change | Tests |
|---|---|---|---|
| Review 1 (blocker) + security F2: `Identifier` hardening (D10) | `19e51df` | `app/mail/identifier.py`: marker has its own after-mode core-schema validator (ASCII only, no non-printable or whitespace char, second `re.fullmatch` against the field pattern; fixed error `identifier_invalid`, never the value). The walker still refuses foreign before/plain/wrap validators (the marker's validator is an after validator, so no exemption was needed). `app/registry/model.py::_check_identifier` also refuses a pattern with `\|`, with `(?` not followed by `:`, or ending in `\$`. | `test_identifier.py`: params `alternation`, `inline_flag`, `escaped_dollar`; `test_identifier_value_must_be_ascii`; `test_identifier_loose_class_still_refuses_space_and_newline` (`^[^x]+$`); `test_identifier_error_never_holds_the_value` (the existing `test_422_details_have_no_values` covers `details` for `org_code` and `event.id`). |
| Security F1: canonical origins | `d7d13d6` | `app/render/links.py::parse_origin` refuses non-ASCII, whitespace or control chars, a host that is not an ASCII DNS name or bracketed IP (IPv6 zone ids refused), port 0 or an empty port, and any origin that differs from `scheme://netloc` after `urlsplit`. `app_url` now serialises the parsed key (lowercase host, `:port` only when non-default; one trailing `/` tolerated as before). `app/core/config.py` untouched (the gate already calls `parse_origin`). | Shared list `BAD_CANONICAL_ORIGINS` (every string in F1's table, plus port 65536, empty port, leading-dash host, bad IPv6) used in `test_config.py::test_app_origins_bad_origin_rejected` and `test_render_context.py::test_app_url`; new canonicalisation cases (`CALECHIP.Example.test:443` becomes `https://calechip.example.test`, non-default port kept, IPv6 literal, `//` refused); `test_app_origins_canonicalisable_forms_accepted`. |
| Review 3: length caps untested | `6e59b88` | tests only | `test_calechip_types.py::test_length_caps_422` (4 params: recipient 200, actor 200, event.name 500, event.location 500; `cap` renders, `cap+1` gives 422 with the matching `data.…` path). |
| Review 2: `extra` key collisions | `08d94fe` | `app/render/env.py::Renderer.render` raises `ValueError("extra keys collide: [...]")` (names only) when an `extra` key equals a data key, `_subject` or `_content_template`; `body = {**extra, "_subject": line}`. | `test_render_context.py::test_extra_key_collision_refused` (3 params). |
| Review 4: vacuous test | `08d94fe` | tests only | `test_computed_not_in_subject` now also composes a `CALECHIP_LEAKY` fake type (`subject="Hi {{ _computed.link }}"`) and expects `jinja2.exceptions.UndefinedError`. |
| Nits | `19e51df` | One-line comment in `_check_identifier` on why the PlainText check is belt and braces. | n/a |

- Test rename: the plan's `test_ts_rejects_we_reject` is implemented as `test_we_reject_what_ts_rejects` (it covers all 15 invalid cases, not only the TS-rejected ones). Kept on purpose, as the review allows.
- Goldens: unchanged (no output changed). No out-of-plan files.
- Deviation: the marker reads the field pattern from the string core schema built so far; if `IDENTIFIER` is placed before `StringConstraints` in `Annotated`, the second full match is skipped (the ASCII and whitespace checks still run, and the walker still requires the pattern).
- Checks: `make check` exit 0. ruff "All checks passed!", format clean, mypy "Success: no issues found", pytest **808 passed, 1 xfailed** (was 755 passed, 1 xfailed).

## Attempt 2 rework — 2026-12-05 (MAIL-007a)

| Issue | Commit | Fix and tests |
|---|---|---|
| 1 (should-fix, Python/Rust regex mismatch) | `3d49898` | `model.py`: new `_compiles`; `_check_identifier` refuses any pattern Python `re` cannot compile (same error message). `identifier.py`: dropped the redundant `re.fullmatch` (and the `re` import); the marker now checks only ASCII, printable and no whitespace, and the docstrings say the pattern is enforced by pydantic's `StringConstraints` and the walker's pattern-shape refusals. Test: param `python_incompatible` (`^\p{Ll}+$`) in `test_identifier_misdefined_refused`. No test depended on the fullmatch. |
| 2 (should-fix, untested printable guard) | `3d49898` | `test_identifier_loose_class_still_refuses_space_control_and_newline` (renamed) gains `"a\x00b"` and `"a\x7fb"`, both `["identifier_invalid"]`. |
| 3 (should-fix, untested origin canonical check) | `e012d84` | `tests/test_config.py`: `BAD_CANONICAL_ORIGINS` gains `https://calechip.example.test?`, `...#` and `HTTPS://calechip.example.test` (run by `test_app_origins_bad_origin_rejected` and `test_app_url`). |
| Nit (out-of-plan files) | this commit | See below. |

### Out-of-plan files (corrects Attempt 1's "None")
- `tests/test_config.py`: test-only change (new bad-origin cases and the config-gate tests from the Attempt 1 rework), not in the plan's file list.
- `parse_origin` (in `app/render/links.py`, a plan file) is now stricter. It is used by the config gate for **every** app (simap too), so startup refuses any non-canonical `MAIL_APP_ORIGINS` entry (ASCII DNS host, no `_`, no trailing dot, no `?`/`#`, no path, no uppercase scheme). Confirm every staging and production entry is canonical before deploying.

### Checks
`make check` exit 0: "All checks passed!", "99 files already formatted", "Success: no issues found in 41 source files", `815 passed, 1 xfailed` (808 + 1 identifier param + 6 origin params; the 2 control-char values are inside one test).
