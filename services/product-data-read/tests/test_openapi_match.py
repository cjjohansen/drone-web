"""The Python app against the C# app's contract (its openapi.json), with no database.

- Every GET route here is a GET operation of the contract: same path, same operationId, same query parameters, the
  same answers and security, and the row schema the contract names.
- Each Pydantic model of a route has exactly that schema's properties, with the same nullable ones (a nullable
  property is optional in the model, the others required) and the same uuid, date-time and date formats.
- whole_app: every GET operation of the contract is a route here. The slice gate leaves this one out (a slice is
  built before the others); the app gate runs it.
"""

import pytest

from conftest import FakeStore
from contract_routes import load_contract, row_ref
from product_data_read.app import create_app
from product_data_read.settings import Settings

# Settings() is Production: no development headers, so the served document declares only Bearer, as the contract does.
CONTRACT = load_contract()
OURS = create_app(Settings(), FakeStore()).openapi()


def _gets(doc):
    return {(path, op["operationId"]): op for path, item in doc.get("paths", {}).items() for m, op in item.items()
            if m == "get"}


CONTRACT_GETS = _gets(CONTRACT)
OUR_GETS = _gets(OURS)
SERVED = sorted(set(OUR_GETS) & set(CONTRACT_GETS))  # empty before the first slice


def test_no_route_outside_the_contract():
    assert set(OUR_GETS) - set(CONTRACT_GETS) == set()


@pytest.mark.whole_app
def test_every_contract_get_is_served():
    missing = sorted(set(CONTRACT_GETS) - set(OUR_GETS))
    assert not missing, f"{len(missing)} of {len(CONTRACT_GETS)} GET operations have no route yet: {missing}"


@pytest.mark.parametrize("key", SERVED, ids=[k[1] for k in SERVED])
def test_same_parameters_and_row_schema(key):
    theirs, ours = CONTRACT_GETS[key], OUR_GETS[key]
    assert {(p["name"], p["in"]) for p in theirs.get("parameters", [])} == {(p["name"], p["in"]) for p in ours.get("parameters", [])}
    assert row_ref(theirs) == row_ref(ours)
    is_list = "items" in theirs["responses"]["200"]["content"]["application/json"]["schema"]
    assert is_list == ("items" in ours["responses"]["200"]["content"]["application/json"]["schema"])
    assert set(theirs["responses"]) - {"200"} == set(ours["responses"]) - {"200", "422"}
    assert ours.get("security") == theirs.get("security")


def test_same_security_schemes():
    theirs = CONTRACT["components"]["securitySchemes"]
    ours = OURS["components"]["securitySchemes"]
    assert set(ours) == set(theirs) == {"Bearer"}
    for key in ("type", "scheme", "bearerFormat"):
        assert ours["Bearer"][key] == theirs["Bearer"][key]


def _nullable(prop) -> bool:
    t = prop.get("type")
    return (isinstance(t, list) and "null" in t) or any(x.get("type") == "null" for x in prop.get("anyOf", []))


@pytest.mark.parametrize("row", sorted({row_ref(OUR_GETS[key]) for key in SERVED}))
def test_model_has_the_contract_properties(row):
    theirs = CONTRACT["components"]["schemas"][row]["properties"]
    ours_schema = OURS["components"]["schemas"][row]
    ours = ours_schema["properties"]
    assert set(ours) == set(theirs)
    for name, prop in theirs.items():
        assert _nullable(prop) == _nullable(ours[name]), name
        assert (name in ours_schema.get("required", [])) == (not _nullable(prop)), name
        fmt = prop.get("format")
        if fmt in ("uuid", "date-time", "date"):
            our_formats = {ours[name].get("format")} | {x.get("format") for x in ours[name].get("anyOf", [])}
            assert fmt in our_formats, name
