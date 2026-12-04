import copy
from types import SimpleNamespace
from typing import Any, cast

from httpx import ASGITransport, AsyncClient

from app.api.caller import Caller
from app.main import create_app
from app.modules.types.router import list_types
from app.registry import Registry
from tests.conftest import ORIGINS, make_settings


def _client(registry: Registry) -> AsyncClient:
    app = create_app(make_settings(mail_app_origins=ORIGINS), registry=registry)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _request(registry: Registry) -> Any:
    return cast(Any, SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(registry=registry))))


async def test_types_lists_only_callers_types(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        simap = await c.get("/v1/types", headers={"X-Mail-App": "simap"})
        calechip = await c.get("/v1/types", headers={"X-Mail-App": "calechip"})
    assert [t["name"] for t in simap.json()["types"]] == ["SIMAP_EXAMPLE_NOTICE"]
    assert [t["name"] for t in calechip.json()["types"]] == ["CALECHIP_EXAMPLE_NOTICE"]
    item = simap.json()["types"][0]
    assert set(item) == {"name", "priority", "link_fields", "data_schema"}
    assert item["priority"] == "normal"
    assert item["link_fields"] == ["link"]


async def test_types_empty_for_app_without_types(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        r = await c.get("/v1/types", headers={"X-Mail-App": "admin"})
    assert r.status_code == 200
    assert r.json() == {"types": []}


async def test_types_data_schema_pinned(example_registry: Registry) -> None:
    async with _client(example_registry) as c:
        r = await c.get("/v1/types", headers={"X-Mail-App": "simap"})
    schema = r.json()["types"][0]["data_schema"]
    assert schema == example_registry.schema("SIMAP_EXAMPLE_NOTICE")
    assert schema["additionalProperties"] is False
    assert schema["title"] == "ExampleData"
    assert schema["properties"]["recipient_name"]["maxLength"] == 100
    assert schema["properties"]["recipient_name"]["x-plain-text"] is True
    assert schema["properties"]["link"]["format"] == "uri"
    assert "template" not in r.text
    assert '"subject"' not in r.text


async def test_types_does_not_mutate_registry_schema(example_registry: Registry) -> None:
    before = copy.deepcopy(example_registry.schema("SIMAP_EXAMPLE_NOTICE"))
    response = await list_types(_request(example_registry), Caller(app_key="simap"))
    returned = response.types[0].data_schema
    assert returned is not example_registry.schema("SIMAP_EXAMPLE_NOTICE")
    returned["properties"]["recipient_name"]["maxLength"] = 1  # a nested mutation must not leak
    assert example_registry.schema("SIMAP_EXAMPLE_NOTICE") == before
