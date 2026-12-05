# Security review — appsec-engineer (MAIL-009, attempt 1, 2026-12-05)

## appsec-engineer review: MAIL-009 (branch `ticket/MAIL-009`, HEAD db1fc6f)

Read-only review. I edited, committed and pushed nothing. I ran the ticket tests (34 passed, 1 strict xfail) and some throwaway probes in a scratch copy at `/tmp/claude-0/s/800010598047/scratchpad/as9`; the probe scripts are in `/tmp/claude-0/s/800010598047/scratchpad/probes/`.

Verdict: **REWORK**. There is one blocker: the subject is the first header that carries caller data, and a caller can slip text past `PlainText` through it.

### Findings

**🔴 1. RFC 2047 encoded-words in `device.name` get past PlainText and land decoded in the Subject header**
- Where: `app/registry/simap.py:30` (`subject="… {{ device.name }}"`). It becomes reachable through `app/render/message.py:31` (`msg["Subject"] = rendered.subject`). The root gap is in `app/mail/text.py` (`_LINKISH`, about lines 39–46).
- Risk: under the SMTP policy, Python's `EmailMessage` parses `=?charset?b|q?…?=` inside an assigned header value. So a value that PlainText accepts is decoded or re-encoded into the real header. Probes I ran:
  - `device.name="=?utf-8?q?evil=2Eexample?="` gives the raw header `Subject: A device was assigned to you: evil.example`. A base64 word that decodes to `evil.example/login` works the same way. This defeats the D5 "no domains/URLs in free text" control and the phishing mitigation in spec risk R5.
  - A base64 word that decodes to U+202E (RLO, a Cf character PlainText forbids) is re-emitted as an encoded word, so mail clients show bidi-spoofed text.
  - A base64 word that decodes to NUL puts a **raw `\x00` byte** in the Subject line. That breaks the SMTP DATA rules and may get the message rejected or mangled.
  - CR/LF does not inject a header: it is re-encoded, so there is no Bcc injection.
- Why now: before this ticket `ALL_TYPES` was empty. This is the first production type whose subject holds data. The consult (`consult-api-platform-engineer.md:43`) assumed EmailMessage "encodes non-ASCII as RFC 2047", but it also decodes encoded-words the caller supplies.
- Fix:
  - Make `PlainText` reject the encoded-word introducer by adding `r"|=\?"` to `_LINKISH` in `app/mail/text.py`. No real device name, person name or label needs `=?`, so the false-positive risk is negligible, and the reason stays `plain_text_link`.
  - Add regression cases:
    - `tests/test_simap_device_assign.py::test_plain_text_rejections`: add the values `"=?utf-8?q?evil=2Eexample?="` and `"=?utf-8?b?AA==?="`.
    - `tests/test_message.py`: add a test that a subject containing `=?…?=` never leaves `build_email` decoded.
  - Optional defence in depth: in `Renderer.render` (`app/render/env.py`), refuse a rendered subject line that contains `=?`.
  - This touches `app/mail/text.py`, outside this ticket's planned files. It is High-path, so add it to the plan as an out-of-plan file with a reason, or split it into a blocking ticket before MAIL-009 merges.

**🟡 2. Required PlainText fields accept empty or whitespace-only values**
- Where: `app/registry/simap.py:11` (`device.name`), `:17` (`member_name`) and `:19` (`assigned_by`).
- Risk:
  - `""` and `"   "` both validate (whitespace is stripped to `""`). The result is a mail reading `Hello ,`, an empty `Device:` row and the subject `A device was assigned to you:`.
  - This is a content-integrity problem rather than an exploit. It does let a buggy or compromised caller send blank "official" mail.
  - `Field(min_length=1)` is **not** enough. Pydantic checks it before `strip_whitespace`, so `"   "` still passes (probed).
- Fix:
  - Use `name: Annotated[PlainText, StringConstraints(min_length=1)] = Field(max_length=120)`, and the same for `member_name` and `assigned_by`. Probed: `"   "` then fails with `too_short`, and the registry walker still accepts the field.
  - Add `""` and `"   "` cases to the tests, expecting 422 on `data.<path>`.

**💭 3. Extra-key names supplied by the caller are echoed in 422 `details` (spec R1)**
- Where: `app/render/compose.py:36–39`, which is existing code. This ticket's `test_extra_key_422` pins the behaviour, including for the nested `Device` (`data.device.serial`).
- Risk: the `loc` of an `extra_forbidden` error is a key the caller chose, so it can hold personal data, and R1 says `data` never goes into `details`. The value only goes back to the authenticated caller, and I found no log of `details`, so impact is low.
- Fix (follow-up, not in this ticket): for `extra_forbidden`, report the parent path only (for example `{"field": "data.device", "reason": "extra_forbidden"}`).

**💭 4. Timezone handling is correct; minor display edge**
- Where: `templates/simap/device_assign.{html,txt}.j2:7/9`.
- What I checked:
  - `%:z` is safe on the pinned Python (requires `>=3.12.5`).
  - The offset is kept exactly as sent; I probed +07:00, -05:00, Z and ±23:59.
  - Naive datetimes and dates get a 422; offsets with seconds or `+24:00` are rejected.
  - Fractional seconds are truncated.
- Edge: year 1 renders as `1-01-01`, which is cosmetic. Unix timestamps are already tracked as debt #91 (strict xfail).
- No change needed. Optionally bound `assigned_at` to a sane range in a later ticket.

### Areas checked with no issue
- **HTML escaping:** autoescape is on and there is no `|safe`. `<b>&"x` is escaped in the HTML and stays raw only in the text part and subject, as intended. The `href` value is HTML-escaped: `'` becomes `&#39;` and `">` is percent-encoded by HttpUrl.
- **Links:**
  - `link` is printed only inside `{% if link %}` in both templates, and only after `check_links`.
  - The string that is checked (`str(HttpUrl)`) is the same string that is rendered.
  - Probes all behaved: `http:`, a trailing-dot host, userinfo `@evil`, `#@` and a punycode host are rejected; `javascript:` gives `url_scheme`; `\@evil` is normalised into a path on the allowed host; `:443` is normalised; an overlong URL gives `url_too_long`.
  - Fail-closed with empty origins (D3) is tested.
- **Header injection through CR/LF, tab, U+2028 or control characters:** rejected by PlainText, and the subject is also collapsed with `split()`. Finding 1 is the remaining path.
- **Registry walker:** the nested `Device` inherits `MailData` (`extra=forbid`, `hide_input_in_errors`). The walker recurses into it, every leaf is PlainText with `max_length`, and there are no extra validators. The schema test confirms `x-plain-text` on the `$defs.Device` fields.
- **`/v1/types`:** it returns only the caller app's own types. The schema exposes field names, length limits and the PlainText description; there are no examples, and the "inventory number" note is only a code comment.
- **Logs and errors (R1):** the new code adds no logging. Validation `details` carry only the path and error type, apart from finding 3.
- **Tests and goldens:** the names (`Nguyễn Thị Ánh`, `Trần Văn Bình`, `An`, `Binh`) are generic placeholders already used as fixtures in MAIL-002. `LAP-0023` and `MBP-14 #23` look synthetic. `simap.mmlabs.online` is the intended deployment origin and is not a secret. Nothing looks like real personal data.

### Follow-ups (out of scope)
- Finding 3: stop echoing extra-key names in `details`. This is service-wide, so file it as a `debt` issue with label `project:mail-service`.
- `docker build .` was not run in implementation (no daemon), so it is still unverified.
- Deployment must set `MAIL_APP_ORIGINS["simap"]`, as already noted in impl-log. Until then every simap link is rejected (fail closed).
