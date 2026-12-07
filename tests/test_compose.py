import pytest
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.core.errors import (
    InvalidDataError,
    LinkNotAllowedError,
    TypeNotAllowedError,
    UnknownTypeError,
)
from app.main import create_app
from app.registry import Registry
from app.render.compose import compose
from tests.conftest import ORIGINS, make_settings

SENTINEL = "SENTINEL-do-not-leak-7c1e"
GOOD = {
    "recipient_name": "A",
    "note": "n",
    "starts_at": "2026-12-04T09:00:00+07:00",
    "link": "https://simap.example.test/x",
}


def _c(
    reg: Registry,
    data: dict[str, object],
    type_name: str = "SIMAP_EXAMPLE_NOTICE",
    app: str = "simap",
):  # type: ignore[no-untyped-def]
    return compose(reg, caller_app=app, type_name=type_name, data=data, origins=ORIGINS)


def test_unknown_type_422(example_registry: Registry) -> None:
    with pytest.raises(UnknownTypeError) as exc:
        _c(example_registry, GOOD, "SIMAP_NOPE")
    assert exc.value.status_code == 422


def test_foreign_type_403(example_registry: Registry) -> None:
    with pytest.raises(TypeNotAllowedError) as exc:
        _c(example_registry, GOOD, "CALECHIP_EXAMPLE_NOTICE")
    assert exc.value.status_code == 403


BAD = {
    "recipient_name": SENTINEL * 20,  # too long
    "note": {"a": SENTINEL},  # wrong type
    "starts_at": "2026-12-04T09:00:00",  # naive
    "link": "https://simap.example.test/x",
    "extra_key": SENTINEL,  # extra key, value must not leak
}


def test_invalid_data_details_paths_only(example_registry: Registry) -> None:
    with pytest.raises(InvalidDataError) as exc:
        _c(example_registry, BAD)
    err = exc.value
    assert SENTINEL not in repr(err.details) + err.message
    assert all(set(d) == {"field", "reason"} for d in err.details)
    fields = {d["field"] for d in err.details}
    assert {"data.recipient_name", "data.note", "data.starts_at"} <= fields
    assert err.__cause__ is None
    assert err.__suppress_context__


async def test_invalid_data_via_http_envelope(example_registry: Registry) -> None:
    app = create_app(make_settings(), registry=example_registry)
    router = APIRouter()

    @router.get("/t")
    async def t() -> None:
        _c(example_registry, BAD)

    app.include_router(router)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        resp = await c.get("/t")
    assert resp.status_code == 422
    body = resp.json()["error"]
    assert body["code"] == "invalid_data"
    assert SENTINEL not in resp.text


def test_link_not_allowed_details_no_url(example_registry: Registry) -> None:
    bad = {**GOOD, "link": f"https://{SENTINEL.lower()}.evil.example/x"}
    with pytest.raises(LinkNotAllowedError) as exc:
        _c(example_registry, bad)
    err = exc.value
    assert err.code == "link_not_allowed"
    assert err.details == [{"field": "data.link", "reason": "origin_not_allowed"}]
    assert SENTINEL.lower() not in repr(err.details) + err.message


def test_rendered_mail_repr_hides_content(example_registry: Registry) -> None:
    r = _c(example_registry, {**GOOD, "note": SENTINEL})
    assert SENTINEL in r.html
    assert SENTINEL not in repr(r)


def test_extra_keys_one_detail_per_container(example_registry: Registry) -> None:
    with pytest.raises(InvalidDataError) as exc:
        _c(example_registry, {**GOOD, "x1": 1, "x2": 2})
    assert exc.value.details == [{"field": "data", "reason": "extra_forbidden"}]
    bad = {**GOOD, "x1": 1, "recipient_name": 5, "x2": 2}
    with pytest.raises(InvalidDataError) as exc2:
        _c(example_registry, bad)
    assert exc2.value.details == [
        {"field": "data.recipient_name", "reason": "string_type"},
        {"field": "data", "reason": "extra_forbidden"},
    ]


def test_dedupe_keeps_distinct_reasons_for_one_field(
    example_registry: Registry, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Dedupe is on the full (field, reason) entry, never on the field alone."""
    model = example_registry.get("SIMAP_EXAMPLE_NOTICE").data  # type: ignore[union-attr]

    def fail(*_: object, **__: object) -> None:
        raise ValidationError.from_exception_data(
            "T",
            [
                {"type": "extra_forbidden", "loc": ("x1",), "input": 1},
                {"type": "string_type", "loc": (), "input": 1},
                {"type": "extra_forbidden", "loc": ("x2",), "input": 2},
            ],
        )

    monkeypatch.setattr(model, "model_validate", fail)
    with pytest.raises(InvalidDataError) as exc:
        _c(example_registry, GOOD)
    assert exc.value.details == [
        {"field": "data", "reason": "extra_forbidden"},
        {"field": "data", "reason": "string_type"},
    ]
