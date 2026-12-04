# Ming's to-do (things only Ming can do)

Agents read this before `/run`. A ticket waits on an item only if it lists the item in `Needs Ming`.
Tick (`- [x]`) and date items when done. `/run` adds plan-approval and escalation items here.
Never write a secret value here: name the secret and where Ming puts it.

## Always
- Review and merge the PRs that `/run` opens (`/status` lists them). Agents never merge.

## Open
- [ ] M-1 Approve `docs/spec-v1.md` (PLAN gate for the whole service; mail sending is High). Open questions in §12.
- [ ] M-2 Gmail: create a new App Password on the org-admin-api Gmail account, only for mail-service
      (`SMTP_PASSWORD` in the mail-service production deploy env; never in `agent.env`). Needed by P5.
- [ ] M-3 Admin alert channel (spec §12 Q1) and its token in the deploy env. Needed by P2/P5.
- [ ] M-4 org-admin-api: issue `mail:send` credentials per caller app after the introspection ticket (P3) ships.
- [ ] M-5 Cloudflare tunnel hostname `mail.mmlabs.online` → the mail-service container. Needed by P5.
