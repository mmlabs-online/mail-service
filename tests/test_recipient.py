import pytest

from app.api.recipient import strict_recipient


@pytest.mark.parametrize(
    "value", ["an@example.com", "a.b+c@sub.example.co", "x@xn--bcher-kva.ch", "a" * 64 + "@x.io"]
)
def test_valid(value: str) -> None:
    assert strict_recipient(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "a@x.com, b@y.com",
        "Bob <a@x.com>",
        "a@x.com\r\nBcc: c@y.com",
        "a@x.com​",
        "a@bücher.ch",
        "ä@x.com",
        "a@[1.2.3.4]",
        "a@1.2.3.4",
        "a@x.123",
        "a@localhost",
        "a@x..com",
        "a@-x.com",
        "a@x-.com",
        "a@x.com.",
        "(c)a@x.com",
        '"a b"@x.com',
        "a" * 65 + "@x.com",
        "a@" + "x" * 63 + "." + "y" * 63 + "." + "z" * 63 + "." + "w" * 63 + ".com",
        "",
        "a@@x.com",
        "@x.com",
        "a@" + "x" * 64 + ".com",
        "a b@x.com",
    ],
)
def test_invalid(value: str) -> None:
    with pytest.raises(ValueError, match=r"^invalid recipient$"):
        strict_recipient(value)


def test_total_length_boundary() -> None:
    tail = "@" + "x" * 63 + "." + "y" * 63 + "." + "z" * 63 + ".com"
    ok = "a" * (254 - len(tail)) + tail
    assert len(ok) == 254
    assert strict_recipient(ok) == ok
    with pytest.raises(ValueError):
        strict_recipient("a" + ok)


def test_error_text_fixed() -> None:
    secret = "SentinelZq81 <a@x.com>"
    with pytest.raises(ValueError) as info:
        strict_recipient(secret)
    assert str(info.value) == "invalid recipient"
    assert info.value.__cause__ is None
    assert info.value.__context__ is None
