"""The signing keys, issuer and audiences that `dotnet user-jwts` keeps for the C# app. Development only.

`dotnet user-jwts` writes them to two places, and the C# app's Bearer scheme reads both:

- the key: the C# project's user secrets, `Authentication:Schemes:Bearer:SigningKeys` in
  %APPDATA%\\Microsoft\\UserSecrets\\<UserSecretsId>\\secrets.json (on Linux and macOS
  ~/.microsoft/usersecrets/<UserSecretsId>/secrets.json). The UserSecretsId is in the .csproj.
- the issuer and the audiences: `Authentication:Schemes:Bearer:ValidIssuer` and `ValidAudiences` in
  appsettings.UserJwts.json beside the C# project (the file named by `--appsettings-file`).

This module reads them, so that in Development the read side accepts the same tokens as the C# app with no
environment variables, and so that POST /dev/token (dev_signin.py) can mint a token that both apps accept.
"""

from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

BEARER = "Authentication:Schemes:Bearer"
# The C# project (kit parameter csharpProject), relative to this app's folder (two folders above src/<package>/).
CSHARP_PROJECT = "../product-lifecycle-app/src/ProductLifecycle.csproj"
DEFAULT_PROJECT = (Path(__file__).resolve().parents[2] / CSHARP_PROJECT).resolve()
SETTINGS_FILE = "appsettings.UserJwts.json"
# The one command that makes the key (and writes the issuer and audience file), from this app's folder.
CREATE_KEY_COMMAND = f"dotnet user-jwts create --project {CSHARP_PROJECT} --appsettings-file appsettings.UserJwts.json"


@dataclass(frozen=True)
class SigningKey:
    id: str | None
    issuer: str | None
    value: bytes


@dataclass(frozen=True)
class UserJwts:
    keys: list[SigningKey]
    issuer: str
    audiences: list[str] = field(default_factory=list)


class UserJwtsMissing(Exception):
    """No key (or no project, or no issuer) yet. The message says what is missing."""


def _lookup(node, path: str):
    """A value from a .NET configuration JSON: keys are case-insensitive and may be flat ("A:B:C") at any depth or
    nested objects, as .NET reads them."""
    if not isinstance(node, dict):
        return None
    lowered = {k.lower(): v for k, v in node.items()}
    parts = path.split(":")
    for i in range(len(parts), 0, -1):
        head = ":".join(parts[:i]).lower()
        if head in lowered:
            rest = ":".join(parts[i:])
            return lowered[head] if not rest else _lookup(lowered[head], rest)
    return None


def secrets_path(user_secrets_id: str, env: dict[str, str] | None = None) -> Path:
    env = dict(os.environ) if env is None else env
    appdata = env.get("APPDATA") or os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "Microsoft" / "UserSecrets" / user_secrets_id / "secrets.json"
    return Path.home() / ".microsoft" / "usersecrets" / user_secrets_id / "secrets.json"


def user_secrets_id(project: Path) -> str:
    match = re.search(r"<UserSecretsId>\s*([^<\s]+)\s*</UserSecretsId>", project.read_text(encoding="utf-8"))
    if not match:
        raise UserJwtsMissing(f"{project} has no UserSecretsId.")
    return match.group(1)


def load(project: Path = DEFAULT_PROJECT, env: dict[str, str] | None = None) -> UserJwts:
    """The keys, issuer and audiences; raises UserJwtsMissing with the reason when there is no key yet."""
    if not project.is_file():
        raise UserJwtsMissing(f"The C# project {project} is not there.")
    secrets = secrets_path(user_secrets_id(project), env)
    if not secrets.is_file():
        raise UserJwtsMissing(f"No user-jwts key yet ({secrets} is not there).")
    raw_keys = _lookup(json.loads(secrets.read_text(encoding="utf-8-sig")), f"{BEARER}:SigningKeys") or []
    keys = [
        SigningKey(k.get("Id"), k.get("Issuer"), base64.b64decode(k["Value"]))
        for k in raw_keys
        if isinstance(k, dict) and k.get("Value")
    ]
    if not keys:
        raise UserJwtsMissing(f"No user-jwts key yet ({secrets} has no {BEARER}:SigningKeys).")
    settings_file = project.parent / SETTINGS_FILE
    issuer, audiences = None, []
    if settings_file.is_file():
        doc = json.loads(settings_file.read_text(encoding="utf-8-sig"))
        issuer = _lookup(doc, f"{BEARER}:ValidIssuer")
        audiences = list(_lookup(doc, f"{BEARER}:ValidAudiences") or [])
        if not audiences and (one := _lookup(doc, f"{BEARER}:ValidAudience")):
            audiences = [one]
    issuer = issuer or keys[0].issuer or "dotnet-user-jwts"
    return UserJwts(keys, issuer, audiences)


class UserJwtsSource:
    """Loads on first use and keeps the result; while there is no key it tries again on each use, so a key made
    after the server started counts without a restart."""

    def __init__(self, project: Path | None = DEFAULT_PROJECT, env: dict[str, str] | None = None) -> None:
        self.project = project
        self.env = env
        self._found: UserJwts | None = None

    def get(self) -> UserJwts:
        if self._found is None:
            if self.project is None:
                raise UserJwtsMissing("No C# project is set (Settings.user_jwts_project).")
            self._found = load(self.project, self.env)
        return self._found

    def get_or_none(self) -> UserJwts | None:
        try:
            return self.get()
        except (UserJwtsMissing, OSError, ValueError):
            return None
