## Attempt 1 — 2026-12-05 (MAIL-007b)

### Adaptations from the plan
- **A1 (MAIL-003c merged first):** the plan said leak tests would adapt to `create_app(transport=)` / lifespan. The preview
  path needs neither, so the leak tests use `create_app(make_settings(mail_app_origins=ORIGINS), registry=registry)` with
  `ASGITransport` as `test_calechip_types.py` does (no `running_app`, no dispatcher). `OutboundMail(...)` is built directly
  from `build_email(...)` for the repr and console-transport tests.
- **Logger level (found by mutation 12):** `create_app` pins the `app` logger to INFO (`_configure_logging`), so
  `caplog.at_level(DEBUG)` on the root alone would drop `app.*` DEBUG records. The leak tests use a `_debug(caplog)`
  helper that sets DEBUG on the root and on `app`.
- `_check_identifier` runs the metadata allowlist **after** the pattern/max_length checks (PlainText-as-identifier carries
  an AfterValidator; the existing "needs an anchored ASCII pattern" refusal must keep naming it).
- Extra tests beyond the plan list: `test_data_models_are_the_registered_ones`,
  `test_golden_files_are_committed_and_use_the_sentinel`, `test_member_guest_token_422`/`test_guest_extra_keys_422` as listed.

### Files touched
| File | Required because |
|---|---|
| `app/registry/model.py` | C1: identifier metadata allowlist and field-validator refusal (Q36, spaceM#96) |
| `app/registry/calechip.py` | C2: `GuestToken`, two data models, `guest_context`, two `MailType`s, `event_context` annotation widened, docstring |
| `templates/calechip/invitation_{member,guest}.{html,txt}.j2` | C2: the four templates |
| `tests/test_identifier.py` | C1: R4 tests |
| `tests/test_calechip_invitations.py` | C2: new (55 tests) |
| `tests/test_calechip_types.py` | C2: three assertions compare against `NAMES + INVITATION_NAMES` (the plan said two; `for_app` sorted list is the third) |
| `tests/golden/CALECHIP_INVITATION_{GUEST,MEMBER}.{subject.txt,html,txt}` | C2: 6 goldens (token is the sentinel, no `/profile` in guest) |
| `tests/golden/calechip_ts/{cases.json,verdicts.json,SOURCE.txt}` + 12 `invitation_*` outputs | C3: parity cases, same calechip SHA `47bbdd0` |
| `tests/test_calechip_parity.py` | C3: `test_ts_reference_is_synthetic` hex-run sentinel check |
| `work/tickets/MAIL-007b/{impl-log.md,ticket.md}` | log, state REVIEW, handoff |

### Tests added / changed
- `test_identifier.py`: `test_identifier_with_transforming_metadata_refused[after_validator|custom]`,
  `test_identifier_field_validator_refused[after|star]`, `test_field_validator_on_plain_text_still_allowed`.
  Written first: the 4 refusal tests failed (`DID NOT RAISE`), the PlainText test passed (it guards over-breadth).
- `test_calechip_invitations.py`: `test_registered`, `test_golden[2]`, `test_bad_guest_token_422[12]`,
  `test_guest_extra_keys_422[8]`, `test_member_guest_token_422[2]`, `test_blank_names_422[2]`,
  `test_missing_required_422[6]`, `test_member_org_code`, `test_looser_than_ts_documented`,
  `test_member_is_event_invited_word_for_word[2]`, `test_guest_context_keys_exact`, `test_guest_button_url`,
  `test_guest_context_quotes_token`, `test_guest_has_no_member_links`, `test_guest_footer_escaped`,
  `test_token_in_bodies_not_subject`, `test_token_not_in_repr`, `test_token_excluded_from_dump`,
  `test_no_leak_{compose,preview_200,bad_token_422,render_exception,console_transport}`,
  `test_templates_never_name_token`, `test_guest_subject_source_clean`, `test_guest_token_metadata_pinned`.
  Bad-token reasons: `64+"\n"` is `string_too_long` (65 chars); `63+"\n"`/`63+" "` reach the pattern (`string_pattern_mismatch`).
- `test_calechip_parity.py`: 4 new `test_matches_ts_reference[invitation_*]`, 16 new `test_we_reject_what_ts_rejects`,
  extended `test_ts_reference_is_synthetic` (a `0123456789abcdef`x4 token in `cases.json` makes it fail: tried).

### Mutations run (plan list)
Each failed at least one listed test (then reverted): 1, 2, 3, 4 (quote), 5, 9 (allowlist on all fields: fails at
startup / identifier tests), 11, 12 (needed the `_debug` fix above), 13 (a no-op as written, `include_input` is not used
by the details; with `input` added to the details the 422 leak test fails), 14, 15, 17 (RegistryError at startup).
Not run by hand: 6, 7, 8, 10, 16, 18, 19 (covered by startup, `test_identifier_*`, `test_template_guard`, parity).

### Checks (actual output summary)
- `make check` after C1: `881 passed, 1 xfailed`; after C2: `936 passed, 1 xfailed`; after C3 (final): `956 passed, 1 xfailed`
  (ruff lint, `ruff format --check`, `mypy --strict` clean).
- build: not run (no Docker/dependency change).

### Allowed diffs (ready for the PR; items 1-8 are 007a's list from PR #18)
9. **Stricter than TS:** `CALECHIP_INVITATION_GUEST` refuses `org_code` and `recipient_name` with any value, including
   `null`; `CALECHIP_INVITATION_MEMBER` refuses `guest_token`, including `null`. TS accepts those nulls (verdicts
   `guest_org_code_null`, `guest_recipient_name_null`, `member_guest_token_null` = `accepted`). `kind`, `invitation_id`
   and `to` are not data keys.
10. **Looser than TS (F7):** a guest request without a `recipient_name` key and a member request without a `guest_token`
    key are accepted. TS requires both as `null`. The generator proves it: for each valid case it deletes the defaulted
    key and throws unless TS rejects.
11. `guest_token` is never repaired (`Identifier`, D10): same set as TS `^[0-9a-f]{64}$`; refusals come with reasons
    `string_pattern_mismatch` / `string_too_long` / `string_type`.

PR notes (MAIL-004 idempotency store keeps a body hash of the raw request body, never the body; `exclude=True` hides the
token from `model_dump`; ordering with MAIL-003c) as in plan `## PR notes`; calechip P6a contract as in plan.

### Out-of-plan files
None beyond the third `test_calechip_types.py` assertion noted above.

### Follow-ups (noticed, not done)
- spaceM#96: comment/close with the PR link after merge (orchestrator).
- Q40 debt is spaceM#99 (already open).
- `app/render/compose.py` builds 422 details from `loc`/`type` only, so `include_input=True` alone is not a leak; a future
  edit adding `input` to the details is what `test_no_leak_bad_token_422` guards.

### Scope self-check
- Could the diff be smaller? No: app code is the plan's list; the bulk is tests and generated goldens.
- Diff size (b27a13a..C3): app + templates +96/-5; hand-written tests +523/-5; goldens, cases and generated outputs +605/-4.

### Generator source (scratch, not in the repo)
Same as MAIL-007's, extended. Run: `python3 mkcases.py <repo>/tests/golden/calechip_ts/cases.json && /opt/node22/bin/node gen.mjs <repo>/tests/golden/calechip_ts`
(calechip checkout at `47bbdd0`, `send-event-email/` clean). The 48 existing outputs and `dates.json` stayed byte-identical.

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

// invitation_* kinds: `parseInvitationEmailRequest` requires `recipientName` as null on a guest and
// `guestToken` as null on a member. Our data omits both keys, so the missing one defaults to null
// here; `defaulted` lists the keys to delete again for the self-check below (allowed diff 10).
function toInvitationRequest(kind, data, forValid) {
  const req = toRequest(kind, data, forValid);
  delete req.recipientName;
  delete req.actorName;
  delete req.notificationId;
  req.invitationId = "00000000-0000-4000-8000-0000000000fe";
  req.inviterName = data.inviter_name;
  const defaulted = [];
  if ("recipient_name" in data) req.recipientName = data.recipient_name;
  else if (kind === "invitation_guest") (req.recipientName = null), defaulted.push("recipientName");
  if ("guest_token" in data) req.guestToken = data.guest_token;
  else if (kind === "invitation_member") (req.guestToken = null), defaulted.push("guestToken");
  return { req, defaulted };
}

for (const c of cases.valid) {
  let parsed, r;
  if (c.kind.startsWith("invitation_")) {
    const { req, defaulted } = toInvitationRequest(c.kind, c.data, true);
    parsed = t.parseInvitationEmailRequest(req);
    if (parsed === null) throw new Error(`valid case rejected by TS: ${c.name}`);
    for (const key of defaulted) {
      const stripped = { ...req };
      delete stripped[key];
      if (t.parseInvitationEmailRequest(stripped) !== null)
        throw new Error(`TS accepts ${c.name} without ${key}: allowed diff 10 is wrong`);
    }
    r = t.renderInvitationEmail(parsed, APP_URL);
  } else {
    parsed = t.parseEventEmailRequest(toRequest(c.kind, c.data, true));
    if (parsed === null) throw new Error(`valid case rejected by TS: ${c.name}`);
    r = t.renderEventEmail(parsed, APP_URL);
  }
  writeFileSync(join(out, `${c.name}.subject.txt`), r.subject);
  writeFileSync(join(out, `${c.name}.html`), r.html);
  writeFileSync(join(out, `${c.name}.txt`), r.text);
}

const verdicts = {};
for (const c of cases.invalid) {
  const parsed = c.kind.startsWith("invitation_")
    ? t.parseInvitationEmailRequest(toInvitationRequest(c.kind, c.data, false).req)
    : t.parseEventEmailRequest(toRequest(c.kind, c.data, false));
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
# MAIL-007b: invitation cases (UUIDs ...0040+). The token is the sentinel `deadbeef` x 8 (gitleaks).
T = "deadbeef" * 8
def inv_guest(n, **kw):
    d = {"inviter_name": "Trần Văn Bình", "event": ev(n), "guest_token": T}
    d.update(kw)
    return d
def inv_member(n, **kw):
    d = {"inviter_name": "Trần Văn Bình", "recipient_name": "Nguyễn Thị Ánh", "org_code": "acme-test", "event": ev(n)}
    d.update(kw)
    return d
g, m = "invitation_guest", "invitation_member"
valid += [
 {"name": "invitation_member_org", "kind": m, "data": inv_member(40, event=ev(40, s="2026-10-12", e="2026-10-14"))},
 {"name": "invitation_member_org_null", "kind": m, "data": inv_member(41, org_code=None)},
 {"name": "invitation_guest_baseline", "kind": g, "data": inv_guest(42, event=ev(42, s="2026-10-12", e="2026-10-14"))},
 {"name": "invitation_guest_escaping", "kind": g, "data": inv_guest(43, inviter_name="<b>x</b> & \"q\" 'a'", event=ev(43, name="<i>y</i> & \"r\" 'b'", loc="<u>z</u> & \"s\" 'c'"))},
]
invalid += [
 {"name": "guest_token_uppercase", "kind": g, "data": inv_guest(50, guest_token=T.upper())},
 {"name": "guest_token_63", "kind": g, "data": inv_guest(51, guest_token=T[:-1])},
 {"name": "guest_token_65", "kind": g, "data": inv_guest(52, guest_token=T + "d")},
 {"name": "guest_token_trailing_newline", "kind": g, "data": inv_guest(53, guest_token=T + "\n")},
 {"name": "guest_token_trailing_space", "kind": g, "data": inv_guest(54, guest_token=T + " ")},
 {"name": "guest_token_63_newline", "kind": g, "data": inv_guest(55, guest_token=T[:-1] + "\n")},
 {"name": "guest_token_null", "kind": g, "data": inv_guest(56, guest_token=None)},
 {"name": "guest_missing_token", "kind": g, "data": {k: v for k, v in inv_guest(57).items() if k != "guest_token"}},
 {"name": "guest_org_code_set", "kind": g, "data": inv_guest(58, org_code="acme-test")},
 {"name": "guest_org_code_null", "kind": g, "data": inv_guest(59, org_code=None)},
 {"name": "guest_recipient_name_set", "kind": g, "data": inv_guest(60, recipient_name="Nguyễn Thị Ánh")},
 {"name": "guest_recipient_name_null", "kind": g, "data": inv_guest(61, recipient_name=None)},
 {"name": "guest_blank_inviter", "kind": g, "data": inv_guest(62, inviter_name="   ")},
 {"name": "member_guest_token_set", "kind": m, "data": inv_member(63, guest_token=T)},
 {"name": "member_guest_token_null", "kind": m, "data": inv_member(64, guest_token=None)},
 {"name": "member_blank_recipient", "kind": m, "data": inv_member(65, recipient_name="   ")},
]
json.dump({"valid": valid, "invalid": invalid}, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
open(sys.argv[1], "a").write("\n")
```
