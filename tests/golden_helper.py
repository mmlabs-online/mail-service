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
