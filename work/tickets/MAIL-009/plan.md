Status: READY

# Plan — MAIL-009: SIMAP_DEVICE_ASSIGN mail type

READY on stated defaults. Gate `plan-approval` applies (High path `app/**`). The questions for Ming are under
`## Questions for Ming (with defaults)`. Q1 (does simap want this mail at all) does not change the code. It decides
whether we build the type now or park it. If Ming answers "park", the ticket goes back to BACKLOG and nothing here
is implemented.

## Scope summary
- `docs/spec-v1.md` §0 **M9**: "`SIMAP_DEVICE_ASSIGN` goes to **the member the device is assigned to**."
- `docs/spec-v1.md` §0 **M13**: "… one `to` per request; `SIMAP_DEVICE_ASSIGN` fields as drafted in §5, one type for now."
  It also says "templates keep their current language (English)".
- `docs/spec-v1.md` §5 table (l.117): "`SIMAP_DEVICE_ASSIGN` | `simap` | normal | draft: `member_name`,
  `device{name, code?, type?}`, `assigned_by`, `assigned_at`, `link?` | new". Then l.119: "`to` … = the assigned member's
  email (M9). Fields are a draft until the simap spec exists."
- `docs/spec-v1.md` §5 code sketch (l.122-149): `Device` / `DeviceAssignData` / `register(MailType(name="SIMAP_DEVICE_ASSIGN",
  app="simap", template="simap/device_assign", layout="mmlabs", subject="A device was assigned to you: {{ device.name }}",
  link_fields=["link"], priority=Priority.NORMAL))`.
- `docs/spec-v1.md` §9 checklist (l.335-341): "data model + `register(...)` in `app/registry/<app>.py`, templates in
  `templates/<app>/`, golden test."
- `work/decisions.md` **D3**: "`MAIL_APP_ORIGINS` … Empty = every link rejected (fail closed)."
- `work/decisions.md` **D5**: "Every data leaf must be an allowed type: `PlainText` (required `max_length` …), `HttpUrl`
  declared in `link_fields`, … `AwareDatetime`, … nested `MailData`, and `X | None` of these."
- Ticket scope: the type, its data, and "Recipient = the assigned member (caller's choice; one `to`)". Out of scope:
  unassign/return mails and simap's own sending code.
- CLAUDE.md **R3**: "Every type is one registry entry … with a golden render test."

**Conflict found by the consult** (`consult-api-platform-engineer.md` Finding 1). simap's own spec
(`/home/user/mmlabs-online/simap/docs/spec-v1.md`) says the member gets only an **in-app** NTF-01 notification on assign:
- DEV-07 l.435 and NTF-01 l.1047: "No email, no push".
- §9 non-goals l.1405: "Notifications by email or push".
- DEV-10 l.464 and REG-02 l.813: "no email in v1".

M9/M13 still win for this repo (loop.config: "decisions M1–M13 in §0 win over the rest"). See Q1.

**Field reconciliation (adopted from the consult, Finding 2).** The draft max lengths were tighter than simap's own
limits, so a valid simap device would get a 422. The plan uses simap's limits:
- device `name`: 120
- `type`: 60
- `code`: 60. In simap this is the inventory number. The wire name stays `code`.
- `member_name` and `assigned_by`: 100, kept from the draft. simap's own limit is 50.

These are Q2/Q3.

## Acceptance criteria → verification
| # | Criterion | How the reviewer verifies it |
|---|---|---|
| 1 | Valid data renders subject `A device was assigned to you: <device name>` plus HTML and text | `tests/test_simap_device_assign.py › test_subject_full`, `test_golden_full`: `rendered.subject == "A device was assigned to you: MBP-14 #23"`, and `html`/`text` are non-empty and match the goldens |
| 2 | Optional fields absent → their rows are omitted, no empty labels | `test_golden_minimal`: the minimal golden `.html`/`.txt` hold no `Inventory number`, `Type` or `View your devices`, and the `.txt` has no blank line where a row was dropped. `test_optional_rows_omitted` asserts the labels are absent in both parts, and also with `link: null`, `code: null` and `type: null` sent explicitly |
| 3 | `assigned_at` renders in the timezone given; missing timezone → 422 | `test_assigned_at_keeps_offset` (`+07:00` → `2026-12-04 09:00 (UTC+07:00)`; `-05:00` → `(UTC-05:00)`; `Z` → `(UTC+00:00)`; no conversion). `test_assigned_at_naive_422` is parametrized over a naive datetime and a date-only value: `InvalidDataError`, details `[{"field": "data.assigned_at", "reason": "timezone_aware"}]` |
| 4 | Golden test covers full and minimal data | `test_golden_full`, `test_golden_minimal` → `tests/golden/SIMAP_DEVICE_ASSIGN.full.{subject.txt,html,txt}` and `SIMAP_DEVICE_ASSIGN.minimal.{…}` |
| 5 | (R3/D5) The type registers under the default-deny walker and is wired into `ALL_TYPES` | `test_in_real_registry`: `build_registry()` (real `ALL_TYPES`) has `get("SIMAP_DEVICE_ASSIGN")` with app `simap` and priority `normal`. `make check` passes, including `tests/test_startup.py › test_import_ok_by_default` |
| 6 | (R2/M13) Only simap may send it; one recipient (existing envelope) | `test_foreign_app_403`: `caller_app="calechip"` → `TypeNotAllowedError`. Recipient handling is unchanged envelope code (MAIL-002b/MAIL-004), with nothing to add here |
| 7 | (D3/R4) `link` only to simap's origins, escaped | `test_link_off_origin_422` → `LinkNotAllowedError` with `{"field":"link","reason":"origin_not_allowed"}`. `test_link_absent_no_origins_ok`: with no link and `origins={}`, it renders. `test_html_escapes_data`: a `<b>&"` device name appears escaped in the HTML and raw in the text and subject |

## Ming verification after merge
None. Rendering is fully covered by goldens. A staging preview waits for MAIL-006 (D4).

## Files to create / modify
| File | Change | Required because | High path? |
|---|---|---|---|
| `app/registry/simap.py` | **new**. `Device(MailData)`, `DeviceAssignData(MailData)`, `SIMAP_DEVICE_ASSIGN = MailType(...)`, `TYPES: tuple[MailType, ...] = (SIMAP_DEVICE_ASSIGN,)` | spec §5 sketch; `app/registry/__init__.py` docstring ("Per-app modules … export `TYPES`") | **Yes** (`app/**`) |
| `app/registry/__init__.py` | Two lines only: `from app.registry import simap as _simap` (placed with the other imports) and `ALL_TYPES: tuple[MailType, ...] = (*_simap.TYPES,)` (l.8). See the hotspot note in Assumptions | wire the type into startup | **Yes** |
| `templates/simap/device_assign.html.j2` | **new**. HTML content block, included by the existing `_layouts/mmlabs.html.j2` | spec §5 `template="simap/device_assign"` | No (Medium) |
| `templates/simap/device_assign.txt.j2` | **new**. Plain-text part | same | No (Medium) |
| `tests/test_simap_device_assign.py` | **new**. Model, compose and golden tests listed below | R3; ACs 1–7 | No |
| `tests/golden/SIMAP_DEVICE_ASSIGN.full.subject.txt`, `.full.html`, `.full.txt`, `.minimal.subject.txt`, `.minimal.html`, `.minimal.txt` | **new**. Generated once with `UPDATE_GOLDEN=1 uv run pytest tests/test_simap_device_assign.py`, then read line by line | AC 4 | No |

Not touched: `templates/_layouts/mmlabs.html.j2`, `app/render/**`, `app/registry/model.py`, `app/mail/text.py` and
`tests/conftest.py`. The tests pass their own `origins` and do not use or change the shared `ORIGINS`.

## Data model / migration
No DB. Pydantic data model in `app/registry/simap.py`. The imports follow `tests/fixtures/example_type.py`:
`from pydantic import AwareDatetime, Field, HttpUrl`, `from app.mail.text import PlainText`,
`from app.mail.types import Priority`, `from app.registry.model import MailData, MailType`. Import from `.model`, not
from `app.registry`, so the package `__init__` importing `simap` does not create an import cycle.

```python
class Device(MailData):
    name: PlainText = Field(max_length=120)
    code: PlainText | None = Field(default=None, max_length=60)   # simap: inventory number
    type: PlainText | None = Field(default=None, max_length=60)

class DeviceAssignData(MailData):
    member_name: PlainText = Field(max_length=100)
    device: Device
    assigned_by: PlainText = Field(max_length=100)
    assigned_at: AwareDatetime
    link: HttpUrl | None = None          # D3: checked against MAIL_APP_ORIGINS["simap"]

SIMAP_DEVICE_ASSIGN = MailType(
    name="SIMAP_DEVICE_ASSIGN", app="simap", data=DeviceAssignData,
    template="simap/device_assign", layout="mmlabs",
    subject="A device was assigned to you: {{ device.name }}",
    link_fields=("link",), priority=Priority.NORMAL,
)
TYPES: tuple[MailType, ...] = (SIMAP_DEVICE_ASSIGN,)
```

Notes:
- `MailType.link_fields` is a tuple (`model.py` l.52), not the list shown in the spec sketch.
- Plain `AwareDatetime` is used. No strict alias: see Q4. The consult's suggestion
  `Annotated[AwareDatetime, Field(strict=True)]` was **checked and rejected**. `compose` calls `model_validate(dict)`
  (python mode), and in python mode strict refuses ISO strings too. With pydantic 2.14.4 the value
  `"2026-12-04T09:00:00+07:00"` gives `datetime_type`. Strict only helps in `model_validate_json`.
- `note` and `expiry_date` from simap DEV-07 are not added (Q6).

## API contract
No endpoint change. `GET /v1/types` for caller `simap` now also lists `SIMAP_DEVICE_ASSIGN` (priority `normal`,
`link_fields: ["link"]`, `data_schema` from the model). `POST /v1/preview` works for it in local/test (D4).

## Tests to write
All tests are in `tests/test_simap_device_assign.py`. The module sets up:
- `REG = build_registry(TYPES)`, with the default renderer and real `templates/`. This keeps the tests separate from
  the other types in the batch.
- `ORIGINS = {"simap": ["https://simap.mmlabs.online"]}`.

Data constants:
- `FULL`:
  - `member_name` "Nguyễn Thị Ánh"
  - `device{name:"MBP-14 #23", code:"LAP-0023", type:"Laptop"}`
  - `assigned_by` "Trần Văn Bình"
  - `assigned_at` "2026-12-04T09:00:00+07:00"
  - `link` "https://simap.mmlabs.online/portal/devices"
- `MINIMAL`:
  - `member_name` "An"
  - `device{name:"MBP-14 #23"}`
  - `assigned_by` "Binh"
  - `assigned_at` "2026-12-04T02:00:00Z"

`MINIMAL` matches spec §9's curl example, except that it uses `Z`.

| Test (file › name) | Covers |
|---|---|
| `test_simap_device_assign.py › test_in_real_registry` | AC 5. The real `build_registry()` contains the type with app `simap`, priority `NORMAL`, `link_fields == ("link",)`. Assert membership only, not an exact list, because MAIL-007/008 add types |
| `› test_golden_full` | ACs 1 and 4. `assert_golden("SIMAP_DEVICE_ASSIGN.full", compose(..., data=FULL))` |
| `› test_golden_minimal` | ACs 2 and 4. `assert_golden("SIMAP_DEVICE_ASSIGN.minimal", compose(..., data=MINIMAL))` |
| `› test_subject_full` | AC 1. The subject is exactly `A device was assigned to you: MBP-14 #23` |
| `› test_optional_rows_omitted` | AC 2. Parametrized with: keys absent, and `code/type/link` set to explicit `None`. Neither `html` nor `text` contains `Inventory number`, `Type:` or `View your devices`. The text has no `\n\n\n` |
| `› test_assigned_at_keeps_offset` | AC 3. Parametrized: `+07:00` → `2026-12-04 09:00 (UTC+07:00)`, `-05:00` → `(UTC-05:00)`, `Z` → `2026-12-04 02:00 (UTC+00:00)`. The string appears in both `html` and `text` |
| `› test_assigned_at_naive_422` | AC 3. Parametrized over `"2026-12-04T09:00:00"` and `"2026-12-04"`. Raises `InvalidDataError`, and the `details` are `[{"field":"data.assigned_at","reason":"timezone_aware"}]` |
| `› test_assigned_at_numeric_timestamp_known_gap` | Q4 default. `pytest.mark.xfail(strict=True, reason="AwareDatetime accepts unix timestamps; debt issue")` asserts that `1796000000` → `InvalidDataError`. It flips to XPASS, so the build fails, when someone closes the gap |
| `› test_required_fields_422` | Removing each of `member_name`, `device`, `device.name`, `assigned_by` and `assigned_at` → `InvalidDataError` with the matching field path and reason `missing` |
| `› test_extra_key_422` | `device.serial` → `extra_forbidden` at `data.device.serial`. A top-level `note` → `data.note`, `extra_forbidden` |
| `› test_max_lengths` | `device.name` at 120 passes and 121 → `string_too_long`. `device.code` and `device.type` at 60 pass and 61 fail. `member_name` and `assigned_by` at 100 pass and 101 fail |
| `› test_plain_text_rejections` | Parametrized: `device.name="Node.js box"` and `member_name="J.Smith"`, plus `device.name="foo\r\nBcc: x"` for header safety (R4). Each → `plain_text_link` at its path. Documents the data-quality failure simap must handle |
| `› test_foreign_app_403` | AC 6. `caller_app="calechip"` → `TypeNotAllowedError` |
| `› test_link_off_origin_422` | AC 7. `link="https://evil.example/x"` → `LinkNotAllowedError`, details `[{"field":"link","reason":"origin_not_allowed"}]` |
| `› test_link_absent_no_origins_ok` | AC 7 and D3. `MINIMAL` with `origins={}` renders. The same data plus a link with `origins={}` → `LinkNotAllowedError` (fail closed) |
| `› test_html_escapes_data` | R4. `device.name='<b>&"x'` is a PlainText-legal value. The HTML has `&lt;b&gt;&amp;&#34;x`. The text and subject keep it raw. `|safe` is never used |
| `› test_schema_marks_plain_text` | `REG.schema("SIMAP_DEVICE_ASSIGN")`: `member_name`, `assigned_by` and the `Device` `name`/`code`/`type` carry `x-plain-text`, and `additionalProperties` is false |

## Approach
1. Create `app/registry/simap.py` exactly as in "Data model". Run `uv run python -c "from app.registry import build_registry; build_registry()"` and expect no `RegistryError`. The walker accepts nested `MailData`, `PlainText | None` with `max_length`, `AwareDatetime`, and `HttpUrl | None` listed in `link_fields`. See `model.py` l.74-125 and `tests/test_registry.py` l.196-208.
2. Edit `app/registry/__init__.py`. Add one import line, and change l.8 to `ALL_TYPES: tuple[MailType, ...] = (*_simap.TYPES,)`. Make no other edits, and do not re-sort or reflow the file (merge hotspot).
3. Create `templates/simap/device_assign.html.j2`. The content is included by the layout, so it has no `<html>`/`<body>`. All values use autoescape, with no `|safe`:
   ```
   <p>Hello {{ member_name }},</p>
   <p>A device was assigned to you.</p>
   <p>Device: {{ device.name }}</p>
   {% if device.code %}<p>Inventory number: {{ device.code }}</p>
   {% endif %}{% if device.type %}<p>Type: {{ device.type }}</p>
   {% endif %}<p>Assigned by: {{ assigned_by }}</p>
   <p>Assigned at: {{ assigned_at.strftime('%Y-%m-%d %H:%M (UTC%:z)') }}</p>
   {% if link %}<p><a href="{{ link }}">View your devices</a></p>
   {% endif %}
   ```
4. Create `templates/simap/device_assign.txt.j2` with the same wording and the same `{% endif %}`-before-next-line idiom as `tests/fixtures/templates/example/notice.txt.j2`, so a dropped row leaves no blank line:
   ```
   Hello {{ member_name }},

   A device was assigned to you.

   Device: {{ device.name }}
   {% if device.code %}Inventory number: {{ device.code }}
   {% endif %}{% if device.type %}Type: {{ device.type }}
   {% endif %}Assigned by: {{ assigned_by }}
   Assigned at: {{ assigned_at.strftime('%Y-%m-%d %H:%M (UTC%:z)') }}
   {% if link %}
   View your devices: {{ link }}
   {% endif %}
   ```
   - `%:z` is supported by Python 3.12's `strftime`, and the project requires ≥3.12.5. It was verified to give `+07:00`, `+00:00` for `Z`, and `-05:30`.
   - Never call `astimezone()`: Q5 and AC 3 say "the timezone given".
   - The context is `model_dump(mode="python")` (`app/render/env.py` l.44), so `assigned_at` is a `datetime` and `link` is an `HttpUrl`, which renders via `str`.
5. Write `tests/test_simap_device_assign.py`, then run `UPDATE_GOLDEN=1 uv run pytest tests/test_simap_device_assign.py` once. Read all 6 golden files and check for stray blank lines, the escaping, and Vietnamese diacritics. Then run `make check` without the flag.
6. Run `make check` and `docker build .`.

CLAUDE.md rules:
- **R1**: no logging is added.
- **R2**: app `simap` matches the prefix, which the registry enforces.
- **R3**: one registry entry, plus goldens.
- **R4**: autoescape, the link only inside `{% if link %}`, the subject from code, and PlainText blocks CR/LF.
- **R8**: there are no changes in simap. Any simap-side work becomes a simap ticket or debt item (Q1).
- **D5**: only allowed leaf types are used.

## Specialist input used
From `consult-api-platform-engineer.md`:
- Adopted **Rec 1**, the model and limits 120/60/60/100/100, with no `note`/`expiry_date`.
- Adopted **Rec 3**: render in the given offset with no `astimezone`. Simplified with `%:z`, and a `-05:00` case added.
- Adopted **Rec 4**: optional-row idiom.
- Adopted **Rec 5**: templates and wording. "View your devices" is used.
- Adopted **Rec 6** in part. All the listed model and compose tests are kept. The `/v1/types` HTTP test is replaced by `test_in_real_registry`, because the existing types-API tests already cover the endpoint against a registry.
- Adopted **Rec 7** as a note for simap in Q1/Q8. **Rec 8**, the `MAIL_APP_ORIGINS` config, is a deployment note in Q7.
- **Rec 2(b) rejected**: `Field(strict=True)` breaks ISO-string input under `model_validate` (python mode). This was verified. The working alternative needs a new `BeforeValidator` and an exception in the walker's validator check (`model.py` l.103-108, `app/mail/text.py::is_own_validator`), which is a cross-cutting High-path change. It is put to Ming as Q4 with default "document and track as debt". Rec 2(a) was taken, plus a strict xfail test so the gap stays visible.
- Took the consult's Finding 1 and Open questions 1–7, merged into the Questions below.

## Assumptions
- **Merge hotspot, batch 2026-12-05-1.** MAIL-007 (calechip) and MAIL-008 (identity) branch off the same `main`. Each adds `app/registry/<app>.py` and appends to `ALL_TYPES` in `app/registry/__init__.py`. MAIL-009 changes that file by exactly **one import line plus one tuple entry**. The second and third merges resolve the conflict by keeping every import and every `*_<app>.TYPES` entry. That is trivial.
- **mmlabs layout, MAIL-008.** MAIL-008 will change `templates/_layouts/mmlabs.html.j2` on its branch: CID logo, `lang="en"`, new footer, a `_subject` in the layout context, and `RenderedMail.inline` / `build_email` related-part support. MAIL-009 does **not** edit the layout or anything under `app/render/**`. All device-assign markup lives in `templates/simap/device_assign.{html,txt}.j2`. Whichever of MAIL-008/MAIL-009 merges second rebases and regenerates its goldens with `UPDATE_GOLDEN=1`. For MAIL-009 that is `SIMAP_DEVICE_ASSIGN.full.html` and `.minimal.html`. The `.txt` and `.subject.txt` files do not use the layout. The existing `SIMAP_EXAMPLE_NOTICE.html` golden changes with the layout too, which is MAIL-008's job. The new content template must not depend on layout-only variables such as `_subject`.
- **`tests/conftest.py`.** Other tickets may add `ORIGINS` entries. MAIL-009 does not edit conftest: `ORIGINS` already has a `simap` line (`https://simap.example.test`), and these tests pass their own `{"simap": ["https://simap.mmlabs.online"]}`.
- **No shared datetime helper.** The default for Q4 adds no helper. If Ming picks Q4 option B, the helper goes in its own small module, `app/mail/datetimes.py` (`StrictAwareDatetime`), which MAIL-007 can reuse. The walker/`is_own_validator` change would then be a separate small ticket, so MAIL-009 can merge on its own.
- **simap's `code` is its inventory number.** The user-facing label is "Inventory number", which is what simap members see in simap. The wire name stays `code` (Q2).
- **Follow-up issues.** The planner cannot open issues, so the orchestrator files these in the workspace repo:
  - a `decision` issue for Q1;
  - a `debt` issue with `project:mail-service` for Q4, the unix-timestamp gap;
  - a simap-side debt item: "simap DEV-07: add email, or drop SIMAP_DEVICE_ASSIGN".

## Questions for Ming (with defaults)
1. **Does simap want this email at all?** simap's spec says no email in v1, only the in-app NTF-01 notification (DEV-07 l.435, NTF-01 l.1047, §9 l.1405), while M9/M13 here assume it sends this mail. *Why it matters:* we could ship a type nobody calls. The cost is low: it is additive and about 300 lines, most of them tests and goldens. *Default:* **build it now** as M9/M13 say, and open a `decision` issue plus a simap debt item ("DEV-07: add email, or drop `SIMAP_DEVICE_ASSIGN`"). If Ming says "park", MAIL-009 goes back to BACKLOG with this plan kept.
2. **Wire name for the device identifier: `code` or `inventory_number`?** *Why:* renaming later is a breaking change. *Default:* **`code`** (spec §5, M13, §9 usage), documented as simap's inventory number, with the email label "Inventory number".
3. **Max lengths.** *Why:* the draft's 100/50/50 would 422 valid simap devices, which allow 120/60/60. Loosening later is safe. Tightening later breaks callers. *Default:* `device.name` 120, `device.code` 60, `device.type` 60, `member_name` 100, `assigned_by` 100. The last two are looser than simap's 50.
4. **Reject numeric timestamps for `assigned_at`?** `AwareDatetime` accepts `1796000000` or `"1796000000"` as UTC, so a caller with no timezone passes silently. The same gap exists for any `AwareDatetime` field, so it also affects MAIL-007. *Why:* closing it after callers integrate is a tightening. The simple strict mode does not work here, because it also refuses ISO strings under `model_validate`. Options:
   - **A:** document it, add a strict xfail test and a `debt` issue.
   - **B:** a shared `StrictAwareDatetime` in `app/mail/datetimes.py`, with a `BeforeValidator` that refuses int, float and digit-only strings, recognised by the walker. That is a High-path change to `model.py`/`text.py`, done as a separate small ticket before MAIL-007/009 merge.

   *Default:* **A** in MAIL-009, with B as the follow-up ticket if Ming wants it.
5. **Time display.** *Default:* the time exactly as given, with its offset, e.g. `Assigned at: 2026-12-04 09:00 (UTC+07:00)`. No conversion to UTC+7 or to server time (AC 3).
6. **Optional `note` (500 chars) and `expiry_date` from simap DEV-07.** *Default:* **not in v1**. Both can be added later without breaking anything. `note` is free text from managers, and PlainText would reject URLs in it.
7. **Link and config.** *Default:* check the origin only, and leave the path to simap (suggest My Portal → My devices). The origin is `https://simap.mmlabs.online` (simap `docs/go-live.md` item 1). The P5 deployment entry must set `MAIL_APP_ORIGINS={"simap":["https://simap.mmlabs.online"]}` (D3), or every `link` is rejected. That gets a note on the deployment/MAIL-006 side, not here.
8. **PlainText false positives on names** (`Node.js box`, `J.Smith` → 422 `plain_text_link`). *Default:* **accept as-is** (D5, debt #86). simap handles the 422 by retrying with the inventory number as `device.name`, or by stripping dotted tokens. Put that in the simap debt item from Q1.

## Blocking questions
None. All questions above have defaults that let the work proceed. Q1 can only cancel the ticket, not change the plan.

## Split proposal
None. Predicted diff, size **S**:
- `simap.py` about 35 lines
- `__init__.py` 2 lines
- templates about 25 lines
- tests about 170 lines
- goldens about 60 lines

Total about 290 lines, most of them tests and snapshots.
