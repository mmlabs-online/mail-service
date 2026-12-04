# Security review — MAIL-010 (appsec-engineer)

## Attempt 1

Scope: `git diff origin/main...HEAD` on `ticket/MAIL-010` (ci.yml, Dockerfile, dependabot.yml, pyproject.toml, uv.lock `requires-python` line). Pins verified read-only: `actions/checkout@11d5960a…` = v4.4.0 commit; `astral-sh/setup-uv@d4b2f3b6…` = v5.4.2 peeled commit; `uv:0.5.31@sha256:7bff3c37…` and `python:3.12.16-slim-trixie@sha256:5b5fe805…` match registry index digests.

**Verdict: no 🔴 blockers.** Pins are real commit SHAs and index digests; `persist-credentials: false` on both checkouts; `USER 10001:10001` with root-owned `/app` and `.venv`; guards fail closed on every bypass tried except tag/digest mismatch; Dependabot covers 3 ecosystems with 7-day cooldown; floor `>=3.12.5` closes CVE-2024-6923 (email header injection).

### Findings

- 🟡 **ci.yml:18-21,28 + `.python-version`: CI Python is not pinned.** ubuntu-24.04 system Python is 3.12.3 (below floor). uv may fail or download an unpinned managed Python.
  **Fix:** set `.python-version` to `3.12.16` (match image) or `python-version:` in setup-uv; confirm `check` green.
  *Orchestrator note:* CI run on 7c… head: `check` green, log shows `Downloading cpython-3.12.9` / `Using CPython 3.12.9` — floor satisfied, but the interpreter version floats.
- 💭 **ci.yml:24-25: uv guard compares text, not the installed uv.** Fix (optional): `test "$(uv --version | cut -d' ' -f2)" = "$ci"`.
- 💭 **Dockerfile:1 + ci.yml:24: guard passes when tag and digest disagree** (hand edit only; Dependabot updates both). Reviewers of later `Dockerfile:1-2` changes re-check digest vs tag with the impl-log commands.
- 💭 **ci.yml:39-42: UID assertion does not check writability.** Fix: `docker run --rm --entrypoint sh mail-service:ci -c 'test ! -w /app && test ! -w /app/.venv'`.
- 💭 **dependabot.yml:25-26: uv ignore skips semver-minor, not semver-major.** Either add major or document it as the intended tripwire.
- 💭 **Accepted residual risk:** uv frozen on 0.5.31 (no further fixes); 7-day cooldown delays security rebuilds (Q1/Q13 defaults).

### Follow-ups (out of scope)
- Kit-owned `.github/workflows/risk-tier.yml:23` still `actions/checkout@v4` → spaceM debt #85.
- Ming after merge: Insights → Dependency graph → Dependabot shows no config error; enable Dependabot security updates and alerts (bypass cooldown).
- Separate ticket: move uv off 0.5.x (`uv.lock` revision 3 written by newer uv).
- Dependency vulnerability scanning in CI (`pip-audit`) — still open from MAIL-001.
