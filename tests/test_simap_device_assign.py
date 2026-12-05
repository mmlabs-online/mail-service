import copy
from typing import Any

import pytest

from app.core.errors import InvalidDataError, LinkNotAllowedError, TypeNotAllowedError
from app.mail.types import Priority, RenderedMail
from app.registry import build_registry
from app.registry.simap import TYPES
from app.render.compose import compose
from app.render.message import build_email
from tests.golden_helper import assert_golden

REG = build_registry(TYPES)
ORIGINS = {"simap": ["https://simap.mmlabs.online"]}
NAME = "SIMAP_DEVICE_ASSIGN"

FULL: dict[str, Any] = {
    "member_name": "Nguyễn Thị Ánh",
    "device": {"name": "MBP-14 #23", "code": "LAP-0023", "type": "Laptop"},
    "assigned_by": "Trần Văn Bình",
    "assigned_at": "2026-12-04T09:00:00+07:00",
    "link": "https://simap.mmlabs.online/portal/devices",
}
MINIMAL: dict[str, Any] = {
    "member_name": "An",
    "device": {"name": "MBP-14 #23"},
    "assigned_by": "Binh",
    "assigned_at": "2026-12-04T02:00:00Z",
}


def _c(
    data: dict[str, Any],
    *,
    app: str = "simap",
    origins: dict[str, list[str]] | None = None,
) -> RenderedMail:
    return compose(
        REG,
        caller_app=app,
        type_name=NAME,
        data=data,
        origins=ORIGINS if origins is None else origins,
    )


def _with(base: dict[str, Any], path: str, value: Any) -> dict[str, Any]:
    data = copy.deepcopy(base)
    target = data
    *parents, last = path.split(".")
    for key in parents:
        target = target[key]
    target[last] = value
    return data


def _without(base: dict[str, Any], path: str) -> dict[str, Any]:
    data = copy.deepcopy(base)
    target = data
    *parents, last = path.split(".")
    for key in parents:
        target = target[key]
    del target[last]
    return data


def _details(data: dict[str, Any]) -> list[dict[str, str]]:
    with pytest.raises(InvalidDataError) as exc:
        _c(data)
    return exc.value.details


def test_in_real_registry() -> None:
    mail_type = build_registry().get(NAME)
    assert mail_type is not None
    assert mail_type.app == "simap"
    assert mail_type.priority == Priority.NORMAL
    assert mail_type.link_fields == ("link",)


def test_golden_full() -> None:
    assert_golden("SIMAP_DEVICE_ASSIGN.full", _c(FULL))


def test_golden_minimal() -> None:
    assert_golden("SIMAP_DEVICE_ASSIGN.minimal", _c(MINIMAL))


def test_subject_full() -> None:
    assert _c(FULL).subject == "A device was assigned to you: MBP-14 #23"


@pytest.mark.parametrize(
    "data",
    [
        MINIMAL,
        {**MINIMAL, "link": None, "device": {"name": "X", "code": None, "type": None}},
    ],
)
def test_optional_rows_omitted(data: dict[str, Any]) -> None:
    out = _c(data)
    for part in (out.html, out.text):
        assert "Inventory number" not in part
        assert "Type:" not in part
        assert "View your devices" not in part
    assert "\n\n\n" not in out.text


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("2026-12-04T09:00:00+07:00", "2026-12-04 09:00 (UTC+07:00)"),
        ("2026-12-04T09:00:00-05:00", "2026-12-04 09:00 (UTC-05:00)"),
        ("2026-12-04T02:00:00Z", "2026-12-04 02:00 (UTC+00:00)"),
    ],
)
def test_assigned_at_keeps_offset(given: str, shown: str) -> None:
    out = _c(_with(MINIMAL, "assigned_at", given))
    assert shown in out.html
    assert shown in out.text


@pytest.mark.parametrize("value", ["2026-12-04T09:00:00", "2026-12-04"])
def test_assigned_at_naive_422(value: str) -> None:
    assert _details(_with(MINIMAL, "assigned_at", value)) == [
        {"field": "data.assigned_at", "reason": "timezone_aware"}
    ]


@pytest.mark.xfail(
    strict=True,
    reason="AwareDatetime accepts unix timestamps; debt https://github.com/mmlabs-online/spaceM/issues/91",
)
def test_assigned_at_numeric_timestamp_known_gap() -> None:
    with pytest.raises(InvalidDataError):
        _c(_with(MINIMAL, "assigned_at", 1796000000))


@pytest.mark.parametrize(
    ("path", "field"),
    [
        ("member_name", "data.member_name"),
        ("device", "data.device"),
        ("device.name", "data.device.name"),
        ("assigned_by", "data.assigned_by"),
        ("assigned_at", "data.assigned_at"),
    ],
)
def test_required_fields_422(path: str, field: str) -> None:
    assert _details(_without(MINIMAL, path)) == [{"field": field, "reason": "missing"}]


@pytest.mark.parametrize(
    ("path", "field"),
    [("device.serial", "data.device.serial"), ("note", "data.note")],
)
def test_extra_key_422(path: str, field: str) -> None:
    assert _details(_with(MINIMAL, path, "x")) == [{"field": field, "reason": "extra_forbidden"}]


@pytest.mark.parametrize(
    ("path", "limit"),
    [
        ("device.name", 120),
        ("device.code", 60),
        ("device.type", 60),
        ("member_name", 100),
        ("assigned_by", 100),
    ],
)
def test_max_lengths(path: str, limit: int) -> None:
    _c(_with(MINIMAL, path, "a" * limit))
    details = _details(_with(MINIMAL, path, "a" * (limit + 1)))
    assert [d["field"] for d in details] == [f"data.{path}"]
    assert details[0]["reason"] in {"string_too_long", "too_long"}  # optional fields: too_long


@pytest.mark.parametrize(
    "path",
    ["device.name", "member_name"],
)
@pytest.mark.parametrize(
    "value", ["Node.js box", "J.Smith", "foo\r\nBcc: x", "=?utf-8?q?evil=2Eexample?="]
)
def test_plain_text_rejections(path: str, value: str) -> None:
    details = _details(_with(MINIMAL, path, value))
    assert [d["field"] for d in details] == [f"data.{path}"]
    assert details[0]["reason"] == "plain_text_link"


@pytest.mark.parametrize("path", ["device.name", "member_name", "assigned_by"])
@pytest.mark.parametrize("value", ["", "   "])
def test_required_text_not_empty_422(path: str, value: str) -> None:
    details = _details(_with(MINIMAL, path, value))
    assert [d["field"] for d in details] == [f"data.{path}"]


def test_encoded_word_never_reaches_subject_header() -> None:
    assert _details(_with(MINIMAL, "device.name", "=?utf-8?b?AA==?=")) == [
        {"field": "data.device.name", "reason": "plain_text_link"}
    ]
    msg = build_email(_c(_with(MINIMAL, "device.name", "a = b?")), to="x@example.org")
    raw = bytes(msg).split(b"\r\n\r\n", 1)[0]
    assert b"Subject: A device was assigned to you: a = b?" in raw
    assert b"\x00" not in raw


def test_foreign_app_403() -> None:
    with pytest.raises(TypeNotAllowedError):
        _c(FULL, app="calechip")


def test_link_off_origin_422() -> None:
    with pytest.raises(LinkNotAllowedError) as exc:
        _c(_with(FULL, "link", "https://evil.example/x"))
    assert exc.value.details == [{"field": "data.link", "reason": "origin_not_allowed"}]


def test_link_absent_no_origins_ok() -> None:
    assert _c(MINIMAL, origins={}).html
    with pytest.raises(LinkNotAllowedError):
        _c(FULL, origins={})


def test_html_escapes_data() -> None:
    out = _c(_with(MINIMAL, "device.name", '<b>&"x'))
    assert "&lt;b&gt;&amp;&#34;x" in out.html
    assert '<b>&"x' not in out.html
    assert '<b>&"x' in out.text
    assert out.subject == 'A device was assigned to you: <b>&"x'


def test_schema_marks_plain_text() -> None:
    schema = REG.schema(NAME)
    assert schema["additionalProperties"] is False
    for key in ("member_name", "assigned_by"):
        assert schema["properties"][key]["x-plain-text"] is True
    device = schema["$defs"]["Device"]
    for key in ("name", "code", "type"):
        prop = device["properties"][key]
        prop = next((p for p in prop.get("anyOf", [prop]) if "x-plain-text" in p), prop)
        assert prop["x-plain-text"] is True
