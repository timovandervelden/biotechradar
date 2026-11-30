"""Vaste definities en hulpfuncties die de opslagmodules delen."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from .storage_core import _json_value
from .context_management import CONTEXT_PROCEDURE_CONTRACT
from .signaalkaart_contract import extraction_contract_definition


_EXTRACTION_V1_CONTRACT = extraction_contract_definition()


ADMIN_SECTIONS = (
    ("prompts_procedures", "Prompts en procedures"),
    ("context_questions", "Context en vragen"),
    ("domain_scope", "Domein en scope"),
    ("execution", "Uitvoering"),
    ("development_procedure", "Ontwikkeling vormen"),
)

# Deze onderdelen hebben geen eigen kaart in Beheer. Hun procedure draagt de modelkeuze van een AI-stap.
ZONDER_BEHEERKAART = frozenset({"context_questions", "development_procedure"})

PROCEDURE_DEFINITIONS = {
    "prompts_procedures": {
        "procedure_key": "article-to-signal-card",
        "label": "Artikel naar signaalkaart",
        "status": "available",
        "fixed_instructions": _EXTRACTION_V1_CONTRACT["fixed_instructions"],
        "schema_version": _EXTRACTION_V1_CONTRACT["schema_version"],
        "allowed_tools": _EXTRACTION_V1_CONTRACT["allowed_tools"],
        "evidence_validation": _EXTRACTION_V1_CONTRACT["evidence_validation"],
        "model_profile": {"status": "not_configured", "source": "beheerkeuze vereist", "secrets_excluded": True},
        "batch_size": 1,
        "max_retries": 1,
    },
    "context_questions": {
        "procedure_key": "context-research",
        "label": CONTEXT_PROCEDURE_CONTRACT["label"],
        "status": "available",
        "fixed_instructions": CONTEXT_PROCEDURE_CONTRACT["fixed_instructions"],
        "schema_version": CONTEXT_PROCEDURE_CONTRACT["schema_version"],
        "schema_definition": CONTEXT_PROCEDURE_CONTRACT["schema"],
        "allowed_tools": CONTEXT_PROCEDURE_CONTRACT["allowed_tools"],
        "evidence_validation": CONTEXT_PROCEDURE_CONTRACT["evidence_validation"],
        "model_profile": {"status": "not_configured", "source": "beheerkeuze vereist", "secrets_excluded": True},
        "batch_size": 1,
        "max_retries": 1,
    },
    "domain_scope": {
        "procedure_key": "source-scope",
        "label": "Bron en scope",
        "status": "not_connected",
        "fixed_instructions": "De V3-scope wordt alleen-lezen overgenomen; lokale tekst is een concept.",
        "schema_version": "not-connected",
        "allowed_tools": [],
        "evidence_validation": {"exact_passages_required": True, "unknown_remains_visible": True},
        "model_profile": None,
        "batch_size": 1,
        "max_retries": 1,
    },
    "execution": {
        "procedure_key": "pipeline-execution",
        "label": "Pijplijnuitvoering",
        "status": "available",
        "fixed_instructions": "Geen modelcall zonder expliciete start. Een herstart gebruikt de bevroren runversie.",
        "schema_version": "execution-v1",
        "allowed_tools": [],
        "evidence_validation": {"exact_passages_required": True, "unknown_remains_visible": True},
        "model_profile": None,
        "batch_size": 1,
        "max_retries": 1,
    },
    "development_procedure": {
        "procedure_key": "development-discovery",
        "label": "Kandidaatontwikkelingen vormen",
        "status": "available",
        "fixed_instructions": "Gebruik alleen opgeslagen canonieke eventversies, kaartclaims en exacte passages. Onderwerpsoverlap is geen ontwikkeling. Contextduiding en instrumentadvies vallen buiten deze procedure.",
        "schema_version": "development-discovery-v1",
        "allowed_tools": [],
        "evidence_validation": {
            "exact_passages_required": True,
            "event_versions_required": True,
            "claim_versions_remain_context": True,
            "unknown_remains_visible": True,
        },
        "model_profile": {"status": "not_configured", "source": "beheerkeuze vereist", "secrets_excluded": True},
        "batch_size": 1,
        "max_retries": 1,
    },
}


def _normalise_entity_name(value: str) -> str:
    """Maak alleen een zoekvorm; dit is nooit op zichzelf een identiteitstoewijzing."""
    folded = unicodedata.normalize("NFKC", value).casefold().strip()
    return re.sub(r"[^\w]+", " ", folded, flags=re.UNICODE).strip()


def _json_list(value: Any) -> list[str]:
    value = _json_value(value)
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]
