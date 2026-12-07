import json
import logging
from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.body import MAX_BODY_BYTES
from app.main import create_app
from app.registry import Registry
from app.render.compose import compose
from tests.conftest import ORIGINS, make_settings
from tests.test_caller import client_for, settings_for
from tests.test_compose import GOOD, SENTINEL

SIMAP = {"X-Mail-App": "simap"}


def _client(registry: Registry) -> AsyncClient:
    app = create_app(make_settings(mail_app_origins=ORIGINS), registry=registry)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _body(**data: object) -> dict[str, object]:
    return {"type": "SIMAP_EXAMPLE_NOTICE", "data": {**GOOD, **data}}


async def test_preview_ok(example_registry: Registry) -> None:
    data = {**GOOD, "recipient_name": "Nguyễn Thị Ánh"}
    async with _client(example_registry) as c:
        r = await c.post(
            "/v1/preview", json={"type": "SIMAP_EXAMPLE_NOTICE", "data": data}, headers=SIMAP
        )
    assert r.status_code == 200
    assert set(r.json()) == {"subject", "html", "text"}
    expected = compose(
        example_registry,
        caller_app="simap",
        type_name="SIMAP_EXAMPLE_NOTICE",
        data=data,
        origins=ORIGINS,
    )
    assert r.json()["subject"] == expected.subject
    assert "Nguyễn Thị Ánh" in r.json()["subject"]
    assert r.headers["Cache-Control"] == "no-store"
    assert r.headers["content-type"].startswith("application/json")


async def test_preview_foreign_type_403(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        r = await c.post(
            "/v1/preview",
            json={"type": "CALECHIP_EXAMPLE_NOTICE", "data": GOOD},
            headers=SIMAP,
        )
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "type_not_allowed"


@pytest.mark.parametrize("name", ["SIMAP_NOPE", "../x"])
async def test_preview_unknown_type_422(example_registry: Registry, name: str) -> None:
    async with _client(example_registry) as c:
        r = await c.post("/v1/preview", json={"type": name, "data": {}}, headers=SIMAP)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "unknown_type"


async def test_preview_type_too_long_validation_error(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        r = await c.post("/v1/preview", json={"type": "S" * 65, "data": {}}, headers=SIMAP)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


async def test_preview_invalid_data_paths_only_no_sentinel(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        r = await c.post(
            "/v1/preview", json=_body(recipient_name="x" * 101 + SENTINEL), headers=SIMAP
        )
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["code"] == "invalid_data"
    assert error["details"] == [{"field": "data.recipient_name", "reason": "string_too_long"}]
    assert SENTINEL not in r.text


async def test_preview_off_origin_link_no_url(example_registry: Registry) -> None:
    link = "https://evil.example/" + SENTINEL
    async with _client(example_registry) as c:
        r = await c.post("/v1/preview", json=_body(link=link), headers=SIMAP)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "link_not_allowed"
    assert "evil.example" not in r.text
    assert SENTINEL not in r.text


async def test_preview_plain_text_link_reason(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        r = await c.post("/v1/preview", json=_body(note="see evil.example"), headers=SIMAP)
    assert r.status_code == 422
    error = r.json()["error"]
    assert error["code"] == "invalid_data"
    assert error["details"] == [{"field": "data.note", "reason": "plain_text_link"}]


async def test_preview_rejects_to_accepts_locale(example_registry: Registry) -> None:
    base = _body()
    async with _client(example_registry) as c:
        ok = await c.post("/v1/preview", json={**base, "locale": "vi"}, headers=SIMAP)
        to = await c.post("/v1/preview", json={**base, "to": "a@example.com"}, headers=SIMAP)
        long = await c.post("/v1/preview", json={**base, "locale": "v" * 17}, headers=SIMAP)
    assert ok.status_code == 200
    assert to.status_code == 422
    assert to.json()["error"]["code"] == "validation_error"
    assert "a@example.com" not in to.text
    assert long.status_code == 422


async def test_preview_logs_no_data(
    example_registry: Registry, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    async with _client(example_registry) as c:
        await c.post("/v1/preview", json=_body(recipient_name=SENTINEL[:20]), headers=SIMAP)
        await c.post("/v1/preview", json=_body(recipient_name="x" * 101 + SENTINEL), headers=SIMAP)
    assert SENTINEL not in caplog.text
    assert SENTINEL[:20] not in caplog.text


async def test_preview_absent_in_production(example_registry: Registry) -> None:
    settings = settings_for("production").model_copy(update={"api_docs_enabled": True})
    app = create_app(settings, registry=example_registry)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        post = await c.post("/v1/preview", json={}, headers=SIMAP)
        get = await c.get("/v1/preview", headers=SIMAP)
        types = await c.get("/v1/types")
        spec = await c.get("/openapi.json")
    for r in (post, get):
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "not_found"
    assert types.status_code == 401
    assert "/v1/preview" not in spec.json()["paths"]
    assert "/v1/types" in spec.json()["paths"]


async def test_preview_mounted_in_staging(example_registry: Registry) -> None:
    async with client_for("staging", example_registry) as c:
        spec = await c.get("/openapi.json")
        r = await c.post("/v1/preview", json=_body(), headers=SIMAP)
    assert "/v1/preview" in spec.json()["paths"]
    assert r.status_code == 401


async def test_preview_malformed_json_authenticated_is_422_no_input(
    example_registry: Registry,
) -> None:
    sentinel = "SENTINEL-do-not-leak-3f9a"
    async with _client(example_registry) as c:
        r = await c.post(
            "/v1/preview",
            content=f'{{"type": "{sentinel}", not json'.encode(),
            headers={**SIMAP, "Content-Type": "application/json"},
        )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    for item in r.json()["error"]["details"]:
        assert set(item) == {"type", "loc", "msg"}
    assert r.json()["error"]["details"][0]["loc"] == ["body"]
    assert sentinel not in r.text


async def test_preview_wrong_shape_loc_starts_with_body(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        r = await c.post("/v1/preview", json={**_body(), "evil": 1}, headers=SIMAP)
    assert r.status_code == 422
    details = r.json()["error"]["details"]
    assert details
    assert all(item["loc"][0] == "body" for item in details)
    assert ["body"] in [item["loc"] for item in details]
    assert "evil" not in r.text


async def test_preview_request_body_in_openapi(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        spec = (await c.get("/openapi.json")).json()
    schema = spec["paths"]["/v1/preview"]["post"]["requestBody"]["content"]["application/json"][
        "schema"
    ]
    assert schema["required"] == ["type", "data"]


async def test_preview_openapi_statuses(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        spec = (await c.get("/openapi.json")).json()
    operation = spec["paths"]["/v1/preview"]["post"]
    assert {"401", "403", "411", "413", "415", "422", "503"} <= set(operation["responses"])
    schema = operation["requestBody"]["content"]["application/json"]["schema"]
    assert "$defs" not in schema
    assert "$ref" not in json.dumps(schema)
    assert "x-mail-app" not in json.dumps(operation).lower()


async def test_preview_body_limits_411(example_registry: Registry) -> None:
    async def chunked() -> AsyncIterator[bytes]:
        yield json.dumps(_body()).encode()

    async with _client(example_registry) as c:
        r = await c.post(
            "/v1/preview", content=chunked(), headers={**SIMAP, "Content-Type": "application/json"}
        )
    assert r.status_code == 411
    assert r.json()["error"]["code"] == "length_required"


async def test_preview_body_limits_413(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        at_cap = await c.post(
            "/v1/preview",
            content=b" " * MAX_BODY_BYTES,
            headers={**SIMAP, "Content-Type": "application/json"},
        )
        over = await c.post(
            "/v1/preview",
            content=b" " * (MAX_BODY_BYTES + 1),
            headers={**SIMAP, "Content-Type": "application/json"},
        )
    assert at_cap.status_code == 422  # passes the size checks, then fails validation
    assert at_cap.json()["error"]["code"] == "validation_error"
    assert over.status_code == 413
    assert over.json()["error"]["code"] == "payload_too_large"


async def test_preview_body_limits_415(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        r = await c.post(
            "/v1/preview",
            content=json.dumps(_body()).encode(),
            headers={**SIMAP, "Content-Type": "text/plain"},
        )
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_media_type"
