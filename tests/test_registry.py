import pytest
from pydantic import Field, HttpUrl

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
    name: str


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
    with pytest.raises(RegistryError, match="containers"):
        build_registry([_t(data=_InList, link_fields=())], test_renderer)


def test_missing_template_rejected(test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="not found"):
        build_registry([_t(template="example/missing")], test_renderer)


def test_bad_subject_syntax_rejected(test_renderer: Renderer) -> None:
    with pytest.raises(RegistryError, match="syntax"):
        build_registry([_t(subject="{% if %}")], test_renderer)


def test_data_must_subclass_maildata(test_renderer: Renderer) -> None:
    from pydantic import BaseModel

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
