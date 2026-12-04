# Consult: software-architect — MAIL-002 (2026-12-04, read-only)

## Findings
1. `jinja2` is not in `pyproject.toml`; `Dockerfile` copies only `app/` — root `templates/` would be missing from the image (fails only in prod).
2. Prefix ≠ app key (`IDENTITY` → `admin`), so a prefix→app map is needed, separate from origins.
3. A plain `startswith(origin)` check passes `https://calechip.mmlabs.online.evil.com` and `https://calechip.mmlabs.online@evil.com`.
4. One autoescape env would turn `&` into `&amp;` in subject and text part. CR/LF in a subject value makes `EmailMessage` raise, giving a 500, not a 422.
5. calechip builds links from app URL + `event.id`/`guest_token`; renderer needs a per-app base URL, not only origins.
6. MAIL-003 needs `Priority`; MAIL-004 needs the full validate→render pipeline. Both are uncontracted.

## Recommendations
Layout:
```
app/mail/types.py       Priority(StrEnum), RenderedMail(subject, html, text; repr=False)  ← shared contract (MAIL-003 imports only this)
app/registry/model.py   MailData base (extra=forbid, frozen, hide_input_in_errors), MailType, Registry.register()/get()/for_app()
app/registry/apps.py    APP_PREFIXES = {"IDENTITY":"admin","CALECHIP":"calechip","SIMAP":"simap"} (code: policy, R2)
app/registry/__init__.py build_registry(): explicit imports of app/registry/<app>.py (empty now)
app/registry/errors.py  UnknownType/InvalidData/LinkNotAllowed (422), TypeNotAllowed (403)
app/render/env.py       Jinja env: FileSystemLoader(templates/), StrictUndefined, select_autoescape(["html.j2"]); txt + subject unescaped
app/render/links.py     check_links(data, link_fields, origins)
app/render/compose.py   compose(registry, app_key, type, raw) -> RenderedMail  (lookup→owner→validate→links→render)
app/render/message.py   build_email(rendered, *, to, sender) -> EmailMessage (used by MAIL-004)
app/api/caller.py       get_caller() stub dependency → Caller(app_key)  (MAIL-006 swaps body only)
app/modules/types/router.py, app/modules/preview/router.py
templates/_layouts/{mmlabs,calechip}.html.j2
tests/fixtures/templates/example/…, tests/golden/, tests/golden_helper.py
```
- **Registry (AC1, R3):** `Registry` instance, not a module global; built in `create_app` → `app.state.registry`. `register()` checks name regex `^[A-Z][A-Z0-9]*(_[A-Z0-9]+)+$`, duplicate, prefix in `APP_PREFIXES`, `type.app == APP_PREFIXES[prefix]`, every `link_fields` path exists and is `HttpUrl`, every `HttpUrl` field is listed, templates load. Example type registered only in a test registry with a `ChoiceLoader` (tests dir + `templates/`).
- **invalid_data (AC2, R1):** catch `ValidationError` in `compose`; details `[{"field":"device.name","reason":e["type"]}]`. No `msg`/`input`/`ctx`. Preview body `data: dict[str, Any]` so the model validates in `compose`, not FastAPI's `validation_error`.
- **Escaping/UTF-8 (AC3, R4):** collapse whitespace (`\s+`→space) in rendered subject, cap 200 chars; `EmailMessage(policy=SMTP)` stays the backstop. `set_content(text, charset="utf-8", cte="quoted-printable")` + `add_alternative(html, subtype="html")`. Never call `from_string` on data. Context = `data` fields + per-app constants only; never settings.
- **Links (AC4):** `urlsplit`; require exact scheme+host+port match against `MAIL_APP_ORIGINS` (JSON env, per-app list); reject userinfo; https only except `local`/`test`. Empty → fail closed. Add name to `.env.example`, `CONFIG_KEYS`.
- **Preview (AC5):** include router only when `app_env != "production"` → existing 404 envelope, absent from OpenAPI. Same `compose()` as MAIL-004; returns `{subject, html, text}`.
- **/v1/types:** `{name, priority, link_fields, schema}` for caller's app; schema cached at startup; no template paths.
- **Golden (AC6):** snapshot `subject`/`html`/`text` (not MIME: random boundaries) at `tests/golden/<TYPE>.*`; `UPDATE_GOLDEN=1` rewrites; missing file fails. Fixed input with Vietnamese, `<script>&"`, aware datetime.
- Add `jinja2` (pyproject + lock) and `COPY templates ./templates` in Dockerfile (High paths, in plan).

## Risks
- Auth stub reaching prod: stub must 401 in `production`. P3 already blocks public deploy.
- Parallel MAIL-003 may define its own `Priority`; agree `app/mail/types.py` in both plans.
- StrictUndefined + optional fields: templates must use `{% if x %}`; golden covers the None path.
- Link check on nested/list fields needs a path walker; keep v1 to dotted paths, no lists.

## Open questions (defaults)
1. Stub identity source? **Default:** `X-Mail-App` header, non-production only; production → 401.
2. Origins required by the production gate? **Default:** no; empty = every link rejected (fail closed). MAIL-006 revisits.
3. Datetime display zone? **Default:** `Asia/Ho_Chi_Minh`, shown as "GMT+7" via one `format_datetime` filter; data uses `AwareDatetime`.
4. Text part layout? **Default:** optional `_layouts/<name>.txt.j2` footer; types may skip it.
