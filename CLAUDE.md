# mail-service

Shared transactional email service for the mmlabs apps. A caller (org-admin-api for identity mail,
calechip, simap, …) sends `type + to + data`; the service validates the data against the type,
renders the template it owns and sends the mail through Gmail SMTP. Callers authenticate with an
org-admin-api app credential (scope `mail:send`).

- Spec, decisions M1–M10, plan and usage: [docs/spec-v1.md](docs/spec-v1.md) — source of truth for
  scope. If this file, a ticket and the spec disagree, the spec wins; flag the conflict.
- Status: design phase; no code yet (skeleton is plan phase P1).

## Repo
- Remote: `git@github.com:mmlabs-online/mail-service.git` — default branch `main`, write mode `direct`.
- Backlog: `work/` board (project-kit), ticket prefix `MAIL`.

## Stack
Same as org-admin-api, so code and habits transfer (do not change without Ming's decision):

| Layer | Choice |
|---|---|
| API | Python 3.12, FastAPI, Pydantic v2, pydantic-settings, httpx |
| Templates | Jinja2 (autoescape on), HTML + plain-text part per type |
| Transport | stdlib `smtplib`, `smtp.gmail.com:587` STARTTLS, App Password (ported from org-admin-api `app/modules/email/sender.py`) |
| Queue | in memory (M8), ported from org-admin-api `EmailDispatcher`; **no database in v1** |
| Tooling | `uv`, `ruff`, `mypy --strict`, `pytest` |
| Runtime | one Docker image; deployed through `mmlabs-online/deployment` |

## Commands
- `make install` — `uv sync` (deps incl. dev)
- `make dev` — run the API with reload; local default is `MAIL_TRANSPORT=console`, docs at `/docs`
- `make check` — ruff lint + `ruff format --check`, `mypy --strict`, pytest (what CI runs)
- `make format` — ruff fix + format
- `docker build .` — build the image

## Rules (reviewer enforces these)

| ID | Rule |
|---|---|
| R1 | **No leaks.** Never log, echo or put in an error `details` a recipient address, `data`, a link or token, or SMTP reply text (it quotes the recipient). Logs: event, message id, type, app, attempt, SMTP code. |
| R2 | **Callers send only their own types.** Type prefix ↔ org-admin-api app key; one recipient per request; `Idempotency-Key` required. |
| R3 | **Every type is one registry entry** (Pydantic data model + templates + link fields + priority) with a golden render test. |
| R4 | **Escape everything.** Jinja2 autoescape; link fields only to the caller app's origins; headers built with `EmailMessage` (refuses CR/LF). |
| R5 | **No real mail outside production.** Tests and CI use a fake transport; local uses console/Mailpit; staging uses a recipient allowlist. |
| R6 | **Config from env only**, names listed in `.env.example` without values. Production refuses to start without SMTP and auth settings. |
| R7 | **One error shape**: `{"error": {"code", "message", "details"}}` (as org-admin-api). |
| R8 | **Stay inside the ticket's plan.** Changes needed in org-admin-api, calechip, simap or deployment become tickets there. |

## Risk tiers
- `.github/risk-tiers.yml`: `app/**`, workflows, Docker and dependency files are High; `templates/**` Medium; docs, tests, `work/` Low (spec M6).

## Workflow

<!-- spaceM project-kit 1.1.2 — inserted by /apply-kit. Settings: `.claude/loop.config.md`. Kit files: `.claude/kit.lock`. -->

One orchestrated loop per ticket. **The main session is the orchestrator** (subagents cannot dispatch other subagents), driven by `/run`.

```
/ticket "..."   →  BACKLOG
/bug "..."      →  BACKLOG (BUG-xxx; then: record PR, record another, or fix the batch now)
/run [ID]       →  CONSULT → PLAN ─(gate: High path → Ming approves)→ IMPLEMENT → REVIEW ─PASS→ DONE → PR → Ming merges → MERGED
                                                                         ^            │
                                                                         └── REWORK ──┘  max 2 reworks → ESCALATED (stop, ask Ming)
/solo "..."     →  small direct change outside the loop (logged in work/solo-log.md)
/status         →  board summary
/run-batch …    →  several tickets: plan all → one approval round → build + PR each (--auto-merge: merge Low / approved Medium, then continue)
```

- Each ticket runs on branch `ticket/<ID>` (or the session's mandated branch). The board `work/backlog.md` changes only on `main`; tickets run in the pick order of `loop.config.md` (default: row order).
- A ticket is claimed with `Claimed by: claude@<timestamp>` and every run appends to `## Handoff` in its `ticket.md`.
- **Ming approves and merges every PR.** The only exception is `/run-batch --auto-merge`: Low PRs when `Auto-merge Low` is on, Medium PRs Ming approved in the batch round; High never.
- Project settings (ticket prefix, scope sources, checks, consult table, review triggers, High paths, guardrails): `.claude/loop.config.md`.
- Ticket states: `BACKLOG` → `PLANNING` → `IN_PROGRESS` → `REVIEW` → `DONE` → `MERGED`, plus `REWORK`, `BLOCKED`, `ESCALATED`.

Files: `work/backlog.md` (board), `work/ming-todo.md` (Ming-only steps), `work/decisions.md`, `work/solo-log.md`,
`work/templates/`, `work/batches/` (`/run-batch` state), `work/tickets/<ID>/` (`ticket.md`, `consult-*.md`, `plan.md`, `impl-log.md`, `review.md`, review-agent files, `escalation.md`).

Kit-managed files (`.claude/commands/`, `.claude/agents/`, `work/templates/`, `.github/scripts/risk_tier.py`,
`.github/workflows/risk-tier.yml`) come from spaceM `skills-library/project-kit`; change them there, not here, so every project gets the fix.
