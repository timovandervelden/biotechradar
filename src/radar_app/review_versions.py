"""Gedeelde selectie van actuele, beoordeelde inhoud.

De opslag bewaart bron- en AI-versies naast menselijke correcties. Deze kleine
module bevat de enige projectie die lezers voor een nieuwe actie mogen gebruiken:
de actuele conceptversie, de laatst bevestigde versie en de herkomst van de
gekozen inhoud blijven daarbij afzonderlijk zichtbaar.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any


def passage_refs(value: Any) -> list[str]:
    """Geef alle bewijsverwijzingen in een versie terug, in leesvolgorde."""
    refs: list[str] = []

    def visit(item: Any) -> None:
        if isinstance(item, dict):
            for raw_key, child in item.items():
                key = str(raw_key)
                if key.endswith("evidence_refs") or key in {"passage_refs", "passage_ids", "context_refs"}:
                    values = child if isinstance(child, list) else [child]
                    for value in values:
                        if isinstance(value, str) and value not in refs:
                            refs.append(value)
                else:
                    visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    return refs


def resolve_review_state(
    original_version_id: str,
    original_content: Any,
    reviews: list[dict[str, Any]],
    corrections: list[dict[str, Any]],
) -> dict[str, Any]:
    """Projecteer één reviewhistorie naar concept, bevestiging en herkomst.

    ``correction_needed`` met een opgeslagen correctieversie maakt die versie
    actueel en bevestigbaar. Het verandert het oordeel over de oorspronkelijke
    AI-uitvoer niet. Een latere beoordeling van een correctieversie bevestigt
    de gekozen inhoud, terwijl een oude run altijd zijn eigen frozen input
    behoudt.
    """
    original_id = str(original_version_id)
    current = {
        "version_id": original_id,
        "version_number": 1,
        "content": deepcopy(original_content),
        "is_corrected": False,
        "source": "original_ai",
    }
    confirmed: dict[str, Any] | None = None
    by_id = {str(item["version_id"]): item for item in corrections if item.get("version_id")}
    for review in reviews:
        decision = review.get("decision")
        if decision == "correction_needed":
            correction = by_id.get(str(review.get("corrected_version_id")))
            if correction is not None:
                current = {**deepcopy(correction), "is_corrected": True, "source": "human_correction"}
                confirmed = {**deepcopy(current), "review_id": review.get("review_id")}
        elif decision == "correct":
            if str(review.get("reviewed_version_id")) == original_id:
                current = {
                    "version_id": original_id,
                    "version_number": 1,
                    "content": deepcopy(original_content),
                    "is_corrected": False,
                    "source": "original_ai",
                }
            confirmed = {**deepcopy(current), "review_id": review.get("review_id")}

    candidate = deepcopy(current)
    return {
        "current": deepcopy(current),
        "confirmed": deepcopy(confirmed),
        "candidate": candidate,
        "newer_concept_available": bool(confirmed and current["version_id"] != confirmed["version_id"]),
        "current_evidence": {
            "version_id": current["version_id"],
            "source": current["source"],
            "passage_refs": passage_refs(current["content"]),
        },
        "confirmed_evidence": {
            "version_id": confirmed["version_id"],
            "source": confirmed["source"],
            "passage_refs": passage_refs(confirmed["content"]),
        } if confirmed else None,
    }
