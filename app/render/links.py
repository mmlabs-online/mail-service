"""Link-field check (R4): scheme + host + port must equal an allowed origin of the owner app."""

from collections.abc import Iterable, Sequence
from urllib.parse import urlsplit

from pydantic import BaseModel

_DEFAULT_PORTS = {"http": 80, "https": 443}

OriginKey = tuple[str, str, int | None]


def parse_origin(origin: str) -> OriginKey | None:
    """`scheme://host[:port]` only (no path, query, fragment or userinfo); None when malformed."""
    try:
        parts = urlsplit(origin)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in _DEFAULT_PORTS or not parts.hostname:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    if parts.path or parts.query or parts.fragment or origin.endswith(("?", "#")):
        return None
    return (parts.scheme, parts.hostname.lower(), port or _DEFAULT_PORTS[parts.scheme])


def app_url(origins: Sequence[str]) -> str | None:
    """The app's canonical URL: the first allowed origin (trailing `/` stripped), or None.

    None when there is no entry or the first one is not a plain origin (fail closed, D3).
    """
    if not origins:
        return None
    first = origins[0].rstrip("/")
    return first if parse_origin(first) is not None else None


def _walk(model: BaseModel, path: str) -> object:
    value: object = model
    for part in path.split("."):
        if value is None:
            return None
        value = getattr(value, part)
    return value


def check_links(model: BaseModel, link_fields: Iterable[str], origins: Sequence[str]) -> list[str]:
    """Return the dotted paths (under `data`) of link fields that leave the allowed origins.

    Fails closed: no usable origin means every present link is rejected.
    """
    allowed = {key for key in map(parse_origin, origins) if key is not None}
    failing: list[str] = []
    for path in link_fields:
        value = _walk(model, path)
        if value is None:
            continue
        try:
            parts = urlsplit(str(value))
            port = parts.port
        except ValueError:
            failing.append(f"data.{path}")
            continue
        if parts.username is not None or parts.password is not None or not parts.hostname:
            failing.append(f"data.{path}")
            continue
        key = (parts.scheme, parts.hostname.lower(), port or _DEFAULT_PORTS.get(parts.scheme))
        if key not in allowed:
            failing.append(f"data.{path}")
    return failing
