"""The FastAPI app: settings, the document store and one router per query slice.

Run it:  uv run uvicorn product_data_read.app:create_app --factory --port <port>

Uvicorn's factory mode calls create_app() when the server starts. This module builds no app when it is imported,
so importing it needs no database and no environment.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from sqlalchemy import create_engine

from . import dev_signin, openapi_docs
from .problems import ProblemError, problem_response
from .settings import Settings
from .slices import ROUTERS
from .store import DocumentStore, PostgresDocumentStore
from .user_jwts import UserJwtsSource

TITLE = "Drone Web Product Data: read side (Python)"


def create_app(settings: Settings | None = None, store: DocumentStore | None = None) -> FastAPI:
    """The app. Tests pass their own settings and a fake store; without them it reads the environment and Postgres."""
    settings = settings or Settings.from_env()
    if store is None:
        engine = create_engine(settings.database_url, pool_pre_ping=True)
        store = PostgresDocumentStore(engine, settings.schema)

    app = FastAPI(
        title=TITLE,
        version="0.1.0",
        description=openapi_docs.description(settings.dev_headers),
        swagger_ui_parameters=openapi_docs.swagger_ui_parameters(settings.dev_headers),
        # Development: dev_signin serves /docs, with the sign-in panel. Production: FastAPI's own page.
        docs_url=None if settings.dev_headers else "/docs",
    )
    app.state.settings = settings
    app.state.store = store

    @app.exception_handler(ProblemError)
    async def _problem(_: Request, exc: ProblemError):
        return problem_response(exc.status, exc.detail)

    for router in ROUTERS:
        app.include_router(router)
    openapi_docs.install(app, settings.dev_headers)
    if settings.dev_headers:
        source = UserJwtsSource(settings.user_jwts_project, settings.user_jwts_env)
        dev_signin.install(app, source, openapi_docs.swagger_ui_parameters(True), settings.demo_anonymous)
    return app
