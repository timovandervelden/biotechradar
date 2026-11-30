"""Gedeelde voorbereiding en kostenregels voor opgeslagen modelruns.

Deze module doet geen provider-call en schrijft geen opslag. De route die een
modelrun opslaat blijft verantwoordelijk voor de atomische reservering. Door
de voorbereiding hier te delen, gebruiken extractie en latere modelroutes
dezelfde invoercontrole, reserveringsberekening en herstelparameters.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_UP
from math import ceil
from typing import Any, Callable


class ModelExecutionPreparationError(ValueError):
    """De aanvraag kan niet veilig worden voorbereid."""


class ModelExecutionBudgetError(ModelExecutionPreparationError):
    """De aanvraag past niet binnen de bekende modelgrenzen."""


@dataclass(frozen=True)
class ExecutionPreparation:
    """Resultaat van de controle vóór reserveren of verzenden."""

    request: dict[str, Any]
    input_preflight: dict[str, Any]
    reservation_eur: Decimal
    max_retries: int

    def as_audit(self) -> dict[str, Any]:
        return {
            "input_preflight": self.input_preflight,
            "reservation_eur": str(self.reservation_eur),
            "max_retries": self.max_retries,
        }


def _decimal(value: Any, label: str) -> Decimal:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ModelExecutionPreparationError(f"{label} moet een geldig bedrag zijn.") from error
    if not parsed.is_finite() or parsed < 0:
        raise ModelExecutionPreparationError(f"{label} moet eindig en niet-negatief zijn.")
    return parsed


def estimate_input_tokens(request: Any) -> int:
    """Schat tokens conservatief vóór de provider-call.

    De payload wordt eerst op dezelfde JSON-manier geserialiseerd als de
    transportlaag. Vier UTF-8 bytes per token is bewust ruim genoeg voor deze
    preflight; het blijft een schatting en wordt daarom zichtbaar opgeslagen.
    """

    encoded = json.dumps(request, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return max(1, ceil(len(encoded) / 4))


def reservation_for_profile(profile: dict[str, Any]) -> Decimal:
    """Bereken de conservatieve reservering voor één modelpoging."""

    if not isinstance(profile, dict):
        raise ModelExecutionPreparationError("Het modelprofiel ontbreekt.")
    required = (
        "max_input_tokens", "max_output_tokens", "max_reasoning_tokens",
        "input_price_eur_per_million", "output_price_eur_per_million",
        "reasoning_price_eur_per_million", "currency_rate_eur", "surcharge_ratio",
    )
    if any(key not in profile for key in required):
        raise ModelExecutionPreparationError("Het modelprofiel bevat geen volledige kosten- en tokenbovengrens.")
    limits = {}
    for key in ("max_input_tokens", "max_output_tokens", "max_reasoning_tokens"):
        value = profile[key]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0 or (key != "max_reasoning_tokens" and value <= 0):
            raise ModelExecutionPreparationError(f"{key} moet een geldige positieve bovengrens zijn.")
        limits[key] = value
    amount = (
        Decimal(limits["max_input_tokens"]) * _decimal(profile["input_price_eur_per_million"], "Invoerprijs")
        + Decimal(limits["max_output_tokens"]) * _decimal(profile["output_price_eur_per_million"], "Uitvoerprijs")
        + Decimal(limits["max_reasoning_tokens"]) * _decimal(profile["reasoning_price_eur_per_million"], "Redeneerprijs")
    ) / Decimal(1_000_000)
    currency_rate = _decimal(profile["currency_rate_eur"], "Valutakoers")
    if currency_rate <= 0:
        raise ModelExecutionPreparationError("Valutakoers moet groter dan nul zijn.")
    amount *= currency_rate
    surcharge = _decimal(profile["surcharge_ratio"], "Toeslag")
    return (amount * (Decimal("1") + surcharge)).quantize(Decimal("0.000001"), rounding=ROUND_UP)


def actual_cost_for_profile(profile: dict[str, Any], usage: dict[str, Any]) -> Decimal | None:
    """Bereken werkelijk verbruik als de provider bruikbare usage geeft."""

    if not isinstance(usage, dict):
        return None
    token_counts = {}
    for key in ("input_tokens", "output_tokens", "reasoning_tokens"):
        value = usage.get(key, 0) if key == "reasoning_tokens" else usage.get(key)
        if not isinstance(value, (int, float, Decimal)) or isinstance(value, bool):
            if key == "reasoning_tokens" and key in usage:
                _decimal(value, f"Werkelijke {key}")
            return None
        count = _decimal(value, f"Werkelijke {key}")
        if count != count.to_integral_value():
            raise ModelExecutionPreparationError(f"Werkelijke {key} moet een geheel aantal tokens zijn.")
        token_counts[key] = count
    input_tokens = token_counts["input_tokens"]
    output_tokens = token_counts["output_tokens"]
    reasoning_tokens = token_counts["reasoning_tokens"]
    amount = (
        input_tokens * _decimal(profile["input_price_eur_per_million"], "Invoerprijs")
        + output_tokens * _decimal(profile["output_price_eur_per_million"], "Uitvoerprijs")
        + reasoning_tokens * _decimal(profile["reasoning_price_eur_per_million"], "Redeneerprijs")
    ) / Decimal(1_000_000)
    currency_rate = _decimal(profile["currency_rate_eur"], "Valutakoers")
    if currency_rate <= 0:
        raise ModelExecutionPreparationError("Valutakoers moet groter dan nul zijn.")
    limits = {
        "input_tokens": profile.get("max_input_tokens"),
        "output_tokens": profile.get("max_output_tokens"),
        "reasoning_tokens": profile.get("max_reasoning_tokens", 0),
    }
    for key, value in limits.items():
        if not isinstance(value, int) or isinstance(value, bool) or value < 0 or (key != "reasoning_tokens" and value <= 0):
            raise ModelExecutionPreparationError(f"{key} moet een geldige bovengrens zijn.")
        if token_counts[key] > value:
            raise ModelExecutionPreparationError("Modelgebruik overschrijdt de bevroren tokenlimiet.")
    amount *= currency_rate
    return (amount * (Decimal("1") + _decimal(profile["surcharge_ratio"], "Toeslag"))).quantize(Decimal("0.000001"), rounding=ROUND_UP)


class SharedModelExecution:
    """Deelbare controle rond een duurzame modelrun.

    ``start_method`` en ``retry_method`` zijn opslagfuncties. Zij voeren de
    atomische databasehandeling uit, zodat gelijktijdige aanvragen niet twee
    reserveringen kunnen aanmaken. Deze klasse legt alleen de gedeelde
    voorbereidings- en aanroepvorm vast.
    """

    def __init__(self, *, request_builder: Callable[[dict[str, Any]], dict[str, Any]] | None = None):
        self.request_builder = request_builder

    def prepare(self, frozen: dict[str, Any]) -> ExecutionPreparation:
        if not isinstance(frozen, dict):
            raise ModelExecutionPreparationError("De bevroren modelinvoer moet een object zijn.")
        model = frozen.get("model")
        if not isinstance(model, dict):
            raise ModelExecutionPreparationError("De bevroren modelinvoer mist het modelprofiel.")
        request = self.request_builder(frozen) if self.request_builder else frozen
        if not isinstance(request, dict):
            raise ModelExecutionPreparationError("De providerpayload moet een object zijn.")
        max_input = model.get("max_input_tokens")
        if not isinstance(max_input, int) or isinstance(max_input, bool) or max_input <= 0:
            raise ModelExecutionPreparationError("De maximale invoerlengte ontbreekt.")
        estimated = estimate_input_tokens(request)
        preflight = {
            "status": "ok" if estimated <= max_input else "blocked_oversize",
            "conservative_input_tokens": estimated,
            "max_input_tokens": max_input,
            "request_bytes": len(json.dumps(request, ensure_ascii=False, separators=(",", ":")).encode("utf-8")),
            "basis": "dezelfde JSON-providerpayload als de transportlaag",
        }
        if estimated > max_input:
            raise ModelExecutionBudgetError(
                f"De volledige modelinvoer is te groot ({estimated} conservatieve tokens, maximum {max_input})."
            )
        max_retries = (frozen.get("configuration") or {}).get("max_retries", 0)
        if not isinstance(max_retries, int) or isinstance(max_retries, bool) or not 0 <= max_retries <= 1:
            raise ModelExecutionPreparationError("Het maximum voor herstelpogingen moet 0 of 1 zijn.")
        return ExecutionPreparation(request, preflight, reservation_for_profile(model), max_retries)

    @staticmethod
    def start(start_method: Callable[..., dict[str, Any]], frozen: dict[str, Any], fingerprint: str, preparation: ExecutionPreparation) -> dict[str, Any]:
        return start_method(frozen, fingerprint, preparation.reservation_eur)

    @staticmethod
    def retry(retry_method: Callable[..., dict[str, Any]], run_id: str, preparation: ExecutionPreparation) -> dict[str, Any]:
        return retry_method(run_id, preparation.reservation_eur, preparation.max_retries)
