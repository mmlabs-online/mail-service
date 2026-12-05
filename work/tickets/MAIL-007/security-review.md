# Security review — appsec-engineer (MAIL-007, attempt 1, 2026-12-05)

# Security review: MAIL-007 (slice a, calechip event mails)

- Reviewer: appsec-engineer (read-only). I edited, committed and pushed nothing in the worktree. I opened no `.env*` file and nothing under `~/.config`.
- Scope: `git diff origin/main...HEAD` at `2f6a251` (branch `ticket/MAIL-007`, draft PR #18). That covers `app/mail/identifier.py`, `app/registry/{calechip,calechip_format,model,__init__}.py`, `app/render/{compose,env,links}.py`, `templates/_layouts/calechip.html.j2` and `templates/calechip/**`.
- Inputs read: ticket, plan, impl-log, consult-security-architect, decisions D3/D5/D9/D10.
- Where I probed: a `git archive HEAD` copy in `/tmp/claude-0/s/800010598047/scratchpad/as7`, using the worktree's `.venv`. The probe scripts are in `/tmp/claude-0/s/800010598047/scratchpad/probes/` (p1–p5).
- Tests: the new and touched test files pass on the copy (169 passed).

## Verdict

**PASS with should-fixes. No blockers.**

- Caller-controlled input cannot inject headers, inject HTML, change link hosts or crash the service. Every probe got a clean 422 or a correct render.
- The two should-fix items both harden guards whose inputs are trusted today:
  - the deployer-controlled origin string, which now goes raw into links;
  - the D10 walker rule, which checks patterns by their text.
- Neither can be exploited by a caller through the five types in this PR.

## What I probed and the results

### 1. Subject and header injection (`event.name`, `actor_name`)
- Refused with 422 `plain_text_link`:
  - CR/LF, `\x85`, U+2028, TAB, VT, `\x1c`;
  - BOM, soft hyphen, ZWNJ, RLO U+202E, U+2066, U+061C;
  - `=?utf-8?b?QQ==?=`, its fullwidth NFKC form `＝？…？＝`, `=​?x`, `x?= =?`.
- Blank or whitespace-only values (`" "`, U+3000, `"\r\n"`) give 422 `blank_text`.
- Accepted, and harmless (not an encoded word, no line break): `= ?utf-8?q?x?=`, `foo ﹖=` (NFKC gives `foo ?=`), `%0d%0aBcc:`.
- Long subjects: a 663–710 character subject with non-ASCII, emoji and 499 combining marks builds with `EmailMessage(policy=SMTP)`. After parsing it back the subject is identical, and the only headers are To, Subject, MIME-Version and Content-Type.
- NFKC runs before every check, so no compatibility form turns into a forbidden character after the checks.

### 2. HTML and text injection
- `<b>x</b>&"'`, `"><img src=x onerror=1>` and `<script>` are escaped in `<title>` and in the body (`&lt;b&gt;…&amp;&#34;&#39;`).
- The card's `{% set %}…{% endset %}` blocks capture Markup built from autoescaped values. `headline` and `greeting` are plain `~` concatenations, escaped on output. There is no `|safe` and no `Markup`, and `test_template_guard.py` passes.
- `{{ 7*7 }}` and `{% raw %}` in data render literally. Data never reaches a template source; subjects are code.
- `_computed` (and `_subject`) cannot be supplied by data:
  - data keys `_computed`, `event._computed`, `app_url` and `__class__` all give 422 `extra_forbidden`;
  - pydantic field names cannot start with `_`.

### 3. Links built from Identifier values
- `org_code`: these are refused with 422:
  - `acme\n` (the Rust regex `$` does not match before a trailing newline), ` acme`, `ACME`;
  - `acme/../x`, `..`, `-a`, `a-`, `acme%2f`, `acme?x`, `acme#x`, `acme@x`;
  - fullwidth `ａｃｍｅ`, dotless-i `acmeı`, 33 characters, `""`, `123`, `["a"]`.
- `org_code: "guest"` is accepted and gives `/guest/events/<id>`. The calechip database refuses reserved codes, so this matches consult F5 and Q4, and is low risk.
- `event.id`: these are refused:
  - trailing `\n`, uppercase hex, `../../x`, int `1`;
  - the 32-hex form without dashes, the `{…}` form, the `urn:uuid:` form.
- `event_links` also applies `quote(safe="")` as defence in depth.

### 4. Links built from the configured origin
- `app_url()` returns None, so compose answers 503, for `[]`, a path, userinfo, `?x`, `javascript://`, `%2f@evil` and `not a url`.
- `https://calechip.example.test/` is refused by the config gate. If it reached `app_url` directly, the code would strip the trailing slash, so the result is correct either way.
- Other strings are accepted by the config gate (`parse_origin`) and then written **verbatim** into `href`, `src` and the text part. See F1.

### 5. The 503 path
- The body is `{"error":{"code":"service_unavailable","message":"Mail type is not configured","details":null}}`. It leaks no config, origin, app key or data.
- It is raised only after validation and the link check pass.
- No app-level log entry is written (F4).

### 6. Dates
- No crash for any input tried.
- Accepted:
  - unix `0` (gives 1970-01-01);
  - `0001-01-01`, `0099-12-31`, the range `0001-01-01`…`9999-12-31`, the single day `9999-12-31`;
  - `…T00:00:00Z`, `+14:00`, `-12:00`.
- 422 `date_from_datetime_inexact`: `-1`, `1e10`, `10**12`, `1.5`, `…T05:00:00`, `20261012`.
- 422 `date_from_datetime_parsing`: `10**20`, `-10**15`, `inf`, `"nan"`, the week and ordinal forms, leading or trailing spaces, fullwidth digits, `""`.
- 422 `date_type`: `True`, `None`, `{}`.
- 422 `end_before_start` when the end is before the start.
- These are already listed as allowed "looser than TS" diffs. None is a security issue.

### 7. Error responses and logs
- A 422 `details` holds only the field path and the reason.
- An unknown key **name** is echoed back, e.g. `data.SECRETKEY<script>`, including a 10 000-character key (F3). The response is JSON, so this is not XSS.
- With every logger at DEBUG, the preview path logged no name, event name or address.

### 8. DoS
- Inputs are cut off at `max_length` before the PlainText regex runs.
- The one cost before that cut-off is NFKC on the whole input: 5 MB of U+FDFA takes 0.28 s and still ends in 422. This depends on the request body limit (F5).
- The domain regex on adversarial 500-character dotted input runs in about 3 ms.

### 9. Phishing through caller text
- Domain-shaped strings are refused:
  - `evil.com/path`, `ⓔⓥⓘⓛ.ⓒⓞⓜ`, `evil。com`, `evil．com`, `evil｡com`;
  - `кремль.рф`, `xn--…`, `1.2.3.4`, `a@b`, `evil.cóm`.
- Defanged forms pass: `evil[.]com`, `evil . com`, `evil(dot)com`, `evil·com`, `localhost:8080`, `a @ b`, `evil.c0m`, `call +84 900` (F6).

## Findings

### 🟡 F1. The configured origin goes raw into mail links, and the config gate accepts malformed hosts

**Where:**
- `app/render/links.py:29-37` (`app_url`)
- `app/render/links.py:13-26` (`parse_origin`)
- `app/core/config.py:84-94` (the gate)

**Risk:**
- Before this PR, `MAIL_APP_ORIGINS` entries were only compared as parsed `(scheme, host, port)` tuples. MAIL-007 makes the raw string a new output: every calechip button, profile, logo and footer link, in both HTML and text.
- `parse_origin` relies on `urlsplit`. That function silently removes `\t\r\n` and leading spaces, and does not check what characters the host contains.

**Evidence:**
- The gate accepts each of these strings, and `app_url` returns it unchanged:

  | Origin string | What the mail gets |
  |---|---|
  | `https://evil.example\.calechip.example.test` | Python sees host `evil.example\.calechip.example.test`. Browsers (WHATWG) read `\` as `/`, so the link goes to **`evil.example`**. The string also reads like a calechip subdomain to a reviewer. |
  | `https://cale\nchip.example.test`, `https://cale\tchip.example.test`, `" https://calechip.example.test"` | `\n`, `\t` or the leading space is kept in `href` and splits the link in the text part. |
  | `https://a b.test` | A space in the host. |
  | `https://calechip.example.test"onmouseover=x`, `…<x>` | Autoescape keeps the HTML safe. The text part gets the raw string. |
  | `https://x​.test`, `https://bücher.example` | A zero-width character, or a raw non-ASCII host (homograph risk). |
  | `https://CALECHIP.Example.test:443`, `…:0`, trailing-dot host | Non-canonical forms. |

- The production gate only adds an https check, so all the https forms above pass there too.

**Likelihood and impact:**
- The input is controlled by the deployer, so it is a typo or insider risk, not a caller attack.
- The impact is real users' links pointing at the wrong host with no test noticing (consult Risk 3).

**Fix:** make the origin canonical in one place and emit only the canonical form.
- In `parse_origin`, reject the origin unless:
  - `origin.isascii()`;
  - it contains no whitespace or control characters;
  - `parts.hostname` fully matches `^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$` (after `.lower()`), or is a bracketed IP literal;
  - the port is in 1..65535;
  - `origin == f"{parts.scheme}://{parts.netloc}"`, which catches anything `urlsplit` stripped.
- Make `app_url` return a serialisation of the parsed key, not the input string: `f"{scheme}://{host}"`, plus `f":{port}"` only when the port is not the default.
- Add tests for each string in the table above, at both the config gate and `app_url`.
- This also tightens `check_links` comparisons. That is safe, because it only refuses more.

### 🟡 F2. The D10 walker checks Identifier patterns by their text, so a loose Identifier can still register

**Where:**
- `app/registry/model.py:82-98` (`_check_identifier`)
- `app/mail/identifier.py`

**Risk:**
- D10 says an Identifier is "ASCII only, an anchored full-match pattern".
- The walker only checks that the pattern *string* is ASCII and starts with `^` and ends with `$`. Nothing checks the *value* for ASCII or whitespace.
- This is the guard consult Risk 2 names: "a loose `Identifier` would reopen the hole D5 closed".
- A future type, such as `guest_token` in MAIL-007b or a simap identifier, could pass review with a pattern that lets path characters into a computed link.

**Evidence:** probe p4, a synthetic model run through `_leaf_paths`. Every case is accepted by the walker:

| Pattern | Values that then validate |
|---|---|
| `^a\|b$` | `"a\nb"`, `"bbb"`, `"ab"` |
| `^.*$` | `"zzz/../é?#@"` |
| `^[^x]+$` | `"zzz/../é?#@"`, `"a\nb"` |
| `^(?m)a$` | `"a\nb"` |
| `^a\$` | accepted by the walker (it ends with a literal `$`, so it is not anchored at the end) |

- The two patterns in this PR (`OrgCode` and `EventId`) are tight. There is no current exploit.

**Fix:** move the guarantee from pattern text to the value, and make the anchoring structural.
1. In `app/mail/identifier.py`, give the marker its own after-mode validator, and have the walker require it, just as `is_own_validator` identifies PlainText's validator. The validator:
   - refuses unless `value.isascii()`;
   - refuses any character with `not ch.isprintable() or ch.isspace()`;
   - re-checks with `re.fullmatch(pattern, value)`, which guards against engine `$` differences.

   Fixed message, never the value (R1).
2. In `_check_identifier`:
   - require the pattern to be exactly of the form `^(?:…)$`, for example with `p.startswith("^(?:") and p.endswith(")$") and not p.endswith("\\)$")`;
   - refuse inline flags with `"(?" in p.replace("(?:", "")`;
   - or better, build it in a factory `identifier(pattern, max_length)` that wraps the pattern itself, so a hand-written pattern string never reaches the walker.
3. Add walker tests for the five patterns in the table above. Each must raise `RegistryError`.

### 🟢 F3. An unknown data key name is echoed in the 422 `details`

**Where:** `app/render/compose.py:38-41` (existing behaviour, already a follow-up in impl-log).

- **Evidence:** a key named `SECRETKEY<script>`, and a 10 000-character key, are returned in `details[].field`.
- **Risk:** low. The response goes only to the authenticated caller, it is JSON, and it is a key, not a value. Still, it sits awkwardly with R1 ("never echo data").
- **Fix (separate ticket):** for `extra_forbidden`, report the parent path plus a fixed `"<unknown key>"` in place of the key. Or truncate each `loc` part to 64 characters.

### 🟢 F4. The 503 for missing calechip origins is invisible to operators, and the response has no `Retry-After`

**Where:** `app/render/compose.py:46-52`.

- **Risk:** availability, not confidentiality.
  - calechip posts fire-and-forget, so a missing `MAIL_APP_ORIGINS["calechip"]` in production silently drops every calechip mail.
  - No log line says so.
  - D3 keeps origins out of the start gate.
- **Fix:** both are cheap.
  - Log one `mail_type_unconfigured` event with only the type and app (D2/D7 style), and add `Retry-After` to the 503.
  - Or check at startup: when CALECHIP types are registered and `APP_ENV=production`, warn, or refuse to start if Ming agrees (that is a decision; D3 currently says not to gate).
- Also add the 503 to the `/v1/preview` OpenAPI responses (already in the impl-log follow-ups).

### 🟢 F5. NFKC runs over the whole input before `max_length`

**Where:** `app/mail/text.py:96-102` (existing; PlainText from MAIL-009).

- **Evidence:** 5 MB of U+FDFA in `event.name` costs 0.28 s of CPU, then 422.
- **Risk:** the cost is bounded only by the request body limit. `errors.py` maps 413, but I did not confirm where the limit is enforced (FastAPI and uvicorn set none by default).
- **Fix:** confirm a request body cap exists (for example 64 KiB in middleware or at the proxy), and add a test that a larger body gets 413. Alternatively, have `_nfkc` reject inputs longer than `MAX_PLAIN_TEXT_LENGTH * 4` before normalising.

### 🟢 F6. Defanged links and phone numbers pass PlainText

- **Evidence:** `evil[.]com`, `evil . com`, `evil(dot)com`, `evil·com`, `localhost:8080`, `a @ b`, `call +84 900` all render.
- **Risk:** this is the known residual abuse case (consult F11). Mail clients do not auto-link the defanged forms. Mobile Gmail does auto-link phone numbers, so a leaked calechip credential could send "X invited you to Y, call +84…" from the shared mmlabs mailbox.
- **Fix:** no code change in this ticket. Per-app rate limits (spec §6.1) are the control. Optionally track a follow-up to refuse runs of 7 or more digits in names, after the production-data measurement (plan Q3).

### 🟢 F7. Remote resources load when the mail is opened (parity with TS)

**Where:** `templates/_layouts/calechip.html.j2:5` (Google Fonts), `_card.html.j2` (logo `…/logo.png?v=2`).

- **Risk:** the recipient's IP and user-agent go to Google and to calechip when the mail is opened. This is a privacy and tracking matter, not injection.
- It is kept on purpose for byte parity, and the consult accepted it.
- **Fix:** none now. If parity is relaxed later, drop the Fonts `<link>`, which email clients mostly ignore anyway.

## Confirmed controls (no action)

- Templates and subjects are code only. Autoescape is on for HTML and off for text and subject. `StrictUndefined` is set. The subject's whitespace is collapsed before it reaches `EmailMessage(policy=SMTP)`.
- `extra` / `_computed` reaches the bodies only, never the subject, and cannot collide with data keys.
- `MailData` keeps `extra="forbid"` and `hide_input_in_errors`. Errors carry path and reason only.
- The 503 message is fixed text and leaks no config.
- Golden fixtures are synthetic (`calechip.example.test`, `example.test` addresses). No real names, addresses or local paths are committed.
- Only the `calechip` app can send `CALECHIP_*`; another app gets 403 `type_not_allowed`.

## Follow-ups (out of scope)

- MAIL-007b (guest token): build the token type through the hardened Identifier from F2. Add the consult's R-e test: no token in any log record, `details` or `repr` at DEBUG.
- MAIL-004: the idempotency store keeps a body hash, never the body.
- calechip P6a: confirm production `APP_URL` equals the first `MAIL_APP_ORIGINS["calechip"]` entry in canonical form (F1). Run the read-only PlainText measurement (plan Q3).
- The `/v1/send` endpoint was not mounted in this tree (404), so I did not probe the 503 path through send. Re-check it once send lands.
