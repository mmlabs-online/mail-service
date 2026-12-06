"""`app_url()`, the `MailType.context` hook and the `extra` merge (MAIL-007)."""

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from jinja2.exceptions import UndefinedError
from pydantic import Field

from app.core.errors import RETRY_AFTER_SECONDS, InvalidDataError, ServiceUnavailableError
from app.mail.text import PlainText
from app.registry import MailData, MailType, Registry, build_registry
from app.render.compose import compose
from app.render.env import TEMPLATES_DIR, Renderer
from app.render.links import app_url
from tests.conftest import ORIGINS
from tests.test_config import BAD_CANONICAL_ORIGINS


class _Data(MailData):
    name: PlainText = Field(max_length=50)


_SEEN: list[tuple[Any, str]] = []


def _context(data: Any, url: str) -> Mapping[str, str]:
    _SEEN.append((data, url))
    return {"link": f"{url}/hello/{data.name}"}


@pytest.fixture
def ctx_registry(tmp_path: Path) -> Registry:
    folder = tmp_path / "ctx"
    folder.mkdir()
    (folder / "t.html.j2").write_text("<p>{{ name }} {{ _computed.link }}</p>", "utf-8")
    (folder / "t.txt.j2").write_text("{{ name }} {{ _computed.link }}", "utf-8")
    (folder / "plain.html.j2").write_text("<p>{{ name }}</p>", "utf-8")
    (folder / "plain.txt.j2").write_text("{{ name }}", "utf-8")
    mail_type = MailType(
        name="CALECHIP_CTX",
        app="calechip",
        data=_Data,
        template="ctx/t",
        layout="mmlabs",
        subject="Hi {{ name }}",
        context=_context,
    )
    plain = MailType(
        name="CALECHIP_PLAIN",
        app="calechip",
        data=_Data,
        template="ctx/plain",
        layout="mmlabs",
        subject="Hi {{ name }}",
    )
    leaky = MailType(
        name="CALECHIP_LEAKY",
        app="calechip",
        data=_Data,
        template="ctx/t",
        layout="mmlabs",
        subject="Hi {{ _computed.link }}",
        context=_context,
    )
    _SEEN.clear()
    return build_registry([mail_type, plain, leaky], Renderer([TEMPLATES_DIR, tmp_path]))


def _compose(reg: Registry, data: dict[str, object], origins: Any = ORIGINS, t: str = "CTX") -> Any:
    return compose(
        reg, caller_app="calechip", type_name=f"CALECHIP_{t}", data=data, origins=origins
    )


@pytest.mark.parametrize(
    ("origins", "expected"),
    [
        (["https://calechip.example.test"], "https://calechip.example.test"),
        (["https://a.example.test", "https://b.example.test"], "https://a.example.test"),
        (["https://calechip.example.test/"], "https://calechip.example.test"),
        (["http://localhost:8080"], "http://localhost:8080"),
        ([], None),
        (["calechip.example.test"], None),
        (["https://calechip.example.test/app"], None),
        (["https://u:p@calechip.example.test"], None),
        (["", "https://b.example.test"], None),
        (["https://CALECHIP.Example.test:443"], "https://calechip.example.test"),
        (["https://calechip.example.test:8443/"], "https://calechip.example.test:8443"),
        (["http://[::1]:8080"], "http://[::1]:8080"),
        (["https://calechip.example.test//"], None),
        *[([origin], None) for origin in BAD_CANONICAL_ORIGINS],
    ],
    ids=[
        "first_origin",
        "only_first_entry",
        "strips_slash",
        "port",
        "none_when_empty",
        "none_without_scheme",
        "none_with_path",
        "none_with_userinfo",
        "none_when_first_is_bad",
        "canonical_lowercase_default_port",
        "keeps_non_default_port",
        "ipv6_literal",
        "none_double_slash",
        *[f"none_bad_{i}" for i in range(len(BAD_CANONICAL_ORIGINS))],
    ],
)
def test_app_url(origins: list[str], expected: str | None) -> None:
    assert app_url(origins) == expected


def test_context_hook_gets_validated_model_and_url(ctx_registry: Registry) -> None:
    rendered = _compose(ctx_registry, {"name": "  An  "})
    (model, url), *_ = _SEEN
    assert model.name == "An"
    assert url == "https://calechip.example.test"
    assert "https://calechip.example.test/hello/An" in rendered.html
    assert rendered.text == "An https://calechip.example.test/hello/An"


def test_computed_not_in_subject(ctx_registry: Registry) -> None:
    assert _compose(ctx_registry, {"name": "An"}).subject == "Hi An"
    # A subject that names `_computed` must fail (StrictUndefined): the subject never sees `extra`.
    with pytest.raises(UndefinedError):
        _compose(ctx_registry, {"name": "An"}, t="LEAKY")


@pytest.mark.parametrize("key", ["_subject", "_content_template", "name"])
def test_extra_key_collision_refused(ctx_registry: Registry, key: str) -> None:
    renderer = ctx_registry._renderer
    mail_type = ctx_registry.get("CALECHIP_PLAIN")
    assert mail_type is not None
    with pytest.raises(ValueError, match="extra keys collide") as exc:
        renderer.render(
            mail_type,
            renderer.compile_subject("s"),
            _Data(name="An"),
            extra={key: "SECRET-value"},
        )
    assert "SECRET-value" not in str(exc.value)


def test_no_origin_is_503_after_validation(ctx_registry: Registry) -> None:
    with pytest.raises(ServiceUnavailableError) as exc:
        _compose(ctx_registry, {"name": "An"}, origins={})
    assert exc.value.status_code == 503
    assert exc.value.code == "service_unavailable"
    assert exc.value.details is None
    with pytest.raises(InvalidDataError):
        _compose(ctx_registry, {"name": "x" * 51}, origins={})
    assert not _SEEN


def test_no_origin_503_retry_after_and_log(
    ctx_registry: Registry, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    with pytest.raises(ServiceUnavailableError) as exc:
        _compose(ctx_registry, {"name": "SENTINEL-name-7c1d"}, origins={})
    assert exc.value.headers == {"Retry-After": "30"}
    assert exc.value.headers == {"Retry-After": str(RETRY_AFTER_SECONDS)}
    lines = [r for r in caplog.records if r.getMessage().startswith("mail_type_unconfigured")]
    assert len(lines) == 1
    assert lines[0].levelno == logging.WARNING
    assert lines[0].getMessage() == "mail_type_unconfigured type=CALECHIP_CTX app=calechip"
    assert "SENTINEL-name-7c1d" not in caplog.text


def test_types_without_context_unchanged(ctx_registry: Registry) -> None:
    rendered = _compose(ctx_registry, {"name": "An"}, origins={}, t="PLAIN")
    assert rendered.text == "An"
    assert "_computed" not in rendered.html
