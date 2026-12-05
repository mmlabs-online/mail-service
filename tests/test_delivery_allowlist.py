from email.message import EmailMessage

import pytest

from app.delivery.allowlist import AllowlistTransport, RecipientNotAllowed, recipient_allowed
from app.delivery.errors import MailDeliveryError
from app.delivery.mail import OutboundMail
from tests.test_delivery_dispatcher import FakeTransport, _mail

ALLOWLIST = frozenset({"a@x.com", "k@x.com"})


@pytest.mark.parametrize(
    ("to", "expected"),
    [
        ("a@x.com", True),
        ("A@X.COM", True),
        ("\u212a@x.com", False),  # Kelvin sign: proves `isascii()` runs before `lower()`
        ("a@x.co\u0441", False),  # Cyrillic es
        ("a+t@x.com", False),
        ("a@sub.x.com", False),
        ("b@x.com", False),
    ],
    ids=["exact", "case", "kelvin", "cyrillic", "plus_tag", "subdomain", "other"],
)
def test_recipient_allowed(to: str, expected: bool) -> None:
    assert recipient_allowed(to, ALLOWLIST) is expected


def test_empty_allowlist_matches_nothing() -> None:
    assert recipient_allowed("a@x.com", frozenset()) is False


async def test_comment_form_matches_envelope() -> None:
    inner = FakeTransport()
    msg = EmailMessage()
    msg.set_content("x")
    mail = OutboundMail(
        id="m1", type="T", app="app", priority="normal", to="a(c)@x.com", message=msg
    )
    assert recipient_allowed(mail.to, ALLOWLIST)
    seen: list[str] = []

    class Spy:
        async def send(self, m: OutboundMail) -> None:
            seen.append(m.to)

    await AllowlistTransport(Spy(), ALLOWLIST).send(mail)
    assert seen == ["a@x.com"]
    assert inner.calls == []


async def test_allowlist_transport_blocks_before_inner() -> None:
    inner = FakeTransport()
    wrapper = AllowlistTransport(inner, frozenset({"other@example.com"}))
    mail = _mail()
    with pytest.raises(RecipientNotAllowed):
        await wrapper.send(mail)
    assert inner.calls == []
    assert mail.message["To"] is None
    assert mail.message["From"] is None
    await AllowlistTransport(inner, frozenset({mail.to.lower()})).send(mail)
    assert len(inner.calls) == 1


def test_recipient_not_allowed_shape() -> None:
    assert str(RecipientNotAllowed()) == "recipient not allowed"
    assert not issubclass(RecipientNotAllowed, MailDeliveryError)
