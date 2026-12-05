# ruff: noqa: RUF001  (en dash and look-alike characters are the point here)
"""calechip date and link helpers (ports of `template.ts` `formatEventDates` and friends)."""

import json
from datetime import date
from pathlib import Path

import pytest

from app.registry.calechip_format import event_links, format_event_dates, format_event_weekdays

URL = "https://calechip.example.test"
TS_DIR = Path(__file__).resolve().parent / "golden" / "calechip_ts"


def _d(value: str) -> date:
    return date.fromisoformat(value)


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2026-10-12", "2026-10-12", "12 Oct 2026"),
        ("2026-10-12", "2026-10-14", "12–14 Oct 2026"),
        ("2026-10-30", "2026-11-02", "30 Oct – 2 Nov 2026"),
        ("2026-12-30", "2027-01-02", "30 Dec 2026 – 2 Jan 2027"),
        ("2026-01-05", "2026-01-05", "5 Jan 2026"),
    ],
)
def test_format_dates_branches(start: str, end: str, expected: str) -> None:
    assert format_event_dates(_d(start), _d(end)) == expected


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("2026-10-12", "2026-10-12", "Monday"),
        ("2026-12-06", "2026-12-06", "Sunday"),
        ("2026-10-12", "2026-10-14", "Mon – Wed"),
        ("2026-12-30", "2027-01-02", "Wed – Sat"),
        ("2028-02-29", "2028-02-29", "Tuesday"),
        ("2026-12-05", "2026-12-06", "Sat – Sun"),
    ],
)
def test_weekdays(start: str, end: str, expected: str) -> None:
    assert format_event_weekdays(_d(start), _d(end)) == expected


def test_dates_match_ts_table() -> None:
    pairs = json.loads((TS_DIR / "dates.json").read_text("utf-8"))
    assert len(pairs) >= 35
    for row in pairs:
        start, end = _d(row["start"]), _d(row["end"])
        assert format_event_dates(start, end) == row["dates"], row
        assert format_event_weekdays(start, end) == row["weekdays"], row


def test_event_links_with_org() -> None:
    assert event_links("acme-test", "e-1", URL) == {
        "button_url": f"{URL}/acme-test/events/e-1",
        "profile_url": f"{URL}/acme-test/profile",
    }


def test_event_links_without_org() -> None:
    assert event_links(None, "e-1", URL) == {
        "button_url": f"{URL}/events/e-1",
        "profile_url": f"{URL}/profile",
    }


def test_event_links_encode_segments() -> None:
    links = event_links("a/b?c", "x/y?z#!*'()", URL)
    assert links["button_url"] == f"{URL}/a%2Fb%3Fc/events/x%2Fy%3Fz%23%21%2A%27%28%29"
    assert links["profile_url"] == f"{URL}/a%2Fb%3Fc/profile"
