"""Shared FastAPI dependencies."""

from __future__ import annotations

from fastapi import Request

from .store import DocumentStore


def get_store(request: Request) -> DocumentStore:
    """The document store the app was made with (tests replace it with a fake)."""
    return request.app.state.store
