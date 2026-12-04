"""Test helpers: a fake document store, a client with the development headers on, and the gate's exit codes.

The fake store holds Marten documents as the C# app stores them (PascalCase keys) and filters them the way
PostgresDocumentStore does, so the unit tests need no database.

Exit codes (the kit gate, ADR-0163 decision 2): 0 pass, 1 fail, 2 cannot run. pytest's own codes are mapped:
no test collected (5) is a fail (1): a slice with no tests proves nothing; a run whose contract tests were all
skipped because a container engine or the .NET SDK is missing ("cannot-run") is 2.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient

from product_data_read.app import create_app
from product_data_read.auth import require_role
from product_data_read.roles import ALL_ROLES
from product_data_read.settings import Settings
from product_data_read.store import View

PROBE_PATH = "/kit-probe"
NO_ROLE_OF_THIS_APP = "no-role-of-this-app"


def as_role(*roles: str, user: str = "test-user") -> dict[str, str]:
    """The development headers of a caller with these roles."""
    return {"X-Dev-User": user, "X-Dev-Roles": ",".join(roles)}


class FakeStore:
    """DocumentStore in memory: {doc_type: [document, ...]}. Records each call, so a test can check the filters."""

    def __init__(self, docs: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.docs = docs or {}
        self.calls: list[tuple[str, str, Any]] = []

    def list(self, view: View, filters: dict[str, UUID]) -> list[dict[str, Any]]:
        self.calls.append(("list", view.doc_type, filters))
        rows = self.docs.get(view.doc_type, [])
        return [r for r in rows if all(str(r.get(k)) == str(v) for k, v in filters.items())]

    def load(self, view: View, row_id: UUID) -> dict[str, Any] | None:
        self.calls.append(("load", view.doc_type, row_id))
        return next((r for r in self.docs.get(view.doc_type, []) if str(r[view.id_key]) == str(row_id)), None)

    def load_key(self, view: View, key: str) -> dict[str, Any] | None:
        self.calls.append(("load_key", view.doc_type, key))
        return next((r for r in self.docs.get(view.doc_type, []) if r[view.id_key] == key), None)


def probe_app(settings: Settings, role: str = ALL_ROLES[0]) -> FastAPI:
    """The app with one extra GET route that needs `role`, so the sign-in tests need no query slice."""
    app = create_app(settings, FakeStore())
    probe = APIRouter(dependencies=[Depends(require_role(role))])

    @probe.get(PROBE_PATH, operation_id="KitProbe")
    def kit_probe() -> dict[str, str]:
        return {"ok": "yes"}

    app.include_router(probe)
    return app


@pytest.fixture
def store() -> FakeStore:
    return FakeStore()


@pytest.fixture
def client(store: FakeStore) -> TestClient:
    return TestClient(create_app(Settings(dev_headers=True), store))


_cannot_run: list[str] = []


def pytest_runtest_logreport(report):
    if report.skipped and "contract" in report.keywords and "cannot-run" in str(report.longrepr):
        _cannot_run.append(report.nodeid)


def pytest_sessionfinish(session, exitstatus):
    if exitstatus == pytest.ExitCode.NO_TESTS_COLLECTED:
        session.exitstatus = 1
    elif exitstatus == pytest.ExitCode.OK and _cannot_run:
        session.exitstatus = 2
