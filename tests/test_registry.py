from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal

import pytest
from pydantic import (
    AnyHttpUrl,
    AnyUrl,
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    HttpUrl,
    PlainValidator,
    PrivateAttr,
    SecretStr,
    WrapValidator,
    computed_field,
    constr,
    create_model,
    field_serializer,
    field_validator,
    model_serializer,
    model_validator,
)

from app.mail.text import PlainText
from app.main import create_app
from app.registry import MailData, MailType, Registry, RegistryError, build_registry
from app.render.env import Renderer
from tests.conftest import make_settings
from tests.fixtures.example_type import SIMAP_EXAMPLE_NOTICE, ExampleData


def _t(**kw: object) -> MailType:
    base = {
        "name": "SIMAP_X",
        "app": "simap",
        "data": ExampleData,
        "template": "example/notice",
        "layout": "mmlabs",
        "subject": "s",
        "link_fields": ("link",),
    }
    return MailType(**{**base, **kw})  # type: ignore[arg-type]


def test_duplicate_name_rejected(test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="duplicate"):
        build_registry([SIMAP_EXAMPLE_NOTICE, SIMAP_EXAMPLE_NOTICE], test_renderer)


def test_unknown_prefix_rejected(test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="prefix"):
        build_registry([_t(name="FOO_BAR")], test_renderer)


@pytest.mark.parametrize("name", ["simap_x", "SIMAP", "SIMAP__X", "SIMAP_x"])
def test_bad_name_format_rejected(test_renderer: Renderer, name: str) -> None:
    with pytest.raises(RegistryError, match="UPPER_SNAKE"):
        build_registry([_t(name=name)], test_renderer)


def test_app_must_match_prefix(test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="app does not match"):
        build_registry([_t(app="calechip")], test_renderer)


class _Nested(MailData):
    link: HttpUrl | None = None


class _WithNested(MailData):
    event: _Nested
    name: PlainText = Field(max_length=100)


class _InList(MailData):
    links: list[HttpUrl]


def test_link_field_must_exist_and_be_url(test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="not a URL field"):
        build_registry([_t(link_fields=("link", "note"))], test_renderer)
    with pytest.raises(RegistryError, match="not a URL field"):
        build_registry([_t(link_fields=("link", "nope"))], test_renderer)


def test_url_field_must_be_listed(test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="not listed"):
        build_registry([_t(link_fields=())], test_renderer)


def test_nested_link_field_accepted(test_renderer: Renderer) -> None:
    build_registry([_t(data=_WithNested, link_fields=("event.link",))], test_renderer)


def test_url_inside_list_rejected(test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="allowed type"):
        build_registry([_t(data=_InList, link_fields=())], test_renderer)


def test_missing_template_rejected(test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="not found"):
        build_registry([_t(template="example/missing")], test_renderer)


def test_bad_subject_syntax_rejected(test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="syntax"):
        build_registry([_t(subject="{% if %}")], test_renderer)


def test_data_must_subclass_maildata(test_renderer: Renderer) -> None:
    class Plain(BaseModel):
        x: str = Field(default="")

    with pytest.raises(RegistryError, match="MailData"):
        build_registry([_t(data=Plain, link_fields=())], test_renderer)  # type: ignore[arg-type]


def test_create_app_fails_on_bad_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.registry.ALL_TYPES", (SIMAP_EXAMPLE_NOTICE, SIMAP_EXAMPLE_NOTICE))
    with pytest.raises(RegistryError):
        create_app(make_settings())


def test_for_app_sorted_and_filtered(example_registry: Registry) -> None:
    assert [t.name for t in example_registry.for_app("simap")] == ["SIMAP_EXAMPLE_NOTICE"]
    assert example_registry.for_app("admin") == []


def test_schema_cached_forbids_extra(example_registry: Registry) -> None:
    schema = example_registry.schema("SIMAP_EXAMPLE_NOTICE")
    assert schema["additionalProperties"] is False
    assert example_registry.schema("SIMAP_EXAMPLE_NOTICE") is schema


class _Item(MailData):
    link: HttpUrl


class _Nested2(MailData):
    x: str


class _SelfRef(MailData):
    child: "_SelfRef | None" = None


def _model(**fields: object) -> type[MailData]:
    return create_model("M", __base__=MailData, **fields)  # type: ignore[call-overload,no-any-return]


_REFUSED: list[tuple[str, object]] = [
    ("str", str),
    ("constr", constr(max_length=5)),
    # `EmailStr` is not exercised: it needs `email-validator`, which is not installed; it is
    # refused by the same default-deny branch as the rows here.
    ("bare_str_max_length", Annotated[str, Field(max_length=5)]),
    ("float", float),
    ("naive_datetime", datetime),
    ("any_url", AnyUrl),
    ("any_http_url", AnyHttpUrl),
    ("secret", SecretStr),
    ("any", Any),
    ("plain_base_model", BaseModel),
    ("list_plain_text", list[PlainText]),
    ("list_item", list[_Item]),
    ("dict", dict[str, int]),
    ("tuple", tuple[int, ...]),
    ("union", int | PlainText),
]


@pytest.mark.parametrize(("label", "annotation"), _REFUSED, ids=[r[0] for r in _REFUSED])
def test_leaf_allowlist_refuses(test_renderer: Renderer, label: str, annotation: object) -> None:
    data = _model(x=(annotation, ...))
    with pytest.raises(RegistryError, match=r"must be PlainText or an allowed type") as exc:
        build_registry([_t(data=data, link_fields=())], test_renderer)
    assert "x" in str(exc.value)


def test_leaf_allowlist_refuses_nested_path(test_renderer: Renderer) -> None:
    data = _model(event=(_Nested2, ...))
    with pytest.raises(RegistryError, match=r"event\.x"):
        build_registry([_t(data=data, link_fields=())], test_renderer)


class _Color(StrEnum):
    RED = "red"


class _Everything(MailData):
    count: int
    flag: bool
    amount: Decimal
    day: date
    at: AwareDatetime
    kind: Literal["a", "b"]
    color: _Color
    name: PlainText = Field(max_length=10)
    nick: PlainText | None = Field(default=None, max_length=10)
    event: _Nested | None = None
    link: HttpUrl | None = None


def test_leaf_allowlist_accepts(test_renderer: Renderer) -> None:
    build_registry(
        [_t(data=_Everything, link_fields=("link", "event.link"))],
        test_renderer,
    )


def test_plain_text_needs_max_length(test_renderer: Renderer) -> None:
    for annotation in (PlainText, PlainText | None):
        data = _model(x=(annotation, ...))
        with pytest.raises(RegistryError, match="needs max_length"):
            build_registry([_t(data=data, link_fields=())], test_renderer)


def test_recursive_model_refused(test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="recursive"):
        build_registry([_t(data=_SelfRef, link_fields=())], test_renderer)


class _AllowExtra(MailData):
    model_config = ConfigDict(extra="allow", frozen=True, hide_input_in_errors=True)
    n: int


class _ShowInput(MailData):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=False)
    n: int


@pytest.mark.parametrize("bad", [_AllowExtra, _ShowInput])
def test_model_config_checked_top_level(test_renderer: Renderer, bad: type[MailData]) -> None:
    with pytest.raises(RegistryError, match=r"<root> must not change model_config"):
        build_registry([_t(data=bad, link_fields=())], test_renderer)


@pytest.mark.parametrize("bad", [_AllowExtra, _ShowInput])
def test_model_config_checked_nested(test_renderer: Renderer, bad: type[MailData]) -> None:
    data = _model(event=(bad, ...))
    with pytest.raises(RegistryError, match=r"data model event must not change model_config"):
        build_registry([_t(data=data, link_fields=())], test_renderer)


@pytest.mark.parametrize(
    "overrides",
    [
        {"str_strip_whitespace": True},
        {"coerce_numbers_to_str": True},
        {"frozen": False},
        {"extra": "allow"},
    ],
    ids=["strip_whitespace", "coerce_numbers", "not_frozen", "extra_allow"],
)
def test_model_config_must_equal_mail_data(
    test_renderer: Renderer, overrides: dict[str, Any]
) -> None:
    cfg = ConfigDict(**{**dict(MailData.model_config), **overrides})  # type: ignore[typeddict-item]
    data = create_model("Cfg", __base__=MailData, n=(int, 1))
    data.model_config = cfg
    data.model_rebuild(force=True)
    with pytest.raises(
        RegistryError, match=r"SIMAP_X: data model <root> must not change model_config"
    ):
        build_registry([_t(data=data, link_fields=())], test_renderer)


# --- plain-Python overrides (MAIL-007c, appsec A): refused on every model in the walk ----------


class _GetattrSub(MailData):
    n: int = 1

    def __getattribute__(self, key: str) -> Any:
        return object.__getattribute__(self, key)


class _Mixin:
    def __getattribute__(self, key: str) -> Any:
        return object.__getattribute__(self, key)


class _MixinSub(_Mixin, MailData):
    n: int = 1


class _CoreSchema(MailData):
    n: int = 1

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: Any) -> Any:
        return handler(source)


class _Dump(MailData):
    n: int = 1

    def model_dump(self, **kwargs: Any) -> dict[str, Any]:
        return {}


class _Validate(MailData):
    n: int = 1

    @classmethod
    def model_validate(cls, obj: Any, **kwargs: Any) -> Any:
        return super().model_validate(obj, **kwargs)


_REAL_DICT = BaseModel.__dict__["__dict__"]


class _DictProp(MailData):
    n: int = 1

    # A pass-through property: pydantic-core's serializer would read whatever it returns.
    __dict__ = property(_REAL_DICT.__get__, _REAL_DICT.__set__)  # type: ignore[assignment]


class _OnComplete(MailData):
    n: int = 1

    @classmethod
    def __pydantic_on_complete__(cls) -> None:  # could swap `__pydantic_serializer__`
        return None


class _InitSubParent(MailData):
    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:
        return None


class _InitSubChild(_InitSubParent):
    n: int = 1


@pytest.mark.parametrize(
    ("bad", "key"),
    [
        (_GetattrSub, "__getattribute__"),
        (_MixinSub, "__getattribute__"),
        (_CoreSchema, "__get_pydantic_core_schema__"),
        (_Dump, "model_dump"),
        (_Validate, "model_validate"),
        (_DictProp, "__dict__"),
        (_OnComplete, "__pydantic_on_complete__"),
        (_InitSubChild, "__pydantic_init_subclass__"),
    ],
    ids=[
        "getattribute",
        "mixin_getattribute",
        "core_schema",
        "model_dump",
        "model_validate",
        "dict_property",
        "on_complete",
        "init_subclass",
    ],
)
@pytest.mark.parametrize("nested", [False, True], ids=["top", "nested"])
def test_plain_python_overrides_refused(
    test_renderer: Renderer, bad: type[MailData], key: str, nested: bool
) -> None:
    data = _wrap_in_event(bad) if nested else bad
    with pytest.raises(RegistryError, match=rf"SIMAP_X: data model {bad.__name__} overrides {key}"):
        build_registry([_t(data=data, link_fields=())], test_renderer)


@pytest.mark.parametrize("max_length", [0, 2001, 10**9])
def test_plain_text_max_length_bounds(test_renderer: Renderer, max_length: int) -> None:
    data = _model(x=(PlainText, Field(max_length=max_length)))
    with pytest.raises(RegistryError, match=r"max_length must be 1\.\.2000"):
        build_registry([_t(data=data, link_fields=())], test_renderer)


@pytest.mark.parametrize("max_length", [1, 2000])
def test_plain_text_max_length_bounds_accepted(test_renderer: Renderer, max_length: int) -> None:
    data = _model(x=(PlainText, Field(max_length=max_length)))
    build_registry([_t(data=data, link_fields=())], test_renderer)


_BAD_VALIDATORS: list[tuple[str, object]] = [
    ("before", Annotated[int, BeforeValidator(lambda v: v)]),
    ("plain", Annotated[int, PlainValidator(lambda v: v)]),
    ("wrap", Annotated[int, WrapValidator(lambda v, h: v)]),
    ("plain_text_before", Annotated[PlainText, BeforeValidator(lambda v: v), Field(max_length=5)]),
]


@pytest.mark.parametrize(
    ("label", "annotation"), _BAD_VALIDATORS, ids=[b[0] for b in _BAD_VALIDATORS]
)
def test_field_metadata_validators_refused(
    test_renderer: Renderer, label: str, annotation: object
) -> None:
    data = _model(x=(annotation, ...))
    with pytest.raises(RegistryError, match=r"before, plain or wrap validator"):
        build_registry([_t(data=data, link_fields=())], test_renderer)


@pytest.mark.parametrize("mode", ["plain", "wrap"])
def test_decorator_validators_refused(test_renderer: Renderer, mode: str) -> None:
    if mode == "plain":

        @field_validator("name", mode="plain")
        @classmethod
        def check(cls, v: object) -> object:
            return v
    else:

        @field_validator("name", mode="wrap")
        @classmethod
        def check(cls, v: object, handler: object) -> object:
            return v

    data = create_model(
        "M",
        __base__=MailData,
        __validators__={"check": check},
        name=(PlainText, Field(max_length=5)),
    )
    with pytest.raises(RegistryError, match=r"plain or wrap field validator"):
        build_registry([_t(data=data, link_fields=())], test_renderer)


# --- model hooks (MAIL-007c, Q61): refused on every model in the walk -------------------------


def _hook_model(kind: str) -> type[MailData]:
    namespace: dict[str, Any] = {
        "__annotations__": {"name": PlainText},
        "name": Field(max_length=5),
    }
    if kind == "post_init":

        def model_post_init(self: Any, context: Any) -> None:
            return None

        namespace["model_post_init"] = model_post_init
    elif kind == "private_attr":
        namespace["__annotations__"]["_cache"] = int
        namespace["_cache"] = PrivateAttr(default=0)
    elif kind == "wrap_validator":

        def wrap(cls: Any, value: Any, handler: Any) -> Any:
            return handler(value)

        namespace["wrap"] = model_validator(mode="wrap")(classmethod(wrap))
    elif kind == "computed_field":
        shout = property(lambda self: self.name.upper())
        namespace["shout"] = computed_field(return_type=str)(shout)
    elif kind == "model_serializer":
        namespace["ser"] = model_serializer(lambda self: {"name": self.name})
    elif kind == "field_serializer":
        namespace["ser"] = field_serializer("name")(lambda self, value: value)
    else:
        raise AssertionError(kind)
    return type("Hooked", (MailData,), namespace)


def _wrap_in_event(inner: type[MailData]) -> type[MailData]:
    return create_model("Outer", __base__=MailData, event=(inner, ...))


@pytest.mark.parametrize(
    ("kind", "nested", "hook"),
    [
        ("post_init", False, "model_post_init"),
        ("private_attr", False, "private attributes"),
        ("wrap_validator", False, "wrap model validator"),
        ("post_init", True, "model_post_init"),
    ],
    ids=["post_init", "private_attr", "wrap_validator", "nested_post_init"],
)
def test_model_hooks_refused(test_renderer: Renderer, kind: str, nested: bool, hook: str) -> None:
    data = _hook_model(kind)
    data = _wrap_in_event(data) if nested else data
    with pytest.raises(RegistryError, match=rf"data model Hooked has a .*{hook}"):
        build_registry([_t(data=data, link_fields=())], test_renderer)


@pytest.mark.parametrize(
    ("kind", "nested", "hook"),
    [
        ("computed_field", False, "computed field"),
        ("model_serializer", False, "model serializer"),
        ("field_serializer", False, "field serializer"),
        ("computed_field", True, "computed field"),
    ],
    ids=["computed_field", "model_serializer", "field_serializer", "nested_computed_field"],
)
def test_serializer_hooks_refused(
    test_renderer: Renderer, kind: str, nested: bool, hook: str
) -> None:
    data = _hook_model(kind)
    data = _wrap_in_event(data) if nested else data
    with pytest.raises(RegistryError, match=rf"data model Hooked has a {hook}"):
        build_registry([_t(data=data, link_fields=())], test_renderer)


def test_before_model_validator_allowed(test_renderer: Renderer) -> None:
    def before(cls: Any, value: Any) -> Any:
        return value

    namespace = {
        "__annotations__": {"name": PlainText},
        "name": Field(max_length=5),
        "before": model_validator(mode="before")(classmethod(before)),
    }
    data = type("M", (MailData,), namespace)
    build_registry([_t(data=data, link_fields=())], test_renderer)
