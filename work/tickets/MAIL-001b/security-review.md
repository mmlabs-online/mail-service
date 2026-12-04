# Security review — MAIL-001b (appsec-engineer)

## Attempt 1

Scope: `git diff origin/main...HEAD` on `ticket/MAIL-001b` (`.github/workflows/release.yml`, `work/ming-todo.md` M-6), compared with the org-admin-api reference.

**Verdict: no 🔴 blockers.** Top-level `permissions: {}`, per-job least privilege (`contents: write` only in `tag`, which has no checkout); secrets reach only the jobs that use them; no `${{ }}` in any `run:` line (ref name, TAG, DIGEST via env, regex-checked); all 5 `uses:` SHA-pinned with version comment; `persist-credentials: false` everywhere; `gh auth setup-git` (no token in URL); deploy PR asserts exactly one file changed and never merges; no GHA cache; smoke test after `docker logout`, console transport (R5). The real risk is the setup outside the diff (M-6).

### Findings

- 🟡 **ming-todo.md:18 (M-6) + release.yml:1-12,35,49-50: the "commit is on main" guard is not a security boundary.** On `push`, GitHub runs the workflow from the pushed commit, so anyone with write access (including an agent) can push `release/9.9.9` at a commit whose workflow drops the guard and still get `DOCKERHUB_TOKEN` and `DEPLOY_REPO_TOKEN`.
  **Fix:** make the `refs/heads/release/*` ruleset **required** in M-6 (restrict create/update/delete, Ming only bypass); optionally required reviewer on environment `release`. Header comment: the guard catches mistakes only; the ruleset is the control.
- 🟡 **ming-todo.md:18 (M-6) + release.yml:103-115: a `v*` tag ruleset that restricts creation breaks the `tag` job** (it creates the tag as github-actions[bot]).
  **Fix:** word M-6 as "ruleset on `refs/tags/v*`: restrict update and deletion, not creation" (creation is gated by the release branch ruleset).
- 🟡 **ming-todo.md:18 (M-6): a PAT with Contents RW on `mmlabs-online/deployment` can push to its `main` directly (prod deploy).**
  **Fix:** M-6 step: confirm deployment `main` requires a PR with Ming's review and blocks direct and force pushes before creating `DEPLOY_REPO_TOKEN`.
- 💭 release.yml:184,213: deploy PR author = PAT owner; if Ming, he cannot approve his own PR. Decide in P5 (machine account or GitHub App token).
- 💭 release.yml:10,133-136: Docker Hub PAT is not repo-scoped (covers all `mingming21400/*`). Keep expiry short; org token if the account moves to an org.
- 💭 release.yml:146: `provenance: mode=max` publishes repo URL/commit; use `mode=min` if the Docker Hub repo is public.
- 💭 release.yml:140-147: releases built from floating base tags until MAIL-010 lands (land it first).

### Follow-ups (out of scope)
- First real run after M-6: tag creation under the tag ruleset, `gh auth setup-git` push with PAT, `docker pull` of an image index, logout before run.
- P5 / deployment repo: branch protection on deployment `main`; deploy PR author identity.
