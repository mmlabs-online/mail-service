import re

import pytest

from app.delivery.ids import msgid_domain, new_message_id


def test_new_message_id_format() -> None:
    first, second = new_message_id(), new_message_id()
    assert re.fullmatch(r"msg_[0-9a-f]{32}", first)
    assert first != second


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("a@mmlabs.online", "mmlabs.online"),
        ("A@MMLabs.Online", "mmlabs.online"),
        (None, "localhost"),
        ("", "localhost"),
        ("no-at", "localhost"),
        ("a@", "localhost"),
        ("a@bad domain", "localhost"),
        ("a@xn--ü.vn", "localhost"),
        ("a@<x>.test", "localhost"),
        ("mmlabs <noreply@x.com>", "x.com"),
        ("a@localhost", "localhost"),
        ("a@intranet", "localhost"),
        ("a@x\\y.com", "localhost"),
    ],
)
def test_msgid_domain(value: str | None, expected: str) -> None:
    assert msgid_domain(value) == expected
