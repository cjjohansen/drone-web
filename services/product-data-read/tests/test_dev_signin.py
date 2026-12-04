"""Development sign-in: the panel on /docs, POST /dev/token, and the user-jwts key the read side reads itself.

A temporary C# project and user secrets folder stand in for the C# app and %APPDATA%, so the tests do not read the
machine's real `dotnet user-jwts` key.
"""

import base64
import json
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from conftest import NO_ROLE_OF_THIS_APP, PROBE_PATH, as_role, probe_app
from product_data_read import user_jwts
from product_data_read.dev_signin import STORAGE_KEY
from product_data_read.roles import ALL_ROLES, DEMO_PEOPLE, DEMO_USER
from product_data_read.settings import Settings

KEY = b"0123456789abcdef0123456789abcdef"
SECRETS_ID = "test-read-side"
AUDIENCE = "http://localhost:5080"
ROLE = ALL_ROLES[0]


def _project(tmp_path: Path, with_key: bool = True, flat: bool = True) -> tuple[Path, dict[str, str]]:
    src = tmp_path / "app" / "src"
    src.mkdir(parents=True)
    project = src / "App.csproj"
    project.write_text(f"<Project><PropertyGroup><UserSecretsId>{SECRETS_ID}</UserSecretsId></PropertyGroup></Project>")
    (src / "appsettings.UserJwts.json").write_text(json.dumps(
        {"Authentication": {"Schemes": {"Bearer": {"ValidAudiences": [AUDIENCE], "ValidIssuer": "dotnet-user-jwts"}}}}))
    appdata = tmp_path / "appdata"
    if with_key:
        secrets = appdata / "Microsoft" / "UserSecrets" / SECRETS_ID / "secrets.json"
        secrets.parent.mkdir(parents=True)
        keys = [{"Id": "1", "Issuer": "dotnet-user-jwts", "Value": base64.b64encode(KEY).decode(), "Length": 32}]
        doc = ({"Authentication:Schemes:Bearer:SigningKeys": keys} if flat
               else {"Authentication": {"Schemes": {"Bearer": {"SigningKeys": keys}}}})
        secrets.write_text(json.dumps(doc))
    return project, {"APPDATA": str(appdata)}


def _dev_client(tmp_path: Path, **kw) -> TestClient:
    project, env = _project(tmp_path, **kw)
    return TestClient(probe_app(Settings.from_env(
        {"APP_ENV": "Development", "READ_USER_JWTS_PROJECT": str(project), **env})))


def _prod_client() -> TestClient:
    return TestClient(probe_app(Settings.from_env({"APP_ENV": "Production"})))


@pytest.mark.parametrize("role", list(DEMO_PEOPLE))
def test_the_token_is_one_the_csharp_app_accepts(tmp_path, role):
    person = DEMO_PEOPLE[role]
    answer = _dev_client(tmp_path).post("/dev/token", json={"role": role})
    assert answer.status_code == 200
    body = answer.json()
    claims = jwt.decode(body["token"], KEY, algorithms=["HS256"], issuer="dotnet-user-jwts", audience=AUDIENCE)
    assert claims["sub"] == person.id == body["user"]
    assert claims["roles"] == [role] == body["roles"]
    assert claims["exp"] > claims["iat"]


def test_the_read_side_accepts_the_token_with_no_environment_keys(tmp_path):
    client = _dev_client(tmp_path)
    token = client.post("/dev/token", json={"role": ROLE}).json()["token"]
    assert client.get(PROBE_PATH, headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert client.get(PROBE_PATH, headers={"Authorization": "Bearer nonsense"}).status_code == 401


def test_every_role(tmp_path):
    client = _dev_client(tmp_path)
    body = client.post("/dev/token", json={"role": "all"}).json()
    assert set(body["roles"]) == set(ALL_ROLES)
    assert body["user"] == DEMO_USER.id
    assert client.get(PROBE_PATH, headers={"Authorization": f"Bearer {body['token']}"}).status_code == 200


def test_an_unknown_role_is_422(tmp_path):
    assert _dev_client(tmp_path).post("/dev/token", json={"role": NO_ROLE_OF_THIS_APP}).status_code == 422


def test_no_key_yet_says_so_and_names_the_command(tmp_path):
    answer = _dev_client(tmp_path, with_key=False).post("/dev/token", json={"role": ROLE})
    assert answer.status_code == 409
    assert "No user-jwts key yet" in answer.json()["detail"]
    assert user_jwts.CREATE_KEY_COMMAND in answer.json()["detail"]


def test_nested_user_secrets_work_too(tmp_path):
    project, env = _project(tmp_path, flat=False)
    found = user_jwts.load(project, env)
    assert [k.value for k in found.keys] == [KEY]
    assert (found.issuer, found.audiences) == ("dotnet-user-jwts", [AUDIENCE])


def test_production_has_no_token_endpoint_and_no_panel():
    client = _prod_client()
    assert client.post("/dev/token", json={"role": ROLE}).status_code == 404
    page = client.get("/docs")
    assert page.status_code == 200
    assert "kit-signin" not in page.text
    assert "/dev/token" not in client.get("/openapi.json").json().get("paths", {})


def test_production_reads_no_user_jwts():
    assert Settings.from_env({"APP_ENV": "Production"}).user_jwts_project is None
    assert Settings.from_env({"APP_ENV": "Development"}).user_jwts_project == user_jwts.DEFAULT_PROJECT


def test_development_docs_page_has_the_sign_in_panel(tmp_path):
    client = _dev_client(tmp_path)
    page = client.get("/docs")
    assert page.status_code == 200
    text = page.text
    assert 'id="kit-signin"' in text
    for role in (*ALL_ROLES, '"all"'):
        assert role in text
    for person in DEMO_PEOPLE.values():
        assert person.id in text
    assert 'preauthorizeApiKey("X-Dev-User"' in text
    assert 'preauthorizeApiKey("Bearer"' in text
    assert "Generate token" in text and "navigator.clipboard" in text
    assert '"persistAuthorization": true' in text
    assert "SwaggerUIBundle" in text
    assert STORAGE_KEY in text
    # Opens signed in as everyone, and says so.
    assert 'state = { choice: "all", how: "headers" }' in text and "whenReady(100)" in text
    assert "Demo mode: signed in as everyone. Production needs a token." in text
    # Swagger UI is a top-level const ui on FastAPI's page, not window.ui: the panel must find it either way.
    assert 'typeof ui !== "undefined"' in text
    # The token route stays out of the OpenAPI document, so the served document keeps the C# contract's routes.
    assert "/dev/token" not in client.get("/openapi.json").json().get("paths", {})


def test_demo_mode_treats_a_call_with_no_sign_in_as_everyone(tmp_path):
    client = _dev_client(tmp_path)
    assert client.get(PROBE_PATH).status_code == 200
    # A token that does not validate is still 401, and a role from the headers still counts.
    assert client.get(PROBE_PATH, headers={"Authorization": "Bearer nonsense"}).status_code == 401
    assert client.get(PROBE_PATH, headers=as_role(NO_ROLE_OF_THIS_APP)).status_code == 403


def test_demo_mode_can_be_turned_off_and_has_no_banner_then(tmp_path):
    project, env = _project(tmp_path)
    settings = Settings.from_env({"APP_ENV": "Development", "READ_DEMO_ANONYMOUS": "0",
                                  "READ_USER_JWTS_PROJECT": str(project), **env})
    assert settings.dev_headers and not settings.demo_anonymous
    client = TestClient(probe_app(settings))
    assert client.get(PROBE_PATH).status_code == 401
    assert "Demo mode" not in client.get("/docs").text


def test_production_needs_a_token_for_every_call():
    settings = Settings.from_env({"APP_ENV": "Production"})
    assert not settings.demo_anonymous
    client = TestClient(probe_app(settings))
    assert client.get(PROBE_PATH).status_code == 401
    assert client.get(PROBE_PATH, headers=as_role(ROLE)).status_code == 401
