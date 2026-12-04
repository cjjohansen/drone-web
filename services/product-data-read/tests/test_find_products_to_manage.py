"""Query slice FindProductsToManage: view ProductsUnderManagement (GET /product-data/products-under-management).

Unit tests on the fake store (no database), with Marten documents as the C# app stores them (PascalCase keys). The
rows come from the model's scenarios of the slice (product-lifecycle.kairos.yml, FindProductsToManage.tests).

The last test (marker contract) compares this route with the C# endpoint on the same Marten database. It uses the
fixtures of test_contract_csharp.py and needs a container engine, the .NET SDK and the C# app at the kit parameter
csharpApp; without them it is skipped with "cannot-run".
"""

from __future__ import annotations

from uuid import UUID

import pytest

from contract_routes import load_contract
from product_data_read.models import ProductsUnderManagementRow

PATH = "/product-data/products-under-management"
VELOX = "6a1f3c2e-4b5d-4e8f-9a0b-1c2d3e4f5a61"
VELOX3 = "7b2e4d3f-5c6e-4f90-8b1c-2d3e4f5a6b72"
F405 = "8c3f5e40-6d7f-4a01-9c2d-3e4f5a6b7c83"


def _doc(product_id, sku, brand, name, state, specified, review, replacement=None):
    """A ProductsUnderManagementRow document as Marten keeps it in mt_doc_productsundermanagementrow."""
    return {"ProductId": product_id, "Sku": sku, "Brand": brand, "Name": name, "LifecycleState": state,
            "Specified": specified, "Review": review, "ReplacementProductId": replacement}


# Scenario FollowsTheVeloxFromDraftToReplaced: the Velox is discontinued and replaced by the Velox V3 (a draft).
VELOX_DOC = _doc(VELOX, "TMOTOR-VELOX-V2306-1750KV", "T-Motor", "T-Motor Velox V2306 V2 1750KV", "discontinued", True,
                 "none", VELOX3)
VELOX3_DOC = _doc(VELOX3, "TMOTOR-VELOX-V2306V3-1950KV", "T-Motor", "T-Motor Velox V2306 V3 1950KV", "draft", False,
                  "none")
# Scenario ShowsEachProductWithItsStateAndReview: a draft with no specifications and no request.
F405_DOC = _doc(F405, "SPEEDYBEE-F405-V4", "SpeedyBee", "SpeedyBee F405 V4 Flight Controller", "draft", False, "none")


def test_answers_each_row_in_camel_case_with_a_null(client, store):
    store.docs["ProductsUnderManagementRow"] = [VELOX_DOC, VELOX3_DOC]
    r = client.get(PATH)
    assert r.status_code == 200
    assert r.json() == [
        {"productId": VELOX, "sku": "TMOTOR-VELOX-V2306-1750KV", "brand": "T-Motor",
         "name": "T-Motor Velox V2306 V2 1750KV", "lifecycleState": "discontinued", "specified": True,
         "review": "none", "replacementProductId": VELOX3},
        {"productId": VELOX3, "sku": "TMOTOR-VELOX-V2306V3-1950KV", "brand": "T-Motor",
         "name": "T-Motor Velox V2306 V3 1950KV", "lifecycleState": "draft", "specified": False, "review": "none",
         "replacementProductId": None},
    ]


def test_no_document_is_an_empty_list(client):
    r = client.get(PATH)
    assert r.status_code == 200
    assert r.json() == []


def test_filter_product_id(client, store):
    store.docs["ProductsUnderManagementRow"] = [VELOX_DOC, VELOX3_DOC, F405_DOC]
    r = client.get(PATH, params={"productId": F405})
    assert r.status_code == 200
    assert [row["productId"] for row in r.json()] == [F405]
    assert store.calls[-1][2] == {"ProductId": UUID(F405)}


def test_filter_replacement_product_id(client, store):
    store.docs["ProductsUnderManagementRow"] = [VELOX_DOC, VELOX3_DOC, F405_DOC]
    r = client.get(PATH, params={"replacementProductId": VELOX3})
    assert r.status_code == 200
    assert [row["productId"] for row in r.json()] == [VELOX]


@pytest.mark.parametrize("name", ["productId", "replacementProductId"])
def test_a_filter_that_is_not_a_uuid_is_400(client, store, name):
    store.docs["ProductsUnderManagementRow"] = [VELOX_DOC]
    r = client.get(PATH, params={name: "not-a-uuid"})
    assert r.status_code == 400
    assert r.headers["content-type"].startswith("application/problem+json")
    assert name in r.text


def test_needs_no_sign_in_as_the_csharp_endpoint(client, store):
    """The contract declares no security for this GET (the model's actors have no role), so a call with no sign-in
    and a call by a caller with another role both answer 200, as the C# endpoint does."""
    store.docs["ProductsUnderManagementRow"] = [F405_DOC]
    assert client.get(PATH).status_code == 200
    assert client.get(PATH, headers={"X-Dev-User": "someone", "X-Dev-Roles": "another-role"}).status_code == 200


def test_the_document_shape_is_the_contract_row_in_pascal_case():
    """The contract over the view document: a Marten document has one PascalCase key per property of the contract's
    row schema (the C# property names), and the model reads exactly those keys and answers the camelCase names."""
    props = load_contract()["components"]["schemas"]["ProductsUnderManagementRow"]["properties"]
    assert {name[0].upper() + name[1:] for name in props} == set(VELOX_DOC)
    assert set(ProductsUnderManagementRow.model_validate(VELOX_DOC).model_dump(by_alias=True)) == set(props)


@pytest.mark.contract
def test_same_json_as_the_csharp_endpoint(csharp, python_app, seeded):
    """This route against the C# endpoint, on the Marten database the C# app filled from the model's scenarios:
    the unfiltered list, each filter value in it, and a filter that is not a uuid."""
    from test_contract_csharp import _same

    _, rows = _same(csharp, python_app, PATH, {})
    assert rows, "the list stayed empty, so it proves nothing"
    compared = 1
    for name in ("productId", "replacementProductId"):
        for value in sorted({str(r[name]) for r in rows if r.get(name)}):
            _same(csharp, python_app, PATH, {}, params={name: value})
            compared += 1
        _same(csharp, python_app, PATH, {}, params={name: "not-a-uuid"})
        compared += 1
    print(f"\ncontract FindProductsToManage: {len(rows)} rows, {compared} GET calls compared", flush=True)


# The fixtures of the contract test (Postgres in a container, the C# app, the seeded views, this app on them).
from test_contract_csharp import csharp, postgres, python_app, seeded  # noqa: E402,F401
