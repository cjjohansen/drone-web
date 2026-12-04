"""Settings from environment variables, with the same meaning as the C# app's settings where one exists."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    # The C# app's ConnectionStrings:Marten, as a SQLAlchemy URL (postgresql+psycopg://user:pass@host:port/db).
    # Use a database role that can only read (kit rules.md); the store also opens read-only transactions.
    database_url: str = "postgresql+psycopg://kairos:kairos@localhost:5432/productlifecycle"
    # The C# app's Kairos:Schema: the Postgres schema that holds Marten's tables.
    schema: str = "public"
    # The development headers X-Dev-User and X-Dev-Roles sign a caller in. The C# app accepts them in
    # Development (ASPNETCORE_ENVIRONMENT=Development) or with the demo flag KAIROS_DEMO=1.
    dev_headers: bool = False
    # JWT bearer tokens signed with a shared key (HS256), as `dotnet user-jwts` writes them.
    jwt_signing_keys: list[bytes] = field(default_factory=list)
    jwt_issuer: str | None = None
    jwt_audiences: list[str] = field(default_factory=list)
    # The C# app's Kairos:Auth:RolesClaim.
    roles_claim: str = "roles"
    # Demo mode (Development, or KAIROS_DEMO=1, unless READ_DEMO_ANONYMOUS=0): a request with no sign-in at all (no
    # X-Dev-User, no Authorization) is the demo user with every role. A bad token is still 401. Production: off.
    demo_anonymous: bool = False
    # Only with the development headers on: the C# project whose `dotnet user-jwts` key, issuer and audiences the read
    # side reads (user_jwts.py), to accept the C# app's tokens and to mint them (POST /dev/token). None: not read.
    user_jwts_project: Path | None = None
    # Where %APPDATA% is, for the user secrets (tests point it at a temporary folder); None: the process environment.
    user_jwts_env: dict[str, str] | None = None

    @staticmethod
    def from_env(env: dict[str, str] | None = None) -> "Settings":
        import base64

        env = dict(os.environ) if env is None else env
        from .user_jwts import DEFAULT_PROJECT

        environment = env.get("APP_ENV") or env.get("ASPNETCORE_ENVIRONMENT") or "Production"
        dev_headers = environment == "Development" or env.get("KAIROS_DEMO") == "1"
        keys = [base64.b64decode(k) for k in env.get("READ_JWT_SIGNING_KEYS", "").split(",") if k.strip()]
        audiences = [a.strip() for a in env.get("READ_JWT_AUDIENCES", "").split(",") if a.strip()]
        return Settings(
            database_url=env.get("DATABASE_URL", Settings.database_url),
            schema=env.get("KAIROS_SCHEMA", "public"),
            dev_headers=dev_headers,
            demo_anonymous=dev_headers and env.get("READ_DEMO_ANONYMOUS") != "0",
            jwt_signing_keys=keys,
            jwt_issuer=env.get("READ_JWT_ISSUER") or None,
            jwt_audiences=audiences,
            roles_claim=env.get("KAIROS_ROLES_CLAIM") or "roles",
            user_jwts_project=Path(env.get("READ_USER_JWTS_PROJECT") or DEFAULT_PROJECT) if dev_headers else None,
            user_jwts_env=env,
        )
