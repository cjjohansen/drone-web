"""The security schemes in the served OpenAPI, so that the /docs page (Swagger UI) shows the Authorize button.

- Always: Bearer (HTTP bearer, JWT), as in the C# contract (the C# app's openapi.json). Every route that needs a role
  has `security: [{"Bearer": []}]`, the same as the C# operation.
- Only when the development headers are on (Settings.dev_headers: Development, or KAIROS_DEMO=1): two apiKey schemes
  in the header, X-Dev-User and X-Dev-Roles. A role route then also accepts both headers together, so Swagger UI sends
  them. The page keeps what was typed across a reload (persistAuthorization) and the API description says how to sign in.
  The sign-in panel at the top of /docs and POST /dev/token are in dev_signin.py.

The routes stay as they are: this module only adds to the OpenAPI document that FastAPI makes.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from fastapi.routing import APIRoute

from .auth import DEV_ROLES_HEADER, DEV_USER_HEADER
from .roles import ALL_ROLES, DEMO_PEOPLE, DEMO_USER
from .user_jwts import CREATE_KEY_COMMAND, CSHARP_PROJECT

BEARER = "Bearer"
EXAMPLE_USER = "00000000-0000-4000-8000-000000000001"

BEARER_SCHEME = {
    "type": "http",
    "scheme": "bearer",
    "bearerFormat": "JWT",
    "description": "An HS256 JWT made by dotnet user-jwts, as for the C# app. The roles come from the claim roles, "
    "the user id from sub.",
}
DEV_SCHEMES = {
    DEV_USER_HEADER: {
        "type": "apiKey",
        "in": "header",
        "name": DEV_USER_HEADER,
        "description": f"Development only: the user id, any text (for example {EXAMPLE_USER}).",
    },
    DEV_ROLES_HEADER: {
        "type": "apiKey",
        "in": "header",
        "name": DEV_ROLES_HEADER,
        "description": f"Development only: the roles, comma-separated: {', '.join(ALL_ROLES)}.",
    },
}

DESCRIPTION = "The GET routes of the C# app (its openapi.json), read from the same Marten views."


def sign_in_help() -> str:
    """The sign-in help of the Development page, with the app's roles and demo people."""
    people = ", ".join(f"`{role}` {person.name}" for role, person in DEMO_PEOPLE.items())
    roles = ", ".join(f"`{role}`" for role in ALL_ROLES)
    return f"""

## How to sign in

**You are already signed in.** The green panel at the top of this page signs you in as everyone ({DEMO_USER.name}
with every role) when the page opens, so every "Try it out" call works at once. The selector there switches who you
are: {people}.

**Demo mode**: a call with no sign-in at all (no X-Dev-User, no Authorization) counts as everyone too, so curl, a
notebook or a browser URL works with no headers. A call that sends a token still needs a valid one. Production has none
of this: every call needs a token.

**A token for both apps**: click **Generate token**. The panel shows a bearer token with **Copy** and **Use here**.
The C# app accepts the same token: it is signed with its `dotnet user-jwts` key, issuer and audience. If there is no
key yet, the panel says so; make it once, from this app's folder:

```
{CREATE_KEY_COMMAND}
```

**By hand**: click **Authorize** and fill in X-Dev-User (a user id, for example `{EXAMPLE_USER}`) and X-Dev-Roles
({roles}; several, comma-separated), or paste a token (without `Bearer `) into Bearer. A token from `dotnet user-jwts`
works too, from this app's folder:

```
dotnet user-jwts create --project {CSHARP_PROJECT} --appsettings-file appsettings.UserJwts.json --name {EXAMPLE_USER} --claim 'roles={ALL_ROLES[0]}' -o token
```

In Development this service reads the `dotnet user-jwts` key of the C# project itself; no environment variables are
needed. The page keeps your choice when you reload it.
"""


def description(dev_headers: bool) -> str:
    return DESCRIPTION + (sign_in_help() if dev_headers else "")


def swagger_ui_parameters(dev_headers: bool) -> dict[str, Any] | None:
    return {"persistAuthorization": True} if dev_headers else None


def _needs_role(route: APIRoute) -> bool:
    stack = list(route.dependant.dependencies)
    while stack:
        dep = stack.pop()
        if getattr(dep.call, "required_role", None):
            return True
        stack.extend(dep.dependencies)
    return False


def install(app: FastAPI, dev_headers: bool) -> None:
    """Replaces app.openapi with one that adds the security schemes; the document is made once and cached."""

    def openapi() -> dict[str, Any]:
        if app.openapi_schema:
            return app.openapi_schema
        doc = get_openapi(title=app.title, version=app.version, description=app.description, routes=app.routes)
        schemes = doc.setdefault("components", {}).setdefault("securitySchemes", {})
        schemes[BEARER] = BEARER_SCHEME
        security: list[dict[str, list[str]]] = [{BEARER: []}]
        if dev_headers:
            schemes.update(DEV_SCHEMES)
            security.append({DEV_USER_HEADER: [], DEV_ROLES_HEADER: []})
        for route in app.routes:
            if not isinstance(route, APIRoute) or not _needs_role(route):
                continue
            for method in route.methods:
                op = doc.setdefault("paths", {}).get(route.path_format, {}).get(method.lower())
                if op is not None:
                    op["security"] = [dict(s) for s in security]
        app.openapi_schema = doc
        return doc

    app.openapi = openapi  # type: ignore[method-assign]
