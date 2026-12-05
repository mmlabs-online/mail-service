"""Link-field check (R4): scheme + host + port must equal an allowed origin of the owner app."""

import ipaddress
import re
from collections.abc import Iterable, Sequence
from urllib.parse import urlsplit

from pydantic import BaseModel

_DEFAULT_PORTS = {"http": 80, "https": 443}

OriginKey = tuple[str, str, int | None]


_HOST_RE = re.compile(
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
)


def _valid_host(origin: str, host: str) -> bool:
    if "[" in origin:  # bracketed IP literal
        if "%" in host:
            return False
        try:
            ipaddress.ip_address(host)
        except ValueError:
            return False
        return True
    return _HOST_RE.fullmatch(host) is not None


def parse_origin(origin: str) -> OriginKey | None:
    """Canonical `scheme://host[:port]` only; None when malformed.

    Refused: non-ASCII, whitespace or control characters, a host that is not an ASCII DNS name or
    bracketed IP, a port outside 1..65535, and anything `urlsplit` would silently strip or reshape
    (path, query, fragment, userinfo, empty port).
    """
    if not origin.isascii() or any(ch.isspace() or not ch.isprintable() for ch in origin):
        return None
    try:
        parts = urlsplit(origin)
        port = parts.port
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if parts.scheme not in _DEFAULT_PORTS or not host or not _valid_host(origin, host):
        return None
    if port == 0 or origin != f"{parts.scheme}://{parts.netloc}":
        return None
    if parts.username is not None or parts.password is not None or "@" in parts.netloc:
        return None
    if parts.path or parts.query or parts.fragment or parts.netloc.endswith(":"):
        return None
    return (parts.scheme, host, port or _DEFAULT_PORTS[parts.scheme])


def app_url(origins: Sequence[str]) -> str | None:
    """The app's canonical URL: the first allowed origin (one trailing `/` tolerated), or None.

    Built from the parsed key, never from the input string. None when there is no entry or the
    first one is not a canonical origin (fail closed, D3).
    """
    if not origins:
        return None
    key = parse_origin(origins[0].removesuffix("/"))
    if key is None:
        return None
    scheme, host, port = key
    netloc = f"[{host}]" if ":" in host else host
    if port != _DEFAULT_PORTS[scheme]:
        netloc = f"{netloc}:{port}"
    return f"{scheme}://{netloc}"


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
