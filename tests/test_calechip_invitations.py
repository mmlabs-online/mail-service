# ruff: noqa: RUF001  (a fullwidth digit is the point of one case)
"""calechip invitation mails (MAIL-007b): registration, 422s, guest link, R1 leaks, goldens."""

import copy
import logging
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import StringConstraints, ValidationError

from app.core.errors import InvalidDataError
from app.delivery.mail import OutboundMail
from app.delivery.transports import ConsoleTransport
from app.mail.identifier import IDENTIFIER
from app.mail.types import Priority, RenderedMail
from app.main import create_app
from app.registry import ALL_TYPES, Registry, build_registry
from app.registry.calechip import (
    TYPES,
    CalechipInvitationGuestData,
    CalechipInvitationMemberData,
    guest_context,
)
from app.render.compose import compose
from app.render.env import TEMPLATES_DIR, Renderer
from app.render.message import build_email
from tests.conftest import ORIGINS, make_settings
from tests.golden_helper import assert_golden

GUEST_TYPE = "CALECHIP_INVITATION_GUEST"
MEMBER_TYPE = "CALECHIP_INVITATION_MEMBER"
BOTH = [GUEST_TYPE, MEMBER_TYPE]
GUEST = "deadbeef" * 8
EVENT: dict[str, Any] = {
    "id": "00000000-0000-4000-8000-000000000001",
    "name": "Họp nhóm quý 4",
    "start_date": "2026-10-12",
    "end_date": "2026-10-14",
    "location": "Phòng 3.1, Quận 1",
}
GUEST_DATA: dict[str, Any] = {"inviter_name": "Trần Văn Bình", "event": EVENT, "guest_token": GUEST}
MEMBER_DATA: dict[str, Any] = {
    "inviter_name": "Trần Văn Bình",
    "recipient_name": "Nguyễn Thị Ánh",
    "org_code": "acme-test",
    "event": EVENT,
}
DATA = {GUEST_TYPE: GUEST_DATA, MEMBER_TYPE: MEMBER_DATA}
URL = "https://calechip.example.test"


@pytest.fixture(scope="module")
def registry() -> Registry:
    return build_registry()


def _with(base: dict[str, Any], **changes: Any) -> dict[str, Any]:
    data = copy.deepcopy(base)
    data.update(changes)
    return data


def _without(base: dict[str, Any], *keys: str) -> dict[str, Any]:
    data = copy.deepcopy(base)
    for key in keys:
        del data[key]
    return data


def _compose(registry: Registry, type_name: str, data: dict[str, Any], **kw: Any) -> RenderedMail:
    kw.setdefault("origins", ORIGINS)
    return compose(registry, caller_app="calechip", type_name=type_name, data=data, **kw)


def _reasons(registry: Registry, type_name: str, data: dict[str, Any]) -> list[tuple[str, str]]:
    with pytest.raises(InvalidDataError) as exc:
        _compose(registry, type_name, data)
    return [(d["field"], d["reason"]) for d in exc.value.details]


def _api(registry: Registry) -> AsyncClient:
    app = create_app(make_settings(mail_app_origins=ORIGINS), registry=registry)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@contextmanager
def _debug(caplog: pytest.LogCaptureFixture) -> Iterator[None]:
    """DEBUG on the root and on `app`: `create_app` pins the `app` logger to INFO."""
    with caplog.at_level(logging.DEBUG), caplog.at_level(logging.DEBUG, logger="app"):
        yield


def _assert_absent(caplog: pytest.LogCaptureFixture, *needles: str) -> None:
    """No needle in any record's message, args, exception text, exception message or the text."""
    for record in caplog.records:
        haystacks = [record.getMessage(), repr(record.args), record.exc_text or ""]
        if record.exc_info and record.exc_info[1] is not None:
            haystacks.append(str(record.exc_info[1]))
        for needle in needles:
            assert all(needle not in h for h in haystacks), record.name
    for needle in needles:
        assert needle not in caplog.text


# --- registration and goldens ---------------------------------------------------------------


def test_registered(registry: Registry) -> None:
    by_name = {t.name: t for t in ALL_TYPES}
    for name in BOTH:
        mail_type = registry.get(name)
        assert mail_type is not None and by_name[name] is mail_type
        assert (mail_type.app, mail_type.layout, mail_type.priority) == (
            "calechip",
            "calechip",
            Priority.NORMAL,
        )
        assert mail_type.link_fields == ()
        assert mail_type.context is not None
        assert name in [t.name for t in registry.for_app("calechip")]
    assert registry.get(GUEST_TYPE).context is guest_context  # type: ignore[union-attr]
    assert {t.name for t in TYPES} >= set(BOTH)


@pytest.mark.parametrize("name", BOTH)
def test_golden(registry: Registry, name: str) -> None:
    assert_golden(name, _compose(registry, name, DATA[name]))


# --- 422s ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        (GUEST.upper(), "string_pattern_mismatch"),
        (GUEST[:-1], "string_pattern_mismatch"),
        (GUEST + "0", "string_too_long"),
        (GUEST + "\n", "string_too_long"),
        (GUEST + " ", "string_too_long"),
        (" " + GUEST, "string_too_long"),
        (GUEST[:-1] + "\n", "string_pattern_mismatch"),
        (GUEST[:-1] + " ", "string_pattern_mismatch"),
        ("０" * 64, "string_pattern_mismatch"),
        ("", "string_pattern_mismatch"),
        (None, "string_type"),
        (123, "string_type"),
    ],
    ids=[
        "uppercase",
        "63",
        "65",
        "64_newline",
        "64_space",
        "space_64",
        "63_newline",
        "63_space",
        "fullwidth",
        "empty",
        "none",
        "int",
    ],
)
def test_bad_guest_token_422(registry: Registry, value: object, reason: str) -> None:
    assert _reasons(registry, GUEST_TYPE, _with(GUEST_DATA, guest_token=value)) == [
        ("data.guest_token", reason)
    ]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("org_code", None),
        ("org_code", "acme-test"),
        ("recipient_name", None),
        ("recipient_name", "X"),
        ("kind", "invitation_guest"),
        ("to", "r@example.test"),
        ("invitation_id", "x"),
        ("app_url", "https://evil.test"),
    ],
)
def test_guest_extra_keys_422(registry: Registry, key: str, value: object) -> None:
    assert _reasons(registry, GUEST_TYPE, _with(GUEST_DATA, **{key: value})) == [
        ("data", "extra_forbidden")
    ]


@pytest.mark.parametrize("value", [None, GUEST])
def test_member_guest_token_422(registry: Registry, value: object) -> None:
    assert _reasons(registry, MEMBER_TYPE, _with(MEMBER_DATA, guest_token=value)) == [
        ("data", "extra_forbidden")
    ]
    with pytest.raises(ValidationError) as exc:
        CalechipInvitationMemberData.model_validate(_with(MEMBER_DATA, guest_token=value))
    assert [(e["type"], e["loc"]) for e in exc.value.errors()] == [
        ("extra_forbidden", ("guest_token",))
    ]


@pytest.mark.parametrize("value", ["", "   "])
def test_blank_names_422(registry: Registry, value: str) -> None:
    cases = [
        (GUEST_TYPE, _with(GUEST_DATA, inviter_name=value)),
        (MEMBER_TYPE, _with(MEMBER_DATA, inviter_name=value)),
        (MEMBER_TYPE, _with(MEMBER_DATA, recipient_name=value)),
    ]
    for type_name, data in cases:
        reasons = _reasons(registry, type_name, data)
        assert reasons and reasons[0][1] in {"string_too_short", "blank_text"}


@pytest.mark.parametrize(
    ("type_name", "key"),
    [(GUEST_TYPE, k) for k in ("guest_token", "inviter_name", "event")]
    + [(MEMBER_TYPE, k) for k in ("inviter_name", "recipient_name", "event")],
)
def test_missing_required_422(registry: Registry, type_name: str, key: str) -> None:
    assert _reasons(registry, type_name, _without(DATA[type_name], key)) == [
        (f"data.{key}", "missing")
    ]


def test_member_org_code(registry: Registry) -> None:
    for data in (_with(MEMBER_DATA, org_code=None), _without(MEMBER_DATA, "org_code")):
        html = _compose(registry, MEMBER_TYPE, data).html
        assert f'href="{URL}/events/{EVENT["id"]}"' in html
        assert f'href="{URL}/profile"' in html
    assert _reasons(registry, MEMBER_TYPE, _with(MEMBER_DATA, org_code="Acme"))[0] == (
        "data.org_code",
        "string_pattern_mismatch",
    )


@pytest.mark.parametrize(
    ("type_name", "field"),
    [(GUEST_TYPE, "inviter_name"), (MEMBER_TYPE, "inviter_name"), (MEMBER_TYPE, "recipient_name")],
    ids=["guest-inviter_name", "member-inviter_name", "member-recipient_name"],
)
def test_name_caps_422(registry: Registry, type_name: str, field: str) -> None:
    assert _compose(registry, type_name, _with(DATA[type_name], **{field: "x" * 200})).subject
    reasons = _reasons(registry, type_name, _with(DATA[type_name], **{field: "x" * 201}))
    assert reasons[0] == (f"data.{field}", "string_too_long")


def test_looser_than_ts_documented(registry: Registry) -> None:
    """Allowed diff 10: TS needs `recipientName: null` / `guestToken: null`; we need no key.

    The fixtures deliberately omit `recipient_name` (guest) and `guest_token` (member).
    """
    assert _compose(registry, GUEST_TYPE, GUEST_DATA).html
    assert _compose(registry, MEMBER_TYPE, MEMBER_DATA).html


# --- rendering -------------------------------------------------------------------------------


@pytest.mark.parametrize("org", ["acme-test", None])
def test_member_is_event_invited_word_for_word(registry: Registry, org: str | None) -> None:
    member = _compose(registry, MEMBER_TYPE, _with(MEMBER_DATA, org_code=org))
    invited = _compose(
        registry,
        "CALECHIP_EVENT_INVITED",
        {
            "recipient_name": MEMBER_DATA["recipient_name"],
            "actor_name": MEMBER_DATA["inviter_name"],
            "org_code": org,
            "event": EVENT,
        },
    )
    assert (member.subject, member.html, member.text) == (
        invited.subject,
        invited.html,
        invited.text,
    )


def test_guest_context_keys_exact() -> None:
    model = CalechipInvitationGuestData.model_validate(GUEST_DATA)
    assert guest_context(model, URL).keys() == {
        "logo_url",
        "product_url",
        "button_url",
        "dates",
        "weekdays",
    }


def test_guest_button_url(registry: Registry) -> None:
    rendered = _compose(registry, GUEST_TYPE, GUEST_DATA)
    assert f'href="{URL}/guest/{GUEST}"' in rendered.html
    assert f"View & register: {URL}/guest/{GUEST}" in rendered.text
    other = _compose(
        registry, GUEST_TYPE, GUEST_DATA, origins={"calechip": ["https://first.example.test"]}
    )
    assert f'href="https://first.example.test/guest/{GUEST}"' in other.html
    assert URL not in other.html


def test_guest_context_quotes_token() -> None:
    model = CalechipInvitationGuestData.model_construct(
        inviter_name="x", event=None, guest_token="a/b?c"
    )
    model.__dict__["event"] = CalechipInvitationGuestData.model_validate(GUEST_DATA).event
    assert guest_context(model, URL)["button_url"] == f"{URL}/guest/a%2Fb%3Fc"


def test_guest_has_no_member_links(registry: Registry) -> None:
    rendered = _compose(registry, GUEST_TYPE, GUEST_DATA)
    for body in (rendered.html, rendered.text):
        assert "/profile" not in body
        assert "/events/" not in body
        assert "Profile" not in body
    assert "Hi there," in rendered.html


def test_guest_footer_escaped(registry: Registry) -> None:
    name = "<b>&\"'"
    rendered = _compose(registry, GUEST_TYPE, _with(GUEST_DATA, inviter_name=name))
    footer = "You got this email because "
    assert footer + "&lt;b&gt;&amp;&#34;&#39; invited you to an event on CaleChip." in rendered.html
    assert "<b>" not in rendered.html
    assert f"{footer}{name} invited you to an event on CaleChip." in rendered.text


# --- the token never leaks (R1) --------------------------------------------------------------


def test_token_in_bodies_not_subject(registry: Registry) -> None:
    rendered = _compose(registry, GUEST_TYPE, GUEST_DATA)
    assert GUEST in rendered.html and GUEST in rendered.text
    assert GUEST not in rendered.subject


def test_token_not_in_repr(registry: Registry) -> None:
    model = CalechipInvitationGuestData.model_validate(GUEST_DATA)
    rendered = _compose(registry, GUEST_TYPE, GUEST_DATA)
    mail = OutboundMail(
        id="m1",
        type=GUEST_TYPE,
        app="calechip",
        priority="normal",
        to="r@example.test",
        message=build_email(rendered, to="r@example.test"),
    )
    for obj in (model, rendered, mail):
        assert GUEST not in repr(obj)
        assert GUEST not in str(obj)


def test_token_excluded_from_dump() -> None:
    model = CalechipInvitationGuestData.model_validate(GUEST_DATA)
    assert "guest_token" not in model.model_dump()
    assert GUEST not in model.model_dump_json()
    assert model.guest_token == GUEST


def test_no_leak_compose(registry: Registry, caplog: pytest.LogCaptureFixture) -> None:
    token = secrets.token_hex(32)
    with _debug(caplog):
        _compose(registry, GUEST_TYPE, _with(GUEST_DATA, guest_token=token))
    _assert_absent(caplog, token, f"/guest/{token}")


async def test_no_leak_preview_200(registry: Registry, caplog: pytest.LogCaptureFixture) -> None:
    token = secrets.token_hex(32)
    body = {"type": GUEST_TYPE, "data": _with(GUEST_DATA, guest_token=token)}
    with _debug(caplog):
        async with _api(registry) as c:
            r = await c.post("/v1/preview", headers={"X-Mail-App": "calechip"}, json=body)
    assert r.status_code == 200
    assert token in r.json()["html"] and token in r.json()["text"]
    assert token not in r.json()["subject"]
    assert all(token not in f"{k}{v}" for k, v in r.headers.items())
    _assert_absent(caplog, token)


async def test_no_leak_bad_token_422(registry: Registry, caplog: pytest.LogCaptureFixture) -> None:
    token = secrets.token_hex(32)
    for bad in (token.upper(), token + "\n"):
        data = _with(GUEST_DATA, guest_token=bad)
        needles = (token, bad, token.upper())
        with _debug(caplog):
            with pytest.raises(InvalidDataError) as exc:
                _compose(registry, GUEST_TYPE, data)
            async with _api(registry) as c:
                r = await c.post(
                    "/v1/preview",
                    headers={"X-Mail-App": "calechip"},
                    json={"type": GUEST_TYPE, "data": data},
                )
        assert r.status_code == 422
        for needle in needles:
            assert needle not in str(exc.value.details)
            assert needle not in str(exc.value)
            assert needle not in r.text
            assert all(needle not in f"{k}{v}" for k, v in r.headers.items())
        _assert_absent(caplog, *needles)


async def test_no_leak_render_exception(
    registry: Registry, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = secrets.token_hex(32)

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError(token)

    monkeypatch.setattr(Renderer, "render", boom)
    body = {"type": GUEST_TYPE, "data": _with(GUEST_DATA, guest_token=token)}
    with _debug(caplog):
        async with _api(registry) as c:
            r = await c.post("/v1/preview", headers={"X-Mail-App": "calechip"}, json=body)
    assert r.status_code == 500
    assert token not in r.text
    assert all(token not in f"{k}{v}" for k, v in r.headers.items())
    assert any("unhandled_exception" in rec.getMessage() for rec in caplog.records)
    _assert_absent(caplog, token)


async def test_no_leak_console_transport(
    registry: Registry, caplog: pytest.LogCaptureFixture
) -> None:
    token = secrets.token_hex(32)
    rendered = _compose(registry, GUEST_TYPE, _with(GUEST_DATA, guest_token=token))
    mail = OutboundMail(
        id="m1",
        type=GUEST_TYPE,
        app="calechip",
        priority="normal",
        to="r@example.test",
        message=build_email(rendered, to="r@example.test"),
    )
    with _debug(caplog):
        await ConsoleTransport().send(mail)
    assert caplog.records
    _assert_absent(caplog, token, "r@example.test")


# --- static guards (R2) ----------------------------------------------------------------------


def test_templates_never_name_token() -> None:
    for path in TEMPLATES_DIR.rglob("*.j2"):
        source = path.read_text("utf-8")
        assert "guest_token" not in source, path.name
        assert "guest/" not in source, path.name


def test_guest_subject_source_clean() -> None:
    subject = next(t for t in TYPES if t.name == GUEST_TYPE).subject
    assert "_computed" not in subject and "guest_token" not in subject


def test_data_models_are_the_registered_ones(registry: Registry) -> None:
    assert registry.get(GUEST_TYPE).data is CalechipInvitationGuestData  # type: ignore[union-attr]
    assert registry.get(MEMBER_TYPE).data is CalechipInvitationMemberData  # type: ignore[union-attr]


def test_golden_files_are_committed_and_use_the_sentinel() -> None:
    golden = Path(__file__).resolve().parent / "golden"
    html = (golden / f"{GUEST_TYPE}.html").read_text("utf-8")
    assert f"/guest/{GUEST}" in html


def test_guest_token_metadata_pinned() -> None:
    """The field carries exactly the constraint and the marker: nothing can rewrite the token."""
    metadata = CalechipInvitationGuestData.model_fields["guest_token"].metadata
    assert [type(m) for m in metadata] == [StringConstraints, type(IDENTIFIER)]
    assert metadata[0].pattern == r"^[0-9a-f]{64}$"
    assert metadata[0].max_length == 64
