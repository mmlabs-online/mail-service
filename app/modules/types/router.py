import copy
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.api.caller import Caller, get_caller
from app.core.errors import ErrorEnvelope
from app.mail.types import Priority
from app.registry import Registry

router = APIRouter(tags=["types"])


class TypeInfo(BaseModel):
    name: str
    priority: Priority
    link_fields: list[str]
    data_schema: dict[str, Any]


class TypesResponse(BaseModel):
    types: list[TypeInfo]


@router.get("/types", responses={401: {"model": ErrorEnvelope}})
async def list_types(
    request: Request, caller: Annotated[Caller, Depends(get_caller)]
) -> TypesResponse:
    """The caller app's own types, sorted by name, with the JSON Schema of each data model."""
    registry: Registry = request.app.state.registry
    return TypesResponse(
        types=[
            TypeInfo(
                name=t.name,
                priority=t.priority,
                link_fields=list(t.link_fields),
                data_schema=copy.deepcopy(registry.schema(t.name)),
            )
            for t in registry.for_app(caller.app_key)
        ]
    )
