# ruff: noqa: RUF001, RUF002  (en dash and look-alike characters are the point here)
"""Pure helpers for the calechip mails (no Jinja): dates, weekdays and links.

Ports `formatEventDates`, `formatEventWeekdays` and the link building of calechip's
`send-event-email/template.ts`. Links are built here with `quote(safe="")` (R4), never with
Jinja's `|urlencode`, which keeps `/` and escapes `!*'()`.
"""

from datetime import date
from typing import Final
from urllib.parse import quote

MONTHS: Final = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
WEEKDAYS: Final = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
WEEKDAYS_LONG: Final = (
    "Sunday",
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
)
EN_DASH: Final = "–"


def _dow(day: date) -> int:
    """Sunday = 0, as in JavaScript's `getUTCDay` (`date.weekday()` has Monday = 0)."""
    return (day.weekday() + 1) % 7


def format_event_dates(start: date, end: date) -> str:
    """`12 Oct 2026`, `12–14 Oct 2026`, `30 Oct – 2 Nov 2026`, `30 Dec 2026 – 2 Jan 2027`.

    English month abbreviations (no `strftime`: it depends on the locale), never zero-padded.
    """
    if start.year != end.year:
        return (
            f"{start.day} {MONTHS[start.month - 1]} {start.year} {EN_DASH} "
            f"{end.day} {MONTHS[end.month - 1]} {end.year}"
        )
    if start.month != end.month:
        return (
            f"{start.day} {MONTHS[start.month - 1]} {EN_DASH} "
            f"{end.day} {MONTHS[end.month - 1]} {end.year}"
        )
    if start.day != end.day:
        return f"{start.day}{EN_DASH}{end.day} {MONTHS[end.month - 1]} {end.year}"
    return f"{start.day} {MONTHS[start.month - 1]} {start.year}"


def format_event_weekdays(start: date, end: date) -> str:
    """`Monday` for one day, `Mon – Wed` for a range."""
    if start == end:
        return WEEKDAYS_LONG[_dow(start)]
    return f"{WEEKDAYS[_dow(start)]} {EN_DASH} {WEEKDAYS[_dow(end)]}"


def event_links(org_code: str | None, event_id: str, url: str) -> dict[str, str]:
    """The event button and the Profile link: `{url}/{org_code}/...` for a member, else `{url}/...`.

    `url` is the app URL without a trailing slash. Both segments are percent-encoded; the
    validated data never needs it, so this is defence in depth.
    """
    base = f"{url}/{quote(org_code, safe='')}" if org_code is not None else url
    return {
        "button_url": f"{base}/events/{quote(event_id, safe='')}",
        "profile_url": f"{base}/profile",
    }
