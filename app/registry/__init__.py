"""Registry assembly. Per-app modules (`app/registry/<app>.py`, MAIL-007/008/009) export `TYPES`."""

from collections.abc import Sequence

from app.registry import calechip as _calechip
from app.registry import identity
from app.registry import simap as _simap
from app.registry.model import MailData, MailType, Registry, RegistryError
from app.render.env import TEMPLATES_DIR, Renderer

ALL_TYPES: tuple[MailType, ...] = (*identity.TYPES, *_simap.TYPES, *_calechip.TYPES)

__all__ = ["ALL_TYPES", "MailData", "MailType", "Registry", "RegistryError", "build_registry"]


def build_registry(
    types: Sequence[MailType] | None = None, renderer: Renderer | None = None
) -> Registry:
    """Register every type; a bad definition raises `RegistryError`, which stops startup."""
    registry = Registry(renderer or Renderer([TEMPLATES_DIR]))
    for mail_type in ALL_TYPES if types is None else types:
        registry.register(mail_type)
    return registry
