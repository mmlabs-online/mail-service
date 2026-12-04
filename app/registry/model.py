"""Mail type registry (R2, R3): one entry per type, checked when it is registered."""

import re
import types
import typing
from dataclasses import dataclass
from typing import Any, Literal

from jinja2 import Template, TemplateSyntaxError
from jinja2.exceptions import TemplateNotFound
from pydantic import BaseModel, ConfigDict, HttpUrl

from app.mail.apps import APP_PREFIXES
from app.mail.types import Priority
from app.render.env import Renderer

_NAME_RE = re.compile(r"^[A-Z][A-Z0-9]*(_[A-Z0-9]+)+$")


class RegistryError(Exception):
    """A bad type definition; the message names the type and the rule, never data."""


class MailData(BaseModel):
    """Base of every type's data model: unknown keys are refused, input is never echoed."""

    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


@dataclass(frozen=True, slots=True)
class MailType:
    name: str
    app: str
    data: type[MailData]
    template: str  # e.g. "simap/device_assign" -> .html.j2 + .txt.j2
    layout: Literal["mmlabs", "calechip"]
    subject: str  # Jinja source, from code only, never from data
    link_fields: tuple[str, ...] = ()
    priority: Priority = Priority.NORMAL


@dataclass(frozen=True, slots=True)
class _Entry:
    mail_type: MailType
    subject: Template
    schema: dict[str, Any]


def _unwrap(annotation: Any) -> tuple[Any, bool]:
    """Strip `X | None`; return (inner, was_optional)."""
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return args[0], len(args) != len(typing.get_args(annotation))
    return annotation, False


def _is_model(annotation: Any) -> bool:
    return isinstance(annotation, type) and issubclass(annotation, BaseModel)


def _contains_url(annotation: Any) -> bool:
    if annotation is HttpUrl:
        return True
    return any(_contains_url(a) for a in typing.get_args(annotation))


def _url_paths(model: type[BaseModel], prefix: str, name: str) -> set[str]:
    """Dotted paths of every HttpUrl field; an HttpUrl inside a container is refused."""
    found: set[str] = set()
    for field_name, info in model.model_fields.items():
        path = f"{prefix}{field_name}"
        inner, _ = _unwrap(info.annotation)
        if inner is HttpUrl:
            found.add(path)
        elif _is_model(inner):
            found |= _url_paths(inner, f"{path}.", name)
        elif _contains_url(inner):
            raise RegistryError(f"{name}: URL fields inside containers are not supported ({path})")
    return found


def _resolve(model: type[BaseModel], path: str) -> Any:
    current: Any = model
    for part in path.split("."):
        if not _is_model(current) or part not in current.model_fields:
            return None
        current, _ = _unwrap(current.model_fields[part].annotation)
    return current


class Registry:
    def __init__(self, renderer: Renderer) -> None:
        self._renderer = renderer
        self._entries: dict[str, _Entry] = {}

    def register(self, mail_type: MailType) -> None:
        name = mail_type.name
        if not _NAME_RE.fullmatch(name):
            raise RegistryError(f"{name}: name must be UPPER_SNAKE_CASE as <PREFIX>_<EVENT>")
        if name in self._entries:
            raise RegistryError(f"{name}: duplicate type name")
        prefix = name.split("_", 1)[0]
        app = APP_PREFIXES.get(prefix)
        if app is None:
            raise RegistryError(f"{name}: prefix maps to no app")
        if mail_type.app != app:
            raise RegistryError(f"{name}: app does not match the name prefix")
        if not (isinstance(mail_type.data, type) and issubclass(mail_type.data, MailData)):
            raise RegistryError(f"{name}: data must subclass MailData")
        self._check_links(mail_type)
        try:
            self._renderer.check(mail_type)
            subject = self._renderer.compile_subject(mail_type.subject)
        except TemplateNotFound as exc:
            raise RegistryError(f"{name}: template file not found ({exc.name})") from None
        except TemplateSyntaxError:
            raise RegistryError(f"{name}: template syntax error") from None
        schema = mail_type.data.model_json_schema(mode="validation")
        self._entries[name] = _Entry(mail_type, subject, schema)

    @staticmethod
    def _check_links(mail_type: MailType) -> None:
        name = mail_type.name
        urls = _url_paths(mail_type.data, "", name)
        for path in mail_type.link_fields:
            if path not in urls:
                raise RegistryError(f"{name}: link field {path} is not a URL field")
        for path in sorted(urls - set(mail_type.link_fields)):
            raise RegistryError(f"{name}: URL field {path} is not listed in link_fields")

    def get(self, name: str) -> MailType | None:
        entry = self._entries.get(name)
        return entry.mail_type if entry else None

    def subject_template(self, name: str) -> Template:
        return self._entries[name].subject

    def for_app(self, app: str) -> list[MailType]:
        return sorted(
            (e.mail_type for e in self._entries.values() if e.mail_type.app == app),
            key=lambda t: t.name,
        )

    def schema(self, name: str) -> dict[str, Any]:
        return self._entries[name].schema

    @property
    def renderer(self) -> Renderer:
        return self._renderer
