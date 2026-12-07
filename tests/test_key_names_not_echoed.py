"""A 422 never reflects a caller-chosen key name (R1, MAIL-012, spaceM#94)."""

import copy
import logging
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient, Response

from app.delivery.mail import OutboundMail
from tests.conftest import ORIGINS, make_settings, running_app
from tests.test_calechip_invitations import MEMBER_DATA
from tests.test_simap_device_assign import MINIMAL

SIMAP = {"X-Mail-App": "simap"}
CALECHIP = {"X-Mail-App": "calechip"}
DEVICE = "SIMAP_DEVICE_ASSIGN"
MEMBER = "CALECHIP_INVITATION_MEMBER"


class NullTransport:
    async def send(self, mail: OutboundMail) -> None:  # pragma: no cover
        return None


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    settings = make_settings(mail_app_origins=ORIGINS)
    async with (
        running_app(settings, transport=NullTransport()) as app,
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c,
    ):
        yield c


def _sentinel() -> str:
    return f"leak.{uuid4().hex}@example.com"


def _request(
    location: str, endpoint: str, keys: list[str]
) -> tuple[dict[str, Any], dict[str, str]]:
    """The body and headers for one matrix cell; `keys` are the unknown caller-chosen keys."""
    if location == "data.event":
        type_name, data, headers = MEMBER, copy.deepcopy(MEMBER_DATA), dict(CALECHIP)
    else:
        type_name, data, headers = DEVICE, copy.deepcopy(MINIMAL), dict(SIMAP)
    body: dict[str, Any] = {"type": type_name, "data": data}
    target = {
        "body": body,
        "data": data,
        "data.device": data.get("device"),
        "data.event": data.get("event"),
    }[location]
    for key in keys:
        target[key] = "x"
    if endpoint == "/v1/messages":
        body["to"] = "someone@example.com"
        headers["Idempotency-Key"] = f"k-{uuid4().hex}"
    return body, headers


EXPECTED: dict[str, tuple[str, list[dict[str, Any]]]] = {
    "body": (
        "validation_error",
        [{"type": "extra_forbidden", "loc": ["body"], "msg": "Extra inputs are not permitted"}],
    ),
    "data": ("invalid_data", [{"field": "data", "reason": "extra_forbidden"}]),
    "data.device": ("invalid_data", [{"field": "data.device", "reason": "extra_forbidden"}]),
    "data.event": ("invalid_data", [{"field": "data.event", "reason": "extra_forbidden"}]),
}


def _assert_absent(r: Response, caplog: pytest.LogCaptureFixture, sentinels: list[str]) -> None:
    headers = [f"{k}: {v}" for k, v in r.headers.items()]
    for s in sentinels:
        assert s not in r.text
        assert all(s not in h for h in headers)
        assert s not in caplog.text


@pytest.mark.parametrize("location", list(EXPECTED))
@pytest.mark.parametrize("endpoint", ["/v1/preview", "/v1/messages"])
async def test_unknown_key_not_echoed(
    client: AsyncClient, caplog: pytest.LogCaptureFixture, endpoint: str, location: str
) -> None:
    caplog.set_level(logging.DEBUG)
    sentinel = _sentinel()
    body, headers = _request(location, endpoint, [sentinel])
    r = await client.post(endpoint, json=body, headers=headers)
    code, details = EXPECTED[location]
    assert r.status_code == 422
    assert r.json()["error"]["code"] == code
    assert r.json()["error"]["details"] == details
    _assert_absent(r, caplog, [sentinel])


@pytest.mark.parametrize("location", list(EXPECTED))
@pytest.mark.parametrize("endpoint", ["/v1/preview", "/v1/messages"])
async def test_many_unknown_keys_one_entry(
    client: AsyncClient, caplog: pytest.LogCaptureFixture, endpoint: str, location: str
) -> None:
    caplog.set_level(logging.DEBUG)
    sentinels = [_sentinel() for _ in range(10)]
    body, headers = _request(location, endpoint, sentinels)
    r = await client.post(endpoint, json=body, headers=headers)
    assert r.status_code == 422
    assert r.json()["error"]["details"] == EXPECTED[location][1]
    _assert_absent(r, caplog, sentinels)


@pytest.mark.parametrize("endpoint", ["/v1/preview", "/v1/messages"])
async def test_known_field_path_kept(
    client: AsyncClient, caplog: pytest.LogCaptureFixture, endpoint: str
) -> None:
    caplog.set_level(logging.DEBUG)
    sentinel = _sentinel()
    body, headers = _request("data.device", endpoint, [sentinel])
    del body["data"]["device"]["name"]
    r = await client.post(endpoint, json=body, headers=headers)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_data"
    assert r.json()["error"]["details"] == [
        {"field": "data.device.name", "reason": "missing"},
        {"field": "data.device", "reason": "extra_forbidden"},
    ]
    _assert_absent(r, caplog, [sentinel])
