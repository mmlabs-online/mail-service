"""Template escape hatches (`|safe`, `autoescape false`, `Markup`) are banned (R5)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FORBIDDEN = re.compile(r"\|\s*safe\b|autoescape\s+false|Markup", re.IGNORECASE)


def test_no_escape_hatches_in_templates() -> None:
    files = [
        *(ROOT / "templates").rglob("*.j2"),
        *(ROOT / "tests" / "fixtures" / "templates").rglob("*.j2"),
    ]
    assert files
    bad = [str(f.relative_to(ROOT)) for f in files if FORBIDDEN.search(f.read_text("utf-8"))]
    assert not bad
