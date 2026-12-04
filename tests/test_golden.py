from pathlib import Path

import pytest

from app.mail.types import RenderedMail
from app.registry import Registry
from app.render.compose import compose
from tests.conftest import ORIGINS
from tests.golden_helper import assert_golden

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
