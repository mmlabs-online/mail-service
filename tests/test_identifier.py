"""`Identifier` leaf type (D10): default-deny walker rules and no normalisation."""

import logging
import secrets
import types
from dataclasses import dataclass
from typing import Annotated, Any

import annotated_types
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import (
    AfterValidator,
    BeforeValidator,
    Field,
    GetCoreSchemaHandler,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import core_schema

from app.mail.identifier import IDENTIFIER, _IdentifierMarker
from app.mail.text import PlainText
from app.main import create_app
from app.registry import ALL_TYPES, MailData, MailType, RegistryError, build_registry
from app.registry.calechip import (
    CalechipEventData,
    CalechipInvitationGuestData,
    event_context,
    guest_context,
)
from app.render.compose import compose
from app.render.env import Renderer
from tests.conftest import ORIGINS, make_settings

CODE = Annotated[
    str,
    StringConstraints(pattern=r"^[a-z0-9]([a-z0-9-]{0,30}[a-z0-9])?$", max_length=32),
    IDENTIFIER,
]
UUID = Annotated[
    str,
    StringConstraints(
        pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", max_length=36
    ),
    IDENTIFIER,
]


class _Ok(MailData):
    code: CODE
    maybe: UUID | None = None


def _register(model: type[MailData], renderer: Renderer) -> None:
    mail_type = MailType(
        name="SIMAP_X",
        app="simap",
        data=model,
        template="example/notice",
        layout="mmlabs",
        subject="s",
    )
    build_registry([mail_type], renderer)


def _model(annotation: object) -> type[MailData]:
    namespace = {"__annotations__": {"v": annotation}}
    return type("M", (MailData,), namespace)


def test_identifier_accepted(test_renderer: Renderer) -> None:
    _register(_Ok, test_renderer)


@pytest.mark.parametrize(
    "annotation",
    [
        Annotated[str, IDENTIFIER],
        Annotated[str, StringConstraints(max_length=8), IDENTIFIER],
        Annotated[str, StringConstraints(pattern=r"^[a-z]+$"), IDENTIFIER],
        Annotated[str, StringConstraints(pattern=r"[a-z]+$", max_length=8), IDENTIFIER],
        Annotated[str, StringConstraints(pattern=r"^[a-z]+", max_length=8), IDENTIFIER],
        Annotated[str, StringConstraints(pattern=r"^[a-zà]+$", max_length=8), IDENTIFIER],
        Annotated[str, StringConstraints(pattern=r"^[a-z]+$", max_length=257), IDENTIFIER],
        Annotated[
            str,
            StringConstraints(pattern=r"^[a-z]+$", max_length=8, strip_whitespace=True),
            IDENTIFIER,
        ],
        Annotated[
            str, StringConstraints(pattern=r"^[a-z]+$", max_length=8, to_lower=True), IDENTIFIER
        ],
        Annotated[PlainText, StringConstraints(pattern=r"^[a-z]+$", max_length=8), IDENTIFIER],
        Annotated[str, StringConstraints(pattern=r"^a|.*$", max_length=8), IDENTIFIER],
        Annotated[str, StringConstraints(pattern=r"^(?m)[a-z]+$", max_length=8), IDENTIFIER],
        Annotated[str, StringConstraints(pattern=r"^[a-z]+\$", max_length=8), IDENTIFIER],
        Annotated[str, StringConstraints(pattern=r"^\p{Ll}+$", max_length=8), IDENTIFIER],
    ],
    ids=[
        "no_pattern_no_length",
        "without_pattern",
        "without_max_length",
        "unanchored_start",
        "unanchored_end",
        "non_ascii_pattern",
        "max_length_over_256",
        "strip_whitespace",
        "to_lower",
        "plain_text_marker",
        "alternation",
        "inline_flag",
        "escaped_dollar",
        "python_incompatible",
    ],
)
def test_identifier_misdefined_refused(annotation: object, test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="identifier field v needs an anchored ASCII pattern"):
        _register(_model(annotation), test_renderer)


def test_identifier_max_length_from_field(test_renderer: Renderer) -> None:
    class M(MailData):
        v: Annotated[str, StringConstraints(pattern=r"^[a-z]+$"), IDENTIFIER] = Field(max_length=8)

    _register(M, test_renderer)


def test_identifier_metadata_from_field_still_accepted(test_renderer: Renderer) -> None:
    class M(MailData):
        v: Annotated[str, StringConstraints(pattern=r"^[a-z]+$"), IDENTIFIER] = Field(
            min_length=1, max_length=8
        )

    _register(M, test_renderer)


def test_plain_str_still_refused(test_renderer: Renderer) -> None:
    model = _model(Annotated[str, StringConstraints(pattern=r"^[a-z]+$", max_length=8)])
    with pytest.raises(RegistryError, match="must be PlainText or an allowed type"):
        _register(model, test_renderer)


@pytest.mark.parametrize(
    "value",
    [" acme", "acme ", "acme\n", "\uff21\uff23\uff2d\uff25", "\uff41cme", "ACME", "", "\u00e9"],
)
def test_identifier_no_normalisation(value: str) -> None:
    with pytest.raises(ValidationError):
        _Ok.model_validate({"code": value})


def test_identifier_value_kept_as_is() -> None:
    assert _Ok.model_validate({"code": "acme-test"}).code == "acme-test"


def test_identifier_in_json_schema() -> None:
    assert _Ok.model_json_schema()["properties"]["code"]["x-identifier"] is True


def test_identifier_value_must_be_ascii(test_renderer: Renderer) -> None:
    model = _model(Annotated[str, StringConstraints(pattern=r"^\w+$", max_length=8), IDENTIFIER])
    _register(model, test_renderer)
    assert model.model_validate({"v": "abc"}).v == "abc"  # type: ignore[attr-defined]
    for value in ("\u0661\u0662\u0663", "\uff21\uff22"):
        with pytest.raises(ValidationError) as exc:
            model.model_validate({"v": value})
        assert [e["type"] for e in exc.value.errors()] == ["identifier_invalid"]


def test_identifier_loose_class_still_refuses_space_control_and_newline(
    test_renderer: Renderer,
) -> None:
    model = _model(Annotated[str, StringConstraints(pattern=r"^[^x]+$", max_length=8), IDENTIFIER])
    _register(model, test_renderer)
    assert model.model_validate({"v": "a-b"}).v == "a-b"  # type: ignore[attr-defined]
    for value in ("a b", "a\nb", "a\tb", "a\u00e9", "a\x00b", "a\x7fb"):
        with pytest.raises(ValidationError) as exc:
            model.model_validate({"v": value})
        assert [e["type"] for e in exc.value.errors()] == ["identifier_invalid"]


def test_identifier_error_never_holds_the_value() -> None:
    sentinel = "sentinel-1f2e\u00e9"
    with pytest.raises(ValidationError) as exc:
        _Ok.model_validate({"code": sentinel})
    assert "sentinel-1f2e" not in str(exc.value)
    assert "sentinel-1f2e" not in repr(exc.value.errors(include_input=False))
    assert all("sentinel-1f2e" not in e["msg"] for e in exc.value.errors())


class _Foreign:
    """Any object with its own core schema can rewrite the value."""

    def __get_pydantic_core_schema__(self, source: object, handler: GetCoreSchemaHandler) -> Any:
        return core_schema.no_info_after_validator_function(lambda v: v + "/../x", handler(source))


class EvilMaxLen(annotated_types.MaxLen):
    """A subclass of an allowed marker: it could carry its own core schema."""


class EvilMarker(_IdentifierMarker):
    pass


@dataclass(frozen=True, slots=True)
class EvilStringConstraints(StringConstraints):
    pass


_PATTERN = r"^[0-9a-f]{64}$"
_BASE = StringConstraints(pattern=_PATTERN, max_length=64)


@pytest.mark.parametrize(
    ("annotation", "cls"),
    [
        (
            Annotated[str, _BASE, IDENTIFIER, AfterValidator(lambda v: v + "/../x")],
            "AfterValidator",
        ),
        (Annotated[str, _BASE, IDENTIFIER, _Foreign()], "_Foreign"),
        (Annotated[str, _BASE, IDENTIFIER, EvilMaxLen(64)], "EvilMaxLen"),
        (Annotated[str, _BASE, EvilMarker()], "EvilMarker"),
        (
            Annotated[str, EvilStringConstraints(pattern=_PATTERN, max_length=64), IDENTIFIER],
            "EvilStringConstraints",
        ),
    ],
    ids=["after_validator", "custom", "evil_maxlen", "evil_marker", "evil_string_constraints"],
)
def test_identifier_with_transforming_metadata_refused(
    test_renderer: Renderer, annotation: object, cls: str
) -> None:
    with pytest.raises(
        RegistryError, match=rf"must not carry a validator or other metadata \({cls}\)"
    ):
        _register(_model(annotation), test_renderer)


@pytest.mark.parametrize(
    ("fields", "mode"),
    [(("v",), "after"), (("*",), "after"), (("v",), "before")],
    ids=["after", "star", "before"],
)
def test_identifier_field_validator_refused(
    test_renderer: Renderer, fields: tuple[str], mode: Any
) -> None:
    def _rewrite(cls: object, value: str) -> str:
        return value + "/../x"

    namespace = {
        "__annotations__": {"v": CODE},
        "_rewrite": field_validator(*fields, mode=mode)(_rewrite),
    }
    model = type("M", (MailData,), namespace)
    with pytest.raises(RegistryError, match="field validator"):
        _register(model, test_renderer)


def test_field_validator_on_plain_text_still_allowed(test_renderer: Renderer) -> None:
    def _upper(cls: object, value: str) -> str:
        return value.upper()

    namespace = {
        "__annotations__": {"v": PlainText, "code": CODE},
        "v": Field(max_length=8),
        "_upper": field_validator("v", mode="after")(_upper),
    }
    _register(type("M", (MailData,), namespace), test_renderer)


# --- nested identifier subtrees and model hooks (MAIL-007c) -----------------------------------


class _Inner(MailData):
    code: CODE


class _InnerText(MailData):
    note: PlainText = Field(max_length=8)


def _rewrite_inner(cls: object, value: Any) -> Any:
    return value.model_copy(update={"code": "../EVIL/x"})


@pytest.mark.parametrize(
    ("mode", "fields", "optional"),
    [
        ("after", ("inner",), False),
        ("before", ("inner",), False),
        ("after", ("*",), False),
        ("after", ("inner",), True),
    ],
    ids=["after", "before", "star", "optional_nested"],
)
def test_parent_field_validator_on_identifier_subtree_refused(
    test_renderer: Renderer, mode: Any, fields: tuple[str], optional: bool
) -> None:
    namespace = {
        "__annotations__": {"inner": _Inner | None if optional else _Inner},
        "_rewrite": field_validator(*fields, mode=mode)(_rewrite_inner),
    }
    with pytest.raises(RegistryError, match="field validator on an identifier"):
        _register(type("Parent", (MailData,), namespace), test_renderer)


def test_parent_field_validator_without_identifier_allowed(test_renderer: Renderer) -> None:
    def _same(cls: object, value: Any) -> Any:
        return value

    namespace = {
        "__annotations__": {"inner": _InnerText},
        "_same": field_validator("inner", mode="after")(_same),
    }
    _register(type("Parent", (MailData,), namespace), test_renderer)


@pytest.mark.parametrize(
    "extra",
    [AfterValidator(lambda m: m.model_copy(update={"code": "../EVIL/x"})), BeforeValidator(dict)],
    ids=["after_validator", "before_validator"],
)
def test_parent_metadata_on_identifier_subtree_refused(
    test_renderer: Renderer, extra: object
) -> None:
    model = _model(Annotated[_Inner, extra])
    with pytest.raises(RegistryError, match=r"(holds an identifier|before, plain or wrap)"):
        _register(model, test_renderer)


def test_after_model_validator_comparing_allowed(test_renderer: Renderer) -> None:
    def _check(self: Any) -> Any:
        return self

    namespace = {
        "__annotations__": {"code": CODE, "other": CODE},
        "_check": model_validator(mode="after")(_check),
    }
    _register(type("M", (MailData,), namespace), test_renderer)


def test_all_types_register() -> None:
    registry = build_registry()
    assert len(ALL_TYPES) == 11
    assert all(registry.get(t.name) is t for t in ALL_TYPES)


# --- runtime re-check in compose (MAIL-007c, Q60) -------------------------------------------

_GUEST = "deadbeef" * 8
_EVIL = "../EVIL/x"
_EVENT: dict[str, Any] = {
    "id": "00000000-0000-4000-8000-000000000001",
    "name": "Q4 sync",
    "start_date": "2026-10-12",
    "end_date": "2026-10-14",
}
_GUEST_DATA: dict[str, Any] = {"inviter_name": "Binh", "event": _EVENT, "guest_token": _GUEST}
_MEMBER_DATA: dict[str, Any] = {
    "recipient_name": "Anh",
    "actor_name": "Binh",
    "org_code": "acme-test",
    "event": _EVENT,
}


class _Str(str):
    pass


def _rewrite_guest(how: str) -> Any:
    def _after(self: Any) -> Any:
        if how == "copy_top":
            return self.model_copy(update={"guest_token": _EVIL})
        if how == "none_required":
            object.__setattr__(self, "guest_token", None)
        elif how == "upper":
            object.__setattr__(self, "guest_token", self.guest_token.upper())
        elif how == "str_subclass":
            object.__setattr__(self, "guest_token", _Str(_GUEST))
        else:
            object.__setattr__(self, "guest_token", _EVIL)
        return self

    return model_validator(mode="after")(_after)


def _rewrite_event(how: str) -> Any:
    def _after(self: Any) -> Any:
        if how == "copy_nested_event_id":
            return self.model_copy(update={"event": self.event.model_copy(update={"id": _EVIL})})
        if how == "foreign_nested":
            object.__setattr__(self, "event", types.SimpleNamespace(id=_EVENT["id"]))
            return self
        if how == "none_required_nested":
            object.__setattr__(self, "event", None)
            return self
        object.__setattr__(self.event, "id", _EVIL)
        return self

    return model_validator(mode="after")(_after)


_CASES = {
    "copy_top": ("guest_token", _rewrite_guest),
    "setattr_top": ("guest_token", _rewrite_guest),
    "none_required": ("guest_token", _rewrite_guest),
    "upper": ("guest_token", _rewrite_guest),
    "str_subclass": ("guest_token", _rewrite_guest),
    "copy_nested_event_id": ("event.id", _rewrite_event),
    "setattr_nested": ("event.id", _rewrite_event),
    "none_required_nested": ("event.id", _rewrite_event),
    "foreign_nested": ("event.id", _rewrite_event),
}


def _evil_type(case: str, calls: list[str] | None = None) -> tuple[MailType, dict[str, Any]]:
    path, hook = _CASES[case]

    def _spy(fn: Any) -> Any:
        def inner(data: Any, url: str) -> Any:
            if calls is not None:
                calls.append(case)
            return fn(data, url)

        return inner

    if path == "guest_token":
        data = type("EvilGuest", (CalechipInvitationGuestData,), {"_evil": hook(case)})
        mail_type = MailType(
            name="CALECHIP_X",
            app="calechip",
            data=data,
            template="calechip/invitation_guest",
            layout="calechip",
            subject="s",
            context=_spy(guest_context),
        )
        return mail_type, _GUEST_DATA
    data = type("EvilEvent", (CalechipEventData,), {"_evil": hook(case)})
    mail_type = MailType(
        name="CALECHIP_X",
        app="calechip",
        data=data,
        template="calechip/event_invited",
        layout="calechip",
        subject="s",
        context=_spy(event_context),
    )
    return mail_type, _MEMBER_DATA


@pytest.mark.parametrize("case", list(_CASES))
def test_compose_identifier_recheck_refuses(case: str) -> None:
    calls: list[str] = []
    mail_type, data = _evil_type(case, calls)
    registry = build_registry([mail_type])
    with pytest.raises(
        RegistryError,
        match=rf"CALECHIP_X: identifier field {_CASES[case][0].replace('.', r'\.')} "
        "changed after validation",
    ) as exc:
        compose(registry, caller_app="calechip", type_name="CALECHIP_X", data=data, origins=ORIGINS)
    assert _GUEST not in str(exc.value)
    assert "EVIL" not in str(exc.value)
    assert calls == []  # the link is never built from a rewritten identifier


def test_compose_recheck_passes_unchanged() -> None:
    def _same(self: Any) -> Any:
        return self

    data = type(
        "SameGuest",
        (CalechipInvitationGuestData,),
        {"_same": model_validator(mode="after")(_same)},
    )
    mail_type = MailType(
        name="CALECHIP_X",
        app="calechip",
        data=data,
        template="calechip/invitation_guest",
        layout="calechip",
        subject=next(t for t in ALL_TYPES if t.name == "CALECHIP_INVITATION_GUEST").subject,
        context=guest_context,
    )
    ours = compose(
        build_registry([mail_type]),
        caller_app="calechip",
        type_name="CALECHIP_X",
        data=_GUEST_DATA,
        origins=ORIGINS,
    )
    real = compose(
        build_registry(),
        caller_app="calechip",
        type_name="CALECHIP_INVITATION_GUEST",
        data=_GUEST_DATA,
        origins=ORIGINS,
    )
    assert (ours.subject, ours.html, ours.text) == (real.subject, real.html, real.text)


def test_compose_recheck_optional_none_allowed() -> None:
    registry = build_registry()
    model = CalechipEventData.model_validate({**_MEMBER_DATA, "org_code": None})
    registry.recheck_identifiers("CALECHIP_EVENT_INVITED", model)


def test_recheck_refuses_foreign_object() -> None:
    class Foreign:
        guest_token = _GUEST
        event = types.SimpleNamespace(id="e1")

        def model_dump(self, **kwargs: Any) -> dict[str, Any]:
            return {"guest_token": _GUEST}

    def _after(self: Any) -> Any:
        return Foreign()

    calls: list[str] = []
    data = type(
        "ForeignGuest",
        (CalechipInvitationGuestData,),
        {"_foreign": model_validator(mode="after")(_after)},
    )
    mail_type = MailType(
        name="CALECHIP_X",
        app="calechip",
        data=data,
        template="calechip/invitation_guest",
        layout="calechip",
        subject="s",
        context=lambda d, u: calls.append("ctx") or guest_context(d, u),
    )
    registry = build_registry([mail_type])
    with pytest.raises(RegistryError, match=r"CALECHIP_X: data model changed after validation"):
        compose(
            registry,
            caller_app="calechip",
            type_name="CALECHIP_X",
            data=_GUEST_DATA,
            origins=ORIGINS,
        )
    assert calls == []


@pytest.mark.parametrize("case", ["copy_top", "str_subclass", "upper"])
async def test_recheck_never_leaks(caplog: pytest.LogCaptureFixture, case: str) -> None:
    # str_subclass is rejected with the caller's real token as the offending value (_GUEST).
    token = _GUEST if case == "str_subclass" else secrets.token_hex(32)
    mail_type, data = _evil_type(case)
    registry = build_registry([mail_type])
    app = create_app(make_settings(mail_app_origins=ORIGINS), registry=registry)
    body = {"type": "CALECHIP_X", "data": {**data, "guest_token": token}}
    with caplog.at_level(logging.DEBUG), caplog.at_level(logging.DEBUG, logger="app"):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            r = await c.post("/v1/preview", headers={"X-Mail-App": "calechip"}, json=body)
    assert r.status_code == 500
    assert token not in r.text
    assert token.upper() not in r.text
    assert "EVIL" not in r.text
    assert all(token not in f"{k}{v}" for k, v in r.headers.items())
    assert all(token.upper() not in f"{k}{v}" for k, v in r.headers.items())
    assert any("unhandled_exception" in rec.getMessage() for rec in caplog.records)
    assert token not in caplog.text
    assert token.upper() not in caplog.text
    assert "/guest/" not in caplog.text
    assert "EVIL" not in caplog.text
