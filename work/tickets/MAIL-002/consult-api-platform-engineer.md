# Consult: api-platform-engineer — MAIL-002 (2026-12-04, read-only)

## Findings

1. The skeleton has the envelope (R7), request-id middleware, health, and `docs_enabled` (off in production). It has no `api_prefix`, no `/v1` router and no `body.py`. MAIL-001's R-D and R-F were not carried over, so MAIL-002 introduces the first `/v1` routes and must set them up.
2. `UnprocessableError` has the generic code `unprocessable`, and the framework validation handler emits `validation_error`. Spec §6.1 needs `unknown_type`, `invalid_data` and `link_not_allowed`, all 422 with `details` as `[{"field","reason"}]` and no values. These fit as `UnprocessableError` subclasses.
3. `ErrorBody.code` documents a closed list of codes; the new codes extend it (additive).
4. Pydantic's `ValidationError` carries `input`, so `invalid_data` must be built from `loc` and `type` only, never `str(exc)`. The existing validation handler already does this for request-level errors.
5. `POST /v1/preview` returns subject, HTML and text. The spec says "404 in production" and "local and staging only".

## Recommendations

- R1 (AC2): add `api_prefix="/v1"`. Mount `app/api/router.py` with `types` and `preview` under it.
- R2 (AC2, AC4): `GET /v1/types` returns `{"types":[{"name","app","priority","link_fields","schema"}]}`.
  - `schema` is `model_json_schema(mode="validation")` (JSON Schema 2020-12).
  - Sort by name and wrap in an object, so fields can be added later.
  - Do not return templates or subject text.
  - Never include `$defs` that point outside the schema.
  - Add a snapshot test of one schema; a schema change is a contract change.
- R3 (AC2): `POST /v1/preview` takes `{type, data}` only.
  - Return `{subject, html, text}`.
  - Production returns the envelope 404 `not_found` by the route not being mounted (`app_env != production`), the same as unknown paths. Test with `APP_ENV=production`.
  - `to` is not accepted, and nothing is sent or logged.
- R4 (AC2): error mapping.
  - `unknown_type`: 422, for a type that does not exist. Do not use 404, because the spec lists it under 422. For a type that exists but belongs to another app, use 403 `type_not_allowed`, as in `/messages`.
  - `invalid_data`: 422, `details=[{"field":"data.event.start_date","reason":"..."}]`. `reason` is the pydantic `type` (e.g. `string_too_long`), never `msg`, which can echo values.
  - `link_not_allowed`: 422, with the field path only, no URL and no origin list.
  - A malformed body gets `validation_error`.
- R5 (auth stub): a dependency `current_app()` returning the app key.
  - Read a config map `{token_name: app_key}` from env for local and test only, and refuse to start in production with the stub.
  - Missing or unknown credentials give 401 `unauthorized`, without a hint.
  - Types are filtered by the app (R2 of CLAUDE.md), so MAIL-006 only swaps the dependency.
  - Preview in staging also requires the stub or the real auth.
- R6 (size and content type): port `body.py` per the MAIL-001 R-F order 411, 413, 415, 422, after auth.
  - Set `MAX_BODY_BYTES` (64 KiB default).
  - List these in OpenAPI for preview.
  - `/v1/types` is GET with no body.
- R7: keep `Cache-Control: no-store` on `/v1/preview`, because it renders user data.
- R8 (JSON Schema): keep `additionalProperties` at the pydantic default (ignore) or set `extra="forbid"` on data models. Choose forbid, so typos fail rather than being dropped silently. Making it forbid later would be breaking.

## Risks

- Tightening validation later (forbid, length limits) is breaking, so choose it now.
- `invalid_data` could leak values via pydantic `msg` or `ctx`. Add a test with a secret-looking value.
- Preview in staging is an open renderer: auth is required, and the response is the only place `data` is echoed (via rendered output). This is acceptable since it is staging only, but record it.
- Link check by `HttpUrl` normalisation: compare scheme, host and port exactly, reject userinfo and `javascript:`.

## Open questions

1. Preview in the schema: include it in OpenAPI in non-production only? Default: yes, and it is absent in production.
2. `extra="forbid"` on all data models. Default: yes.
3. Auth stub config: `STUB_API_KEYS` name format. Default: env map, test and local only; production refuses to start with it set.
4. Does `/v1/types` need a `version` per type? Default: no; add later (additive).
5. Unknown type for a caller who is not allowed: 403 `type_not_allowed` for a known foreign type, and 422 `unknown_type` otherwise. Does this leak other apps' type names? Default: return `unknown_type` for both, to avoid enumeration (MAIL-006 can refine).
