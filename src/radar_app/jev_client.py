"""Jev-client: de aanroep van de OpenRouter Decisions API."""

from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request

from .openrouter_transport import RATE_LIMIT_RETRY_DELAYS_SECONDS, OpenRouterTransportError, _safe_provider_code, send


JEV_MODEL_ID = "typesafe/jev-1.13"
JEV_DECISIONS_ENDPOINT = "https://openrouter.ai/api/alpha/decisions"
# Een mens wacht in het scherm op een Jev-antwoord. Daarom alleen de twee kortste wachttijden na HTTP 429.
JEV_RETRY_DELAYS_SECONDS = RATE_LIMIT_RETRY_DELAYS_SECONDS[:2]


class OpenRouterJevTransport:
    """Call Jev via OpenRouter's typed Decisions API, pinned to Jev 1.13."""

    def __init__(self, api_key: str, *, timeout_seconds: int = 90, endpoint: str = JEV_DECISIONS_ENDPOINT):
        if not api_key.strip():
            raise ValueError("De OpenRouter-sleutel ontbreekt.")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.endpoint = endpoint

    def __call__(self, frozen: dict[str, Any]) -> dict[str, Any]:
        profile = frozen.get("model") if isinstance(frozen.get("model"), dict) else {}
        if profile.get("model_id") != JEV_MODEL_ID or profile.get("provider_route") != "alpha_decisions":
            raise ValueError("De bevroren profielversie is geen Jev 1.13 Decisions-profiel.")
        payload = frozen.get("request")
        if not isinstance(payload, dict) or payload.get("model") != JEV_MODEL_ID:
            raise ValueError("De bevroren Jev-aanvraag ontbreekt of gebruikt een ander model.")
        request = Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            raw = send(request, self.timeout_seconds, JEV_RETRY_DELAYS_SECONDS)
        except HTTPError as error:
            raise OpenRouterTransportError(
                f"OpenRouter gaf HTTP {error.code} voor Jev.", http_status=error.code,
                provider_code=_safe_provider_code(error.code), category="provider_http_error",
            ) from error
        except (URLError, TimeoutError, ConnectionError) as error:
            raise OpenRouterTransportError(
                "OpenRouter was niet bereikbaar; de Jev-uitkomst en kosten zijn onzeker.",
                provider_code="timeout" if isinstance(error, TimeoutError) else "provider_unreachable",
            ) from error
        try:
            result = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise OpenRouterTransportError("OpenRouter gaf geen geldige Jev-JSON terug.", provider_code="invalid_response", category="invalid_response") from error
        if not isinstance(result, dict) or not isinstance(result.get("answers"), dict):
            raise OpenRouterTransportError("OpenRouter gaf geen Decisions-antwoord terug.", provider_code="invalid_response", category="invalid_response")
        usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
        return {
            **result,
            "usage": {
                "input_tokens": usage.get("input_tokens"),
                "output_tokens": usage.get("output_tokens"),
            },
        }


def openrouter_jev_from_environment(environ: dict[str, str] | None = None) -> OpenRouterJevTransport | None:
    values = os.environ if environ is None else environ
    api_key = values.get("OPENROUTER_API_KEY", "").strip()
    return OpenRouterJevTransport(api_key) if api_key else None
