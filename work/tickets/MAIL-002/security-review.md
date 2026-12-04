# Security review — MAIL-002 slice 1 (appsec-engineer)

## Attempt 1

Scope: `git diff origin/main...HEAD` on `ticket/MAIL-002` (app/**, templates/**, Dockerfile, pyproject.toml). Probed `build_email`, `check_links`, `parse_origin` with hostile input (`python -I`, scratch). `.env.example` not reviewed (deny rule).

**Verdict: no 🔴 blockers.** Autoescape on for HTML and layouts; StrictUndefined; no SSTI path (data is only render context); header injection closed twice (whitespace collapse + `policy=SMTP` refuses CR/LF/U+2028 in Subject and To); link check compares exact (scheme, host, port) on pydantic's normalized `HttpUrl` (userinfo, `%2e`, `#@`, other port/scheme, trailing dot, full-width digits rejected; fails closed with no origins); error details carry no msg/input/ctx/url.

### Findings

- 🟡 **app/render/message.py:15-20: weak recipient validation; `IndexError` escapes.** `to="a@"` raises `IndexError` (not caught by `except ValueError`) → 500 later. Accepted with defects: `foo`, `<>`, `@b.com`, `a@b.com\x00`, `a b@c.com`. Display names pass (`'"x@y.com" <a@b.com>'`), letting a caller put arbitrary text in the visible `To:`; the R10 allowlist could be compared against the raw string.
  **Fix:** catch `(ValueError, IndexError)` → `ValueError("invalid recipient") from None`; require exactly one address, no defects, no display name, non-empty username and domain, printable addr_spec. Tests for `a@`, `foo`, `<>`, NUL, display name. Validate with `EmailStr` at the API edge (MAIL-004); R10 compares `addr_spec.lower()`.
- 🟡 **app/registry/model.py:24-27 (`MailData`): free-text `str` fields can carry URLs that bypass the link check (R5).** Mail clients auto-link `https://evil.example/reset` or `evil.example` in a `note`/`org_name` field.
  **Fix:** shared `PlainText` annotated type (max_length, strip, reject `://`, `www.`, domain-like tokens); registry refuses bare `str` fields in `MailData` subclasses. If deferred: `debt` issue blocking the first real template.
- 💭 app/render/compose.py:36-38: unknown extra key echoed in `invalid_data` details. **Acceptable** (returned only to the authenticated caller, not logged, JSON). Cheap hardening: for `extra_forbidden`, emit `data` + reason, or keep the key only if it matches `^[A-Za-z_][A-Za-z0-9_]{0,63}$`.
- 💭 app/render/links.py:13-26: IDN origins never match (pydantic punycodes links, `parse_origin` keeps Unicode); trailing-dot origin accepted. Fails closed. Fix: reject non-ASCII or trailing-dot origins at the config gate, or IDNA-encode.
- 💭 app/render/links.py:38-61: open redirects on allowed origins are out of this service's control; note for MAIL-006/007-009.
- 💭 app/render/env.py:16-22: template escape hatches unguarded (`|safe`, `autoescape false`, `str` in `href`). Fix: a test that scans `templates/**/*.j2` for these.
- 💭 app/render/env.py:45-50: field names like `self` or Jinja globals collide with render args; refuse at registration.
- 💭 app/render/compose.py:28-31: 422 vs 403 reveals type existence; type names are public, nil impact.

### Follow-ups (out of scope)
- MAIL-004/006: `EmailStr` at the API edge; R10 on normalized addr_spec.
- MAIL-007/008/009: `PlainText` for every free-text field with `max_length`; review app origins for open redirects.
