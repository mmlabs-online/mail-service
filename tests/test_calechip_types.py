# ruff: noqa: RUF001  (en dash and look-alike characters are the point here)
"""calechip event mail types (MAIL-007a): registration, schema, 422s, D5 fixtures, R1, goldens."""

import copy
import logging
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.errors import InvalidDataError, ServiceUnavailableError
from app.mail.types import Priority
from app.main import create_app
from app.registry import ALL_TYPES, Registry, build_registry
from app.render.compose import compose
from tests.conftest import ORIGINS, make_settings
from tests.golden_helper import assert_golden

NAMES = [
    "CALECHIP_EVENT_CREATED",
    "CALECHIP_EVENT_INVITED",
    "CALECHIP_ATTENDANCE_APPROVED",
    "CALECHIP_ATTENDANCE_REJECTED",
    "CALECHIP_ATTENDANCE_REMOVED",
]
INVITATION_NAMES = ["CALECHIP_INVITATION_GUEST", "CALECHIP_INVITATION_MEMBER"]
EVENT_ID = "00000000-0000-4000-8000-000000000001"
GOOD: dict[str, Any] = {
    "recipient_name": "Nguyễn Thị Ánh",
    "actor_name": "Trần Văn Bình",
    "org_code": "acme-test",
    "event": {
        "id": EVENT_ID,
        "name": "Họp nhóm quý 4",
        "start_date": "2026-10-12",
        "end_date": "2026-10-14",
        "location": "Phòng 3.1, Quận 1",
    },
}


@pytest.fixture(scope="module")
def registry() -> Registry:
    return build_registry()


def _data(**changes: Any) -> dict[str, Any]:
    data = copy.deepcopy(GOOD)
    for key, value in changes.items():
        if key.startswith("event__"):
            data["event"][key.removeprefix("event__")] = value
        else:
            data[key] = value
    return data


def _drop(data: dict[str, Any], path: str) -> dict[str, Any]:
    target = data
    *parents, last = path.split(".")
    for part in parents:
        target = target[part]
    del target[last]
    return data


def _compose(registry: Registry, data: dict[str, Any], type_name: str = NAMES[0], **kw: Any) -> Any:
    kw.setdefault("origins", ORIGINS)
    return compose(registry, caller_app="calechip", type_name=type_name, data=data, **kw)


def _reasons(registry: Registry, data: dict[str, Any]) -> list[tuple[str, str]]:
    with pytest.raises(InvalidDataError) as exc:
        _compose(registry, data)
    return [(d["field"], d["reason"]) for d in exc.value.details]


def test_registered_in_all_types(registry: Registry) -> None:
    assert [t.name for t in ALL_TYPES if t.app == "calechip"] == NAMES + INVITATION_NAMES
    for name in NAMES:
        mail_type = registry.get(name)
        assert mail_type is not None
        assert (mail_type.app, mail_type.layout, mail_type.priority) == (
            "calechip",
            "calechip",
            Priority.NORMAL,
        )
        assert mail_type.link_fields == ()
    assert [t.name for t in registry.for_app("calechip")] == sorted(NAMES + INVITATION_NAMES)


@pytest.mark.parametrize("name", NAMES)
def test_golden(registry: Registry, name: str) -> None:
    assert_golden(name, _compose(registry, _data(), name))


@pytest.mark.parametrize(
    "path",
    [
        "recipient_name",
        "actor_name",
        "event",
        "event.id",
        "event.name",
        "event.start_date",
        "event.end_date",
    ],
)
def test_missing_required_422(registry: Registry, path: str) -> None:
    assert _reasons(registry, _drop(_data(), path))[0][1] == "missing"


@pytest.mark.parametrize("field", ["recipient_name", "actor_name", "event__name"])
@pytest.mark.parametrize("value", ["", "   ", " 　"])
def test_blank_names_422(registry: Registry, field: str, value: str) -> None:
    reasons = _reasons(registry, _data(**{field: value}))
    assert reasons and reasons[0][1] in {"string_too_short", "blank_text"}


@pytest.mark.parametrize("value", ["2026-02-30", "2026/12/01", "", "12-10-2026", None, "abc"])
def test_bad_dates_422(registry: Registry, value: object) -> None:
    assert _reasons(registry, _data(event__start_date=value, event__end_date=value))


def test_end_before_start_422(registry: Registry) -> None:
    reasons = _reasons(
        registry, _data(event__start_date="2026-10-14", event__end_date="2026-10-12")
    )
    assert reasons == [("data.event", "end_before_start")]


@pytest.mark.parametrize(
    "value", ["", "Acme", "-acme", "acme-", "a/b", "../x", "acme.test", "a" * 33, 123, " acme"]
)
def test_bad_org_code_422(registry: Registry, value: object) -> None:
    assert _reasons(registry, _data(org_code=value))[0][0] == "data.org_code"


@pytest.mark.parametrize(
    "value",
    [
        "",
        "42",
        "0000000A-0000-4000-8000-00000000000A",
        EVENT_ID + "\n",
        "../x",
        EVENT_ID[:-1],
        "０" * 36,
        None,
    ],
)
def test_bad_event_id_422(registry: Registry, value: object) -> None:
    assert _reasons(registry, _data(event__id=value))[0][0] == "data.event.id"


@pytest.mark.parametrize("value", [123, {}, ["x"]])
def test_location_non_string_422(registry: Registry, value: object) -> None:
    assert _reasons(registry, _data(event__location=value))[0][0] == "data.event.location"


@pytest.mark.parametrize("key", ["app_url", "base_url", "kind", "notification_id", "to"])
def test_extra_keys_422(registry: Registry, key: str) -> None:
    assert _reasons(registry, _data(**{key: "x"})) == [(f"data.{key}", "extra_forbidden")]


def test_extra_event_key_422(registry: Registry) -> None:
    assert _reasons(registry, _data(event__description="x")) == [
        ("data.event.description", "extra_forbidden")
    ]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("event__location", "TP.HCM"),
        ("event__location", "Q.1, TP.HCM"),
        ("event__location", "P.Bến Nghé"),
        ("event__location", "meet.google.com/abc-defg"),
        ("event__location", "https://zoom.us/j/1"),
        ("event__name", "Node.js meetup"),
        ("event__name", "=?utf-8?b?QQ==?="),
        ("actor_name", "a@b.vn"),
        ("actor_name", "=?utf-8?q?x?="),
        ("recipient_name", "line\nbreak"),
    ],
)
def test_plain_text_rejections_422(registry: Registry, field: str, value: str) -> None:
    """D5 fail-closed: known compatibility gaps (spaceM#91) stay visible as tests."""
    reasons = _reasons(registry, _data(**{field: value}))
    assert reasons[0][1] == "plain_text_link"


@pytest.mark.parametrize(
    "value",
    [
        "Dr. Smith",
        "Q&A",
        "Phòng 3.1",
        "Quận 1, Hồ Chí Minh",
        "Tầng 5, 123 Lê Lợi, Q.1",
        "St. Louis",
    ],
)
def test_plain_text_accepted(registry: Registry, value: str) -> None:
    assert value.replace("&", "&amp;") in _compose(registry, _data(event__location=value)).html


@pytest.mark.parametrize(
    ("field", "cap"),
    [("recipient_name", 200), ("actor_name", 200), ("event__name", 500), ("event__location", 500)],
)
def test_length_caps_422(registry: Registry, field: str, cap: int) -> None:
    assert _compose(registry, _data(**{field: "x" * cap})).subject
    reasons = _reasons(registry, _data(**{field: "x" * (cap + 1)}))
    path = "data." + field.replace("event__", "event.")
    assert reasons[0][0] == path
    assert reasons[0][1] in {"string_too_long", "too_long"}


@pytest.mark.parametrize("value", [None, "", "   "])
def test_location_blank_or_absent_no_row(registry: Registry, value: object) -> None:
    for data in (_data(event__location=value), _drop(_data(), "event.location")):
        rendered = _compose(registry, data)
        assert "Where" not in rendered.html
        assert rendered.text.count("\n") == _compose(registry, _data()).text.count("\n") - 1


def test_422_details_have_no_values(registry: Registry, caplog: pytest.LogCaptureFixture) -> None:
    sentinel = "SENTINEL-do-not-leak-7c1e"
    data = {
        "recipient_name": sentinel + "@x.test",
        "actor_name": sentinel + "\n",
        "org_code": sentinel,
        "event": {
            "id": sentinel,
            "name": sentinel + "://x",
            "start_date": sentinel,
            "end_date": sentinel,
            "location": sentinel + ".com",
        },
    }
    with caplog.at_level(logging.DEBUG), pytest.raises(InvalidDataError) as exc:
        _compose(registry, data)
    assert sentinel not in str(exc.value.details)
    assert sentinel not in caplog.text
    assert sentinel not in str(exc.value)


def test_no_origin_is_503(registry: Registry) -> None:
    with pytest.raises(ServiceUnavailableError):
        _compose(registry, _data(), origins={})
    with pytest.raises(InvalidDataError):
        _compose(registry, _data(org_code="X"), origins={})


def test_app_url_never_from_data(registry: Registry) -> None:
    assert _reasons(registry, _data(app_url="https://evil.test")) == [
        ("data.app_url", "extra_forbidden")
    ]
    html = _compose(registry, _data(), origins={"calechip": ["https://first.example.test"]}).html
    assert "https://first.example.test/acme-test/events/" in html
    assert "calechip.example.test" not in html


def test_links_without_org(registry: Registry) -> None:
    html = _compose(registry, _drop(_data(), "org_code")).html
    assert f'href="https://calechip.example.test/events/{EVENT_ID}"' in html
    assert 'href="https://calechip.example.test/profile"' in html


def test_subject_not_html_escaped_html_title_escaped(registry: Registry) -> None:
    name = '<b>x</b> & "q"'
    rendered = _compose(registry, _data(event__name=name))
    assert rendered.subject == f"Trần Văn Bình announced {name}"
    assert "<title>Trần Văn Bình announced &lt;b&gt;x&lt;/b&gt; &amp; &#34;q&#34;</title>" in (
        rendered.html
    )
    assert "<b>x</b>" not in rendered.html


def test_subject_has_no_line_break(registry: Registry) -> None:
    assert "\n" not in _compose(registry, _data(event__name="a   b")).subject


def _api(registry: Registry, origins: dict[str, list[str]]) -> AsyncClient:
    app = create_app(make_settings(mail_app_origins=origins), registry=registry)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_types_and_preview_api(registry: Registry) -> None:
    headers = {"X-Mail-App": "calechip"}
    body = {"type": NAMES[0], "data": GOOD}
    async with _api(registry, ORIGINS) as c:
        types = await c.get("/v1/types", headers=headers)
        preview = await c.post("/v1/preview", headers=headers, json=body)
    assert [t["name"] for t in types.json()["types"]] == sorted(NAMES + INVITATION_NAMES)
    assert preview.status_code == 200
    assert preview.json()["subject"] == "Trần Văn Bình announced Họp nhóm quý 4"


async def test_preview_503_without_origin(registry: Registry) -> None:
    async with _api(registry, {}) as c:
        r = await c.post(
            "/v1/preview", headers={"X-Mail-App": "calechip"}, json={"type": NAMES[0], "data": GOOD}
        )
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "service_unavailable"
