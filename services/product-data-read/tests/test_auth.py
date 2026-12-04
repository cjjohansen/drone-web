"""Sign-in: the development headers and HS256 bearer tokens, with the C# app's 401 and 403 texts.

The tests call the probe route of conftest.probe_app, which needs the app's first role, so they need no query slice.
"""

import base64
import time

import jwt
from fastapi.testclient import TestClient

from conftest import NO_ROLE_OF_THIS_APP, PROBE_PATH, as_role, probe_app
from product_data_read.roles import ALL_ROLES
from product_data_read.settings import Settings

KEY = b"0123456789abcdef0123456789abcdef"
ROLE = ALL_ROLES[0]


def _client(**settings) -> TestClient:
    return TestClient(probe_app(Settings(**settings)))


def _token(**claims) -> str:
    body = {"sub": "someone", "iss": "dotnet-user-jwts", "aud": "http://localhost:5080", "exp": int(time.time()) + 600,
            "roles": [ROLE], **claims}
    return jwt.encode(body, KEY, algorithm="HS256")


JWT_SETTINGS = {"jwt_signing_keys": [KEY], "jwt_issuer": "dotnet-user-jwts", "jwt_audiences": ["http://localhost:5080"]}


def test_401_and_403_carry_the_csharp_problem_texts():
    client = _client(dev_headers=True)
    r = client.get(PROBE_PATH)
    assert r.status_code == 401
    assert r.json() == {"type": "https://tools.ietf.org/html/rfc9110#section-15.5.2", "title": "Unauthorized",
                        "status": 401, "detail": "Not signed in: send a valid bearer token."}
    assert r.headers["content-type"] == "application/problem+json"
    r = client.get(PROBE_PATH, headers=as_role(NO_ROLE_OF_THIS_APP))
    assert r.status_code == 403
    assert r.json()["detail"] == "The token has no role that this route needs."


def test_development_headers_count_only_when_on():
    assert _client(dev_headers=False).get(PROBE_PATH, headers=as_role(ROLE)).status_code == 401


def test_dev_roles_are_comma_separated():
    client = _client(dev_headers=True)
    assert client.get(PROBE_PATH, headers=as_role(NO_ROLE_OF_THIS_APP, ROLE)).status_code == 200
    assert client.get(PROBE_PATH, headers={"X-Dev-User": "x", "X-Dev-Roles": f" {NO_ROLE_OF_THIS_APP} , {ROLE} "}).status_code == 200


def test_a_valid_bearer_token_signs_in():
    client = _client(**JWT_SETTINGS)
    assert client.get(PROBE_PATH, headers={"Authorization": f"Bearer {_token()}"}).status_code == 200
    one_role = _token(roles=ROLE)
    assert client.get(PROBE_PATH, headers={"Authorization": f"Bearer {one_role}"}).status_code == 200


def test_a_bad_token_is_401_and_a_token_without_the_role_is_403():
    client = _client(**JWT_SETTINGS)
    for token in [_token(exp=int(time.time()) - 10), _token(aud="other"), _token(iss="other"),
                  jwt.encode({"sub": "x", "exp": int(time.time()) + 60}, b"another-key-another-key-another!", "HS256")]:
        assert client.get(PROBE_PATH, headers={"Authorization": f"Bearer {token}"}).status_code == 401
    other = _token(roles=[NO_ROLE_OF_THIS_APP])
    assert client.get(PROBE_PATH, headers={"Authorization": f"Bearer {other}"}).status_code == 403


def test_settings_from_env():
    s = Settings.from_env({"ASPNETCORE_ENVIRONMENT": "Development", "READ_JWT_SIGNING_KEYS": base64.b64encode(KEY).decode(),
                           "READ_JWT_AUDIENCES": "a, b", "KAIROS_SCHEMA": "views"})
    assert s.dev_headers and s.jwt_signing_keys == [KEY] and s.jwt_audiences == ["a", "b"] and s.schema == "views"
    assert not Settings.from_env({}).dev_headers
    assert Settings.from_env({"KAIROS_DEMO": "1"}).dev_headers
