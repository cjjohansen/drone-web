"""Reads Marten's view documents from Postgres. The only module that knows SQL.

Marten keeps each view row as one JSON document in the table <schema>.mt_doc_<type name in lower case>: the column
`id` holds the row's identity (a uuid) and the column `data` holds the row as JSONB. The C# app writes the JSON with
System.Text.Json and keeps the C# property names (PascalCase: SignalId, TagName, ...). The models in models.py read
those names and answer with the camelCase names of the C# endpoints.

This module never writes: the read side only reads what the C# app's projections built. Every connection runs in a
read-only transaction (postgresql_readonly), so a write fails in the database even if the role could write. It reads
only the view tables of this app's own context, through View; the kit's read-only check
(kits/python-fastapi/checks/read-only.mjs) checks that.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.engine import Engine
from sqlalchemy.exc import ProgrammingError


@dataclass(frozen=True)
class View:
    """One Marten view: the C# row type and the JSON key of its identity."""

    doc_type: str  # the C# class, e.g. SignalsRow (its row schema in the contract has the same name)
    id_key: str  # the identity property, e.g. SignalId

    @property
    def table(self) -> str:
        return f"mt_doc_{self.doc_type.lower()}"


class DocumentStore(Protocol):
    """What a route needs from the database. Tests pass a fake with the same three methods."""

    def list(self, view: View, filters: dict[str, UUID]) -> list[dict[str, Any]]:
        """Every row of the view whose JSON keys equal the filters (PascalCase key -> uuid)."""
        ...

    def load(self, view: View, row_id: UUID) -> dict[str, Any] | None:
        """The row with this identity, or None."""
        ...

    def load_key(self, view: View, key: str) -> dict[str, Any] | None:
        """The one row of a global view, whose identity is a fixed text, or None."""
        ...


class PostgresDocumentStore:
    """DocumentStore on SQLAlchemy 2 Core and psycopg 3, in read-only transactions."""

    def __init__(self, engine: Engine, schema: str = "public") -> None:
        self._engine = engine.execution_options(postgresql_readonly=True)
        self._schema = schema

    def _table(self, view: View) -> sa.TableClause:
        return sa.table(view.table, sa.column("id", PG_UUID(as_uuid=True)), sa.column("data", JSONB), schema=self._schema)

    def list(self, view: View, filters: dict[str, UUID]) -> list[dict[str, Any]]:
        t = self._table(view)
        query = sa.select(t.c.data).order_by(t.c.id)
        for key, value in filters.items():
            if key == view.id_key:
                query = query.where(t.c.id == value)
            else:
                query = query.where(sa.cast(t.c.data[key].astext, PG_UUID(as_uuid=True)) == value)
        return self._rows(query)

    def load(self, view: View, row_id: UUID) -> dict[str, Any] | None:
        t = self._table(view)
        rows = self._rows(sa.select(t.c.data).where(t.c.id == row_id))
        return rows[0] if rows else None

    def load_key(self, view: View, key: str) -> dict[str, Any] | None:
        t = sa.table(view.table, sa.column("id", sa.String), sa.column("data", JSONB), schema=self._schema)
        rows = self._rows(sa.select(t.c.data).where(t.c.id == key))
        return rows[0] if rows else None

    def _rows(self, query: sa.Select) -> list[dict[str, Any]]:
        try:
            with self._engine.connect() as conn:
                return [row[0] for row in conn.execute(query)]
        except ProgrammingError as e:
            # The table does not exist yet: the C# app has not started on this database. No rows, as Marten would say.
            if getattr(e.orig, "sqlstate", None) == "42P01":
                return []
            raise
