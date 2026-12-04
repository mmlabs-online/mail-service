# Ming's to-do (things only Ming can do)

Agents read this before `/run`. A ticket waits on an item only if it lists the item in `Needs Ming`.
Tick (`- [x]`) and date items when done. `/run` adds plan-approval and escalation items here.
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
- [ ] M-6 mail-service release (MAIL-001b): in mmlabs-online/mail-service create GitHub environment `release` (deployment branches: `release/*`) with secrets DOCKERHUB_USERNAME, DOCKERHUB_TOKEN (Docker Hub access token, Read & Write, not Admin) and DEPLOY_REPO_TOKEN (fine-grained PAT on mmlabs-online/deployment only: Contents RW, Pull requests RW, with expiry). Recommended: a ruleset so only Ming can create `release/*` branches and `v*` tags. Needed by P5.
- [x] (2026-12-04) Approve plan for MAIL-001: work/tickets/MAIL-001/plan.md (3 non-blocking questions with defaults in its "Blocking questions")
