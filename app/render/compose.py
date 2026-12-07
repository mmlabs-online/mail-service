"""validate -> link check -> render: the pipeline enqueue (MAIL-004) and preview call."""

import logging
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import ValidationError

from app.core.errors import (
    RETRY_AFTER_SECONDS,
    InvalidDataError,
    LinkNotAllowedError,
    ServiceUnavailableError,
    TypeNotAllowedError,
    UnknownTypeError,
    safe_loc,
)
from app.mail.types import RenderedMail
from app.registry.model import Registry
from app.render.assets import inline_parts
from app.render.links import app_url, check_links

logger = logging.getLogger(__name__)


def compose(
    registry: Registry,
    *,
    caller_app: str,
    type_name: str,
    data: Mapping[str, Any],
    origins: Mapping[str, Sequence[str]],
) -> RenderedMail:
    mail_type = registry.get(type_name)
    if mail_type is None:
        raise UnknownTypeError
    if mail_type.app != caller_app:
        raise TypeNotAllowedError
    try:
        model = mail_type.data.model_validate(data)
    except ValidationError as exc:
        # Field paths and error types only: never `msg`, `input`, `ctx` or `url` (R1).
        details: list[dict[str, str]] = []
        for e in exc.errors(include_url=False, include_input=False, include_context=False):
            loc = safe_loc(e["type"], e["loc"])
            entry = {"field": ".".join(["data", *map(str, loc)]), "reason": e["type"]}
            if entry not in details:  # one entry per container, first-seen order
                details.append(entry)
        raise InvalidDataError(details) from None
    # Before any link is built: a hook the walker cannot see must not rewrite an identifier (D10).
    registry.recheck_identifiers(type_name, model)
    bad = check_links(model, mail_type.link_fields, origins.get(mail_type.app, ()))
    if bad:
        raise LinkNotAllowedError([{"field": f, "reason": "origin_not_allowed"} for f in bad])
    extra: dict[str, Any] | None = None
    if mail_type.context is not None:
        url = app_url(origins.get(mail_type.app, ()))
        if url is None:
            # Not a data error: calechip must retry, not drop the mail (D3 fail closed).
            # Registry values only, never the request's `type_name` (D12, log-injection guard).
            logger.warning("mail_type_unconfigured type=%s app=%s", mail_type.name, mail_type.app)
            raise ServiceUnavailableError(
                "Mail type is not configured",
                headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
            )
        extra = {"_computed": mail_type.context(model, url)}
    subject, html, text = registry.renderer.render(
        mail_type, registry.subject_template(type_name), model, extra
    )
    return RenderedMail(
        type=mail_type.name,
        app=mail_type.app,
        priority=mail_type.priority,
        subject=subject,
        html=html,
        text=text,
        inline=inline_parts(mail_type.layout, html),
    )
