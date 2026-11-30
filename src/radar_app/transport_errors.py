"""Veilige, niet-inhoudelijke diagnose van providertransportfouten."""

from __future__ import annotations

import re
from typing import Any


_SAFE_CATEGORIES = frozenset({"provider_http_error", "transport_error", "invalid_response"})
_SAFE_CODES = frozenset(
    {
        "invalid_request",
        "authentication_failed",
        "forbidden",
        "timeout",
        "conflict",
        "rate_limited",
        "payment_required",
        "provider_error",
        "provider_bad_gateway",
        "provider_unavailable",
        "provider_timeout",
        "provider_http_error",
        "provider_unreachable",
        "invalid_response",
        "output_truncated",
    }
)


# De provider weigerde de aanvraag vóór verwerking: 402 (tegoed op) of 429 (te druk). Er is niets verwerkt en niets
# betaald; zo'n poging telt niet als herstelpoging en niet voor de daggrens. Het patroon werkt in Python én PostgreSQL.
REFUSED_HTTP_STATUSES = frozenset({402, 429})
REFUSED_ERROR_PATTERN = "http_status=(402|429)"


def refused_by_provider(reason: str | None) -> bool:
    """De foutmelding van een poging die de provider vóór verwerking weigerde."""

    return re.search(REFUSED_ERROR_PATTERN, reason or "") is not None


def refused_before_processing(error: BaseException) -> bool:
    """De fout van een aanroep die de provider vóór verwerking weigerde: de reservering komt vrij."""

    return getattr(error, "http_status", None) in REFUSED_HTTP_STATUSES


OUTPUT_TRUNCATED_MESSAGE = (
    "Het model stopte bij de uitvoerlimiet. Het antwoord is afgekapt en niet gebruikt. "
    "Verhoog de maximale uitvoer in Beheer of kies minder onderdelen. Start daarna opnieuw."
)


def is_output_truncated(error: BaseException) -> bool:
    """Het model raakte de uitvoerlimiet; het antwoord is onvolledig."""

    return getattr(error, "provider_code", None) == "output_truncated"


def provider_diagnosis(error: BaseException) -> dict[str, Any] | None:
    """Return only typed provider metadata; never persist an upstream body."""

    category = getattr(error, "category", None)
    code = getattr(error, "provider_code", None)
    http_status = getattr(error, "http_status", None)
    if category not in _SAFE_CATEGORIES or code not in _SAFE_CODES:
        return None
    diagnosis: dict[str, Any] = {"category": category, "provider_code": code}
    if isinstance(http_status, int) and 100 <= http_status <= 599:
        diagnosis["http_status"] = http_status
    return diagnosis


def safe_transport_message(error: BaseException, default: str) -> tuple[str, dict[str, Any] | None]:
    """Compose a user-safe message with enough detail for a bounded rerun."""

    diagnosis = provider_diagnosis(error)
    if is_output_truncated(error):
        return OUTPUT_TRUNCATED_MESSAGE, diagnosis
    if not diagnosis:
        return default, None
    details = "; ".join(f"{key}={value}" for key, value in diagnosis.items())
    return f"Modeltransport onderbroken; providerdiagnose: {details}; verzending en providerkosten zijn onzeker.", diagnosis
