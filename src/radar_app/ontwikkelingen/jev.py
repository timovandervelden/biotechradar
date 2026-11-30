"""Jev-antwoorden lezen. Gedeeld door plaatsing en duiding; geen modelaanroep."""

from __future__ import annotations

from typing import Any, Callable

from ..step_errors import StepError


def read_choice(answer: Any, labels: set[str]) -> dict[str, Any]:
    """Lees een Choice-antwoord: gekozen label, kansen en zekerheid. Onbekende labels vallen weg."""
    if not isinstance(answer, dict):
        return {"label": None, "kansen": {}, "zekerheid": None}
    label = answer.get("choice", answer.get("answer"))
    probabilities = {key: float(value) for key, value in (answer.get("probabilities") or {}).items()
                     if key in labels and isinstance(value, (int, float)) and not isinstance(value, bool)}
    confidence = answer.get("confidence")
    return {"label": label if label in labels else None, "kansen": probabilities,
            "zekerheid": float(confidence) if isinstance(confidence, (int, float)) and not isinstance(confidence, bool) else None}


class JevVraagError(StepError):
    """Jev gaf geen herkenbaar antwoord."""


def vraag_jev(transport: Callable[[dict[str, Any]], Any], budget: Any, state: dict[str, Any], questions: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Eén Jev-aanroep binnen het budget. Geeft de antwoorden en een verslag voor de versie-inhoud."""
    from ..jev_client import JEV_MODEL_ID
    from ..taalmodel import budgeted_call
    from ..signal_triage import JEV_RESERVATION_EUR, jev_cost

    request = {"model": JEV_MODEL_ID, "state": state, "questions": questions}
    frozen = {"model": {"model_id": JEV_MODEL_ID, "provider_route": "alpha_decisions"}, "request": request}
    response, cost = budgeted_call(budget, JEV_RESERVATION_EUR, lambda: transport(frozen), jev_cost)
    answers = response.get("answers") if isinstance(response, dict) else None
    if not isinstance(answers, dict):
        raise JevVraagError("Jev gaf geen herkenbaar antwoord.")
    record = {"vragen": sorted(questions), "antwoorden": answers, "gebruik": response.get("usage") if isinstance(response.get("usage"), dict) else {},
              "kosten_usd": str(cost) if cost is not None else None, "model": response.get("model")}
    return answers, record
