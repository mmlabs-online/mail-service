# Loop config — mail-service

Project-specific settings for the spaceM project-kit commands (`/run`, `/ticket`, `/bug`, `/solo`, `/status`)
and the `planner` / `implementer` / `reviewer` agents. Written by `/apply-kit`, then owned by this project:
a kit upgrade never overwrites this file. Keep it short; rules themselves live in `CLAUDE.md`.

## Identity
- Ticket prefix: `MAIL` (tickets `MAIL-001`…; bugs `BUG-001`…).
- Ticket IDs: `MAIL-NNN` for every ticket that is not a bug.
  <!-- Optional scope-item IDs: when a scope source numbers its items, tickets for those items reuse the item ID,
       e.g. "`F-xxx` from `docs/feature-list.md` (`F-xxx.n` for a split); `MAIL-NNN` for everything else". -->
- Owner: Ming. Reports to Ming in Vietnamese. Ming merges every PR; agents never approve, merge or enable auto-merge.

## Selection
<!-- board: first runnable row in work/backlog.md order (row order is run order).
     priority: P0 > P1 > P2 > P3, then board order. -->
- Pick order: `board`

## Scope sources
<!-- Files the planner quotes. Order = precedence. -->
- `docs/spec-v1.md` (decisions M1–M10 in §0 win over the rest of the spec)
- `docs/adr/` (once ADRs exist)
- `work/decisions.md`

## Prepare
<!-- Run by /run step 0 so checks can run (install, local DB…). "None" if nothing. -->
- `make install` (`uv sync`). TODO(P1): the Makefile does not exist yet; until the skeleton ticket lands, "None".

## Checks
<!-- Every one must pass before a PASS. Omit a row that does not exist. -->
| Check | Command |
|---|---|
| all | `make check` (ruff lint + `ruff format --check` + `mypy --strict` + `pytest`) — TODO(P1): created by the skeleton ticket, as in org-admin-api |
| build | `docker build .` — TODO(P1) |

Bug test level: `pytest` (API tests with `httpx`; SMTP replaced by a fake transport, never a real send); when it cannot see the bug, a one-off scripted check recorded in impl-log.

## Plan approval gate
<!-- high-paths: only tickets touching a High path (TuDoCuaTui default).
     high-paths+P1: also every P1 ticket (spaceM CLAUDE.md §8). -->
- Policy: `high-paths`

## High paths
<!-- Mirror of `high:` in .github/risk-tiers.yml. Money, secrets, prod deploy config, mail sending, DB migrations. -->
The whole service is mail sending (spec M6): everything except `templates/**`, docs, tests and the board is High.
- `app/**`
- `Dockerfile`, `docker-compose*.yml`
- `.github/workflows/**`, `.github/risk-tiers.yml`
- `pyproject.toml`, `uv.lock`

## Consult
<!-- Area → specialist agent (read-only, at PLAN). -->
| Area | Agent |
|---|---|
| architecture | `software-architect` |
| api | `api-platform-engineer` |
| db | `database-optimizer` |
| security | `security-architect` |
| auth | `identity-access-engineer` |

## Review triggers
<!-- Run in parallel with `reviewer`. A 🔴 finding turns PASS into REWORK. -->
| Agent | Output file | Areas | Changed paths |
|---|---|---|---|
| `appsec-engineer` | `security-review.md` | security | `app/**`, `Dockerfile`, `.github/workflows/**`, `.env.example` |

## Cost controls
<!-- Defaults shown; set `off` for projects that want the full loop on every ticket. -->
- Fast lane: `on` — Size XS/S tickets with Gate `none` skip consult; planner runs on sonnet.
- Small-diff review: `on` — diff < 100 changed lines and no High path → reviewer on sonnet.
- Max consultants: `2` per ticket (`0` = no limit).

## Model overrides
<!-- agent: model (opus | sonnet | haiku). Beats the agent file and Cost controls. Empty = kit defaults. -->
- —

## Batch
<!-- Used by /run-batch. -->
- Batch size: `5`
- Auto-merge Low: `off` — mirror of `auto_merge` in spaceM `bootstrap/projects.yaml`; only Ming changes it.
  `on` lets `/run-batch --auto-merge` squash-merge Low-tier PRs. Medium needs Ming's per-ticket "merge approved" in the
  batch approval round; High is never merged by an agent.
- Merge method: `squash`

## /solo limits
<!-- Besides ~50 lines / 3 files / High paths, /solo must stop for: -->
- Secrets, auth, data layer contracts. Also: anything under `app/` (High), the public API contract (`/v1/*` shapes, error codes), the mail type registry names.

## Domain focus
<!-- Edge cases the planner and reviewer must cover. -->
- Never log or echo a recipient address, `data`, a link/token or SMTP reply text (it quotes the recipient); logs carry id, type, app, attempt, SMTP code only.
- Every value in a template is escaped (Jinja2 autoescape); link fields only to the caller app's origins.
- A caller sends only its own types (`<PREFIX>_*` ↔ app key); one recipient per request; `Idempotency-Key` required.
- Gmail errors classified `transient | permanent | quota | auth`; quota/auth pause all sending and alert the admin (spec §7).
- In-memory queue (M8): bounded, drained ≤ 5 s on shutdown; nothing persisted.
- Vietnamese names/diacritics in data render correctly (UTF-8 headers and bodies); dates with explicit timezone.

## Guardrails
<!-- Commands and actions agents must never run in this project. -->
- Never read `.env*` values; never touch hosting or production dashboards.
- Never send a real email from tests, CI or a local run (fake/console/Mailpit transports only).
- Never use or ask for the Gmail App Password; it lives only in the production deploy env (Ming).
- Never change another repo (org-admin-api, calechip, simap, deployment) from a mail-service ticket: open a ticket there.
