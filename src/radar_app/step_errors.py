"""Gedeelde foutfamilie voor AI-stappen.

Iedere stap houdt eigen foutnamen, maar erft van deze basisklassen. De
HTTP-laag vertaalt alleen de basisklassen naar een statuscode.
"""

from __future__ import annotations

from typing import Any


class StepValidationError(ValueError):
    """Invoer of modeluitvoer voldoet niet aan het contract van de stap (400)."""


class StepError(RuntimeError):
    """De stap kan niet veilig worden afgerond (503)."""


class StepBudgetError(StepError):
    """De aanroep past niet binnen het gezamenlijke budget (409)."""


class StepTransportUncertain(StepError):
    """Verzending kan zijn gestart; antwoord en providerkosten zijn onzeker (502)."""

    def __init__(self, message: str, run_id: str | None = None, provider_diagnosis: dict[str, Any] | None = None):
        super().__init__(message)
        self.run_id = run_id
        self.provider_diagnosis = provider_diagnosis
