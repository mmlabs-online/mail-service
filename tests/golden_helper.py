"""Golden snapshots of subject/html/text (not MIME bytes: boundaries are random)."""

import os
from pathlib import Path

from app.mail.types import RenderedMail

GOLDEN_DIR = Path(__file__).resolve().parent / "golden"

_PARTS = (("subject.txt", "subject"), ("html", "html"), ("txt", "text"))


def assert_golden(name: str, rendered: RenderedMail, directory: Path = GOLDEN_DIR) -> None:
    update = os.environ.get("UPDATE_GOLDEN") == "1"
    for suffix, attr in _PARTS:
        path = directory / f"{name}.{suffix}"
        actual = getattr(rendered, attr)
        if update:
            path.write_text(actual, encoding="utf-8")
            continue
        if not path.exists():
            raise AssertionError(f"missing golden file {path.name}: run UPDATE_GOLDEN=1 pytest")
        assert actual == path.read_text(encoding="utf-8"), f"golden mismatch: {path.name}"


UPSTREAM_DIR = GOLDEN_DIR / "upstream"
# Upstream `html.escape` and markupsafe spell the same two characters differently; nothing else
# is normalised.
_ENTITIES = (("&#x27;", "&#39;"), ("&quot;", "&#34;"))


def assert_upstream_parity(
    name: str, rendered: RenderedMail, directory: Path = UPSTREAM_DIR
) -> None:
    """Compare with org-admin-api's own output; UPDATE_GOLDEN never rewrites these snapshots."""
    for suffix, attr in _PARTS:
        path = directory / f"{name}.{suffix}"
        if not path.exists():
            raise AssertionError(f"missing upstream snapshot {path.name}")
        with path.open(encoding="utf-8", newline="") as fh:
            expected = fh.read()
        if attr == "html":
            for old, new in _ENTITIES:
                expected = expected.replace(old, new)
        assert getattr(rendered, attr) == expected, f"upstream parity mismatch: {path.name}"
