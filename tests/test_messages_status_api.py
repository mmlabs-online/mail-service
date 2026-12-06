"""GET /v1/messages/{id}: own app only, never the recipient or data (MAIL-004)."""

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.delivery.status import StatusRecord
from tests.test_caller import UNAUTHORIZED, client_for
from tests.test_messages_api import (
    CALECHIP,
    DATA_SENTINEL,
    SIMAP,
    TO,
    TO_LOCAL,
    _payload,
    _post,
    _until,
)
from tests.test_messages_api import (
    env as _env_fixture,
)

env = _env_fixture  # a module attribute is how pytest finds the shared fixture

NOT_FOUND = {"error": {"code": "not_found", "message": "Not Found", "details": None}}
KEYS = {"id", "type", "status", "attempts", "last_error_kind", "created_at", "sent_at"}


async def _sent(env: Any) -> str:
    app, c, transport = env
    r = await _post(c, _payload(note=DATA_SENTINEL))
    assert r.status_code == 202
    message_id: str = r.json()["id"]
    await _until(lambda: len(transport.calls) == 1)
    await _until(lambda: app.state.status_store.get(message_id).status == "sent")
    return message_id


async def test_get_own_200_exact_keys(env: Any) -> None:
    _, c, _ = env
    r = await _post(c, _payload())
    message_id = r.json()["id"]
    got = await c.get(f"/v1/messages/{message_id}", headers=SIMAP)
    assert got.status_code == 200
    body = got.json()
    assert set(body) == KEYS
    assert body["id"] == message_id
    assert body["type"] == "SIMAP_EXAMPLE_NOTICE"
    assert body["attempts"] in {0, 1}
    assert body["last_error_kind"] is None
    datetime.fromisoformat(body["created_at"])
    assert got.headers["Cache-Control"] == "no-store"


async def test_get_after_send_status_sent(env: Any) -> None:
    _, c, _ = env
    message_id = await _sent(env)
    body = (await c.get(f"/v1/messages/{message_id}", headers=SIMAP)).json()
    assert body["status"] == "sent"
    assert body["attempts"] == 1
    assert datetime.fromisoformat(body["sent_at"])


async def test_get_never_has_recipient(
    env: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, c, _ = env
    caplog.set_level(logging.DEBUG)
    message_id = await _sent(env)
    got = await c.get(f"/v1/messages/{message_id}", headers=SIMAP)
    other = await c.get(f"/v1/messages/{message_id}", headers=CALECHIP)
    for r in (got, other):
        dump = r.text + str(dict(r.headers))
        for secret in (TO, TO_LOCAL, DATA_SENTINEL, "example.com", '"app"'):
            assert secret not in dump
    assert TO_LOCAL not in caplog.text


async def test_other_app_404_identical(env: Any) -> None:
    _, c, _ = env
    message_id = (await _post(c, _payload())).json()["id"]
    other = await c.get(f"/v1/messages/{message_id}", headers=CALECHIP)
    unknown = await c.get(f"/v1/messages/msg_{'0' * 32}", headers=CALECHIP)
    assert other.status_code == unknown.status_code == 404
    assert other.json() == unknown.json() == NOT_FOUND


async def test_404_bodies_identical(env: Any) -> None:
    app, c, _ = env
    old = datetime.now(UTC) - timedelta(hours=25)
    expired = f"msg_{'a' * 32}"
    app.state.status_store.add(
        StatusRecord(expired, "SIMAP_EXAMPLE_NOTICE", "simap", "sent", 1, None, old, old)
    )
    own = (await _post(c, _payload())).json()["id"]
    ids = [
        f"msg_{'1' * 32}",  # unknown
        expired,
        "x",
        "msg_" + "Z" * 32,
        "msg_" + "f" * 300,
        own.upper(),
        own[:-1],
        "msg_%20",
    ]
    bodies = []
    for message_id in ids:
        r = await c.get(f"/v1/messages/{message_id}", headers=SIMAP)
        assert r.status_code == 404, message_id
        assert message_id not in r.text
        bodies.append(r.json())
    other = await c.get(f"/v1/messages/{own}", headers=CALECHIP)
    assert other.status_code == 404
    assert [*bodies, other.json()] == [NOT_FOUND] * (len(ids) + 1)
    # The framework's own 404 for an unknown path has the same envelope.
    assert (await c.get("/v1/nope", headers=SIMAP)).json() == NOT_FOUND


async def test_get_unauthenticated_401(env: Any) -> None:
    _, c, _ = env
    message_id = (await _post(c, _payload())).json()["id"]
    for headers in ({}, {"X-Mail-App": "nobody"}):
        r = await c.get(f"/v1/messages/{message_id}", headers=headers)
        assert r.status_code == 401
        assert r.json() == UNAUTHORIZED


@pytest.mark.parametrize("env_name", ["staging", "production"])
async def test_get_d4_staging_production_401(example_registry: Any, env_name: str) -> None:
    async with client_for(env_name, example_registry) as c:
        r = await c.get(f"/v1/messages/msg_{'0' * 32}", headers=SIMAP)
    assert r.status_code == 401
    assert r.json() == UNAUTHORIZED


async def test_allowlist_suppressed_post_queued_get_suppressed(
    example_registry: Any,
) -> None:
    from httpx import ASGITransport, AsyncClient

    from tests.conftest import ORIGINS, make_settings, running_app
    from tests.test_messages_api import Recorder

    transport = Recorder()
    settings = make_settings(
        mail_app_origins=ORIGINS, mail_recipient_allowlist=["someone-else@example.com"]
    )
    async with (
        running_app(settings, transport=transport, registry=example_registry) as app,
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c,
    ):
        r = await _post(c, _payload())
        assert (r.status_code, r.json()["status"]) == (202, "queued")
        got = await c.get(f"/v1/messages/{r.json()['id']}", headers=SIMAP)
        assert got.json()["status"] == "suppressed"
        assert transport.calls == []


async def test_messages_get_openapi(env: Any) -> None:
    _, c, _ = env
    spec = (await c.get("/openapi.json")).json()
    get = spec["paths"]["/v1/messages/{message_id}"]["get"]
    assert set(get["responses"]) == {"200", "401", "404", "422"}
    assert "x-mail-app" not in json.dumps(spec).lower()
