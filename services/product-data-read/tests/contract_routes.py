"""The GET operations of the contract (the C# app's openapi.json), sorted into the three view shapes a read side serves.

- a list view: the 200 answer is an array of rows; optional uuid filters in the query; no path parameter.
- a single view: one row by its id, one path parameter; 404 when no row has the id.
- a global view: one row for the whole context, no parameter.

The OpenAPI match test and the contract test read the routes from here, so neither holds a list of the app's routes.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[1]
# The kit parameter contract: the C# app's served OpenAPI document, relative to this app's folder.
CONTRACT_PATH = (APP_ROOT / "contract/openapi.json").resolve()


@dataclass(frozen=True)
class GetOperation:
    path: str
    operation_id: str
    query: tuple[str, ...]
    path_params: tuple[str, ...]
    is_list: bool
    row: str | None

    @property
    def shape(self) -> str:
        if self.is_list and not self.path_params:
            return "list"
        if not self.is_list and len(self.path_params) == 1:
            return "single"
        if not self.is_list and not self.path_params and not self.query:
            return "global"
        return "other"


def load_contract(path: Path = CONTRACT_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _answer_schema(op: dict) -> dict:
    return op.get("responses", {}).get("200", {}).get("content", {}).get("application/json", {}).get("schema", {})


def row_ref(op: dict) -> str | None:
    schema = _answer_schema(op)
    ref = (schema.get("items") or schema).get("$ref")
    return ref.rsplit("/", 1)[-1] if ref else None


def get_operations(doc: dict) -> list[GetOperation]:
    found = []
    for path, item in doc.get("paths", {}).items():
        op = item.get("get")
        if op is None:
            continue
        params = op.get("parameters", [])
        found.append(GetOperation(
            path=path,
            operation_id=op.get("operationId", ""),
            query=tuple(p["name"] for p in params if p.get("in") == "query"),
            path_params=tuple(p["name"] for p in params if p.get("in") == "path"),
            is_list=_answer_schema(op).get("type") == "array",
            row=row_ref(op),
        ))
    return sorted(found, key=lambda o: o.path)


def by_shape(ops: list[GetOperation], shape: str) -> list[GetOperation]:
    return [o for o in ops if o.shape == shape]
