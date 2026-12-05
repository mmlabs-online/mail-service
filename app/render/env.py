"""Jinja2 rendering (R4): autoescape for HTML, never for the plain-text part and the subject."""

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from jinja2 import Environment, FileSystemLoader, StrictUndefined, Template
from pydantic import BaseModel

if TYPE_CHECKING:
    from app.registry.model import MailType

TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"


def _env(search_paths: Sequence[Path], *, autoescape: bool) -> Environment:
    return Environment(
        loader=FileSystemLoader([str(p) for p in search_paths]),
        autoescape=autoescape,  # noqa: S701 - on for HTML; off only for text and subject
        undefined=StrictUndefined,
        keep_trailing_newline=True,
    )


class Renderer:
    def __init__(self, search_paths: Sequence[Path]) -> None:
        self._html = _env(search_paths, autoescape=True)
        # Plain text and a mail header, not HTML: escaping would corrupt `&` and quotes.
        self._text = _env(search_paths, autoescape=False)

    def check(self, mail_type: "MailType") -> None:
        """Load both templates and the layout so a missing or broken file fails at startup."""
        self._html.get_template(f"_layouts/{mail_type.layout}.html.j2")
        self._html.get_template(f"{mail_type.template}.html.j2")
        self._text.get_template(f"{mail_type.template}.txt.j2")

    def compile_subject(self, source: str) -> Template:
        return self._text.from_string(source)

    def render(
        self,
        mail_type: "MailType",
        subject: Template,
        data: BaseModel,
        extra: Mapping[str, object] | None = None,
    ) -> tuple[str, str, str]:
        """Return (subject, html, text). The context is the validated data; `extra` (code-built
        values such as `_computed`) goes to the bodies only, never to the subject."""
        context = data.model_dump(mode="python")
        # Data must never reach a header as a line break.
        line = " ".join(subject.render(**context).split())
        reserved = set(context) | {"_subject", "_content_template"}
        if extra and (clash := set(extra) & reserved):
            raise ValueError(f"extra keys collide: {sorted(clash)}")  # names only, never values
        body = {**(extra or {}), "_subject": line}  # `_subject` is for `<title>`
        html = self._html.get_template(f"_layouts/{mail_type.layout}.html.j2").render(
            **context, **body, _content_template=f"{mail_type.template}.html.j2"
        )
        text = self._text.get_template(f"{mail_type.template}.txt.j2").render(**context, **body)
        return line, html, text
