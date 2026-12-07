"""Mail type registry (R2, R3): one entry per type, checked when it is registered."""

import re
import types
import typing
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Annotated, Any, Literal

import annotated_types
from jinja2 import Template, TemplateSyntaxError
from jinja2.exceptions import TemplateNotFound
from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    HttpUrl,
    PlainValidator,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    WrapValidator,
)

from app.mail.apps import APP_PREFIXES
from app.mail.identifier import IDENTIFIER, is_identifier
from app.mail.text import is_own_validator, is_plain_text
from app.mail.types import Priority
from app.render.env import Renderer

_MISSING: Any = object()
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
    # Values computed from the validated data and the app URL (first `MAIL_APP_ORIGINS` entry);
    # templates read them as `_computed`. No usable origin -> 503 at compose time.
    context: Callable[[Any, str], Mapping[str, str]] | None = None


@dataclass(frozen=True, slots=True)
class _IdentifierLeaf:
    """One identifier field, as a path of (attribute, may be None, exact class or None).

    The class is the nested data model the attribute must hold; the leaf step has none.
    """

    path: tuple[tuple[str, bool, type[MailData] | None], ...]
    adapter: TypeAdapter[str]


@dataclass(frozen=True, slots=True)
class _Walk:
    urls: set[str]
    identifiers: tuple[_IdentifierLeaf, ...]


@dataclass(frozen=True, slots=True)
class _Entry:
    mail_type: MailType
    subject: Template
    schema: dict[str, Any]
    identifiers: tuple[_IdentifierLeaf, ...]


def _unwrap(annotation: Any) -> tuple[Any, bool]:
    """Strip `X | None`; return (inner, was_optional)."""
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return args[0], len(args) != len(typing.get_args(annotation))
    return annotation, False


MAX_PLAIN_TEXT_LENGTH = 2000
_SCALARS: tuple[Any, ...] = (int, bool, Decimal, date, AwareDatetime)  # identity, not subclass
MAX_IDENTIFIER_LENGTH = 256


def _compiles(pattern: str) -> bool:
    try:
        re.compile(pattern)
    except re.error:
        return False
    return True


# Exact types, not subclasses: a subclass could override its own core schema and rewrite the value.
_IDENTIFIER_METADATA = frozenset(
    {StringConstraints, annotated_types.MaxLen, annotated_types.MinLen, type(IDENTIFIER)}
)


def _check_identifier(name: str, path: str, metadata: list[Any]) -> None:
    """D10: an identifier needs an anchored ASCII pattern and `max_length`, and no normalisation."""
    constraints = [m for m in metadata if isinstance(m, StringConstraints)]
    patterns = [c.pattern for c in constraints if isinstance(c.pattern, str)]
    limits = [c.max_length for c in constraints if c.max_length is not None]
    limits += [m.max_length for m in metadata if isinstance(m, annotated_types.MaxLen)]
    # Belt and braces: PlainText's strip_whitespace already trips the strip rule below.
    if (
        is_plain_text(metadata)
        or not patterns
        or not limits
        or not all(p.isascii() and p.startswith("^") and p.endswith("$") for p in patterns)
        # A top-level `|`, an inline flag such as `(?m)` or an escaped `\$` defeats the anchors.
        or any("|" in p or "(?" in p.replace("(?:", "") or p.endswith("\\$") for p in patterns)
        or not all(_compiles(p) for p in patterns)
        or not all(1 <= n <= MAX_IDENTIFIER_LENGTH for n in limits)
        or any(c.strip_whitespace or c.to_lower or c.to_upper for c in constraints)
    ):
        raise RegistryError(
            f"{name}: identifier field {path} needs an anchored ASCII pattern and max_length"
        )
    foreign = [m for m in metadata if type(m) not in _IDENTIFIER_METADATA]
    if foreign:
        # An `AfterValidator` or any object with its own core schema could rewrite the value.
        raise RegistryError(
            f"{name}: identifier field {path} must not carry a validator or other metadata "
            f"({type(foreign[0]).__name__})"
        )


# Own attributes that pydantic or Python set on a model class themselves (`__pydantic_*__` too).
_OWN_OK = frozenset(
    {
        "model_config", "model_fields", "model_computed_fields", "__hash__", "__module__",
        "__qualname__", "__doc__", "__annotations__", "__class_vars__", "__private_attributes__",
        "__signature__", "__abstractmethods__", "_abc_impl", "__parameters__", "__orig_bases__",
        "__firstlineno__", "__static_attributes__",
        # Data pydantic itself sets on every model class. Its hooks (`__pydantic_on_complete__`,
        # `__pydantic_init_subclass__`) are deliberately not here: they can swap the serializer.
        "__pydantic_complete__", "__pydantic_computed_fields__", "__pydantic_core_schema__",
        "__pydantic_custom_init__", "__pydantic_decorators__", "__pydantic_extra_info__",
        "__pydantic_fields__", "__pydantic_generic_metadata__", "__pydantic_parent_namespace__",
        "__pydantic_post_init__", "__pydantic_serializer__", "__pydantic_setattr_handlers__",
        "__pydantic_validator__",
    }
)  # fmt: skip


def _check_overrides(model: type[MailData], name: str) -> None:
    """Refuse plain-Python overrides of pydantic or attribute-access behaviour (appsec 🟢A).

    A `__getattribute__`, `model_dump`, `__get_pydantic_core_schema__` ... could show the
    re-check one value and the template another, or put an excluded token back in the context.
    """
    for cls in model.__mro__:
        if cls in MailData.__mro__:
            continue
        for key in vars(cls):
            if key in _OWN_OK:
                continue
            if key in ("__dict__", "__weakref__") and isinstance(
                vars(cls)[key], types.GetSetDescriptorType
            ):
                continue  # Python's own slot on a plain mixin, not a property
            if hasattr(BaseModel, key):
                raise RegistryError(f"{name}: data model {model.__name__} overrides {key}")


def _check_hooks(model: type[MailData], name: str) -> None:
    """Refuse model-level hooks that can rewrite or re-expose a value after its checks (Q61)."""
    decorators = model.__pydantic_decorators__
    hook = None
    if model.__pydantic_post_init__ is not None:
        hook = "model_post_init or private attributes"
    elif any(d.info.mode == "wrap" for d in decorators.model_validators.values()):
        hook = "wrap model validator"
    elif decorators.computed_fields:
        hook = "computed field"
    elif decorators.model_serializers:
        hook = "model serializer"
    elif decorators.field_serializers:
        hook = "field serializer"
    if hook is not None:
        raise RegistryError(f"{name}: data model {model.__name__} has a {hook}")
    _check_overrides(model, name)


def _leaf_paths(model: type[MailData], prefix: str, name: str, seen: frozenset[Any]) -> _Walk:
    """Default-deny walk of a data model.

    Returns the HttpUrl paths and the identifier leaves; raises on any other leaf.
    """
    seen = seen | {model}
    where = prefix.rstrip(".") or "<root>"
    if dict(model.model_config) != dict(MailData.model_config):
        # Any change (extra, frozen, str_strip_whitespace, coerce_numbers_to_str, ...) could
        # normalise or repair an identifier instead of refusing it (D10).
        raise RegistryError(f"{name}: data model {where} must not change model_config")
    _check_hooks(model, name)
    if any(
        d.info.mode in ("plain", "wrap")
        for d in model.__pydantic_decorators__.field_validators.values()
    ):
        raise RegistryError(f"{name}: data model {where} has a plain or wrap field validator")
    found: set[str] = set()
    leaves: list[_IdentifierLeaf] = []
    identifiers: set[str] = set()
    for field_name, info in model.model_fields.items():
        path = f"{prefix}{field_name}"
        inner, optional = _unwrap(info.annotation)
        metadata = list(info.metadata)
        if typing.get_origin(inner) is typing.Annotated:
            inner, *extra = typing.get_args(inner)
            metadata += extra
        if any(
            isinstance(m, BeforeValidator | PlainValidator | WrapValidator)
            and not is_own_validator(m)
            for m in metadata
        ):
            raise RegistryError(f"{name}: field {path} has a before, plain or wrap validator")
        if inner is HttpUrl:
            found.add(path)
        elif inner is str and is_identifier(metadata):
            _check_identifier(name, path, metadata)
            identifiers.add(field_name)
            adapter: TypeAdapter[str] = TypeAdapter(
                Annotated[(str, *metadata)],
                config=ConfigDict(hide_input_in_errors=True),
            )
            leaves.append(_IdentifierLeaf(((field_name, optional, None),), adapter))
        elif inner is str and is_plain_text(metadata):
            limits = [m.max_length for m in metadata if isinstance(m, annotated_types.MaxLen)]
            if not limits:
                raise RegistryError(f"{name}: PlainText field {path} needs max_length")
            if not all(1 <= n <= MAX_PLAIN_TEXT_LENGTH for n in limits):
                raise RegistryError(
                    f"{name}: PlainText field {path} max_length must be 1..{MAX_PLAIN_TEXT_LENGTH}"
                )
        elif isinstance(inner, type) and issubclass(inner, MailData):
            if inner in seen:
                raise RegistryError(f"{name}: recursive data models are not supported ({path})")
            walk = _leaf_paths(inner, f"{path}.", name, seen)
            found |= walk.urls
            if walk.identifiers:
                # A rewrite of the nested model would bypass its own identifier checks (Q62).
                if metadata:
                    raise RegistryError(
                        f"{name}: field {path} holds an identifier and must not carry a validator "
                        f"or other metadata ({type(metadata[0]).__name__})"
                    )
                identifiers.add(field_name)
                leaves.extend(
                    _IdentifierLeaf(((field_name, optional, inner), *leaf.path), leaf.adapter)
                    for leaf in walk.identifiers
                )
        elif not (
            any(inner is s for s in _SCALARS)
            or typing.get_origin(inner) is Literal
            or (isinstance(inner, type) and issubclass(inner, Enum))
        ):
            raise RegistryError(f"{name}: field {path} must be PlainText or an allowed type")
    if identifiers and any(
        identifiers.intersection(d.info.fields) or "*" in d.info.fields
        for d in model.__pydantic_decorators__.field_validators.values()
    ):
        raise RegistryError(f"{name}: data model {where} has a field validator on an identifier")
    return _Walk(found, tuple(leaves))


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
        walk = _leaf_paths(mail_type.data, "", name, frozenset())
        self._check_links(mail_type, walk.urls)
        try:
            self._renderer.check(mail_type)
            subject = self._renderer.compile_subject(mail_type.subject)
        except TemplateNotFound as exc:
            raise RegistryError(f"{name}: template file not found ({exc.name})") from None
        except TemplateSyntaxError:
            raise RegistryError(f"{name}: template syntax error") from None
        schema = mail_type.data.model_json_schema(mode="validation")
        self._entries[name] = _Entry(mail_type, subject, schema, walk.identifiers)

    @staticmethod
    def _check_links(mail_type: MailType, urls: set[str]) -> None:
        name = mail_type.name
        for path in mail_type.link_fields:
            if path not in urls:
                raise RegistryError(f"{name}: link field {path} is not a URL field")
        for path in sorted(urls - set(mail_type.link_fields)):
            raise RegistryError(f"{name}: URL field {path} is not listed in link_fields")

    def recheck_identifiers(self, name: str, model: MailData) -> None:
        """Refuse a model whose identifier leaves changed shape after validation (D10).

        A model hook the walker cannot see (an after `model_validator` returning a copy,
        `object.__setattr__`) could rewrite an identifier that later feeds a URL path. The message
        holds the type name and the field path only, never the value (R1, D11).
        """
        entry = self._entries[name]
        if type(model) is not entry.mail_type.data:
            # An after validator may return a foreign object with its own attributes (appsec 🟢B).
            raise RegistryError(f"{name}: data model changed after validation")
        for leaf in entry.identifiers:
            value: Any = model
            ok = True
            for attr, optional, cls in leaf.path:
                value = getattr(value, attr, _MISSING)
                if cls is not None and value is not None and type(value) is not cls:
                    ok = False
                    break
                if value is None:
                    ok = optional
                    break
                if value is _MISSING:
                    ok = False
                    break
            if ok and value is not None and not self._valid_identifier(leaf, value):
                ok = False
            if not ok:
                path = ".".join(step[0] for step in leaf.path)
                raise RegistryError(f"{name}: identifier field {path} changed after validation")

    @staticmethod
    def _valid_identifier(leaf: _IdentifierLeaf, value: Any) -> bool:
        if type(value) is not str:
            return False
        try:
            leaf.adapter.validate_python(value, strict=True)
        except ValidationError:
            return False
        return True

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
