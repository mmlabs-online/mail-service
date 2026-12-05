from pathlib import Path

import pytest
from pydantic import HttpUrl

from app.mail.types import InlinePart
from app.registry import MailData, MailType, build_registry
from app.render import assets
from app.render.compose import compose
from app.render.env import Renderer

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 8


def test_load_inline_accepts_png(tmp_path: Path) -> None:
    f = tmp_path / "a.png"
    f.write_bytes(PNG)
    part = assets.load_inline(f, "a@example.test")
    assert (part.cid, part.maintype, part.subtype, part.data) == (
        "a@example.test",
        "image",
        "png",
        PNG,
    )


@pytest.mark.parametrize(
    "data",
    [b"", b"GIF89a" + b"\0" * 10, PNG + b"\0" * assets.MAX_ASSET_BYTES],
    ids=["empty", "not_png", "too_big"],
)
def test_load_inline_rejects_bad_asset(tmp_path: Path, data: bytes) -> None:
    f = tmp_path / "a.png"
    f.write_bytes(data)
    with pytest.raises(RuntimeError):
        assets.load_inline(f, "a@example.test")


def test_load_inline_rejects_missing(tmp_path: Path) -> None:
    with pytest.raises(OSError):
        assets.load_inline(tmp_path / "none.png", "a@example.test")


def test_inline_parts_only_when_cid_referenced(monkeypatch: pytest.MonkeyPatch) -> None:
    part = InlinePart(cid="a@example.test", maintype="image", subtype="png", data=PNG)
    monkeypatch.setattr(assets, "LAYOUT_INLINE", {"mmlabs": (part,)})
    assert assets.inline_parts("mmlabs", '<img src="cid:a@example.test">') == (part,)
    assert assets.inline_parts("mmlabs", "<p>no image</p>") == ()
    assert assets.inline_parts("calechip", '<img src="cid:a@example.test">') == ()


class _Data(MailData):
    link: HttpUrl


def test_subject_in_html_and_text_context(tmp_path: Path) -> None:
    for rel, body in {
        "_layouts/mmlabs.html.j2": "<title>{{ _subject }}</title>{% include _content_template %}",
        "t/x.html.j2": "<p>x</p>",
        "t/x.txt.j2": "subject={{ _subject }}",
    }.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body, encoding="utf-8")
    t = MailType(
        name="SIMAP_X_Y",
        app="simap",
        data=_Data,
        template="t/x",
        layout="mmlabs",
        subject="Hi & {{ link.host }}",
        link_fields=("link",),
    )
    reg = build_registry([t], Renderer([tmp_path]))
    r = compose(
        reg,
        caller_app="simap",
        type_name="SIMAP_X_Y",
        data={"link": "https://simap.example.test/x"},
        origins={"simap": ["https://simap.example.test"]},
    )
    assert r.subject == "Hi & simap.example.test"
    assert "<title>Hi &amp; simap.example.test</title>" in r.html
    assert r.text == "subject=Hi & simap.example.test"
