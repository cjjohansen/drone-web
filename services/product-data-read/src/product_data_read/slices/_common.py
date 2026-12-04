"""Helpers the slice routers share."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Query, Response

from ..deps import get_store
from ..filters import uuid_filter
from ..store import DocumentStore

Store = Annotated[DocumentStore, Depends(get_store)]


def uuid_query(name: str):
    """A query parameter that must be a uuid when given. It is a str here, so a bad value reaches uuid_filter, which
    answers 400 with problem details as the C# app does (the FastAPI check would answer 422)."""
    return Query(None, alias=name, description=f"Optional filter: {name} (a uuid).", json_schema_extra={"format": "uuid"})


def filters(**given: tuple[str, str | None]) -> dict[str, UUID]:
    """Maps PascalCase document keys to parsed filter values: filters(SignalId=("signalId", raw)).
    Leaves out the filters the caller did not send."""
    parsed = {key: uuid_filter(name, raw) for key, (name, raw) in given.items()}
    return {key: value for key, value in parsed.items() if value is not None}


LIST_ERRORS = {
    400: {"description": "A filter is not a uuid. The problem names the query parameter."},
    401: {"description": "Not signed in."},
    403: {"description": "The caller has no role for this route."},
}
DETAIL_ERRORS = {
    401: {"description": "Not signed in."},
    403: {"description": "The caller has no role for this route."},
    404: {"description": "No row has this id."},
}


def not_found() -> Response:
    """The C# app answers 404 with no body when a single view has no row with the id."""
    return Response(status_code=404)
