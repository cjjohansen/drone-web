"""Who the caller is, and whether they have the role a route needs.

The same rules as the C# app's sign-in, for reads:

- No caller, or a token that does not validate: 401. A caller without the route's role: 403. Both with problem details.
- Development headers: X-Dev-User is the user id, X-Dev-Roles the roles (comma-separated). Only when
  Settings.dev_headers is on (APP_ENV or ASPNETCORE_ENVIRONMENT is Development, or KAIROS_DEMO=1).
- JWT bearer: HS256 tokens signed with a shared key, as `dotnet user-jwts` writes them (issuer, audience, key in
  the settings). The roles come from the claim Settings.roles_claim (default roles), the user id from sub.
  With the development headers on, the read side also takes the key, issuer and audiences that `dotnet user-jwts`
  keeps for the C# project (user_jwts.py), so the C# app's tokens work here with no environment variables.
- Demo mode (Settings.demo_anonymous: Development or KAIROS_DEMO=1, never Production): a request with neither
  X-Dev-User nor Authorization is the demo user (roles.DEMO_USER) with every role, so curl, a notebook or a browser
  URL works with no headers. A request that sends a token still needs a valid one.

Left out: tokens from an OIDC provider (the C# Authority setting: discovery and JWKS keys), and the C# fallback
Kairos:ApiKey. See README.md, "What is left out".
"""

from __future__ import annotations

from dataclasses import dataclass

import jwt
from fastapi import Request

from .problems import NO_ROLE, NOT_SIGNED_IN, ProblemError
from .roles import ALL_ROLES, DEMO_USER
from .settings import Settings

DEV_USER_HEADER = "X-Dev-User"
DEV_ROLES_HEADER = "X-Dev-Roles"


@dataclass(frozen=True)
class Caller:
    user: str
    roles: frozenset[str]


def authenticate(request: Request, settings: Settings) -> Caller | None:
    """The caller, or None when the request does not sign anyone in."""
    if settings.dev_headers and (user := request.headers.get(DEV_USER_HEADER)):
        roles = {r.strip() for r in request.headers.get(DEV_ROLES_HEADER, "").split(",") if r.strip()}
        return Caller(user, frozenset(roles))
    header = request.headers.get("Authorization", "")
    if settings.demo_anonymous and not header.strip():
        return Caller(DEMO_USER.id, frozenset(ALL_ROLES))
    if not header.lower().startswith("bearer "):
        return None
    token = header[7:].strip()
    for keys, issuer, audiences in _bearer_configs(request, settings):
        for key in keys:
            try:
                claims = jwt.decode(
                    token,
                    key,
                    algorithms=["HS256"],
                    issuer=issuer,
                    audience=audiences or None,
                    options={"require": ["exp", "sub"], "verify_aud": bool(audiences)},
                )
            except jwt.InvalidTokenError:
                continue
            raw = claims.get(settings.roles_claim, [])
            roles = [raw] if isinstance(raw, str) else list(raw)
            return Caller(str(claims["sub"]), frozenset(roles))
    return None


def _bearer_configs(request: Request, settings: Settings):
    """(keys, issuer, audiences) to try: the settings' keys, then (development headers on) the user-jwts keys."""
    if settings.jwt_signing_keys:
        yield settings.jwt_signing_keys, settings.jwt_issuer, settings.jwt_audiences
    source = getattr(request.app.state, "user_jwts", None)
    if settings.dev_headers and source is not None and (found := source.get_or_none()) is not None:
        yield [k.value for k in found.keys], found.issuer, found.audiences


def require_role(role: str):
    """A FastAPI dependency: the caller, when they have the role; else a 401 or 403 problem."""

    def dependency(request: Request) -> Caller:
        caller = authenticate(request, request.app.state.settings)
        if caller is None:
            raise ProblemError(401, NOT_SIGNED_IN)
        if role not in caller.roles:
            raise ProblemError(403, NO_ROLE)
        return caller

    dependency.required_role = role  # read by openapi_docs.py: the route gets the security schemes
    return dependency
