from dataclasses import replace
from pathlib import Path

import pytest

from app.mail.types import RenderedMail
from app.registry import Registry
from app.render.compose import compose
from tests.conftest import ORIGINS
from tests.golden_helper import assert_golden, assert_upstream_parity

INPUT = {
    "recipient_name": "Nguyễn Thị Ánh",
    "note": '<script>alert(1)</script> & "quoted"',
    "starts_at": "2026-12-04T09:00:00+07:00",
    "link": "https://simap.example.test/devices/23",
    "org_name": None,
}


def _render(reg: Registry, app: str) -> RenderedMail:
    data = {**INPUT, "link": f"https://{app}.example.test/devices/23"}
    if app == "calechip":
        data["org_name"] = "mmlabs"
    return compose(
        reg, caller_app=app, type_name=f"{app.upper()}_EXAMPLE_NOTICE", data=data, origins=ORIGINS
    )


def test_golden_example_mmlabs(example_registry: Registry) -> None:
    assert_golden("SIMAP_EXAMPLE_NOTICE", _render(example_registry, "simap"))


def test_golden_example_calechip(example_registry: Registry) -> None:
    assert_golden("CALECHIP_EXAMPLE_NOTICE", _render(example_registry, "calechip"))


def test_golden_missing_snapshot_fails(
    example_registry: Registry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("UPDATE_GOLDEN", raising=False)
    with pytest.raises(AssertionError, match="missing golden"):
        assert_golden("SIMAP_EXAMPLE_NOTICE", _render(example_registry, "simap"), tmp_path)


def _snapshots(directory: Path, rendered: RenderedMail) -> None:
    for suffix, attr in (("subject.txt", "subject"), ("html", "html"), ("txt", "text")):
        (directory / f"X.{suffix}").write_text(getattr(rendered, attr), encoding="utf-8")


def test_upstream_parity_ignores_update_golden(
    example_registry: Registry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = _render(example_registry, "simap")
    _snapshots(tmp_path, good)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    monkeypatch.setenv("UPDATE_GOLDEN", "1")
    changed = replace(good, text=good.text + "drift")
    with pytest.raises(AssertionError, match="upstream parity mismatch"):
        assert_upstream_parity("X", changed, tmp_path)
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_upstream_parity_missing_snapshot_never_created(
    example_registry: Registry, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("UPDATE_GOLDEN", "1")
    with pytest.raises(AssertionError, match="missing upstream snapshot"):
        assert_upstream_parity("X", _render(example_registry, "simap"), tmp_path)
    assert list(tmp_path.iterdir()) == []
