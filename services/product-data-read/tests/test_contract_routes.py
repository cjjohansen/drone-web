"""The contract (the C# app's openapi.json) has only GET shapes this kit can serve and the contract test can compare.

No database: this reads the contract file only.
"""

from contract_routes import CONTRACT_PATH, by_shape, get_operations, load_contract


def test_the_contract_file_is_there():
    assert CONTRACT_PATH.is_file(), f"kit parameter contract: {CONTRACT_PATH} is not there"


def test_every_get_is_a_list_a_single_or_a_global_view():
    ops = get_operations(load_contract())
    assert ops, "the contract has no GET operation"
    assert not by_shape(ops, "other"), [o.path for o in by_shape(ops, "other")]


def test_every_get_names_its_row_schema():
    doc = load_contract()
    schemas = doc.get("components", {}).get("schemas", {})
    for op in get_operations(doc):
        assert op.row in schemas, (op.path, op.row)
