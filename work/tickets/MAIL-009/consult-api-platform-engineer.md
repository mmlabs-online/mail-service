# Consult — api-platform-engineer (MAIL-009, 2026-12-05)

**MAIL-009 consult (api-platform-engineer, read-only). Nothing edited, committed or pushed.**

## Findings

1. **simap's spec does NOT describe a device-assign email.** `/home/user/mmlabs-online/simap/docs/spec-v1.md` is the only place it covers this event:
   - DEV-07 (l.435) says the member gets an **NTF-01 in-app** notification on assign (D129).
   - NTF-01 (l.1047) says "No email, no push".
   - §9 non-goals (l.1405) lists "Notifications by email or push".
   - DEV-10 (l.464) and REG-02 (l.813) repeat "no email in v1".
   - A grep for mail-service, mail.mmlabs and SMTP in simap's docs finds nothing. `go-live.md` and `docs/requests/` have no mail item for this.

   So the ticket's "fields are a draft until simap has a spec" cannot be closed by reading simap's spec. M9/M13 (mail-service spec) and simap's spec disagree on whether simap sends this mail at all. Decide this at PLAN. It's more than a field question.

2. **Reconciliation of the draft with simap's Device and Member model** (`src/lib/devices/types.ts`, spec §4 l.138-139):
   - Device `name`: max **120** in simap. The draft says 100, so a valid simap device could return 422. Use 120.
   - Device `type`: free text or catalog name, max **60** in simap. The draft says 50. Use 60.
   - Device `code`: simap has no `code`. Its identifier is the **inventory number** (unique, required, max 60). Spec §9 usage already sends `code: device.code`. Keep the wire name `code` (it is in M13 and the spec example) and map it from the inventory number. Max 60 (draft 50). This is a naming mismatch to confirm, not a blocker.
   - `member_name`: simap display name, max 50 (`DISPLAY_NAME_MAX`). The draft's 100 is fine and looser.
   - `assigned_by`: the actor's display name. Same limit, 100 is fine.
   - `assigned_at`: simap stores UTC and shows UTC+7 for every org (D35/D79). The caller therefore sends an offset such as `+07:00`. Named zones such as `Asia/Ho_Chi_Minh` are not possible in ISO input, so "timezone given" means the offset.
   - Link origin: `https://simap.mmlabs.online` (go-live item 1). The My Devices page is POR-03 (device history is DEV-11). simap's actual route is not documented.
   - simap also has optional assign `note` (500 chars) and `expiry_date`. They are not in the draft. Both are additive later and `note` is free text, so leave them out of v1.

3. **Model under D5** (`/home/user/wt-MAIL-009/app/registry/model.py` `_leaf_paths`):
   - A nested `device: Device(MailData)` is allowed. The walker recurses into `MailData` subclasses.
   - `X | None` is allowed, and `AwareDatetime`, `PlainText` (needs `max_length` 1..2000) and `HttpUrl` (must be listed in `link_fields`) are all allowed.
   - Optional fields should be `PlainText | None = Field(default=None, max_length=N)`, as in `tests/fixtures/example_type.py`.
   - Nested link paths use dotted names, so `link_fields=("link",)` is fine.
   - Spec §5's code sketch matches D5. The mail-service spec's Device block (§5) needs only the max-length changes above.

4. **Timezone handling** (checked with pydantic directly):
   - Naive `2026-12-04T09:00:00` and date-only `2026-12-04` give a `timezone_aware` error. `compose` maps that to `invalid_data` with `{field:"data.assigned_at", reason:"timezone_aware"}` (422, `InvalidDataError`). Acceptance criterion 3 is met.
   - **Gap:** a JSON number such as `1796000000`, or the string `"1796000000"`, is accepted as a UTC datetime, so a caller with no timezone info passes silently. The same gap already exists for the example fixture.
   - `Z` is accepted and renders as UTC. `+07` without minutes gives `datetime_from_date_parsing`.
   - The offset is preserved: `2026-12-04T09:00:00+07:00` gives `strftime('%Y-%m-%d %H:%M %z|%Z')` = `2026-12-04 09:00 +0700|+07:00`. `Z` gives `+0000|UTC`.
   - There is no strftime filter in the environment, but `assigned_at.strftime(...)` works in the templates because the renderer is a non-sandboxed Jinja env and the context is `model_dump(mode="python")`, which keeps the datetime object.

5. **Subject and header safety:**
   - The subject is a code-owned Jinja template, rendered with autoescape off and then `" ".join(split())`, so any CR/LF collapses (`app/render/env.py`).
   - `PlainText` already rejects control, format and `Zl`/`Zp` characters, so device names can't inject line breaks.
   - `build_email` sets the header through `EmailMessage` with the SMTP policy, which refuses CR/LF and encodes non-ASCII as RFC 2047.
   - Subject length is bounded by name max 120, plus a fixed prefix of about 35 chars.
   - **PlainText false positives:**
     - Device names or member names with dotted tokens are rejected with `plain_text_link`. Examples: "Node.js box", "J.Smith", "N.V.An", or any name with a domain-shaped token.
     - Digits-only parts pass (`Dell 15.6`, `LAP.001`).
     - `MBP-14 #23` passes.
     - This is a data-quality issue for simap, which will get 422 and must fall back (see Recommendations).

6. **Link origin:**
   - `check_links` requires scheme, host and port to equal an entry in `MAIL_APP_ORIGINS["simap"]` (`app/render/links.py`, D3).
   - An empty config rejects every link, so with no `simap` entry a `link` returns `link_not_allowed`.
   - It rejects userinfo.
   - It checks origin only, not path.
   - The template must emit `link` only inside `{% if link %}`.

7. **Existing scaffolding:**
   - `app/registry/__init__.py` has `ALL_TYPES = ()` and a docstring saying per-app modules `app/registry/<app>.py` export `TYPES`.
   - `templates/` has only `_layouts/mmlabs.html.j2`, which includes `_content_template` and the footer "Do not reply to this message."
   - The existing example goldens (`tests/golden/SIMAP_EXAMPLE_NOTICE.*`) use `starts_at.isoformat()`.
   - `tests/golden_helper.assert_golden(name, rendered)` writes `.subject.txt`, `.html` and `.txt`, and regenerates with `UPDATE_GOLDEN=1`.
   - `tests/test_types_api.py` asserts `/v1/types` for simap returns exactly `["SIMAP_EXAMPLE_NOTICE"]`, but against the test registry fixture, so adding the real type to `ALL_TYPES` will not break it. Check that `create_app` startup tests (`tests/test_startup.py`) still build the real registry.

## Recommendations

(Each is tied to a ticket acceptance criterion.)

1. **Data model** in new `/home/user/wt-MAIL-009/app/registry/simap.py`, exporting `TYPES`. Wire it into `ALL_TYPES` in `app/registry/__init__.py` (the spec §5 sketch fits the D5 rules):
   ```
   class Device(MailData):  name: PlainText max 120; code: PlainText|None max 60; type: PlainText|None max 60
   class DeviceAssignData(MailData): member_name max 100; device: Device; assigned_by max 100;
                                     assigned_at: AwareDatetime; link: HttpUrl|None = None
   MailType(name="SIMAP_DEVICE_ASSIGN", app="simap", template="simap/device_assign", layout="mmlabs",
            subject="A device was assigned to you: {{ device.name }}", link_fields=("link",), priority=NORMAL)
   ```
   Keep `to` as the single recipient via the existing envelope. Do not add `note` or `expiry_date`.
2. **Strict datetime (criterion 3).** Close the unix-timestamp hole in the model, not the registry. A plain/before validator is refused by the walker, so use one of these:
   - (a) Accept it and document it (cheapest).
   - (b) Add a shared `StrictAwareDatetime = Annotated[AwareDatetime, Field(strict=True)]`. Strict mode rejects ints and floats and accepts only ISO strings or datetimes in JSON (verify with a test).
   - The walker's `_SCALARS` uses identity (`inner is s`), so an `Annotated` alias must unwrap to `AwareDatetime`. The walker already unwraps `Annotated` into `inner` plus metadata (`typing.Annotated` branch).
   - Add a test: int `1796000000`, naive string, date-only string and `"2026-12-04T09:00:00"` all return 422 with `timezone_aware` or a type error. Without strict mode, the int case has to be asserted as accepted or the fix applied.
3. **Rendering format (criterion 3).** Render `{{ assigned_at.strftime('%Y-%m-%d %H:%M') }} (UTC{{ offset }})`.
   - To get a human-readable offset, either use `%z` as `+0700` or format the colon form in the template.
   - Do not call `astimezone()`: it would convert to server time or UTC instead of "the timezone given".
   - Proposed line: `Assigned: 2026-12-04 09:00 (UTC+07:00)`. Use identical wording in HTML and text.
   - Add a second golden input with a non-+07 offset (for example `-05:00`) to prove the offset is kept.
4. **Optional rows (criterion 2).** Wrap rows in `{% if device.code %}` and `{% if device.type %}`, with no label and no empty line when absent. The link row should be `{% if link %}...{% endif %}` in both templates. Keep Jinja whitespace control tight and check the `.txt` golden for stray blank lines. The example text template shows the `{% endif %}` trailing-newline idiom to copy.
5. **Templates.** Create `templates/simap/device_assign.html.j2` and `.txt.j2`.
   - Greeting is "Hello {{ member_name }}," in English (M13 keeps English).
   - Body: device name, optional code and type, "Assigned by", and the assigned time.
   - Optional link: `<a href="{{ link }}">View your devices</a>` in HTML, and `View your devices: {{ link }}` in text.
   - Autoescape is on for HTML. Never use `|safe`.
6. **Golden tests (criterion 4, `tests/test_golden.py` or a new `tests/test_simap_device_assign.py`).**
   - Full: Vietnamese names (Unicode), code, type, link, `+07:00`.
   - Minimal: required fields only (`device.name`, `member_name`, `assigned_by`, `assigned_at`) with `Z` or `+00:00`.
   - Both go through `compose(...)` with `origins={"simap": ["https://simap.mmlabs.online"]}` (not `ORIGINS` from conftest unless it has the same value).
   - Assert on `rendered.subject == "A device was assigned to you: <name>"`.
   - Add registry/model tests:
     - registry builds with `ALL_TYPES`;
     - `/v1/types` for simap lists the type;
     - schema has `x-plain-text` on the string fields;
     - `extra` keys are 422;
     - wrong app (calechip caller) gets `type_not_allowed`;
     - naive datetime gives `timezone_aware`;
     - `link` outside the allowed origin gives `origin_not_allowed`;
     - link absent passes with no origin configured (`link: null`);
     - a name that PlainText rejects (`Node.js box`) gives `plain_text_link`.
   - A preview test could cover a subject with a hostile device name (`foo\r\nBcc: x`): control characters are rejected.
7. **Failure semantics for simap.**
   - Document that a 422 `plain_text_link` on `device.name` or `member_name` is a data-quality failure the caller must handle.
   - A fallback is for simap to send the inventory number as the name, or to strip dotted tokens. That is simap's choice.
   - The `Idempotency-Key` example in the spec (`device-assign:${assignment.id}`) is already right.
8. **Config.** Document in MAIL-006 or the deployment entry that `MAIL_APP_ORIGINS` must contain `{"simap":["https://simap.mmlabs.online"]}` (D3). Without it every `link` is rejected.

## Risks

- **Spec conflict (high):** simap says no email in v1 and uses in-app NTF-01, while mail-service M9/M13 assume simap sends this mail. Building the type before simap decides could ship an unused type, or the simap P6b ticket may drop it. It is cheap and additive, but flag it.
- Max lengths in the draft (100/50/50) were stricter than simap (120/60/60). A valid device would fail with 422. Fixing this now is non-breaking. Loosening later is safe (relaxing a constraint), but tightening later is breaking.
- Renaming `code` to `inventory_number` later would be breaking, so decide the wire name now.
- Unix-timestamp acceptance in `AwareDatetime` silently satisfies "timezone given" without a real timezone. Fixing it after callers integrate would be a tightening.
- PlainText rejects dotted tokens in names. Real device names ("Dell Latitude 5440 v2.0" passes, "Node.js build box" fails) and member display names (`J.Smith`) will produce 422 on some assignments. The caller (simap) must handle this. Weakening PlainText is out of scope (D5, debt #86).
- `High` path risk: `app/**` is a High path per the ticket, so plan-approval applies. The new files are templates and a registry module only. No money, secrets or migrations are touched.
- Template calls `assigned_at.strftime(...)` in a non-sandboxed Jinja env. This is fine because the context is validated data only, but note it if the environment is ever sandboxed.
- Golden file churn: `UPDATE_GOLDEN=1` must be run once and the new snapshots reviewed. Wrong whitespace in optional rows is the likely defect.

## Open questions

1. **Does simap want this email at all, given its spec says no email in v1 and in-app NTF-01 only?** Proposed default: build the type as planned (it is M9/M13 and Ming-approved, and additive), but record at PLAN that simap's DEV-07 currently covers only in-app notification. Open a `decision` issue and a simap-side debt item ("simap DEV-07 spec: add email, or drop SIMAP_DEVICE_ASSIGN"). Ming decides.
2. **Wire name for the device identifier: `code` or `inventory_number`?** Proposed default: keep `code` (spec §5 and M13 usage example), documented as "the device's inventory number in simap".
3. **Max lengths.** Proposed default: device `name` 120, `type` 60, `code` 60, `member_name` 100, `assigned_by` 100 (the last two are looser than simap's 50, for headroom).
4. **Reject numeric timestamps for `assigned_at`?** Proposed default: yes, add a shared strict aware-datetime alias and a test, so only ISO strings with an offset pass. If Ming prefers to keep the plain `AwareDatetime`, document the quirk.
5. **Time display.** Proposed default: show the time exactly as given with its offset, as `2026-12-04 09:00 (UTC+07:00)`, and no conversion to UTC+7. This follows criterion 3.
6. **Optional `note` and `expiry_date` fields from simap's DEV-07.** Proposed default: out of v1 (additive later, `note` is free text from managers).
7. **Link path.** Proposed default: origin-only check, path is simap's concern. Suggest simap links to My Portal → My devices. The origin value is `https://simap.mmlabs.online`, confirmed in simap's `docs/go-live.md` item 1.

Files read: `/home/user/wt-MAIL-009/work/tickets/MAIL-009/ticket.md`, `docs/spec-v1.md` §0, §5, §9, `work/decisions.md` (D3, D5), `app/registry/model.py`, `app/registry/__init__.py`, `app/mail/text.py`, `app/mail/apps.py`, `app/mail/types.py`, `app/render/{env,links,compose,message}.py`, `app/core/errors.py`, `app/core/config.py`, `templates/_layouts/mmlabs.html.j2`, `tests/fixtures/example_type.py`, `tests/golden_helper.py`, `tests/test_golden.py`, and `/home/user/mmlabs-online/simap/docs/{spec-v1.md,go-live.md}`, `src/lib/devices/types.ts`.
