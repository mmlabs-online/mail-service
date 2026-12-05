# Consult — security-architect (MAIL-008, 2026-12-05)

Security architect consult: MAIL-008, three identity mail types (read-only; nothing edited, committed or pushed)

## Findings

**F1 (High, design gap): links point at the requesting app, but the allowlist is keyed by owner app `admin`.**
- In org-admin-api, verify, reset and invite links use the validated `Origin` of the calling app (`X-MM-App`). So they can point at calechip, simap, admin-portal and others. See ADR-0007 §2 and `/home/user/mmlabs-online/org-admin-api/app/modules/invitations/service.py:238`.
- In mail-service, `compose()` checks links only against `origins[mail_type.app]`, which is `MAIL_APP_ORIGINS["admin"]` (D3). See `/home/user/wt-MAIL-008/app/render/compose.py` and `/home/user/wt-MAIL-008/app/render/links.py`.
- Two ways this goes wrong:
  - Someone sets `admin` to admin-portal origins only. Every non-admin-portal user then gets a 422, and sign-up and reset break.
  - Someone widens it carelessly. That brings back the phishing risk R5 protects against.
- Nothing documents that `admin` must hold the union of all apps' registered origins. MAIL-006 ("origins from org-admin-api") does not say this either.

**F2 (Medium): the ported `_checked_link` is too loose for a service that trusts its caller.**
- Source: `/home/user/mmlabs-online/org-admin-api/app/modules/email/messages.py:59-62`. It checks `startswith("http(s)://")` and `"#token=" in link`.
- That accepts `https://x/#a#token=`, `https://x/?next=…#token=`, any path, and an empty token.
- In org-admin-api the origin came from server-validated state. In mail-service the whole link comes from the caller. So the origin check is the only barrier, and path and query are not checked at all.
- All three tokens come from `secrets.token_urlsafe(32)`, so they are 43 base64url characters (email_verification.py:108, password_reset.py:83, invitations/service.py:215). Paths are fixed: `/verify-email`, `/reset-password`, `/accept-invitation` (service.py:67).

**F3 (High for AC4): there is no inline-logo support in the pipeline.**
- `build_email` builds only multipart/alternative (text, html), in `/home/user/wt-MAIL-008/app/render/message.py`.
- `RenderedMail` has no attachment or related-part field (`/home/user/wt-MAIL-008/app/mail/types.py`).
- Source does `html_part.add_related(_LOGO_PNG, cid="<logo-text@mmlabs.online>")` (sender.py:112).
- `templates/_layouts/mmlabs.html.j2` is a placeholder (`lang="vi"`, no logo), so the USR-44 layout has to be ported into it.

**F4 (Low, golden parity, not a security hole): escaping and URL normalisation differ.**
- The source uses `html.escape(quote=True)`, which writes `&#x27;` and `&quot;`. Jinja/markupsafe writes `&#39;` and `&#34;`. Names containing `'` or `"` will not byte-match.
- The link field is a pydantic `HttpUrl`. It lowercases the host, punycodes IDN hosts, percent-encodes some characters and adds a `/` path. Goldens only match for links already in canonical form. The punycode is good for anti-homograph.
- `PlainText` applies NFKC, so non-NFKC names differ too.

**F5 (Medium, availability): `PlainText` (D5) is stricter than org-admin-api's `safe_org_name`.**
- See `/home/user/mmlabs-online/org-admin-api/app/modules/invitations/rules.py:19-32`. `PlainText` also rejects Cf characters (e.g. emoji ZWJ) and some domain shapes the other check misses.
- An org name org-admin-api accepts can therefore get a 422. Once P6c ships, the client maps that to "permanent", so the invitation mail is lost silently.
- App names are not filtered at all on the org-admin-api side today.

**F6 (OK): tokens stay out of logs and errors.**
- `compose()` drops `input/msg/ctx` from validation errors. `link_not_allowed` names only the field path. `MailData` has `hide_input_in_errors`.
- `ConsoleTransport` logs only id and type. The unhandled-error log has no `str(exc)` and no locals. `RenderedMail` and `OutboundMail` use `repr=False`.
- Remaining gap: a new token-fragment check must also raise a fixed-message `PydanticCustomError` (as `PlainText` does), so the value never reaches `ctx`.

**F7 (OK, with a caveat): preview echoes the token.**
- `/v1/preview` returns the rendered html and text, so it hands back the token the caller sent (`Cache-Control: no-store` is set).
- It is mounted in local, test and staging. But D4 makes the stub return 401 in staging, so today it is effectively local/test only.
- After MAIL-006, the `admin` key will be able to preview in staging. That is still the caller's own data, but spec R2 says "data is never echoed by any endpoint". This needs a decision (Q4).

**F8 (OK): subjects and headers.**
- The source subjects are plain constants. The renderer collapses whitespace in subjects and `EmailMessage(policy=SMTP)` refuses CR/LF.
- Nothing yet stops a later edit from adding `{{ org_name }}` to an identity subject.

**F9 (OK): who may send and at what priority.**
- `register()` ties the `IDENTITY` prefix to app `admin`. `compose()` returns 403 when caller app ≠ owner app. Priority comes from the registry, never the request.
- With the D4 stub, anyone in local/test can claim `admin` through `X-Mail-App`. Staging and production return 401, so no IDENTITY mail can go to a real inbox until MAIL-006. MAIL-008 must not loosen this.
- After MAIL-006, a leaked `admin` key could flood the high-priority queue and use up the shared Gmail quota. There is no cap in mail-service (M7, R1).

**F10: golden fixtures.** The ticket says to "generate snapshots by calling org-admin-api's builders". That must not become a CI-time import of another repo, and fixtures must not contain real tokens or addresses.

## Recommendations

1. **Strict token-link type** (AC2, R5). Declare `link` as `Annotated[HttpUrl, AfterValidator(...)]`; the registry walker allows after-validators. Rules on `urlsplit(str(v))`:
   - scheme is `http` or `https` (`HttpUrl` already enforces this; `http` is refused outside local/test by `_origins_gate` in `/home/user/wt-MAIL-008/app/core/config.py`);
   - no userinfo;
   - `query == ""`;
   - path equals the type's single fixed path (`/verify-email`, `/reset-password` or `/accept-invitation`);
   - fragment fullmatches `token=[A-Za-z0-9_-]{43}`.

   Raise `PydanticCustomError("link_token_required", <fixed text>)`. Keep the `check_links` origin check as the second layer. Tests:
   - no fragment, `#x#token=`, a query string, the wrong path, `javascript:`/`ftp:` schemes, userinfo, and a token of the wrong length → 422;
   - the 422 body and the logs never contain the token.

   Put the type and validators in a new `/home/user/wt-MAIL-008/app/mail/identity.py`, or wherever the types live.
2. **Allowlist for identity links** (F1). Document in spec §5 / D3 that `MAIL_APP_ORIGINS["admin"]` is the union of every app's registered origins that serve the identity pages. Add a debt or decision item so MAIL-006 sources the identity origin set as "all active apps' origins". Do not add a separate wildcard mode.
3. **Inline logo** (AC4).
   - Copy `logo-text.png` into the repo, e.g. `/home/user/wt-MAIL-008/templates/_assets/logo-text.png`.
   - Load it once at startup and fail if it is missing; cap its size.
   - Make it a property of the layout, not of type data: a `layout == "mmlabs"` mapping to a fixed `(cid, bytes)` pair.
   - In `build_email`, add it with `add_related` to the html part, using the constant CID `<logo-text@mmlabs.online>`, no filename and no remote images.
   - Test: exactly one part has a Content-ID, it sits inside multipart/related, and the html references `cid:` exactly that.
4. **Constant subjects** (AC3). Add a registry rule for the `IDENTITY` prefix, or a `constant_subject=True` flag: `jinja2.meta.find_undeclared_variables(parse(subject)) == set()`.
   - Test: walk every MIME part's headers of a built message and assert none contains the token, link, app_name, org_name or the address (except `To`).
5. **Data model.**
   - `link`: the strict URL type from rec. 1.
   - `app_name: PlainText(max_length=100)`.
   - `org_name: PlainText(max_length=100) | None`, matching `_ORG_NAME_MAX`.
   - In identity templates, build the preheader inside the template, not as a pre-joined safe string. `/home/user/wt-MAIL-008/tests/test_template_guard.py` already bans `|safe` and `Markup`; keep identity templates under `templates/` so the guard covers them.
6. **Golden fixtures** (AC1, F10).
   - Generate them once with a script that imports org-admin-api's `messages.py`. Commit the outputs to `/home/user/wt-MAIL-008/tests/golden/IDENTITY_*.{subject.txt,html,txt}` and record the org-admin-api commit hash in a comment. CI must not depend on the other repo.
   - Use a reserved origin such as `https://app.example.test` and a low-entropy fake token (e.g. `"0"*43` or `"test-token-not-real-"` padded to 43 base64url characters) so gitleaks stays quiet.
   - No real addresses (`to` is not part of a golden anyway).
   - Include an escaping case such as `Acme <b>Team</b> & "Co"`, plus a `None` org_name case. Pin the known `'`/`"` entity difference (F4) as an accepted deviation, or avoid those characters in the parity fixtures and test escaping separately.
   - Use links that are already canonical for `HttpUrl`.
7. **Priority and auth.** Keep `Priority.HIGH` set only in the registry. Add a test that `X-Mail-App: simap` gets 403 on each `IDENTITY_*` type in preview. Do not change `/home/user/wt-MAIL-008/app/api/caller.py`.
8. **Debt issues** (CLAUDE.md §8). Open three:
   - P6c: align `safe_org_name` with `PlainText`, or fall back to `org_name=None` when the 422 names `data.org_name` (F5).
   - P6c: the Idempotency-Key must be random, never derived from the token.
   - Later: a per-app rate or volume guard for high-priority types once real keys exist (F9).

## Risks

- **R-a.** F1 is left as is → sign-up and reset mail break for every non-admin app, or someone over-widens the allowlist under pressure. This hits production availability of identity mail.
- **R-b.** The loose port of `_checked_link` → a caller holding the `admin` credential can send "official" reset mail pointing at any path or query on an allowed origin, e.g. an open-redirect page in some app. Rec. 1 (fixed path, no query) closes this.
- **R-c.** `HttpUrl` normalisation makes exact byte parity fail for some inputs. It is cosmetic, but it can tempt someone to swap `HttpUrl` for `str`, which would bypass the registry's link detection. Do not allow that.
- **R-d.** The MIME change touches the shared `build_email`, which is on the High path. A regression could affect the calechip and simap types; the existing goldens and `test_message.py` must stay green.
- **R-e.** Preview in staging after MAIL-006 returns live tokens to anyone holding the `admin` key (only its own tokens, but it widens where tokens appear).
- **R-f.** Strict `PlainText` causes silent invitation loss after P6c (F5).
- **R-g.** A leaked `admin` key after MAIL-006 can starve the queue and use up the shared Gmail quota with high-priority mail (M7 accepted, R1).

## Open questions (each with a proposed default)

1. **Origin set for `IDENTITY_*` links.** Default: `MAIL_APP_ORIGINS["admin"]` is the documented union of all apps' identity-serving origins, set by the deployer for now. MAIL-006 replaces it with "all active apps' origins" from org-admin-api. Write it up as decision D9.
2. **Strictness of the link check versus the source's `_checked_link`.** Default: strict, meaning fixed path per type, empty query, and fragment `token=[A-Za-z0-9_-]{43}`. Mail-service has no server-side origin context, so the stricter rule is justified. Failures return 422 `invalid_data` with reason `link_token_required`, and the origin check stays `link_not_allowed`.
3. **Accept the `&#39;`/`&#34;` and `HttpUrl`-canonicalisation differences from org-admin-api output.** Default: yes. Golden fixtures use canonical links and pin the entity difference. AC1 is read as "same for the fixture inputs" and noted in the PR.
4. **Preview of `IDENTITY_*` types.** Default: allowed (caller-owned data, `no-store`). Add one line to spec R2: "preview returns the caller's own rendered input; never logged". Revisit at MAIL-006.
5. **Mismatch between `PlainText` and `safe_org_name`.** Default: mail-service keeps strict `PlainText`. The P6c client retries once with `org_name=None` when the error names `data.org_name`. Track it as a debt issue with `project:mail-service`.
6. **Where the logo lives and how it attaches.** Default: a fixed asset per layout under `templates/_assets/`, attached in `build_email` for `layout == "mmlabs"` only, with a constant CID. It is never part of type data or the request.
7. **`app_name` max_length.** Default: 100, the same as `org_name`. org-admin-api's limit on app names was not confirmed.
