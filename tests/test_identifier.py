"""`Identifier` leaf type (D10): default-deny walker rules and no normalisation."""

from dataclasses import dataclass
from typing import Annotated, Any

import annotated_types
import pytest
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
from app.registry import ALL_TYPES, MailData, MailType, RegistryError, build_registry
from app.render.env import Renderer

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
