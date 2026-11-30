"""Gedeeld contract voor modelkeuze per werkelijk AI-gestuurde stap."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any


# Een API-sleutel als los woord: "sk-" plus een lang token. Gewone tekst als "risk-analyse" of "task-stap" is geen sleutel.
_API_KEY = re.compile(r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}")


def looks_like_secret(text: str) -> bool:
    """Waar als de tekst een API-sleutel, bearer-token of PEM-sleutel bevat."""
    lowered = text.lower()
    return "bearer " in lowered or "-----begin" in lowered or bool(_API_KEY.search(text))


MODEL_STEP_DEFINITIONS = {
    "extraction": {
        "label": "Extractie: bron naar signaalkaart",
        "document_key": "prompts_procedures",
        "procedure_key": "article-to-signal-card",
    },
    "development": {
        "label": "Ontwikkeling vormen",
        "document_key": "development_procedure",
        "procedure_key": "development-discovery",
    },
    "context": {
        "label": "Contextduiding: transitie, knelpunten en instrumenten",
        "document_key": "context_questions",
        "procedure_key": "context-research",
    },
}

MODEL_STEP_ALIASES = {
    "prompts_procedures": "extraction",
    "article-to-signal-card": "extraction",
    "development_procedure": "development",
    "development-discovery": "development",
    "context_questions": "context",
    "context-research": "context",
    "context_research": "context",
}

MODEL_PROFILE_FIELDS = {
    "provider",
    "provider_route",
    "provider_slug",
    "provider_allow_fallbacks",
    "model_id",
    "compatibility_status",
    "supports_json_object",
    "supports_json_schema",
    "supports_temperature",
    "supports_max_tokens",
    "supports_provider_require_parameters",
    "input_price_eur_per_million",
    "output_price_eur_per_million",
    "reasoning_price_eur_per_million",
    "max_input_tokens",
    "max_output_tokens",
    "max_reasoning_tokens",
    "currency_rate_eur",
    "surcharge_ratio",
    "timeout_seconds",
    "max_retries",
    "configuration_version",
}


class ModelProfileError(ValueError):
    """De gekozen profielconfiguratie staat geen veilige modelcall toe."""


def normalise_model_step(value: str) -> str:
    step = MODEL_STEP_ALIASES.get(value, value)
    if step not in MODEL_STEP_DEFINITIONS:
        raise ValueError("Onbekende AI-stap voor modelconfiguratie.")
    return step


def _decimal(value: Any, field: str, *, minimum: Decimal, strictly_positive: bool = False) -> str:
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"{field} moet een geldige prijsinstelling zijn.") from error
    if not parsed.is_finite() or parsed < minimum or (strictly_positive and parsed <= minimum):
        comparison = "groter dan nul" if strictly_positive else "niet-negatief"
        raise ValueError(f"{field} moet {comparison} zijn.")
    return str(parsed)


def _integer(value: Any, field: str, *, minimum: int, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field} moet een geheel getal zijn.")
    if value < minimum or (maximum is not None and value > maximum):
        bound = f"tussen {minimum} en {maximum}" if maximum is not None else f"minimaal {minimum}"
        raise ValueError(f"{field} moet {bound} zijn.")
    return value


def _boolean(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} moet waar of onwaar zijn.")
    return value


def normalise_model_profile(payload: dict[str, Any], *, configuration_version: str | None = None) -> dict[str, Any]:
    """Validate one safe, OpenRouter-specific profile for a new immutable version."""
    if not isinstance(payload, dict):
        raise ValueError("Een modelconfiguratie moet een JSON-object zijn.")
    unknown = set(payload) - MODEL_PROFILE_FIELDS
    if unknown:
        names = ", ".join(sorted(unknown))
        if any(marker in name.lower() for name in unknown for marker in ("secret", "api_key", "token_value", "authorization")):
            raise ValueError("secrets mogen niet in een modelconfiguratie worden opgeslagen.")
        raise ValueError(f"onbekende modelinstelling: {names}.")
    if any(looks_like_secret(str(value)) for value in payload.values()):
        raise ValueError("secrets mogen niet in een modelconfiguratie worden opgeslagen.")

    provider = payload.get("provider")
    route = payload.get("provider_route")
    provider_slug = payload.get("provider_slug")
    provider_allow_fallbacks = payload.get("provider_allow_fallbacks", True)
    model_id = payload.get("model_id")
    if provider != "OpenRouter":
        raise ValueError("Alleen de bestaande OpenRouter-providerroute kan worden opgeslagen.")
    if route not in {"chat_completions", "alpha_decisions"}:
        raise ValueError("provider_route moet chat_completions of alpha_decisions zijn.")
    if provider_slug is not None and (
        not isinstance(provider_slug, str)
        or not provider_slug.strip()
        or any(character.isspace() for character in provider_slug)
    ):
        raise ValueError("provider_slug moet een niet-lege provider-ID zonder spaties zijn.")
    provider_allow_fallbacks = _boolean(provider_allow_fallbacks, "provider_allow_fallbacks")
    if not isinstance(model_id, str) or not model_id.strip() or any(character.isspace() for character in model_id):
        raise ValueError("model_id moet een exacte, niet-lege model-ID zonder spaties zijn.")

    compatibility = payload.get("compatibility_status")
    if compatibility not in {"compatible", "incompatible", "unknown"}:
        raise ValueError("compatibility_status moet compatible, incompatible of unknown zijn.")
    capabilities = {
        field: _boolean(payload.get(field), field)
        for field in (
            "supports_json_object",
            "supports_temperature",
            "supports_max_tokens",
            "supports_provider_require_parameters",
        )
    }
    capabilities["supports_json_schema"] = _boolean(payload.get("supports_json_schema", False), "supports_json_schema")
    if route == "alpha_decisions":
        if model_id != "typesafe/jev-1.13":
            raise ValueError("De Decisions-route is in deze iteratie alleen beschikbaar voor typesafe/jev-1.13.")
        if provider_allow_fallbacks:
            raise ValueError("De Jev Decisions-route staat geen stille providervalidatie of fallback toe.")
        capabilities = {key: False for key in capabilities}
    result = {
        "provider": provider,
        "provider_route": route,
        "provider_slug": provider_slug.strip() if isinstance(provider_slug, str) else None,
        "provider_allow_fallbacks": provider_allow_fallbacks,
        "model_id": model_id.strip(),
        "compatibility_status": compatibility,
        **capabilities,
        "input_price_eur_per_million": _decimal(payload.get("input_price_eur_per_million"), "input_price_eur_per_million", minimum=Decimal("0")),
        "output_price_eur_per_million": _decimal(payload.get("output_price_eur_per_million"), "output_price_eur_per_million", minimum=Decimal("0")),
        "reasoning_price_eur_per_million": _decimal(payload.get("reasoning_price_eur_per_million"), "reasoning_price_eur_per_million", minimum=Decimal("0")),
        "max_input_tokens": _integer(payload.get("max_input_tokens"), "max_input_tokens", minimum=1),
        "max_output_tokens": _integer(payload.get("max_output_tokens"), "max_output_tokens", minimum=1),
        "max_reasoning_tokens": _integer(payload.get("max_reasoning_tokens"), "max_reasoning_tokens", minimum=0),
        "currency_rate_eur": _decimal(payload.get("currency_rate_eur"), "currency_rate_eur", minimum=Decimal("0"), strictly_positive=True),
        "surcharge_ratio": _decimal(payload.get("surcharge_ratio"), "surcharge_ratio", minimum=Decimal("0")),
        "timeout_seconds": _integer(payload.get("timeout_seconds"), "timeout_seconds", minimum=1, maximum=300),
        "max_retries": _integer(payload.get("max_retries"), "max_retries", minimum=0, maximum=1),
        "configuration_version": configuration_version or payload.get("configuration_version") or "onbekend",
        "managed": True,
        "secrets_excluded": True,
    }
    if not isinstance(result["configuration_version"], str) or not result["configuration_version"].strip():
        raise ValueError("configuration_version moet niet-lege tekst zijn.")
    return result


def model_profile_block_reason(profile: Any) -> str | None:
    """Return a visible pre-call reason, or None when the managed profile is usable."""
    if not isinstance(profile, dict):
        return "De modelconfiguratie ontbreekt; kies eerst per AI-stap een profiel in Beheer."
    if not profile.get("managed"):
        return None
    if profile.get("status") == "not_configured" or not profile.get("model_id"):
        return "De modelconfiguratie ontbreekt; kies eerst per AI-stap een profiel in Beheer."
    if profile.get("compatibility_status") != "compatible":
        return "De modelconfiguratie heeft geen bevestigde compatibiliteit met de bestaande OpenRouter-route."
    if profile.get("provider_route") == "alpha_decisions":
        if profile.get("model_id") != "typesafe/jev-1.13":
            return "De Decisions-route vereist het vastgezette model typesafe/jev-1.13."
        return None
    checks = {
        "supports_json_object": "JSON-objectuitvoer",
        "supports_temperature": "temperature=0",
        "supports_max_tokens": "max_tokens",
        "supports_provider_require_parameters": "provider.require_parameters",
    }
    for field, label in checks.items():
        if profile.get(field) is not True:
            return f"De gekozen modelconfiguratie ondersteunt {label} niet; de modelcall is geblokkeerd."
    try:
        candidate = {
            key: value
            for key, value in profile.items()
            if key not in {"managed", "secrets_excluded", "status"}
        }
        normalise_model_profile(candidate, configuration_version=str(profile.get("configuration_version") or ""))
    except ValueError as error:
        return str(error)
    return None


def resolve_model_profile(
    store: Any,
    step: str,
    fallback: Any,
    *,
    require_managed: bool = False,
) -> dict[str, Any]:
    """Resolve the stored profile, with legacy fallback only outside production."""
    canonical_step = normalise_model_step(step)
    stored = store.get_current_model_profile(canonical_step)
    if isinstance(stored, dict) and stored.get("model_id"):
        if require_managed and stored.get("managed") is not True:
            raise ModelProfileError(
                "De opgeslagen modelconfiguratie is niet als beheerde versie vastgelegd; kies een nieuwe versie in Beheer."
            )
        reason = model_profile_block_reason(stored)
        if reason:
            raise ModelProfileError(reason)
        return stored
    if require_managed:
        raise ModelProfileError(
            "De modelconfiguratie ontbreekt; kies eerst per AI-stap een profiel in Beheer."
        )
    if callable(fallback):
        return fallback()
    if isinstance(fallback, dict):
        reason = model_profile_block_reason(fallback)
        if reason:
            raise ModelProfileError(reason)
        return fallback
    raise ModelProfileError("De modelconfiguratie ontbreekt vóór de modelcall.")


def public_step_profile(store: Any, step: str, settings: Any, require_managed: bool) -> dict[str, Any]:
    """Het modelprofiel van een AI-stap zoals Beheer het toont, zonder sleutels."""
    stored = store.get_current_model_profile(step)
    if isinstance(stored, dict) and stored.get("model_id"):
        reason = model_profile_block_reason(stored)
        return {"status": "configured" if reason is None else "blocked", **stored, **({"reason": reason} if reason else {})}
    if require_managed:
        return {"status": "not_configured", "model_id": "UNKNOWN", "configuration_version": "UNKNOWN", "reason": "Kies eerst per AI-stap een modelprofiel in Beheer."}
    try:
        return {"status": "configured", **settings.profile()}
    except Exception as error:  # noqa: BLE001 - de reden staat in het profiel
        return {"status": "not_configured", "model_id": settings.model_id or "UNKNOWN", "reason": str(error)}
