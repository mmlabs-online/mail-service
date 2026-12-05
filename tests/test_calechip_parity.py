"""calechip event mails against the output of calechip's own `template.ts` (MAIL-007a).

`tests/golden/calechip_ts/` holds what `renderEventEmail` produced for synthetic input (the
generator source is in work/tickets/MAIL-007/impl-log.md). Subject and text must be byte-equal;
HTML is compared after `normalise_html`, which has exactly two rules.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from app.core.errors import InvalidDataError
from app.registry import Registry, build_registry
from app.render.compose import compose
from tests.conftest import ORIGINS

TS_DIR = Path(__file__).resolve().parent / "golden" / "calechip_ts"
CASES = json.loads((TS_DIR / "cases.json").read_text("utf-8"))
VERDICTS = json.loads((TS_DIR / "verdicts.json").read_text("utf-8"))
_BETWEEN_TAGS = re.compile(r">\s*\n\s*<")


def normalise_html(html: str) -> str:
    """Rule 1: markupsafe `&#34;` is TS `&quot;`. Rule 2: a break between tags is no content."""
    return _BETWEEN_TAGS.sub("><", html.replace("&#34;", "&quot;"))


@pytest.fixture(scope="module")
def registry() -> Registry:
    return build_registry()


def _compose(registry: Registry, kind: str, data: dict[str, Any]) -> Any:
    return compose(
        registry,
        caller_app="calechip",
        type_name=f"CALECHIP_{kind.upper()}",
        data=data,
        origins=ORIGINS,
    )


def _read(name: str, suffix: str) -> str:
    with (TS_DIR / f"{name}.{suffix}").open(encoding="utf-8", newline="") as fh:
        return fh.read()


@pytest.mark.parametrize("case", CASES["valid"], ids=lambda c: c["name"])
def test_matches_ts_reference(registry: Registry, case: dict[str, Any]) -> None:
    rendered = _compose(registry, case["kind"], case["data"])
    name = case["name"]
    assert rendered.subject == _read(name, "subject.txt")
    assert rendered.text == _read(name, "txt")
    assert normalise_html(rendered.html) == _read(name, "html")


@pytest.mark.parametrize("case", CASES["invalid"], ids=lambda c: c["name"])
def test_we_reject_what_ts_rejects(registry: Registry, case: dict[str, Any]) -> None:
    with pytest.raises(InvalidDataError) as exc:
        _compose(registry, case["kind"], case["data"])
    assert exc.value.status_code == 422


def test_ts_verdicts_cover_every_invalid_case() -> None:
    assert set(VERDICTS) == {c["name"] for c in CASES["invalid"]}
    assert set(VERDICTS.values()) == {"rejected", "accepted"}


def test_normalise_html_rules() -> None:
    assert normalise_html("a&#34;b") == "a&quot;b"
    assert normalise_html("<td>\n  <tr>") == "<td><tr>"
    assert normalise_html("</a>\n<span>") == "</a><span>"
    assert normalise_html("</a> <span>") == "</a> <span>"  # a space-only gap is content
    assert normalise_html("<b>x \n y</b>") == "<b>x \n y</b>"  # text is untouched
    assert normalise_html("&amp;&#39;") == "&amp;&#39;"


def test_ts_reference_is_synthetic() -> None:
    blob = (TS_DIR / "cases.json").read_text("utf-8")
    assert not re.findall(r"[\w.+-]+@(?!example\.test)[\w.-]+", blob)
    for case in CASES["valid"]:
        assert re.fullmatch(r"00000000-0000-4000-8000-[0-9]{12}", case["data"]["event"]["id"])
    # A token-like run is the sentinel `deadbeef` repeated (any case; cut or extended by a character
    # for the invalid cases), never a real key (consult R8).
    sentinel = "deadbeef" * 20
    for path in TS_DIR.glob("*"):
        for run in re.findall(r"[0-9a-fA-F]{60,}", path.read_text("utf-8")):
            assert sentinel.startswith(run.lower()), path.name
    for path in TS_DIR.glob("*.html"):
        assert not re.search(
            r"https?://(?!calechip\.example\.test|mmlabs\.online|fonts\.googleapis)",
            path.read_text("utf-8"),
        )
