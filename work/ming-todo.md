# Ming's to-do (things only Ming can do)

Agents read this before `/run`. A ticket waits on an item only if it lists the item in `Needs Ming`.
Tick (`- [ ] M-8 calechip switch (P6a) gate (MAIL-007, batch 2026-12-05-1 Q19): before switching calechip to mail-service, run a read-only count on calechip production data of event names, locations and display names that `PlainText` would reject (e.g. `TP.HCM`, `P.Bến Nghé`, meeting links, `Node.js`) or that exceed 500/200 chars. If any, open a `decision` issue (calechip nulls the location vs a `LocationText` type). Also confirm calechip's production `APP_URL` has no path (Q18).
- [ ] M-9 Deploy config (D3, D9): set `MAIL_APP_ORIGINS` in the mail-service deploy envs with `admin` = the union of every app origin serving the identity pages, `calechip` = the calechip app URL first, `simap` = `https://simap.mmlabs.online`. Until set, links fail closed. Every entry must be canonical (MAIL-007): lowercase `https`, ASCII DNS host, no `_`, no trailing dot, no path, `?` or `#` — otherwise the service refuses to start. Needed by P5.
- [ ] M-10 Callers and proxy (MAIL-004a/MAIL-004, batch 2026-12-05-1 Q56): every caller of `/v1/preview` and `/v1/messages` must send `Content-Length` (no chunked upload) and `Content-Type: application/json`, or it gets 411/415. httpx `json=`, Node `fetch` with a string body, curl `-d` and `pg_net` all do; confirm for each caller when it switches (P6a/P6b). The `mmlabs-online/deployment` proxy entry for mail-service must not strip `Content-Length` or re-chunk requests, and should cap the request body (e.g. 64 KiB): after an early 413 uvicorn still reads and discards the rest of a declared body (MAIL-004a appsec). Needed by P5.
- [x]`) and date items when done. `/run` adds plan-approval and escalation items here.
Never write a secret value here: name the secret and where Ming puts it.

## Always
- Review and merge the PRs that `/run` opens (`/status` lists them). Agents never merge.

## Open
- [ ] M-1 Approve `docs/spec-v1.md` (PLAN gate for the whole service; mail sending is High). Decisions M1–M13 in §0.
- [ ] M-2 Gmail: create a new App Password on the org-admin-api Gmail account, only for mail-service
      (`SMTP_PASSWORD` in the mail-service production deploy env; never in `agent.env`). Needed by P5.
- [ ] M-3 Zalo alert (spec M12): put `ALERT_ZALO_BOT_TOKEN` and `ALERT_ZALO_CHAT_ID` in the mail-service
      production deploy env (bot token never in `agent.env`). Needed by P5.
- [ ] M-4 org-admin-api: issue `mail:send` credentials per caller app after the introspection ticket (P3) ships.
- [ ] M-5 Cloudflare tunnel hostname `mail.mmlabs.online` → the mail-service container. Needed by P5.
- [ ] M-6 mail-service release (MAIL-001b): in mmlabs-online/mail-service create GitHub environment `release` (deployment branches: `release/*`) with secrets DOCKERHUB_USERNAME, DOCKERHUB_TOKEN (Docker Hub access token, Read & Write, not Admin) and DEPLOY_REPO_TOKEN (fine-grained PAT on mmlabs-online/deployment only: Contents RW, Pull requests RW, with expiry). **Required before adding the secrets:** (a) a ruleset on `refs/heads/release/*` restricting creation, update and deletion, Ming the only bypass actor — this is the real control, since a pushed `release/*` commit runs its own copy of the workflow; (b) a ruleset on `refs/tags/v*` restricting **update and deletion only** (not creation: the workflow's `tag` job creates the tag as GitHub Actions); (c) confirm mmlabs-online/deployment `main` requires a PR with Ming's review and blocks direct and force pushes, before creating DEPLOY_REPO_TOKEN. On the first real release, watch the `tag` and `deploy-pr` steps. Needed by P5.
- [ ] M-7 Staging (MAIL-003c, D6): set `MAIL_RECIPIENT_ALLOWLIST` (JSON list of test addresses) in the mail-service staging deploy env before deploying MAIL-003c, or staging refuses to start. Needed by P5.
- [x] (2026-12-04) Approve plan for MAIL-001: work/tickets/MAIL-001/plan.md (3 non-blocking questions with defaults in its "Blocking questions")
