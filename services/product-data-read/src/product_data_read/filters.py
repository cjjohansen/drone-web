"""Query filters. The C# app answers 400 when a filter is not a uuid, never an unfiltered list (emf-m9a.114.14)."""

from __future__ import annotations

from uuid import UUID

from .problems import ProblemError


def uuid_filter(name: str, value: str | None) -> UUID | None:
    """The filter's value as a UUID, None when the caller left it out, or a 400 that names the query parameter."""
    if value is None:
        return None
    try:
        return UUID(value)
    except ValueError:
        raise ProblemError(400, f"The query parameter {name} is not a uuid: {value!r}.") from None


def uuid_path(value: str) -> UUID | None:
    """A path id as a UUID, or None when it is not one (no row can have it: the route answers 404)."""
    try:
        return UUID(value)
    except ValueError:
        return None
