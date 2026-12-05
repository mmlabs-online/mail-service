## Attempt 1 — 2026-12-05

Commits: C1 `e289bba` engine (inline parts, `_subject`), C2 `7bd3785` mmlabs layout + logo, C3 `4878b98` identity types, templates, upstream snapshots, tests.
Source: org-admin-api `eee8c4726640446fd666881b1c0e59aa6f6e130c`; `messages.py` sha256 `0a80c177…5954`; logo sha256 `8fe73f9b…7405` (matches plan).

### Files touched
| File | Required because |
|---|---|
| `app/mail/types.py` | `InlinePart`, `RenderedMail.inline` (AC4) |
| `app/render/assets.py` (new) | per-layout inline assets, loader checks, `inline_parts` (AC4) |
| `app/render/compose.py` | `inline=inline_parts(...)` |
| `app/render/env.py` | subject rendered first; `_subject` in HTML and text context |
| `app/render/message.py` | `add_related` per inline part |
| `app/registry/identity.py` (new) | data models, `_checked_link`, 3 types |
| `app/registry/__init__.py` | one import + one tuple entry |
| `templates/_layouts/mmlabs.html.j2` | USR-44 shell; `_mail.preheader` slot |
| `templates/_layouts/assets/logo-text.png` | byte-identical copy |
| `templates/identity/_card.html.j2`, `{verify_email,password_reset,org_invitation}.{html,txt}.j2` | content |
| `tests/conftest.py` | one `admin` ORIGINS line |
| `tests/golden_helper.py` | `assert_upstream_parity` |
| `tests/tools/gen_identity_golden.py` (new) | upstream snapshot generator |
| `tests/golden/upstream/*` (new, generated) | 4 cases x {subject.txt, html, txt}, `cases.json`, `SOURCE` |
| `tests/golden/SIMAP_EXAMPLE_NOTICE.html` | regenerated for the new mmlabs layout (CALECHIP goldens unchanged) |
| `tests/test_identity.py` (new), `tests/test_message.py`, `tests/test_assets.py` (new) | tests |

### Tests added / changed
- `tests/test_identity.py`: registry, `test_upstream_parity[4]`, subjects constant, no data in headers, bad links (14 shapes x 3 types), scheme, foreign origin, valid 200, no token leak (response + logs), 403 for other app, invitation field rules, `/v1/types` contract, logo pin.
- `tests/test_message.py`: inline logo attached once, only when cid referenced, build twice, no-inline plain alternative.
- `tests/test_assets.py` (new): loader rejects missing/empty/oversized/non-PNG, `inline_parts` by cid and layout, `_subject` in HTML and text context.

### Checks (actual output summary)
- `make check` (ruff lint + format check + `mypy --strict app` + pytest): exit 0, `422 passed`.
- build: `docker build .` NOT run (no Docker daemon in this environment). The Dockerfile already has `COPY templates ./templates`, which ships the logo.
- Generator re-run (`python3 -I -B tests/tools/gen_identity_golden.py --source /home/user/mmlabs-online/org-admin-api`) leaves `git status` clean; org-admin-api untouched.

### Allowed diffs found (versus org-admin-api)
- HTML entity spelling only: `&#x27;` vs `&#39;` in the invitation `<title>` and preheader (canonicalised in `assert_upstream_parity`). `&quot;` pair is canonicalised too but does not occur in the fixtures.
- Subject, text: byte-identical. HTML: byte-identical otherwise (layout and content joined exactly, no final newline).

### Deviations from plan
- Added `tests/test_assets.py` (plan listed the loader test under `test_message.py`/engine; kept in a separate small file with the `_subject` test, which needs a tmp template dir).
- `InlinePart` has no `Final` mapping type nuance: `LAYOUT_INLINE` is loaded at import in C2; in C1 it is empty so each commit is green.
- `org_name` validation reason for `""`/101 chars is `too_short`/`too_long` (union with None), while `app_name` gives `string_too_short`/`string_too_long`; tests assert what pydantic reports.
- Content templates build their fragments with `{% set %}` blocks and a `frame` macro in `_card.html.j2` (macro args are Markup from set-blocks; no `|safe`/`Markup`). Template guard passes.
- `# noqa: S607` on the `git` call in the generator tool.

### Out-of-plan files
`tests/test_assets.py` only (above).

### Follow-ups (noticed, not done)
- Dotted app names (e.g. `Foo.js`) 422 under PlainText (debt 1 for P6c, as planned).
- Docker build must be run by CI / reviewer (not possible here).

### Scope self-check
- Could the diff be smaller? No: engine pieces, layout and ported markup are required; the largest parts are generated snapshots and tests.
- Diff size: see `git diff --shortstat 24462b3 HEAD`.

## Attempt 2 (rework 1) — 2026-12-05

### Files touched
- `tests/golden_helper.py`: `assert_upstream_parity` gets optional `directory` (default `UPSTREAM_DIR`). Required by review Issue 1.
- `tests/test_golden.py`: two tests, `UPDATE_GOLDEN=1` + mismatch leaves files unchanged; missing snapshot raises and creates no file. Review Issue 1.
- `app/registry/identity.py`: `Field(repr=False, ...)` in `_token_link`. Appsec 1.
- `tests/test_identity.py`: 8 new `BAD_LINKS` shapes (x3 types), `test_normalised_then_accepted` (5 x 3), `test_lookalike_hosts_rejected_by_origin_check` (IDN, trailing dot), `test_token_not_in_model_repr_or_str` (x3), `app_name` reason assert in `test_invitation_missing_fields`, `_client` annotation. Appsec 1, 2 and review nits.
- `app/render/assets.py`: `stat().st_size` check before `read_bytes()`. Appsec 6.

### Behaviour vs appsec's report
All matched, with one input-shape clarification: `https://host%23token=...` (encoded `#` in the host position) is a pydantic `url_parsing` error, not `token_link_invalid`. The intended shape is the encoded hash after the path (`/verify-email%23token=...`), which gives `token_link_invalid`; that is what is tested. `/verify-email/../x` normalises to `/x` and is rejected. Everything else (rejections, normalise-then-accept, IDN and trailing-dot host giving `link_not_allowed`) behaved as reported.

### Mutation check (throwaway copy, worktree untouched)
- (a) `assert_upstream_parity` honours `UPDATE_GOLDEN=1` (rewrites snapshot): both new `test_golden.py` tests fail (2 failed).
- (b) `repr=False` removed: `test_token_not_in_model_repr_or_str` fails for all 3 types.

### Checks
- `make check`: exit 0, `468 passed` (ruff, format, mypy strict clean).

### Out-of-plan files
None new (`tests/test_golden.py` is an existing test file).
