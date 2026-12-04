"""Development only: the /docs page opens signed in, and POST /dev/token, a token the C# app accepts too.

Only when the development headers are on (Settings.dev_headers: Development, or KAIROS_DEMO=1). In Production none of
this exists: /docs is FastAPI's own page and /dev/token answers 404.

- The /docs page gets a small panel at the top. On load it authorizes Swagger UI with X-Dev-User and X-Dev-Roles as
  everyone (roles.DEMO_USER with every role), no click needed; the selector switches who you are, to one role's demo
  person (roles.DEMO_PEOPLE: the model's seed file, the same ids as the web's dev picker). In demo mode
  (Settings.demo_anonymous) it shows the banner "Demo mode: signed in as everyone. Production needs a token."
  **Generate token** calls POST /dev/token and shows a bearer JWT with **Copy** and **Use here**.
- POST /dev/token {role} mints an HS256 JWT with the key, issuer and audiences that `dotnet user-jwts` keeps for the
  C# app (user_jwts.py): sub = the person's id, roles = the role (every role for "all"), as `dotnet user-jwts create
  --claim roles=<role>` writes it. Both apps accept it. No key yet: 409 with the command that makes one.
"""

from __future__ import annotations

import html
import json
import time
import uuid
from typing import Literal

import jwt
from fastapi import APIRouter, FastAPI, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from .problems import ProblemError
from .roles import ALL_ROLES, DEMO_PEOPLE, DEMO_USER, Person
from .user_jwts import CREATE_KEY_COMMAND, UserJwtsMissing, UserJwtsSource

ALL = "all"
TOKEN_HOURS = 12
STORAGE_KEY = f"{__name__.split('.')[0]}.signin"

# role choice -> (person, roles). "all": the demo user with every role, so one sign-in opens every route.
CHOICES: dict[str, tuple[Person, list[str]]] = {
    **{role: (person, [role]) for role, person in DEMO_PEOPLE.items()},
    ALL: (Person(DEMO_USER.id, f"{DEMO_USER.name} (every role)"), list(ALL_ROLES)),
}

Role = Literal[tuple(CHOICES)]  # type: ignore[valid-type]  (an unknown role is 422)


class TokenRequest(BaseModel):
    role: Role


class TokenResponse(BaseModel):
    token: str
    user: str
    name: str
    roles: list[str]
    issuer: str
    audiences: list[str]
    expiresAt: int


def mint(source: UserJwtsSource, role: str, now: int | None = None) -> TokenResponse:
    """A token as `dotnet user-jwts create --name <id> --claim roles=<role>` makes it; raises UserJwtsMissing."""
    found = source.get()
    person, roles = CHOICES[role]
    key = next((k for k in found.keys if k.issuer in (None, found.issuer)), found.keys[0])
    now = int(time.time()) if now is None else now
    claims = {
        "unique_name": person.id,
        "sub": person.id,
        "jti": uuid.uuid4().hex[:8],
        "roles": roles,
        "iss": found.issuer,
        "nbf": now,
        "iat": now,
        "exp": now + TOKEN_HOURS * 3600,
    }
    if found.audiences:
        claims["aud"] = found.audiences if len(found.audiences) > 1 else found.audiences[0]
    token = jwt.encode(claims, key.value, algorithm="HS256")
    return TokenResponse(token=token, user=person.id, name=person.name, roles=roles, issuer=found.issuer,
                         audiences=found.audiences, expiresAt=claims["exp"])


router = APIRouter(include_in_schema=False)


@router.post("/dev/token", response_model=TokenResponse)
def dev_token(body: TokenRequest, request: Request) -> TokenResponse:
    try:
        return mint(request.app.state.user_jwts, body.role)
    except UserJwtsMissing as missing:
        raise ProblemError(409, f"{missing} Make it once, from this app's folder: {CREATE_KEY_COMMAND}") from missing


DEMO_BANNER = """
  <div id="kit-demo-banner" style="font-weight:bold;font-size:15px;margin-bottom:6px;color:#05603a">
    Demo mode: signed in as everyone. Production needs a token.
  </div>
"""

PANEL_HTML = """
<div id="kit-signin" style="font-family:sans-serif;max-width:1460px;margin:0 auto;padding:12px 20px;
  background:#f0f7f4;border-bottom:2px solid #49cc90">
__BANNER__
  <label for="sv-role"><strong>You are</strong></label>
  <select id="sv-role" style="margin-left:8px;padding:4px">
__OPTIONS__
  </select>
  <button id="sv-token" type="button" style="padding:4px 12px">Generate token</button>
  <span id="sv-who" style="margin-left:12px">Signing in...</span>
  <div id="sv-token-box" style="display:none;margin-top:8px">
    <textarea id="sv-token-text" readonly rows="3" style="width:100%;font-family:monospace;font-size:12px"></textarea>
    <button id="sv-copy" type="button" style="padding:4px 12px">Copy</button>
    <button id="sv-use" type="button" style="padding:4px 12px">Use here</button>
    <span id="sv-token-note"></span>
  </div>
  <div id="sv-error" style="display:none;margin-top:8px;color:#a00;white-space:pre-wrap"></div>
</div>
"""

# On load the page signs in as the stored choice (first visit: everyone) once Swagger UI has the document; changing
# the selector switches who you are at once. "Use here" switches to the generated bearer token.
PANEL_SCRIPT = """
<script>
(function () {
  const CHOICES = __CHOICES__;
  const STORE = __STORE__;
  const $ = (id) => document.getElementById(id);
  // FastAPI's page makes Swagger UI as a top-level const ui: global, but not a property of window.
  const swagger = () => (typeof ui !== "undefined" ? ui : window.ui);
  let state = null;
  try { state = JSON.parse(localStorage.getItem(STORE) || "null"); } catch (e) { state = null; }
  if (!state || !CHOICES[state.choice]) state = { choice: "all", how: "headers" };
  function error(text) { $("sv-error").style.display = text ? "block" : "none"; $("sv-error").textContent = text || ""; }
  function apply() {
    const c = CHOICES[state.choice];
    swagger().authActions.logout(["X-Dev-User", "X-Dev-Roles", "Bearer"]);
    if (state.how === "bearer" && state.token) {
      swagger().preauthorizeApiKey("Bearer", state.token);
    } else {
      state.how = "headers";
      swagger().preauthorizeApiKey("X-Dev-User", c.user);
      swagger().preauthorizeApiKey("X-Dev-Roles", c.roles.join(","));
    }
    localStorage.setItem(STORE, JSON.stringify(state));
    $("sv-role").value = state.choice;
    $("sv-who").textContent = "Signed in: " + c.name + " (" + c.roles.join(", ") + ") with "
      + (state.how === "bearer" ? "a bearer token" : "the development headers") + ". Try it out works now.";
  }
  function whenReady(tries) {
    const ui = swagger();
    if (ui && ui.specSelectors && ui.specSelectors.securityDefinitions()) { apply(); return; }
    if (tries > 0) setTimeout(function () { whenReady(tries - 1); }, 100);
    else $("sv-who").textContent = "Swagger UI did not load; reload the page.";
  }
  $("sv-role").onchange = function () { state = { choice: $("sv-role").value, how: "headers" }; error(""); apply(); };
  let minted = null;
  $("sv-token").onclick = async function () {
    error("");
    const response = await fetch("dev/token", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role: $("sv-role").value }),
    });
    const body = await response.json();
    if (!response.ok) { $("sv-token-box").style.display = "none"; error(body.detail || ("HTTP " + response.status)); return; }
    minted = body;
    $("sv-token-text").value = body.token;
    $("sv-token-note").textContent = "For " + body.name + " (" + body.roles.join(", ") + "), valid until "
      + new Date(body.expiresAt * 1000).toLocaleString() + ". The C# app accepts it too.";
    $("sv-token-box").style.display = "block";
  };
  $("sv-copy").onclick = async function () {
    const text = $("sv-token-text");
    try { await navigator.clipboard.writeText(text.value); $("sv-copy").textContent = "Copied"; }
    catch (e) { text.focus(); text.select(); if (document.execCommand) document.execCommand("copy");
                $("sv-copy").textContent = "Selected: press Ctrl+C"; }
    setTimeout(function () { $("sv-copy").textContent = "Copy"; }, 2000);
  };
  $("sv-use").onclick = function () {
    if (!minted) return;
    state = { choice: $("sv-role").value, how: "bearer", token: minted.token };
    apply();
  };
  whenReady(100);
})();
</script>
"""


def _options() -> str:
    """The selector: everyone first, then one entry per role with its demo person."""
    labels = {ALL: f"everyone: {CHOICES[ALL][0].name}"}
    labels.update({role: f"{role}: {person.name}" for role, person in DEMO_PEOPLE.items()})
    order = [ALL, *DEMO_PEOPLE]
    return "\n".join(f'    <option value="{html.escape(k)}">{html.escape(labels[k])}</option>' for k in order)


def docs_page(app: FastAPI, swagger_ui_parameters: dict | None, demo: bool) -> HTMLResponse:
    page = get_swagger_ui_html(
        openapi_url=app.openapi_url or "/openapi.json",
        title=f"{app.title} - Swagger UI",
        swagger_ui_parameters=swagger_ui_parameters,
    )
    choices = {k: {"user": p.id, "name": p.name, "roles": r} for k, (p, r) in CHOICES.items()}
    panel = PANEL_HTML.replace("__BANNER__", DEMO_BANNER if demo else "").replace("__OPTIONS__", _options())
    script = PANEL_SCRIPT.replace("__CHOICES__", json.dumps(choices)).replace("__STORE__", json.dumps(STORAGE_KEY))
    text = page.body.decode("utf-8")
    text = text.replace("<body>", "<body>" + panel, 1)
    text = text.replace("</body>", script + "</body>", 1)
    return HTMLResponse(text)


def install(app: FastAPI, source: UserJwtsSource, swagger_ui_parameters: dict | None, demo: bool) -> None:
    """The /docs page with the panel, and POST /dev/token. Call only with the development headers on.
    demo (Settings.demo_anonymous): the page shows the demo banner."""
    app.state.user_jwts = source
    app.include_router(router)

    @app.get("/docs", include_in_schema=False)
    def docs() -> HTMLResponse:
        return docs_page(app, swagger_ui_parameters, demo)
