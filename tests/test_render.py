from pathlib import Path

import pytest
from jinja2 import UndefinedError

from app.mail.types import Priority, RenderedMail
from app.registry import Registry
from app.render.compose import compose
from app.render.env import TEMPLATES_DIR
from tests.conftest import FIXTURE_TEMPLATES, ORIGINS

BASE = {
    "recipient_name": "Nguyễn Thị Ánh",
    "note": "hello",
    "starts_at": "2026-12-04T09:00:00+07:00",
    "link": "https://simap.example.test/devices/23",
}


def _render(reg: Registry, **over: object) -> RenderedMail:
    return compose(
        reg,
        caller_app="simap",
        type_name="SIMAP_EXAMPLE_NOTICE",
        data={**BASE, **over},
        origins=ORIGINS,
    )


def test_html_in_data_escaped_in_html_part(example_registry: Registry) -> None:
    r = _render(example_registry, note='<script>alert(1)</script> & "q"')
    assert "<script>" not in r.html
    assert "&lt;script&gt;" in r.html


def test_subject_and_text_not_html_escaped(example_registry: Registry) -> None:
    r = _render(example_registry, note="a & b")
    assert "a & b" in r.subject
    assert "a & b" in r.text
    assert "&amp;" not in r.subject + r.text


def test_vietnamese_diacritics_render(example_registry: Registry) -> None:
    r = _render(example_registry, recipient_name="Đặng Nguyễn Thị Ánh")
    for part in (r.subject, r.html, r.text):
        assert "Đặng Nguyễn Thị Ánh" in part


def test_optional_none_branch_renders(example_registry: Registry) -> None:
    r = _render(example_registry, org_name=None)
    assert "Tổ chức" not in r.html
    r2 = _render(example_registry, org_name="mmlabs")
    assert "Tổ chức: mmlabs" in r2.text


def test_context_has_no_settings(example_registry: Registry, tmp_path: Path) -> None:
    from app.registry import MailType, build_registry
    from app.render.env import Renderer
    from tests.fixtures.example_type import ExampleData

    (tmp_path / "x").mkdir()
    (tmp_path / "x" / "t.html.j2").write_text("{{ settings }}")
    (tmp_path / "x" / "t.txt.j2").write_text("ok")
    renderer = Renderer([TEMPLATES_DIR, tmp_path])
    t = MailType(
        name="SIMAP_LEAK",
        app="simap",
        data=ExampleData,
        template="x/t",
        layout="mmlabs",
        subject="s",
        link_fields=("link",),
    )
    reg = build_registry([t], renderer)
    with pytest.raises(UndefinedError):
        compose(reg, caller_app="simap", type_name="SIMAP_LEAK", data=BASE, origins=ORIGINS)


def test_compose_returns_rendered_mail(example_registry: Registry) -> None:
    r = _render(example_registry)
    assert (r.type, r.app, r.priority) == ("SIMAP_EXAMPLE_NOTICE", "simap", Priority.NORMAL)
    assert r.subject and "<html" in r.html and r.text


def test_templates_dir_has_layouts() -> None:
    for name in ("mmlabs", "calechip"):
        assert (TEMPLATES_DIR / "_layouts" / f"{name}.html.j2").is_file()
    assert FIXTURE_TEMPLATES.is_dir()
