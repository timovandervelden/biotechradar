"""De gedeelde aanroep van het taalmodel, met een budgetgrens.

Het modelprofiel komt uit Beheer. Iedere aanroep reserveert vooraf budget in het gezamenlijke register.
De stap bewaart de bevroren invoer, het ruwe antwoord, het tokengebruik en de kosten in zijn eigen runtabel.
"""

from __future__ import annotations

import json
from copy import deepcopy
from decimal import Decimal
from typing import Any, Callable

from .step_errors import StepError
from .transport_errors import OUTPUT_TRUNCATED_MESSAGE, is_output_truncated, refused_before_processing
from .writing_rules import WRITING_RULES_VERSION
from .model_execution import ModelExecutionPreparationError, actual_cost_for_profile, estimate_input_tokens, reservation_for_profile
from .statussen import AiRunStatus
from .storage_core import StorageBudgetError
from .model_profiles import ModelProfileError, model_profile_block_reason, resolve_model_profile


class TaalmodelFout(StepError):
    """De modelstap kon niet veilig worden uitgevoerd."""


class InputTooLarge(TaalmodelFout):
    """De modelinvoer past niet binnen de invoergrens van het modelprofiel. Er is niets verstuurd."""


def resolve_profile(store: Any, fallback: Any, *, require_managed: bool, step: str = "context") -> dict[str, Any]:
    try:
        profile = resolve_model_profile(store, step, fallback, require_managed=require_managed)
    except ModelProfileError as error:
        raise TaalmodelFout(str(error)) from error
    reason = model_profile_block_reason(profile)
    if reason:
        raise TaalmodelFout(reason)
    return deepcopy(profile)


def estimated_input_tokens(transport: Any, frozen: dict[str, Any]) -> int:
    """Dezelfde schatting als vóór de modelaanroep, zonder aanroep en zonder budget."""
    builder = getattr(transport, "build_preflight_payload", None)
    try:
        request = builder(frozen) if callable(builder) else frozen
    except ValueError:
        request = frozen
    return estimate_input_tokens(request)


def build_frozen(profile: dict[str, Any], *, procedure_key: str, instructions: str, task: str, schema: dict[str, Any], model_input: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": schema.get("schema_version"),
        "writing_rules_version": WRITING_RULES_VERSION,
        "model": profile,
        "procedure": {"procedure_key": procedure_key, "fixed_instructions": instructions, "editable_text": task},
        "prompt": {"editable_text": task},
        "schema": schema,
        "model_input": model_input,
    }


def _usage(response: Any) -> dict[str, Any]:
    return response.get("usage") if isinstance(response, dict) and isinstance(response.get("usage"), dict) else {}


def budgeted_call(budget: Any, reservation: Decimal, send: Callable[[], Any],
                  cost_of: Callable[[Any], Decimal | None]) -> tuple[Any, Decimal | None]:
    """Reserveer, verstuur en boek af in het gezamenlijke budget.

    - Weigert de provider vóór verwerking (HTTP 402 of 429), dan komt de reservering vrij: er is niets betaald.
    - Faalt het versturen op een andere manier, dan blijft de reservering als onbekend verbruik staan.
    - Is de prijs niet te bepalen, dan telt de reservering als onbekend verbruik.
    """
    budget.reserve_model_budget(reservation)
    try:
        response = send()
    except BaseException as error:
        budget.settle_model_budget(reservation, status="uncertain", actual_cost_eur=None,
                                   cost_status="not_started" if refused_before_processing(error) else "unknown")
        raise
    try:
        cost = cost_of(response)
    except Exception:  # noqa: BLE001 - onbekende kosten worden als unknown vastgelegd
        cost = None
    budget.settle_model_budget(reservation, status="succeeded", cost_status="known" if cost is not None else "unknown", actual_cost_eur=cost)
    return response, cost


def call_model(transport: Callable[[dict[str, Any]], dict[str, Any]] | None, frozen: dict[str, Any], budget: Any) -> tuple[Any, dict[str, Any], dict[str, Any], Decimal | None]:
    """Voer één modelaanroep uit binnen het gezamenlijke budget.

    `budget` is de opslag met `reserve_model_budget` en `settle_model_budget`.
    Geeft (json, ruw antwoord, gebruik, kosten) terug.
    """
    if transport is None:
        raise TaalmodelFout("Het taalmodel is niet geconfigureerd: OPENROUTER_API_KEY of het modelprofiel ontbreekt.")
    builder = getattr(transport, "build_preflight_payload", None)
    try:
        request = builder(frozen) if callable(builder) else frozen
    except ValueError as error:
        raise TaalmodelFout(str(error)) from error
    limit = frozen["model"].get("max_input_tokens")
    estimate = estimate_input_tokens(request)
    if isinstance(limit, int) and estimate > limit:
        raise TaalmodelFout(f"De modelinvoer is te groot: circa {estimate} tokens bij een grens van {limit}. Kies minder onderdelen.")
    try:
        reservation = reservation_for_profile(frozen["model"])
    except ModelExecutionPreparationError as error:
        raise TaalmodelFout(f"Het modelprofiel heeft geen controleerbare kostengrens: {error}") from error
    response, cost = budgeted_call(budget, reservation, lambda: transport(deepcopy(frozen)),
                                   lambda response: actual_cost_for_profile(frozen["model"], _usage(response)))
    content = response.get("content") if isinstance(response, dict) else None
    usage = _usage(response)
    try:
        parsed = json.loads(content) if isinstance(content, str) else content
    except json.JSONDecodeError as error:
        raise TaalmodelFout("Het model gaf geen geldige JSON terug.") from error
    return parsed, response if isinstance(response, dict) else {}, usage, cost


def run_recorded(store: Any, table: str, run_id: str, transport: Callable[[dict[str, Any]], dict[str, Any]] | None,
                 frozen: dict[str, Any], normalise: Callable[[Any], Any], *,
                 stored: Callable[[Any], Any] = lambda content: content) -> tuple[Any, dict[str, Any], Decimal | None]:
    """Voer de modelaanroep uit en sluit de run in `table` af met de juiste status.

    Geeft (genormaliseerde inhoud, gebruik, kosten) terug.
    """
    try:
        parsed, raw, usage, cost = call_model(transport, frozen, store)
        content = normalise(parsed)
    except StorageBudgetError as error:
        store.finish_ai_run(table, run_id, AiRunStatus.BLOCKED, error=str(error))
        raise
    except TaalmodelFout as error:
        store.finish_ai_run(table, run_id, AiRunStatus.INVALID, error=str(error))
        raise
    except Exception as error:
        if is_output_truncated(error):
            store.finish_ai_run(table, run_id, AiRunStatus.UNCERTAIN, error=OUTPUT_TRUNCATED_MESSAGE)
            raise TaalmodelFout(OUTPUT_TRUNCATED_MESSAGE) from error
        store.finish_ai_run(table, run_id, AiRunStatus.UNCERTAIN, error=str(error)[:500])
        raise TaalmodelFout(f"De modelaanroep gaf geen bruikbaar antwoord: {error}") from error
    store.finish_ai_run(table, run_id, AiRunStatus.SUCCEEDED, result=stored(content), raw_response=raw, usage=usage, cost=cost)
    return content, usage, cost
