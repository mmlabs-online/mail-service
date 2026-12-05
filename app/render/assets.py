"""Fixed inline images per layout (never per recipient, never remote: no tracking)."""

from collections.abc import Mapping
from pathlib import Path
from typing import Final

from app.mail.types import InlinePart
from app.render.env import TEMPLATES_DIR

ASSETS_DIR: Final = TEMPLATES_DIR / "_layouts" / "assets"
MAX_ASSET_BYTES: Final = 64 * 1024
_PNG_MAGIC: Final = b"\x89PNG\r\n\x1a\n"


def load_inline(path: Path, cid: str) -> InlinePart:
    """Read a PNG asset; a missing, empty, oversized or non-PNG file stops startup."""
    if path.stat().st_size > MAX_ASSET_BYTES:
        raise RuntimeError(f"bad inline asset {path.name}")
    data = path.read_bytes()
    if not data or not data.startswith(_PNG_MAGIC):
        raise RuntimeError(f"bad inline asset {path.name}")
    return InlinePart(cid=cid, maintype="image", subtype="png", data=data)


# Layout name -> parts it may reference as `cid:`. Loaded once at import.
LAYOUT_INLINE: Final[Mapping[str, tuple[InlinePart, ...]]] = {
    "mmlabs": (load_inline(ASSETS_DIR / "logo-text.png", "logo-text@mmlabs.online"),),
}


def inline_parts(layout: str, html: str) -> tuple[InlinePart, ...]:
    """The layout's parts whose `cid:` the rendered html references."""
    return tuple(p for p in LAYOUT_INLINE.get(layout, ()) if f"cid:{p.cid}" in html)
