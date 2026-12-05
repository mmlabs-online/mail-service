# Consult — api-platform-engineer (MAIL-008, 2026-12-05)

API consult for MAIL-008 (read-only; nothing edited or run beyond importing org-admin's builders in a throwaway python process).

## Findings

**Source (org-admin-api @ eee8c47, `app/modules/email/messages.py`)**
- It is stdlib-only (dataclasses, html, pathlib), and `app/modules/email/__init__.py` is empty. I imported the module by file path with the system python3.13 and called the builders. No org-admin deps or venv are needed to generate goldens.
- Builders: `verification_message(link)`, `reset_message(link)`, `invitation_message(link, app_name, org_name|None)`. Each returns `EmailContent(subject, text, html)`. All three first call `_checked_link`, which requires an `http://` or `https://` prefix and the substring `#token=`.
- Constant subjects: `Verify your mmlabs email`, `Reset your mmlabs password`, `You're invited to an organization`.
- `sender.py` reads `logo-text.png` once at import and sends `multipart/alternative[text/plain, multipart/related[text/html, image/png inline]]`, with `Content-ID: <logo-text@mmlabs.online>`. org-admin's own test asserts this structure. The asset is 521x214 RGBA, 8315 bytes, sha256 `8fe73f9b7f68f0b896bb2af4629cf15aa162b408da9dd7a3d191a2b693f17405`.
- org-admin already pre-filters the org name with `safe_org_name` (`app/modules/invitations/rules.py`): `None` if empty, over 100 chars, control chars, `://`, `www.`, `@`, or domain-like. `PlainText` (D5) is stricter or equal, so this caller will rarely hit `plain_text_link`.
- App names come from org-admin's app registry; I did not find a length limit.

**mail-service state (main)**
- `app/registry/__init__.py` has `ALL_TYPES = ()`, and the docstring says per-app modules export `TYPES`. Tickets 007, 008 and 009 are in the same batch and will all edit this line, so expect rebase conflicts.
- `app/registry/model.py` default-deny walker:
  - `HttpUrl` must be in `link_fields`.
  - `PlainText` needs `max_length`.
  - Plain and wrap validators are refused, and before-validators are refused unless they are `PlainText`'s own.
  - `AfterValidator` metadata is allowed. `Annotated[HttpUrl, AfterValidator(...)]` still has `info.annotation is HttpUrl`, so the walker accepts it.
  - A `field_validator(mode="after")` is also accepted.
- `app/render/message.py::build_email` produces only `alternative[text, html]`. It has no inline-image support, and `RenderedMail` (`app/mail/types.py`) carries no assets. The logo needs a small `app/**` change, which is a High path.
- `templates/_layouts/mmlabs.html.j2` is a placeholder (`lang="vi"`, "Do not reply"). It is used only by the test fixture type and its goldens (`tests/golden/SIMAP_EXAMPLE_NOTICE.*`).
- The renderer includes the content template inside the layout via `_content_template`, and the context is the data only. The subject and any per-type theme are not visible to the layout.
- The Dockerfile copies `templates/`, so a PNG under `templates/` ships. `app/` also ships.
- `compose` maps validation errors to `invalid_data` with `{field: "data.<path>", reason: <pydantic error type>}`. Origin failures give `link_not_allowed`.
- `assert_golden` in `tests/golden_helper.py` rewrites snapshots when `UPDATE_GOLDEN=1`.

## Recommendations

1. **Data models** in a new `app/registry/identity.py` (exports `TYPES`; `app/registry/__init__.py` becomes `ALL_TYPES = identity.TYPES`, a one-line edit).
   - `TokenLink = Annotated[HttpUrl, AfterValidator(_require_token_fragment), Field(description=...)]`. The check is `url.fragment` starts with `token=` and has a non-empty value. On failure raise `PydanticCustomError("link_token_missing", "<fixed text>")` so the reason is stable and never echoes the value (R1).
   - `HttpUrl` already gives the http(s) rule: a non-http scheme gives a 422 `invalid_data` with `url_scheme`, not an invented code. Keep the name `_checked_link` as the helper function, so the port is greppable.
   - `VerifyData`/`ResetData`: `link: TokenLink`.
   - `InvitationData`: `link: TokenLink`, `app_name: PlainText = Field(min_length=1, max_length=100)`, `org_name: PlainText | None = Field(default=None, max_length=100)`.
   - The org-admin builder treats `""` like `None` (`if org_name`). I would add `min_length=1` to `org_name` and send `null` (see Open question 3).
   - `link_fields=("link",)`, `priority=Priority.HIGH`, `app="admin"` (the `IDENTITY` prefix already maps to `admin` in `app/mail/apps.py`).
   - Templates: `templates/identity/{verify_email,password_reset,org_invitation}.{html,txt}.j2`. The subject is a literal string with no `{{ }}`, e.g. `"You're invited to an organization"`.
2. **Layout and theme.**
   - Keep the renderer's include mechanism, so MAIL-007/009 are not disturbed.
   - Make `mmlabs.html.j2` the outer shell only: doctype, head, preheader slot, logo `<img src="cid:logo-text@mmlabs.online" width="150">`, footer. Put the card pieces (button, note, tinted icon band, copy block) in a macro file, e.g. `templates/_layouts/_identity_card.html.j2`. Each content template then calls the macro with its own theme constants (mint, sky, gold-light), title, paragraphs, note and ignore line.
   - This avoids having to change the renderer to `extends`/blocks.
   - The shell needs `<title>` and the preheader. Either each type hardcodes them in the content template, or `Renderer.render` adds `_subject` to the context. Prefer passing `_subject`, which is a small `app/render/env.py` edit.
   - Change the layout to `lang="en"` and update the fixture goldens. This affects MAIL-009's `SIMAP_DEVICE_ASSIGN`, which also uses `mmlabs`, so call it out in the PR.
3. **Logo, attached once.**
   - Copy the PNG to `templates/_layouts/assets/logo-text.png`. Add a test pinning its sha256 to the value above.
   - Add `inline: tuple[InlineAsset, ...] = field(default=(), repr=False)` to `RenderedMail`. `InlineAsset` holds the cid, the bytes and the mime type, and the bytes are loaded once at import into a per-layout map. `compose` fills it from the layout.
   - `build_email` calls `html_part.add_related(bytes, "image", "png", cid="<...>")` only when the HTML contains `cid:<cid>`. That gives `alternative[text, related[html, image]]`, the same as org-admin.
   - Test: exactly one `image/png` part, `Content-ID` matches, `Content-Disposition: inline`, and the bytes equal the file. A second `build_email` call must not add a second part.
4. **Golden snapshots**
   - Add `tests/tools/gen_identity_golden.py --source <org-admin-api path>`. It loads `messages.py` via `importlib.util.spec_from_file_location` (do not import the `app` package), calls the builders with fixed inputs, and writes `tests/golden/upstream/IDENTITY_*.{subject.txt,html,txt}`. It also writes a `SOURCE` file with the org-admin commit sha and the sha256 of `messages.py`.
   - Run it under system python 3.13 with `python3 -I`. No uv or network is needed.
   - Fixed inputs. Use realistic links, `https://admin.example.test/verify-email#token=Tok3nSentinel_0123456789-abc` (and `/reset-password`, `/accept-invitation`), and add `admin` to the origins in `tests/conftest.py`.
   - Four cases: verify, reset, invitation with an org, invitation without an org.
   - One escaping case for `app_name`/`org_name`, e.g. `Stoktok & <Co>`, `Acme Ltd`. Avoid `'` and `"` in the parity inputs (see the diff list below).
   - Do not reuse `UPDATE_GOLDEN` for the upstream files. If mail-service regenerates them from its own output, parity is meaningless. Give `assert_golden` an `upstream=True` mode that ignores `UPDATE_GOLDEN` and fails if a file is missing.
   - Optional extra: a test that is skipped unless `ORG_ADMIN_API_PATH` is set and compares live builder output with the mail-service render. CI stays cross-repo independent.
5. **Acceptable diffs.**
   - Subject and text: byte-identical, no exceptions.
   - HTML: byte-identical for realistic input. Known exceptions, which are the same character, encoded differently:
     - org-admin's `html.escape` writes `'` as `&#x27;` and `"` as `&quot;`. Jinja/markupsafe writes `&#39;` and `&#34;`. This only affects dynamic values (`app_name`, `org_name`, and a link containing them).
     - Literal apostrophes in org-admin constants that pass through `escape()` come out as `&#x27;`: the invitation `<title>` and preheader (`You&#x27;re`). Write `&#x27;` literally in the template to stay byte-identical.
   - Trailing newline: org-admin's HTML has none after `</html>`. The renderer sets `keep_trailing_newline=True`, so end the template file without a final newline, or assert it explicitly.
   - Anything else (whitespace, attribute order) is a bug in the port, not an accepted diff.
6. **`/v1/types` as callers will see it.**
   - Three entries for caller `admin`, sorted by name: `IDENTITY_ORG_INVITATION`, `IDENTITY_PASSWORD_RESET`, `IDENTITY_VERIFY_EMAIL`. Each has `priority: "high"` and `link_fields: ["link"]`.
   - The schema has `additionalProperties: false`.
   - `link` is `{type: string, format: uri, minLength: 1, maxLength: 2083, description: "..."}`. The pydantic schema cannot express the `#token=` rule, so the description must state it. Suggested text: `https(s) URL whose fragment starts with token=; its origin must be registered for your app`. A `x-link-fragment-prefix: "token="` key is optional. Do not add this to the `PlainText` marker.
   - `app_name` and `org_name` carry `x-plain-text: true` and `maxLength` 100. `org_name` is not in `required`.
   - Add a snapshot test of the `/v1/types` JSON for `admin`, since it is the caller-facing contract.
   - Error contract: no token gives 422 `invalid_data` with `{field: "data.link", reason: "link_token_missing"}`. A non-http scheme gives 422 `invalid_data` with `url_scheme`. An unregistered origin gives 422 `link_not_allowed`. Test all three, plus a link that hits the origin check with a valid token.
7. **Header and leak tests.** Render all three types with hostile `app_name`/`org_name` and assert the subject equals the constant and `build_email(...)` headers contain no data value. Also assert that a failed validation (422) contains no token in the response body or the logs.

## Risks

- **High path, plan gate.** The logo needs `app/**` changes (`RenderedMail`, `build_email`, `compose`, `Renderer`). Ming must approve the plan, and the PR is High-tier.
- **Merge conflicts with MAIL-007/009.** All three edit `ALL_TYPES`, `tests/conftest.py` `ORIGINS`, and possibly the layouts. MAIL-009 shares the `mmlabs` layout.
- **Parity weakened by regenerating goldens.** If the golden workflow reuses `UPDATE_GOLDEN`, the upstream snapshots could be overwritten with mail-service output. Guard in the helper.
- **Layout `lang="vi"` to `en` and the footer change** alters the existing fixture goldens. That is intended, but note it in the PR.
- **`HttpUrl` normalizes the link.** It lowercases the host, adds a `/` to a bare origin, and percent-encodes `"`, spaces and non-ASCII characters. `'` stays, so a link with `'` would hit the escape diff. Tokens are base64url, so real links are unaffected, but state it in the plan.
- **Behavior is stricter than org-admin in places:**
  - A link is limited to 2083 chars by `HttpUrl`.
  - An empty token is rejected.
  - An origin outside `MAIL_APP_ORIGINS` is rejected. With the D3 default of empty origins, everything fails closed until `MAIL_APP_ORIGINS` is set in deployment.
  - `PlainText` can reject an `app_name` such as `Foo.js`. org-admin currently interpolates `app.name` unfiltered, so a dotted app name would start failing (422) once the switch happens in P6c. Flag it to the org-admin ticket.
- **MIME difference.** `build_email` has no `From` or `Message-ID` (the transport sets them). org-admin sets `From: mmlabs <addr>` itself. Parity of the display name `mmlabs` is a transport concern (outside this ticket), but worth a check at P6c.

## Open questions (each with a proposed default)

1. Where does the logo live, and how is it attached? Default: `templates/_layouts/assets/logo-text.png`, loaded once at import, `RenderedMail.inline`, attached in `build_email` only when the HTML references the cid. Alternative: hardcode in `build_email` for `layout == "mmlabs"`. That is simpler, but it breaks as soon as a second layout needs its own image.
2. Is `#token=` required in the fragment only (stricter than org-admin's substring check)? Default: yes, fragment starts with `token=` and is non-empty. Tokens are urlsafe, so this loses nothing. If Ming wants exact parity, use `"#token=" in str(url)`.
3. Empty `org_name` and `app_name`: Default: `app_name` `min_length=1`; `org_name` `None` or non-empty, with `""` rejected as 422. org-admin already sends `None` for a bad or empty org name.
4. Max lengths for `app_name` and `org_name`? Default: 100 each, matching org-admin's `_ORG_NAME_MAX`.
5. Per-type theme and macro approach vs. changing the renderer to `extends`? Default: macros plus `_subject` passed to the layout context (smallest change).
6. Upstream snapshots in `tests/golden/upstream/` plus a `SOURCE` file with the org-admin commit, and a skipped-unless-`ORG_ADMIN_API_PATH` live parity test? Default: yes to both. The generator is a committed tool, not run in CI.
7. Update the fixture goldens for the layout change (`lang="en"`, new footer), or create a separate `identity` layout and leave `mmlabs` for 007/009? Default: spec §5 says "mmlabs (identity look)", so change `mmlabs` and update the fixture goldens, coordinating with MAIL-009.
