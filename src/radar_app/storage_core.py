"""Gedeelde fouttypen en waardeconversie voor PostgreSQL-opslag.

Deze module kent geen ResearchStore; opslagmodules kunnen haar zonder cirkelimport gebruiken.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID


class StorageError(RuntimeError):
    """De eigen onderzoeksopslag is niet beschikbaar of ongeldig gebruikt."""


class StorageValidationError(ValueError):
    """De toepassingsinvoer voldoet niet aan het opslagcontract."""


class StorageConflictError(StorageValidationError):
    """De schrijvende aanvraag gebruikt een verouderde versie."""


class ProcessingBusyError(StorageError):
    """Een andere uitvoering heeft het databaseslot al."""


class StorageBudgetError(StorageValidationError):
    """De gedeelde budgetgrens laat geen nieuwe reservering toe."""


def parse_uuid(value: Any, message: str) -> str:
    """Geef de standaardtekst van een UUID. Bij een ongeldige waarde volgt een StorageValidationError met `message`."""
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as error:
        raise StorageValidationError(message) from error


def _json_value(value: Any) -> Any:
    if isinstance(value, str):
        return json.loads(value)
    return value


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _serializable(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, UUID):
        return str(value)
    return value
