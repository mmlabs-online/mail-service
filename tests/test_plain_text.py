import unicodedata

import pytest
from pydantic import BaseModel, Field, ValidationError

from app.mail.text import PlainText


class _M(BaseModel):
    v: PlainText = Field(max_length=200)


class _Opt(BaseModel):
    v: PlainText | None = Field(default=None, max_length=5)


ACCEPTED = [
    "Nguyễn Thị Ánh",
    "Đặng Nguyễn Thị Ánh",
    "Nguye\u0302\u0303n Thi\u0323 A\u0301nh",  # decomposed Vietnamese
    "v1.2",
    "9.00",
    "3.5",
    "…",
    "J.R.R. Tolkien",
    "e.g. this",
    "St. Louis",
    "U.S.A.",
    "Note: hello",
    "9:00",
    "Data: x",
    "a @ b",
    "a = b?",
    "@handle",
    "hxxp evil[.]com",
    '<script>alert(1)</script> & "quoted"',
]

REJECTED = [
    "https://evil.example/reset",
    "hxxps://x",
    "evil.example",
    "EVIL.COM",
    "www.evil",
    "a@b",
    "user@host.vn",
    "evil\uff0ecom",
    "evil\u3002com",
    "evil\u200b.com",
    "\u202eabc",
    "x\r\nBcc: y",
    "line1\nline2",
    "a\tb",
    "a\u2028b",
    "192.168.1.1",
    "mailto:x",
    "javascript:alert(1)",
    "Node.js",
    "ASP.NET",
    "meet.google.com/abc",
    "ví-dụ.vn",
    "xn--80ak6aa92e.com",
    "evil\u034f.com",  # CGJ
    "evil\ufe0f.com",  # VS16
    "evil\u180b.com",  # Mongolian free variation selector
    "evil.c\ufe0fom",
    "evil.c\u0336om",  # combining long stroke overlay
    "=?utf-8?q?evil=2Eexample?=",
    "=?utf-8?b?AA==?=",
    "Laptop =?utf-8?q?x?= 1",
    "skype:someone",
    "callto:123",
    "intent://x",
    "ws:x",
    "wss:x",
    "sip:x",
    "xmpp:x",
    # Default_Ignorable outside a domain: only the explicit range check catches these.
    "a\u3164b",  # Hangul filler (Lo)
    "a\u115fb",  # Hangul choseong filler (Lo)
    "a\U000e0100b",  # variation selector supplement (Mn)
    "a\ufe0fb",  # VS16 (Mn)
    "a\u180bb",  # Mongolian free variation selector (Mn)
    # Unassigned (Cn) code points, outside the explicit ranges.
    "a\U000e0080b",
    "a\u2065b",
]


@pytest.mark.parametrize("value", ACCEPTED)
def test_plain_text_accepts(value: str) -> None:
    assert _M(v=value).v == unicodedata.normalize("NFKC", value)  # "…" is stored as "..."


@pytest.mark.parametrize("value", REJECTED)
def test_plain_text_rejects(value: str) -> None:
    with pytest.raises(ValidationError) as exc:
        _M(v=value)
    assert [e["type"] for e in exc.value.errors()] == ["plain_text_link"]


def test_plain_text_nfkc_and_strip() -> None:
    assert _M(v="  \uff21\uff22\uff23  ").v == "ABC"


def test_plain_text_error_has_no_value() -> None:
    sentinel = "SENTINEL-do-not-leak-b41d.example"
    with pytest.raises(ValidationError) as exc:
        _M(v=sentinel)
    errors = exc.value.errors(include_input=False)
    assert sentinel not in str(errors)
    assert "Plain text only" in errors[0]["msg"]


def test_plain_text_schema_marker() -> None:
    props = _M.model_json_schema()["properties"]["v"]
    assert props["maxLength"] == 200
    assert props["x-plain-text"] is True
    optional = _Opt.model_json_schema()["properties"]["v"]["anyOf"][0]
    assert optional["maxLength"] == 5
    assert optional["x-plain-text"] is True


def test_plain_text_max_length_after_nfkc() -> None:
    class _Five(BaseModel):
        v: PlainText = Field(max_length=5)

    with pytest.raises(ValidationError) as exc:
        _Five(v="\ufdfa" * 5)  # NFKC expands each to 18 characters
    assert [e["type"] for e in exc.value.errors()] == ["string_too_long"]
