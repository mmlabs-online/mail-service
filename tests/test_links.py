import pytest
from pydantic import BaseModel, HttpUrl

from app.render.links import check_links

OK = "https://calechip.mmlabs.online"
ORIGINS = [OK]


class _Inner(BaseModel):
    link: HttpUrl | None = None


class _M(BaseModel):
    link: HttpUrl | None = None
    event: _Inner = _Inner()


@pytest.mark.parametrize(
    ("url", "origins", "allowed"),
    [
        (f"{OK}/a/b?x=1", ORIGINS, True),
        ("https://calechip.mmlabs.online:443/x", ORIGINS, True),
        ("https://CALECHIP.mmlabs.online/x", ORIGINS, True),
        ("https://calechip.mmlabs.online.evil.com/x", ORIGINS, False),
        ("https://calechip.mmlabs.online@evil.com/x", ORIGINS, False),
        ("https://u:p@calechip.mmlabs.online/x", ORIGINS, False),
        ("http://calechip.mmlabs.online/x", ORIGINS, False),
        ("https://calechip.mmlabs.online:8443/x", ORIGINS, False),
        ("https://other.mmlabs.online/x", ORIGINS, False),
        (f"{OK}/x", [], False),
    ],
)
def test_check_links(url: str, origins: list[str], allowed: bool) -> None:
    result = check_links(_M(link=url), ["link"], origins)  # type: ignore[arg-type]
    assert (result == []) is allowed
    if not allowed:
        assert result == ["data.link"]


def test_none_optional_link_skipped() -> None:
    assert check_links(_M(), ["link"], ORIGINS) == []


def test_nested_link() -> None:
    good = _M(event=_Inner(link=f"{OK}/e"))  # type: ignore[arg-type]
    bad = _M(event=_Inner(link="https://evil.example/e"))  # type: ignore[arg-type]
    assert check_links(good, ["event.link"], ORIGINS) == []
    assert check_links(bad, ["event.link"], ORIGINS) == ["data.event.link"]
