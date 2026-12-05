# Security review — appsec-engineer (MAIL-008, attempt 1, 2026-12-05)

## appsec-engineer review: MAIL-008 (branch `ticket/MAIL-008`, HEAD 1d18f24)

Read-only review. Nothing in the worktree was edited, committed or pushed. I ran the probes against a scratch copy (`git archive HEAD` → `/tmp/claude-0/s/800010598047/scratchpad/as8`) using the worktree's `.venv`. In the scratch copy, `pytest` gives 422 passed.

**Verdict:** I found no exploitable vulnerability and no blockers. The token-link validator holds against every bypass in the brief. Two should-fix items are cheap.

### What I probed and how it behaved (about 40 link shapes, through the validator and then `check_links`)

**Rejected with `token_link_invalid`:**
- encoded fragment: `%23token=`, `#token%3D…`
- extra fragment content: double fragment `#a#token=`, `#token=…#token=…`, `#token=…&x=1`, `#Token=`
- bad token: `%41` or a Greek letter or a zero-width space or NUL inside the token, 42 chars plus `=`
- bad path: `//verify-email`, `/%76erify-email`, `/verify-email/`, `/verify-email;x`, uppercase `/VERIFY-EMAIL`, `%0A` in the path
- query or userinfo: `?#token=`, `user@host`, `evil\@host`, `evil\.host`
- `"><script>` after the token

**Accepted, but safe:**
- Pydantic normalises these before the check runs: uppercase scheme or host, leading or trailing whitespace, tab or newline (WHATWG strips them), `/x/../verify-email`, `/./verify-email`, `host\verify-email`, explicit `:443`, empty userinfo `https://@host`.
- The validator checks `str(url)` after normalisation, and the template renders that same string. So no value can differ between validation and render. It is safe by construction.

**Accepted by the validator, refused by the origin check (fails closed):**
- `:8443`, `http://`, trailing-dot host `admin.example.test.`
- IDN host `ädmin…`, which becomes `xn--…` and then fails.

**Other areas checked:**
- **Error output:** the error is a fixed-message `PydanticCustomError` with no `ctx`. `str(e)` and `repr(e)` hide the input (`hide_input_in_errors`). `compose()` strips input, ctx and msg. The 422 body and the logs are clean, and the existing test covers this.
- **MIME:** the structure is `multipart/alternative[text/plain, multipart/related[text/html, image/png]]`. The PNG has `Content-ID: <logo-text@mmlabs.online>`, `Content-Disposition: inline` and no filename. No token or data appears in any header. Subjects are constants, and a test checks this with `meta.find_undeclared_variables`.
- **`<title>`:** `_subject` reaches it autoescaped. Pydantic field names cannot start with `_`, so a data field cannot overwrite it.
- **Escaping:** the preheader is built by `~` concatenation into a plain `str`, then escaped on output. The golden shows `&amp; &lt;Co&gt;`. `{% set %}` blocks produce Markup, so there is no double escaping and no `|safe`.
- **Inline asset:** the path is fixed and repo-owned, it is loaded once at import, a bad asset stops startup, and there are size and PNG-magic checks. Callers have no influence on which parts are attached: `inline_parts` only filters the layout's fixed set.
- **Logo PNG:** its only text chunk is `Software=Figma`. No personal metadata.
- **Fixtures:** the tokens are low-entropy synthetic values (Shannon entropy 2.43 and 2.79, below gitleaks' generic threshold of about 3.5). Addresses are only `a@example.com` and `*.example.test`. gitleaks is not installed here, so this is by inspection.
- **Docker:** the Dockerfile copies `templates`, and `.dockerignore` does not exclude the asset.

### Findings

**🟡 1. The token appears in the data model's `repr` and `str`.** `app/registry/identity.py:37-42` (`_token_link`)
- **Risk:** `repr(VerifyEmailData(...))` prints `link=HttpUrl('…#token=<live token>')`. I confirmed this with a probe.
  - Nothing logs the model today: the unhandled-error log records frames only, with no locals.
  - But a password-reset token is a bearer credential for account takeover. Any future `logger.debug(model)`, f-string, or error tracker that captures locals (Sentry and similar) would leak it.
  - `RenderedMail` already uses `repr=False` for this reason. The input model should match.
- **Fix:** in `_token_link`, use `Field(repr=False, description=...)`. Add a test: `assert TOKEN not in repr(model) and TOKEN not in str(model)`.

**🟡 2. The regression suite misses the bypass shapes that matter most against a pydantic-core upgrade.** `tests/test_identity.py:110-125` (`BAD_LINKS`) and `:147`
- **Risk:** the check depends on pydantic-core's URL normalisation. An upgrade that changes normalisation (percent-decoding unreserved characters, collapsing `//`, keeping `;`) would silently change what passes. Of the shapes I probed, none of these are in the tests:
  - `%23token=`, `#token%3D`
  - `//verify-email`, `/%76erify-email`, `/VERIFY-EMAIL`, `/verify-email;x`, `/verify-email/../x`
  - `evil\@host`
  - IDN and trailing-dot hosts (should fail the origin check)
  - whitespace variants (should normalise to the canonical link)
- **Fix:**
  - Add the rejected shapes to `BAD_LINKS`, expecting `token_link_invalid`.
  - Add a parametrised "normalised then accepted" test: `/x/../verify-email`, `host\verify-email`, `:443`, uppercase host, leading or trailing space. Assert that the rendered link equals the canonical `f"{ORIGIN}{path}#token={TOKEN}"`.
  - Add a test that `https://ädmin.example.test…` and `https://admin.example.test.…` return 422 `link_not_allowed`.

**💭 3. IDN app origins must be set in punycode.** `app/render/links.py:26`, D9
- A link host is punycoded by `HttpUrl`, but `parse_origin` lowercases the configured origin without IDNA-encoding it. A Unicode origin in `MAIL_APP_ORIGINS["admin"]` would make all identity mail for that app return 422. This fails closed, so it is not a security issue.
- **Fix:** either IDNA-encode the hostname in `parse_origin` (`hostname.encode("idna").decode()`), or note "punycode only" in the D9 or settings docs. MAIL-006 sources origins from org-admin-api, so normalise there.

**💭 4. The generator tool fully trusts the `--source` checkout.** `tests/tools/gen_identity_golden.py:42-49, 75-80`
- `exec_module` runs that repo's `messages.py`, and `git -C <source> rev-parse HEAD` runs under the source repo's git config.
- This is fine for a manual developer tool:
  - pytest does not collect it (the name does not match `test_*.py`).
  - No CI file, Makefile or pyproject entry references it.
  - It is not shipped (`.dockerignore` excludes `tests`).
  - `-I -B` prevents `app` from being shadowed through the script directory.
- **Fix (optional):** keep it out of CI permanently. Optionally add an `--expect-sha256` argument that checks `messages.py` before `exec_module`, so a re-run against an unexpected checkout aborts instead of executing it.

**💭 5. `ValidationError.errors()` returns `input` by default.**
- `compose()` and preview pass `include_input=False`, and the global handler keeps only type, loc and msg. A future call site that calls `exc.errors()` bare would leak the token.
- **Fix (optional, hardening):** add a small `safe_errors(exc)` helper in `app/core/errors.py` and use it everywhere, or add a grep-based guard test like `test_template_guard.py` that bans bare `.errors()` in `app/`.

**💭 6. `load_inline` reads the whole file before checking its size.** `app/render/assets.py:17`
- The asset is repo-owned, so the risk is negligible.
- **Fix (optional):** check `path.stat().st_size > MAX_ASSET_BYTES` before `read_bytes()`.

### Follow-ups (out of scope)
- The preview endpoint echoes live tokens once MAIL-006 gives `admin` a staging key. Decision Q4 from the security-architect consult covers this: confirm it was recorded in spec R2.
- A per-app volume guard for HIGH-priority identity mail after MAIL-006 (consult rec. 8 / R-g). Confirm the debt issue exists.
- The P6c debts from the consult (strictness of `PlainText` vs `safe_org_name`, and a random Idempotency-Key that is never derived from the token): confirm the issues exist.
