# mail-service — analysis, plan and usage (v1 draft)

Status: **v1, decisions closed** (2026-12-04; open questions answered with their defaults). Nothing is built yet. Sending mail is a
High-tier area, so this plan needs Ming's approval before code starts.

## 0. Decisions (Ming, 2026-12-04)

| # | Decision |
|---|---|
| M1 | One shared service; callers send a mail **type** plus data. |
| M2 | Templates live **in the service**. |
| M3 | Gmail over SMTP, using **the Gmail account org-admin-api already sends from**. calechip moves to that account too. |
| M4 | Python / FastAPI (same stack as org-admin-api). |
| M5 | Callers authenticate with an **org-admin-api app credential** (`mail:send`). |
| M6 | Risk tiers: `templates/**` = Medium, everything else = High. |
| M7 | **No daily cap** in mail-service. When Gmail refuses for quota, sending pauses and **the admin is told** the quota is used up. |
| M8 | Queue **in memory, as org-admin-api does today**: nothing is persisted; a restart loses queued mail. |
| M9 | `SIMAP_DEVICE_ASSIGN` goes to **the member the device is assigned to**. |
| M10 | First consumers: identity mail (org-admin-api) and calechip event mail, then simap. |
| M11 | **No database in v1** (confirmed): mail-service creates no DB; queue, idempotency keys and status live in memory. No other app's DB changes. |
| M12 | Quota/auth alert goes to **Ming only**, as a **Zalo message** from a bot token held only in mail-service's deploy env; apps read `GET /v1/status`. |
| M13 | Defaults accepted for the rest: public `mail.mmlabs.online` with key auth; templates keep their current language (English), `locale` reserved; migration order calechip → simap → org-admin-api (last, behind a flag); one `to` per request; `SIMAP_DEVICE_ASSIGN` fields as drafted in §5, one type for now. |

Consequence of M7 + M8: **v1 has no database.** Idempotency keys and message status are kept in
memory too (§7). This removes migrations, retention jobs and the at-rest token problem.

---

## 1. Goal and non-goals

**Goal.** One service sends every transactional email of the mmlabs apps. A caller sends
`type + to + data`; the service owns templates, rendering, queueing, retries and the Gmail
credential.

**Non-goals (v1).** Marketing or bulk mail; open/click tracking; inbound mail and bounce parsing;
attachments supplied by callers; cc/bcc and multiple recipients; unsubscribe preferences; daily
caps; durable queue; other channels (Zalo). Each can be added later without changing the v1 API.

## 2. What exists today (findings)

| | org-admin-api (Identity) | calechip |
|---|---|---|
| Code | `app/modules/email/` — `sender.py`, `dispatcher.py`, `messages.py` | `supabase/functions/send-event-email/` (`index.ts`, `template.ts`, 588 lines) |
| Runtime | FastAPI process on the Mac runner | Supabase Edge Function (Deno), called by the DB (`email_notification()`, `email_invitation()`) with a shared secret |
| Transport | `smtplib`, `smtp.gmail.com:587` STARTTLS, App Password | `nodemailer`, port 465 implicit TLS (hosted functions block 587) |
| Queue / retry | In-memory `asyncio.Queue` (1000), 3 attempts (2 s / 8 s), pause 1 h on quota or auth error, lost on restart | None: a failed send is logged and dropped (ADR-053 d6) |
| Limits | `email_send_log` (HMAC of email), per email/purpose 1/min and 5/24 h, `EMAIL_DAILY_CAP=300` split by purpose | None |
| Mail kinds | verify email, password reset, org invitation (English, mmlabs look, inline logo) | `event_created`, `event_invited`, `attendance_approved`, `attendance_rejected`, `attendance_removed`, `invitation_guest`, `invitation_member` |
| Secrets in links | Yes: one-time token in `#token=` (verify, reset, invite) | Yes for `invitation_guest` (`guestToken`) |
| Account | The shared Gmail of the mmlabs site (ADR-0007 §7) | Its own SMTP account today; moves to the org-admin-api one (M3) |

simap: repo is still empty; `SIMAP_DEVICE_ASSIGN` is new.

Worth porting rather than rewriting: org-admin-api's `GmailSmtpSender` (error classification
`transient | permanent | quota | auth`, no SMTP reply text in logs because it echoes the
recipient), its `EmailDispatcher` (retry, backoff, pause on quota/auth, bounded drain on shutdown),
and both projects' HTML templates.

## 3. Risks and how the design answers them

| # | Risk | Answer |
|---|---|---|
| R1 | **Gmail quota is shared** (~500 recipients/day on a personal account, also used by the mmlabs site). With no cap (M7), one noisy app can use it up and signup mail stops for every app until Gmail resets. | Accepted by M7. Mitigations: identity types get **high priority** in the queue; on quota the service pauses, alerts the admin (§7.3) and answers `503 sending_paused` so callers can show it. org-admin-api keeps its own `EMAIL_DAILY_CAP` and per-email limits. |
| R2 | **One-time tokens travel to another service.** | They now cross the network (HTTPS) but are only held in memory (M8), as in ADR-0007 today. Never logged; `data` is never echoed by any endpoint. |
| R3 | **Auth: org-admin-api keys are stored hash-only and there is no introspection endpoint**, so mail-service cannot verify an `mmak_` key alone. Also the `admin` app (org-admin-api itself) may only hold the `releases` scope today. | New org-admin-api endpoint to introspect a key (§6.3), result cached 60 s; an ADR there allows `mail:send` for the `admin` app. **High ticket in org-admin-api; blocks production.** |
| R4 | **The service must be public.** calechip runs on hosted Supabase, so its caller is on the internet; Cloudflare Access cannot sit in front of it. | `mail.mmlabs.online` through the Cloudflare tunnel. Per-IP rate limit **before** auth, key check, per-app type allowlist, per-app rate limit (abuse guard, not a quota). |
| R5 | **Phishing with our own template.** A leaked key could send "official" mail with any link. | Link fields declared per type and checked against the app's allowed origins. Free text is always escaped (Jinja2 autoescape). One recipient per request. |
| R6 | **Duplicate mail** when a caller retries. | `Idempotency-Key` required; remembered in memory 24 h (lost on restart — accepted with M8). |
| R7 | **Lost mail on restart or deploy** (M8). | Drain on shutdown (as org-admin-api: up to 5 s), log the dropped count. Callers that care (org-admin-api resend button) already handle it. calechip loses nothing it does not lose today. |
| R8 | **Every new mail type needs a mail-service release.** | Accepted (central templates). Template PRs are Medium; `preview` endpoint and golden tests keep them cheap. |
| R9 | **Migrating signup mail is the riskiest step** (High, touches ADR-0007). | Migrate last, behind a flag, after calechip has run stably. |
| R10 | **Staging/local must never reach real people.** | Transport per environment: console / Mailpit locally, recipient allowlist in staging; production refuses to start without credentials. |

## 4. Architecture

```
 org-admin-api ─┐
 calechip (DB)  ├─ HTTPS POST /v1/messages ──►  mail-service (FastAPI, one container, no DB)
 simap         ─┘   Bearer mmak_… (mail:send)     1. per-IP limit
                    Idempotency-Key               2. key check (org-admin-api introspect, cached 60 s)
                                                  3. type lookup + app owns type?
                                                  4. validate data (Pydantic) + link check
                                                  5. render (Jinja2) + size check
                                                  6. Dispatcher.submit: paused? → 503 sending_paused;
                                                     else in-memory priority queue → 202
                                                     (replay 200 / 409 / 422 come before the 503)
                                                        │
                                       worker (asyncio, one sender, ≤ 1 mail/s)
                                       retry transient; pause 1 h + admin alert on quota/auth
                                                        │
                                       GmailSmtpTransport (587 STARTTLS, App Password)
                                       ConsoleTransport (local) · MailpitTransport (local/staging)
```

**Stack** (as org-admin-api): Python 3.12, FastAPI, Pydantic v2, pydantic-settings, Jinja2, httpx,
`uv`, `ruff`, `mypy --strict`, `pytest`. No database in v1. One container, deployed like other apps
through `mmlabs-online/deployment`.

**Render at enqueue:** bad data or a template bug fails the request with 422/500 instead of
failing silently later; the queue holds the finished message.

## 5. Mail type registry

Naming: `<PREFIX>_<EVENT>`, upper snake case. The prefix maps to exactly one app key in
org-admin-api; a caller can only send its own prefix.

| Type | App key | Priority | Data | Ported from |
|---|---|---|---|---|
| `IDENTITY_VERIFY_EMAIL` | `admin` | high | `link` | `verification_message` |
| `IDENTITY_PASSWORD_RESET` | `admin` | high | `link` | `reset_message` |
| `IDENTITY_ORG_INVITATION` | `admin` | high | `link`, `app_name`, `org_name?` | `invitation_message` |
| `CALECHIP_EVENT_CREATED` | `calechip` | normal | `recipient_name`, `actor_name`, `org_code?`, `event{id,name,start_date,end_date,location?}` | `renderEventEmail` |
| `CALECHIP_EVENT_INVITED` | `calechip` | normal | same | same |
| `CALECHIP_ATTENDANCE_APPROVED` | `calechip` | normal | same | same |
| `CALECHIP_ATTENDANCE_REJECTED` | `calechip` | normal | same | same |
| `CALECHIP_ATTENDANCE_REMOVED` | `calechip` | normal | same | same |
| `CALECHIP_INVITATION_GUEST` | `calechip` | normal | `inviter_name`, `event{…}`, `guest_token` | `renderInvitationEmail` |
| `CALECHIP_INVITATION_MEMBER` | `calechip` | normal | `inviter_name`, `recipient_name`, `org_code?`, `event{…}` | `renderInvitationEmail` |
| `SIMAP_DEVICE_ASSIGN` | `simap` | normal | draft: `member_name`, `device{name, code?, type?}`, `assigned_by`, `assigned_at`, `link?` | new |

`to` for `SIMAP_DEVICE_ASSIGN` = the assigned member's email (M9). Fields are a draft until the
simap spec exists. ("SIGUP_SYSTEM" in the first idea = `IDENTITY_VERIFY_EMAIL`.)

Each type is one Python definition, so schema, template and policy are reviewed together:

```python
# app/registry/simap.py
class Device(MailData):
    name: PlainText = Field(max_length=100)
    code: PlainText | None = Field(default=None, max_length=50)
    type: PlainText | None = Field(default=None, max_length=50)

class DeviceAssignData(MailData):
    member_name: PlainText = Field(max_length=100)
    device: Device
    assigned_by: PlainText = Field(max_length=100)
    assigned_at: AwareDatetime
    link: HttpUrl | None = None          # checked against simap's registered origins

register(MailType(
    name="SIMAP_DEVICE_ASSIGN",
    app="simap",
    data=DeviceAssignData,
    template="simap/device_assign",      # .html.j2 + .txt.j2
    layout="mmlabs",
    subject="A device was assigned to you: {{ device.name }}",
    link_fields=["link"],
    priority=Priority.NORMAL,
))
```

Layouts: `templates/_layouts/mmlabs.html.j2` (identity look) and `calechip.html.j2`. Every type has
a golden test (fixed input → stored snapshot).

## 6. API

Error shape is the org-admin-api one: `{"error": {"code", "message", "details"}}`. `details` never
contains submitted values, only field paths.

### 6.1 `POST /v1/messages` — queue one mail

```http
POST /v1/messages
Authorization: Bearer mmak_<key_id>_<secret>
Idempotency-Key: 7f9c…            (required, ≤ 128 chars)
Content-Type: application/json

{
  "type": "SIMAP_DEVICE_ASSIGN",
  "to": "an@example.com",
  "locale": "en",                  // optional; reserved, v1 ignores it
  "data": { "member_name": "An", "device": { "name": "MBP-14 #23" }, "assigned_by": "Binh",
            "assigned_at": "2026-12-04T09:00:00+07:00" }
}
```

| Status | When |
|---|---|
| `202` `{ "id": "msg_…", "status": "queued" }` | accepted |
| `200` same body | replay: same key, same body (within 24 h, same process); returns the original `{id, status}` |
| `409 idempotency_conflict` | same key, different body (permanent: the first request with this key was accepted; do not retry with this key. `details.id` is the id of that first message, returned only to the app that owns the key; read it with `GET /v1/messages/{id}`. A `404` on that id once the status record has expired or been evicted (the status store is capped at 10k records, the idempotency store holds 100k keys for 24 h) means the outcome is unknown and the mail may have been sent: do not resend blindly) |
| `411` / `413` / `415` | no `Content-Length` (chunked upload), body over 64 KiB, content type not `application/json` |
| `401 unauthorized` | missing, unknown or revoked key |
| `403 type_not_allowed` | type belongs to another app |
| `422 validation_error` / `unprocessable` / `unknown_type` / `invalid_data` / `link_not_allowed` | validation (`validation_error`: missing or bad `Idempotency-Key`, `to` not one address, unknown fields; `invalid_data` reasons include `invalid_json_value` for NaN/Infinity and `message_too_large`). For an unknown field the detail names the containing object (`body`, `data`, `data.event`), never the key, one entry per object (R1) |
| `429 rate_limited` + `Retry-After` | per-IP or per-app abuse limit |
| `503 sending_paused` + `Retry-After`, `details.reason` = `quota` \| `auth` | Gmail refused for quota or login (M7); `Retry-After` is 30 once the deadline has passed and the probe is running |
| `503 queue_full` | in-memory queue full (default 1000); `Retry-After: 30` |
| `503 service_unavailable` | shutting down or the sender stopped; `Retry-After: 30` |

`202` means queued, not delivered. A restart loses queued mail (M8).

A failed request (any error response) does not consume the key: the same key with a corrected body is
accepted. Keys are per app (the same key from two apps is two requests). `Idempotency-Key` is 1-128
printable ASCII characters (`0x21`-`0x7e`). A replay returns `200` with the original body.

### 6.2 Other endpoints

| Endpoint | Purpose |
|---|---|
| `GET /v1/messages/{id}` | `{id, type, status, attempts, last_error_kind, created_at, sent_at}`; own app only; kept in memory 24 h; never the recipient or data. Status: `queued`, `sent`, `failed`, `dropped`, `suppressed` (staging allowlist). Another app's id, an unknown, expired or malformed id: the same `404 not_found`. |
| `GET /v1/status` | `{sending: "ok" \| "paused", reason?, paused_until?}` — any valid key; lets an app's admin UI show "mail quota used up". Once the pause deadline has passed and the probe (or its transient retry) is still running, `paused_until` is now + 30 s and `Retry-After` is 30 (never a past time). |
| `GET /v1/types` | The caller's own types with their JSON Schema. |
| `POST /v1/preview` | Render without sending (local and staging only; 404 in production). |
| `GET /health/live`, `/health/ready` | ready = transport configured and introspection reachable: 200 `{"status":"ok"}`, or 200 `{"status":"degraded"}` while sending is paused (no reason, no time); 503 only when the dispatcher is stopped or closing. |

### 6.3 Authentication (needs a ticket in org-admin-api)

1. Staff issue each caller an app credential with scope **`mail:send`** (new scope; ADR so the
   `admin` app may hold it too).
2. mail-service holds its own credential and calls a new org-admin-api endpoint
   `POST /api/v1/app-credentials/introspect {token}` → `{active, app_key, scope}`.
3. Result cached 60 s (a revoked key works for ≤ 60 s). If org-admin-api is down, cached keys keep
   working; unknown keys get `503 auth_unavailable`.

Alternative considered: token exchange (app swaps its key for a short JWT `aud=mail-service`,
verified offline via JWKS). Better isolation, but every client needs an extra call and refresh
logic. Not worth it at this volume.

## 7. Delivery rules

### 7.1 Queue and retry (ported from org-admin-api `EmailDispatcher`)
- In-memory priority queue (high before normal, then FIFO), max 1000, one worker, ≤ 1 mail/s.
- `transient` → up to 3 attempts, backoff 2 s / 8 s ±20 %. `permanent` → `failed`.
- `quota` (Gmail `550 5.4.5`) or `auth` → **pause all sending 1 h**, alert the admin (§7.3), new
  requests get `503 sending_paused`. Queued mail stays queued while the pause lasts (better than
  org-admin-api today, which drops it).
- Clean shutdown drains up to 5 s, then logs `mail_dropped reason=shutdown count=N`.

### 7.2 In-memory state
- Idempotency keys and message status: 24 h, bounded (oldest evicted first). Lost on restart.
- Nothing about a message (recipient, data, rendered body) is kept after it reaches a final state;
  status keeps only id, type, app, timestamps, attempts, error kind.

### 7.3 Admin alert on quota or auth failure (M7)
- One alert per pause (not per mail), again when sending resumes.
- Channel (M12): a Zalo message to Ming through a bot token held only by mail-service's deploy
  environment (mail cannot be used: the quota is the problem).
- Always also: `GET /v1/status`, `/health/ready` degraded, and a `mail_paused reason=quota` log line.

### 7.4 Logs
`mail_queued|mail_sent|mail_retry|mail_failed|mail_paused id= type= app= attempt= smtp_code=`
only. Never address, data, link or SMTP reply text.

## 8. Environments and configuration

| Env | Transport | Notes |
|---|---|---|
| local | `console` (prints type and id) or `mailpit` (docker compose, UI on :8025) | no credentials needed |
| staging | `mailpit` or `gmail` + `MAIL_RECIPIENT_ALLOWLIST` | anyone else → `suppressed` |
| production | `gmail` | refuses to start without every key below |

Config keys (names only; values only in the deploy environment, set by Ming, never in
`agent.env`): `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` (**a new App Password of
the org-admin-api Gmail account, just for mail-service**, revocable on its own), `MAIL_FROM`,
`ORG_ADMIN_API_URL`, `ORG_ADMIN_CREDENTIAL`, `MAIL_TRANSPORT`, `MAIL_RECIPIENT_ALLOWLIST`,
`ALERT_ZALO_BOT_TOKEN`, `ALERT_ZALO_CHAT_ID` (M12).

Callers get: `MAIL_SERVICE_URL`, `MAIL_SERVICE_CREDENTIAL`.

## 9. Usage

### curl

```bash
curl -sS https://mail.mmlabs.online/v1/messages \
  -H "Authorization: Bearer $MAIL_SERVICE_CREDENTIAL" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" \
  -d '{"type":"SIMAP_DEVICE_ASSIGN","to":"an@example.com","data":{"member_name":"An","device":{"name":"MBP-14 #23"},"assigned_by":"Binh","assigned_at":"2026-12-04T09:00:00+07:00"}}'
```

Send `Content-Length` and `Content-Type: application/json` (no chunked upload). A `409` is
permanent: the first request with that key was accepted; do not retry it. Its `details.id` is
the id of that first message (only the app that owns the key ever gets it); read it with
`GET /v1/messages/{id}`. A `404` on that id once the status record has expired or been evicted (the status
store is capped at 10k records, the idempotency store holds 100k keys for 24 h) means the
outcome is unknown: the mail may have been sent, so do not resend blindly. `503` with `Retry-After`
means retry later with the same key.

### Python (org-admin-api: a new `EmailSender` implementation)

```python
class MailServiceSender:
    """Drop-in `EmailSender`: the existing dispatcher and per-email limits stay unchanged."""

    async def send(self, email: OutgoingEmail) -> None:
        r = await self._client.post(
            "/v1/messages",
            headers={"Idempotency-Key": email.idempotency_key},
            json={"type": email.mail_type, "to": email.to, "data": email.data},
        )
        if r.status_code == 503 and r.json()["error"]["code"] == "sending_paused":
            raise EmailDeliveryError("quota", None)      # dispatcher pauses, as today
        if r.status_code >= 500 or r.status_code == 429:
            raise EmailDeliveryError("transient", None)
        if r.status_code >= 400:
            raise EmailDeliveryError("permanent", None)
```

Switching = `EMAIL_TRANSPORT=mail-service` in `build_email_sender`; the Gmail sender stays one
release as fallback.

### calechip (DB → mail-service, Edge Function removed)

`email_notification()` already decides who gets mail. It posts with `pg_net` straight to
mail-service, with the credential from Supabase Vault and `notificationId` as the idempotency key:

```sql
perform net.http_post(
  url     := 'https://mail.mmlabs.online/v1/messages',
  headers := jsonb_build_object(
               'Authorization',   'Bearer ' || (select decrypted_secret from vault.decrypted_secrets where name = 'mail_service_credential'),
               'Idempotency-Key', v_notification_id::text,
               'Content-Type',    'application/json'),
  body    := jsonb_build_object('type', 'CALECHIP_' || upper(v_kind), 'to', v_email, 'data', v_data)
);
```

calechip gains retries (it has none today). `send-event-email` and its SMTP secrets are deleted
after the switch.

### TypeScript (simap or any Node/Next.js app, server side only)

```ts
export async function sendMail(type: string, to: string, data: unknown, key: string) {
  const res = await fetch(`${process.env.MAIL_SERVICE_URL}/v1/messages`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${process.env.MAIL_SERVICE_CREDENTIAL}`,
      "Idempotency-Key": key,          // e.g. `device-assign:${assignmentId}`
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ type, to, data }),
  });
  if (!res.ok) throw new Error(`mail-service ${res.status}`);
  return (await res.json()) as { id: string; status: string };
}

// simap, after an assignment is saved:
await sendMail("SIMAP_DEVICE_ASSIGN", member.email, {
  member_name: member.name,
  device: { name: device.name, code: device.code },
  assigned_by: actor.name,
  assigned_at: assignment.createdAt,
}, `device-assign:${assignment.id}`);
```

Never call it from browser code: the credential is server-side only.

### Adding a new mail type (checklist)

1. Pick the name `<PREFIX>_<EVENT>`; the prefix must belong to your app.
2. In mail-service: data model + `register(...)` in `app/registry/<app>.py`, templates in
   `templates/<app>/`, golden test. PR (Medium unless it touches High paths).
3. Check the render with `POST /v1/preview` on staging. This waits for MAIL-006 (D4): until then staging refuses the caller stub, so preview only works in `local`/`test`.
4. Release mail-service, then ship the caller change.

## 10. Plan

| Phase | Work | Repo | Tier |
|---|---|---|---|
| P0 | This doc approved; mail-service registered in spaceM with the project-kit; ADR-0001 scope, ADR-0002 auth | mail-service, spaceM | High (PLAN gate) |
| P1 | Skeleton: config, error envelope, health, CI (`make check`), Dockerfile, release workflow copied from org-admin-api | mail-service | Medium |
| P2 | Registry + renderer + in-memory queue/worker + Gmail transport ported from org-admin-api; console and Mailpit transports; `/v1/status`; admin alert | mail-service | High |
| P3 | `mail:send` scope + introspection endpoint + ADR | **org-admin-api** | High |
| P3b | Introspection client with cache, per-IP and per-app abuse limits | mail-service | High |
| P4 | Templates: 7 calechip, 3 identity (golden tests against today's output), `SIMAP_DEVICE_ASSIGN` | mail-service | Medium |
| P5 | Deployment entry, `mail.mmlabs.online`, secrets (Ming), staging with allowlist | deployment | High |
| P6a | calechip switches (DB → mail-service, account per M3), Edge Function removed | calechip | High |
| P6b | simap uses it from day one | simap | Medium |
| P6c | org-admin-api switches behind a flag; ADR-0007 amended; old sender removed one release later | org-admin-api | High |
| Later | Durable queue if loss on restart hurts; own domain + SPF/DKIM and another provider as a new transport; usage view in admin-pan; `send_at`; digests | — | — |

P3 (auth) blocks any public deployment.

## 11. Options considered (brainstorm)

| Question | Options | Choice and why |
|---|---|---|
| Shape | shared library per language · **service** | One credential, one quota view, one place for templates; a library would copy the Gmail password into every app. |
| Templates | caller sends HTML · **service owns templates** | M2. Callers cannot send arbitrary content, so a leaked key is less useful. |
| Queue | **in-memory** · Postgres · Redis | M8. Simplest; same behaviour as today; no DB. Revisit if restarts lose mail that matters. |
| Quota | per-app caps · **no cap, pause + alert** | M7. Fewer knobs; the alert makes exhaustion visible. |
| Auth | per-app shared secret · **introspection via org-admin-api** · JWT token exchange | M5. One place to issue and revoke keys; simplest client. |
| Provider | **Gmail SMTP now** · Resend/SES/Brevo + own domain later | M3. The `Transport` interface makes the switch a config change. |
| calechip path | keep Edge Function as proxy · **DB posts directly** | One hop and one secret fewer. |

Later ideas: notification preferences and unsubscribe for non-essential types; daily digest instead
of many single mails; `send_at` for reminders; reading bounces over IMAP; a Zalo transport so the
same types can go to Zalo.

## 12. Open questions

None. All answered on 2026-12-04 (M11–M13).
