from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app
from app.registry import Registry
from tests.conftest import ORIGINS, PRODUCTION_ENV, make_settings

UNAUTHORIZED = {"error": {"code": "unauthorized", "message": "Unauthorized", "details": None}}


def settings_for(env: str) -> Any:
    if env == "production":
        overrides = {k.lower(): v for k, v in PRODUCTION_ENV.items()}
        return make_settings(**overrides, mail_app_origins=ORIGINS)
    if env == "staging":
        return make_settings(app_env="staging", mail_transport="console", mail_app_origins=ORIGINS)
    return make_settings(app_env=env, mail_app_origins=ORIGINS)


def client_for(env: str, registry: Registry) -> AsyncClient:
    app = create_app(settings_for(env), registry=registry)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_stub_ok_in_test_env(example_registry: Registry) -> None:
    async with client_for("test", example_registry) as c:
        r = await c.get("/v1/types", headers={"X-Mail-App": "simap"})
    assert r.status_code == 200


@pytest.mark.parametrize("header", [None, "nobody", " simap", "SIMAP"])
async def test_stub_401_variants_identical(example_registry: Registry, header: str | None) -> None:
    headers = {} if header is None else {"X-Mail-App": header}
    async with client_for("test", example_registry) as c:
        r = await c.get("/v1/types", headers=headers)
    assert r.status_code == 401
    assert r.json() == UNAUTHORIZED
    assert r.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("env", ["staging", "production"])
@pytest.mark.parametrize("header", ["admin", "simap", None, "nobody"])
async def test_stub_refused_in_staging_and_production(
    example_registry: Registry, env: str, header: str | None
) -> None:
    headers = {} if header is None else {"X-Mail-App": header}
    async with client_for(env, example_registry) as c:
        r = await c.get("/v1/types", headers=headers)
    assert r.status_code == 401
    assert r.json() == UNAUTHORIZED
    assert r.headers["WWW-Authenticate"] == "Bearer"


async def test_unauthenticated_bad_body_is_401_not_422(example_registry: Registry) -> None:
    async with client_for("test", example_registry) as c:
        r = await c.post("/v1/preview", json={"type": 1})
    assert r.status_code == 401
    assert r.json() == UNAUTHORIZED


@pytest.mark.parametrize("env", ["test", "staging"])
async def test_unauthenticated_malformed_json_is_401(example_registry: Registry, env: str) -> None:
    async with client_for(env, example_registry) as c:
        r = await c.post(
            "/v1/preview", content=b"{not json", headers={"Content-Type": "application/json"}
        )
    assert r.status_code == 401
    assert r.json() == UNAUTHORIZED


async def test_stub_header_not_in_openapi(example_registry: Registry) -> None:
    async with client_for("test", example_registry) as c:
        r = await c.get("/openapi.json")
    assert r.status_code == 200
    assert "x-mail-app" not in r.text.lower()
