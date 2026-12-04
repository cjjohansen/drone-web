"""Problem details (RFC 9457) with the same type, title and detail texts as the C# app."""

from __future__ import annotations

from fastapi.responses import JSONResponse

_TYPES = {
    400: ("https://tools.ietf.org/html/rfc9110#section-15.5.1", "Bad Request"),
    401: ("https://tools.ietf.org/html/rfc9110#section-15.5.2", "Unauthorized"),
    403: ("https://tools.ietf.org/html/rfc9110#section-15.5.4", "Forbidden"),
    409: ("https://tools.ietf.org/html/rfc9110#section-15.5.10", "Conflict"),  # POST /dev/token: no user-jwts key yet
}

NOT_SIGNED_IN = "Not signed in: send a valid bearer token."
NO_ROLE = "The token has no role that this route needs."


class ProblemError(Exception):
    """Raised by a route or a dependency; the app turns it into a problem response."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def problem_response(status: int, detail: str) -> JSONResponse:
    type_, title = _TYPES[status]
    return JSONResponse(
        {"type": type_, "title": title, "status": status, "detail": detail},
        status_code=status,
        media_type="application/problem+json",
    )
