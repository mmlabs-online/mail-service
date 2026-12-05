"""IDENTITY_* types (MAIL-008): parity with org-admin-api, link rules, headers, leaks, contract."""

import hashlib
import json
import logging
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient, Response
from jinja2 import meta

from app.mail.types import Priority, RenderedMail
from app.main import create_app
from app.registry import Registry, build_registry
from app.render.assets import ASSETS_DIR
from app.render.compose import compose
from app.render.env import Renderer
from app.render.message import build_email
from tests.conftest import ORIGINS, make_settings
from tests.golden_helper import UPSTREAM_DIR, assert_upstream_parity

LOGO_SHA = "8fe73f9b7f68f0b896bb2af4629cf15aa162b408da9dd7a3d191a2b693f17405"
CASES = json.loads((UPSTREAM_DIR / "cases.json").read_text(encoding="utf-8"))["cases"]
NAMES = ["IDENTITY_VERIFY_EMAIL", "IDENTITY_PASSWORD_RESET", "IDENTITY_ORG_INVITATION"]
SUBJECTS = {
    "IDENTITY_VERIFY_EMAIL": "Verify your mmlabs email",
    "IDENTITY_PASSWORD_RESET": "Reset your mmlabs password",
    "IDENTITY_ORG_INVITATION": "You're invited to an organization",
}
PATHS = {
    "IDENTITY_VERIFY_EMAIL": "/verify-email",
    "IDENTITY_PASSWORD_RESET": "/reset-password",
    "IDENTITY_ORG_INVITATION": "/accept-invitation",
}
ORIGIN = "https://admin.example.test"
TOKEN = "sentinel-token-not-real-" + "1" * 19  # 43 base64url chars, synthetic
assert len(TOKEN) == 43
ADMIN = {"X-Mail-App": "admin"}


@pytest.fixture(scope="module")
def registry() -> Registry:
    return build_registry()


def _data(name: str, **over: Any) -> dict[str, Any]:
    data: dict[str, Any] = {"link": f"{ORIGIN}{PATHS[name]}#token={TOKEN}"}
    if name == "IDENTITY_ORG_INVITATION":
        data |= {"app_name": "Calechip", "org_name": "Acme"}
    return data | over


def _compose(
    registry: Registry, name: str, data: dict[str, Any], app: str = "admin"
) -> RenderedMail:
    return compose(registry, caller_app=app, type_name=name, data=data, origins=ORIGINS)


def _client(registry: Registry) -> AsyncClient:
    app = create_app(make_settings(mail_app_origins=ORIGINS), registry=registry)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _preview(
    registry: Registry, name: str, data: dict[str, Any], app: str = "admin"
) -> Response:
    async with _client(registry) as c:
        return await c.post(
            "/v1/preview", json={"type": name, "data": data}, headers={"X-Mail-App": app}
        )


def test_registry_has_identity_types(registry: Registry) -> None:
    for name in NAMES:
        t = registry.get(name)
        assert t is not None
        assert (t.app, t.priority, t.layout, t.link_fields) == (
            "admin",
            Priority.HIGH,
            "mmlabs",
            ("link",),
        )


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_upstream_parity(registry: Registry, case: dict[str, Any]) -> None:
    assert_upstream_parity(case["name"], _compose(registry, case["type"], case["data"]))


def test_subjects_are_constants(registry: Registry) -> None:
    env = Renderer([]).compile_subject("").environment
    for name, subject in SUBJECTS.items():
        t = registry.get(name)
        assert t is not None
        assert t.subject == subject
        assert meta.find_undeclared_variables(env.parse(t.subject)) == set()


def test_no_data_in_any_header(registry: Registry) -> None:
    data = _data(
        "IDENTITY_ORG_INVITATION", app_name="Sentinel App Qx7", org_name="Sentinel Org Zk9"
    )
    msg = build_email(_compose(registry, "IDENTITY_ORG_INVITATION", data), to="a@example.com")
    assert msg["To"] == "a@example.com"
    for part in msg.walk():
        for value in map(str, part.values()):
            for secret in (TOKEN, "admin.example.test", "Sentinel App", "Sentinel Org"):
                assert secret not in value


BAD_LINKS = {
    "no_fragment": f"{ORIGIN}{{p}}",
    "empty_token": f"{ORIGIN}{{p}}#token=",
    "short_token": f"{ORIGIN}{{p}}#token={TOKEN[:42]}",
    "long_token": f"{ORIGIN}{{p}}#token={TOKEN}x",
    "dot_in_token": f"{ORIGIN}{{p}}#token={TOKEN[:42]}.",
    "percent_in_token": f"{ORIGIN}{{p}}#token={TOKEN[:42]}%",
    "double_fragment": f"{ORIGIN}{{p}}#a#token={TOKEN}",
    "extra_param": f"{ORIGIN}{{p}}#token={TOKEN}&next=x",
    "query": f"{ORIGIN}{{p}}?next=/x#token={TOKEN}",
    "empty_query": f"{ORIGIN}{{p}}?#token={TOKEN}",
    "wrong_path": f"{ORIGIN}/other#token={TOKEN}",
    "trailing_slash": f"{ORIGIN}{{p}}/#token={TOKEN}",
    "bare_origin": f"{ORIGIN}#token={TOKEN}",
    "userinfo": f"https://u:p@admin.example.test{{p}}#token={TOKEN}",
    "encoded_hash": f"{ORIGIN}{{p}}%23token={TOKEN}",
    "encoded_equals": f"{ORIGIN}{{p}}#token%3D{TOKEN}",
    "double_slash": f"{ORIGIN}/{{p}}#token={TOKEN}",
    "encoded_path_char": f"{ORIGIN}/%76erify-email#token={TOKEN}",
    "upper_path": f"{ORIGIN}/VERIFY-EMAIL#token={TOKEN}",
    "path_param": f"{ORIGIN}{{p}};x#token={TOKEN}",
    "dot_dot_other": f"{ORIGIN}{{p}}/../x#token={TOKEN}",
    "backslash_userinfo": f"https://evil\\@admin.example.test{{p}}#token={TOKEN}",
}


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("label", list(BAD_LINKS))
async def test_bad_link_422(registry: Registry, name: str, label: str) -> None:
    link = BAD_LINKS[label].format(p=PATHS[name])
    r = await _preview(registry, name, _data(name, link=link))
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "invalid_data"
    assert err["details"] == [{"field": "data.link", "reason": "token_link_invalid"}]


async def test_wrong_path_for_type_422(registry: Registry) -> None:
    link = f"{ORIGIN}/verify-email#token={TOKEN}"
    r = await _preview(registry, "IDENTITY_PASSWORD_RESET", {"link": link})
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["reason"] == "token_link_invalid"


def test_dot_segment_normalised_by_httpurl(registry: Registry) -> None:
    link = f"{ORIGIN}/./verify-email#token={TOKEN}"
    r = _compose(registry, "IDENTITY_VERIFY_EMAIL", {"link": link})
    assert f"{ORIGIN}/verify-email#token={TOKEN}" in r.text


@pytest.mark.parametrize("scheme", ["javascript", "ftp", "mailto", "data"])
async def test_non_http_scheme_422(registry: Registry, scheme: str) -> None:
    r = await _preview(
        registry, "IDENTITY_VERIFY_EMAIL", {"link": f"{scheme}:x/verify-email#token={TOKEN}"}
    )
    assert r.status_code == 422
    assert r.json()["error"]["details"] == [{"field": "data.link", "reason": "url_scheme"}]


async def test_foreign_origin_422(registry: Registry) -> None:
    link = f"https://other.example.test/verify-email#token={TOKEN}"
    r = await _preview(registry, "IDENTITY_VERIFY_EMAIL", {"link": link})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "link_not_allowed"
    assert err["details"] == [{"field": "data.link", "reason": "origin_not_allowed"}]


@pytest.mark.parametrize("name", NAMES)
async def test_valid_link_200(registry: Registry, name: str) -> None:
    r = await _preview(registry, name, _data(name))
    assert r.status_code == 200
    assert r.headers["Cache-Control"] == "no-store"
    assert r.json()["subject"] == SUBJECTS[name]


async def test_token_never_leaks_on_422(
    registry: Registry, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    bodies = []
    for label, template in BAD_LINKS.items():
        link = template.format(p="/verify-email")
        r = await _preview(registry, "IDENTITY_VERIFY_EMAIL", {"link": link})
        assert r.status_code == 422, label
        bodies.append(r.text)
    r = await _preview(
        registry,
        "IDENTITY_VERIFY_EMAIL",
        {"link": f"https://other.example.test/verify-email#token={TOKEN}"},
    )
    bodies.append(r.text)
    for text in (*bodies, caplog.text):
        assert TOKEN not in text
        assert TOKEN[:30] not in text
        assert "admin.example.test" not in text


@pytest.mark.parametrize("name", NAMES)
async def test_other_app_gets_403(registry: Registry, name: str) -> None:
    r = await _preview(registry, name, _data(name), app="simap")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "type_not_allowed"


@pytest.mark.parametrize(
    ("over", "reason"),
    [
        ({"app_name": ""}, "string_too_short"),
        ({"app_name": "a" * 101}, "string_too_long"),
        ({"app_name": "Foo.js"}, "plain_text_link"),
        ({"org_name": ""}, "too_short"),
        ({"org_name": "a" * 101}, "too_long"),
        ({"extra": "x"}, "extra_forbidden"),
    ],
)
async def test_invitation_field_rules(
    registry: Registry, over: dict[str, Any], reason: str
) -> None:
    r = await _preview(
        registry, "IDENTITY_ORG_INVITATION", _data("IDENTITY_ORG_INVITATION", **over)
    )
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["reason"] == reason


async def test_invitation_missing_fields(registry: Registry) -> None:
    r = await _preview(registry, "IDENTITY_ORG_INVITATION", {"app_name": "Calechip"})
    assert r.json()["error"]["details"] == [{"field": "data.link", "reason": "missing"}]
    r = await _preview(
        registry, "IDENTITY_ORG_INVITATION", {"link": _data("IDENTITY_ORG_INVITATION")["link"]}
    )
    assert r.status_code == 422
    assert r.json()["error"]["details"] == [{"field": "data.app_name", "reason": "missing"}]


@pytest.mark.parametrize("omit", [True, False])
def test_invitation_without_org(registry: Registry, omit: bool) -> None:
    data = _data("IDENTITY_ORG_INVITATION")
    del data["org_name"]
    if not omit:
        data["org_name"] = None
    r = _compose(registry, "IDENTITY_ORG_INVITATION", data)
    assert "Acme" not in r.html + r.text
    assert "organization on Calechip" in r.text


async def test_types_admin_contract(registry: Registry) -> None:
    async with _client(registry) as c:
        r = await c.get("/v1/types", headers=ADMIN)
    assert r.status_code == 200
    types = r.json()["types"]
    assert [t["name"] for t in types] == sorted(NAMES)
    by_name = {t["name"]: t for t in types}
    for name, item in by_name.items():
        assert item["priority"] == "high"
        assert item["link_fields"] == ["link"]
        schema = item["data_schema"]
        assert schema["additionalProperties"] is False
        link = schema["properties"]["link"]
        assert link["format"] == "uri"
        assert PATHS[name] in link["description"]
        assert "token=" in link["description"]
    inv = by_name["IDENTITY_ORG_INVITATION"]["data_schema"]
    assert inv["required"] == ["link", "app_name"]
    assert inv["properties"]["app_name"]["x-plain-text"] is True
    assert inv["properties"]["app_name"]["maxLength"] == 100
    org = inv["properties"]["org_name"]
    assert "x-plain-text" in json.dumps(org)
    assert 100 in [x.get("maxLength") for x in org.get("anyOf", [org])]


def test_logo_asset_pinned() -> None:
    logo = ASSETS_DIR / "logo-text.png"
    assert hashlib.sha256(logo.read_bytes()).hexdigest() == LOGO_SHA
    source = (UPSTREAM_DIR / "SOURCE").read_text(encoding="utf-8")
    assert f"logo-text.png sha256: {LOGO_SHA}" in source


NORMALISED = {
    "dot_segment": f"{ORIGIN}/x/../{{q}}#token={TOKEN}",
    "backslash": f"https://admin.example.test\\{{q}}#token={TOKEN}",
    "default_port": f"https://admin.example.test:443/{{q}}#token={TOKEN}",
    "upper_host": f"https://ADMIN.Example.TEST/{{q}}#token={TOKEN}",
    "surrounding_space": f"  {ORIGIN}/{{q}}#token={TOKEN} ",
}


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("label", list(NORMALISED))
def test_normalised_then_accepted(registry: Registry, name: str, label: str) -> None:
    link = NORMALISED[label].format(q=PATHS[name].lstrip("/"))
    r = _compose(registry, name, _data(name, link=link))
    assert f"{ORIGIN}{PATHS[name]}#token={TOKEN}" in r.text


@pytest.mark.parametrize("host", ["ädmin.example.test", "admin.example.test."])
async def test_lookalike_hosts_rejected_by_origin_check(registry: Registry, host: str) -> None:
    link = f"https://{host}/verify-email#token={TOKEN}"
    r = await _preview(registry, "IDENTITY_VERIFY_EMAIL", {"link": link})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "link_not_allowed"


@pytest.mark.parametrize("name", NAMES)
def test_token_not_in_model_repr_or_str(name: str, registry: Registry) -> None:
    model = registry.get(name).data.model_validate(_data(name))
    assert TOKEN not in repr(model)
    assert TOKEN not in str(model)
