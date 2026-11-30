"""Controles op de invoer die de routes van meer dan één pagina gebruiken."""

from __future__ import annotations

from typing import Any

from .http_routes import Request
from .storage import StorageValidationError


def single_filters(r: Request, allowed: set[str], message: str) -> dict[str, list[str]]:
    filters = r.query
    if set(filters) - allowed or any(len(values) != 1 for values in filters.values()):
        raise StorageValidationError(message)
    return filters


def require_empty(payload: dict[str, Any], message: str) -> None:
    if payload:
        raise ValueError(message)
