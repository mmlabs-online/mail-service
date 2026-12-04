# Consult: api-platform-engineer — MAIL-001 (2026-12-04, read-only)

## Findings (consult, read-only; MAIL-001, areas api/security)

1. Envelope: org-admin-api `app/core/errors.py` already gives the R6 shape `{"error":{code,message,details}}`. `details` is always present (null by default), and the 500 comes from an innermost `UnhandledErrorMiddleware` with the fixed message "Internal Server Error". The validation handler keeps only `type/loc/msg` and drops `input/ctx`. The HTTP-exception handler maps 404/405 etc. via `_HTTP_CODES` and never echoes `exc.detail`. Unhandled-error logging records only frames and the exception type, never `str(exc)`. It imports `sqlalchemy` and `app.core.etag`; both must be dropped (M11).
2. Spec §6 uses codes the reference lacks: `idempotency_conflict`, `type_not_allowed`, `unknown_type`, `invalid_data`, `link_not_allowed`, `sending_paused`, `queue_full`, `auth_unavailable`. The reference's `AppError` subclass-per-code pattern (status_code, code, headers) fits them. The skeleton only needs the base classes and the generic ones.
3. Health: the reference uses `/healthz` and `/readyz`, unversioned, returning `{"status","version"}`. mail-service spec §6.2 wants `/health/live` and `/health/ready`, so do not copy the paths.
4. Docs: the reference passes `docs_url`/`openapi_url=None` when docs are disabled, defaulting to on unless `app_env == production`, with an `API_DOCS_ENABLED` override. Redoc is off.
5. Body limits: the reference's `releases/body.py` runs this order: Content-Length required (411), over cap (413), media type must be exactly `application/json` (415), bounded streamed read with a timeout (422 incomplete), then validation. It does this in a route helper, after auth, so unauthenticated callers never make the server buffer a body. Unknown paths and 405 go through the envelope.

## Recommendations

- R-A (AC2): port `errors.py` minus sqlalchemy/etag. Keep `AppError`, the handlers, `UnhandledErrorMiddleware`, `INTERNAL_ERROR_MESSAGE` and `ErrorEnvelope`/`ErrorBody` models. Add the envelope as the `default` response in OpenAPI so clients see one error shape. Test: unknown route, 405, a validation error with a secret-looking value, and a handler that raises. Assert no input value or traceback in the body. Reuse the reference's `_frames`/`_log_unhandled`, which log no message text (spec §7.4).
- R-B: add `RequestIdMiddleware` now (reference: outermost) and echo `X-Request-ID`. Adding the header later is additive, but the middleware ordering is hard to retrofit. Keep `request_id` out of the body (the envelope is fixed by spec §6).
- R-C (spec §6.2, AC4): mount health at `/health/live` and `/health/ready`, outside `/v1`, unauthenticated, and include them in the OpenAPI schema or tag them `health`. Live returns `{"status":"ok"}`. Ready returns 200 `{"status":"ok","transport":"ok"}` when configured. When not ready, return 503 `service_unavailable` in the standard envelope, not a bare 200 with a flag, so MAIL-006 can add the auth check and MAIL-002 can add the "degraded" state without a contract change. Ask whether `version` belongs in live (the reference includes it).
- R-D (versioning): set `api_prefix = "/v1"` in config and include business routers with `prefix=settings.api_prefix`. Note this is `/v1`, not the reference's `/api/v1`, because spec §6 uses `/v1/messages`. The skeleton ships no business routes, but an empty `app/api/router.py` keeps MAIL-002/006 additive. Unknown `/v1/...` returns the envelope 404.
- R-E (production OpenAPI): `docs_enabled` is false when `APP_ENV=production`, overridable only by an explicit `API_DOCS_ENABLED`. Pass `docs_url`, `openapi_url` and `redoc_url=None` accordingly. Test that `/docs` and `/openapi.json` return 404 in the envelope in production. The ticket's manual test ("open `/docs`") applies to local only. Spec §6.2 says `/v1/preview` is 404 in production, so reuse the same flag pattern.
- R-F (size and content type): port `body.py` (rename to `app/core/body.py`) but do not wire it into routes yet, since there are no routes. Fix the cap as a config key (e.g. `MAX_BODY_BYTES`, default small, around 64 KiB, since mail data is small). Document the order 411, 413, 415, 422 so MAIL-002 uses it. Without Content-Length (chunked) it returns 411. Reuse the codes already in the envelope (`length_required`, `payload_too_large`, `unsupported_media_type`). Tell the planner that spec §6.1 does not list 411/413/415, so list them in the OpenAPI schema when the route lands.
- R-G (security): the reference's auth-before-body ordering (read the body only after headers are authenticated) is part of the contract. Record it in the CLAUDE.md `## Commands`/rules note. Also keep the error `details` free of submitted values (spec §6).
- R-H (config, AC3/AC5): in production, refuse start by listing the missing key names only (use a validator that raises a message of names, never values). `.env.example` has the 11 names from §8 plus `APP_ENV`, `API_DOCS_ENABLED`, `MAX_BODY_BYTES` if added. Pydantic's own ValidationError can echo input values, so wrap it in the startup check and print only names.

## Risks

- Copying the reference verbatim brings the wrong health paths (`/healthz`) and the `/api/v1` prefix, either of which would break spec §6 and every client in §9.
- Error-code vocabulary drift: org-admin-api uses `unprocessable`/`validation_error` for 422, while spec §6.1 uses `invalid_data`/`unknown_type`. Decide now which is the generic 422 code.
- Adding a request-size cap later is a tightening, hence breaking. Set it in this ticket.
- A pydantic startup error for missing keys can leak values (see R-H).

## Open questions

1. Generic 422 code: `validation_error` (framework default, reference) with spec-specific codes only for domain failures. Proposed default: yes.
2. Does `/health/ready` return 503 when unready, or 200 with `degraded`? Spec §7.3 mentions "degraded", which suggests 200 for a paused-but-up service and 503 only for misconfig. Proposed: 503 if transport is not configured, 200 `degraded` if paused.
3. `MAX_BODY_BYTES` default: proposed 64 KiB.
4. Is `X-Request-ID` header allowed in the envelope contract? Proposed: yes, header only.
