"""How the app starts: Uvicorn's factory mode (`uvicorn product_data_read.app:create_app --factory`), and the slices."""

import importlib
import pkgutil

import uvicorn
from fastapi import FastAPI

from product_data_read import slices


def test_importing_the_module_builds_no_app():
    module = importlib.import_module("product_data_read.app")
    assert not hasattr(module, "app")


def test_uvicorn_factory_mode_builds_the_app_without_a_database(monkeypatch):
    # create_engine is lazy: building the app opens no connection, so no database is needed here.
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://nobody:nothing@127.0.0.1:1/none")
    config = uvicorn.Config("product_data_read.app:create_app", factory=True)
    config.load()
    assert isinstance(config.loaded_app, FastAPI) or isinstance(getattr(config.loaded_app, "app", None), FastAPI)


def test_every_slice_module_has_a_router():
    names = [m.name for m in pkgutil.iter_modules(slices.__path__) if not m.name.startswith("_")]
    assert len(slices.ROUTERS) == len(names)


def test_the_store_opens_read_only_transactions():
    # The psycopg dialect of SQLAlchemy honours postgresql_readonly (kit rules.md: the read side never writes).
    from sqlalchemy import create_engine
    from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg

    from product_data_read.store import PostgresDocumentStore

    assert hasattr(PGDialect_psycopg, "set_readonly")
    store = PostgresDocumentStore(create_engine("postgresql+psycopg://nobody:nothing@127.0.0.1:1/none"))
    assert store._engine.get_execution_options().get("postgresql_readonly") is True
