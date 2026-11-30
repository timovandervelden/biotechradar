"""Conservatieve, herzienbare regels voor het koppelen van eventvermeldingen."""

from __future__ import annotations

import re
import unicodedata
from typing import Any


UNKNOWN = "UNKNOWN"
KNOWN_STATUSES = {"realized", "announced", "planned", "possible", "conditional", "withdrawn", "denied", "unknown"}
ADDITIONAL_EVIDENCE_KEYS = {
    "amount",
    "amount_eur",
    "funding_amount",
    "decision_name",
    "decision_names",
    "besluitnaam",
    "besluitnamen",
}


def _value(value: Any) -> Any:
    if isinstance(value, dict) and "value" in value:
        return value["value"]
    return value


def _normalise(value: Any) -> str:
    value = _value(value)
    if value is None:
        return ""
    folded = unicodedata.normalize("NFKC", str(value)).casefold().strip()
    return re.sub(r"[^\w]+", " ", folded, flags=re.UNICODE).strip()


def _known(value: Any) -> bool:
    return bool(_normalise(value)) and _normalise(value) not in {"unknown", "onbekend", "nvt", "niet van toepassing"}


def _display(value: Any) -> Any:
    return _value(value)


def _object_names(event: dict[str, Any], object_kind: str) -> set[str]:
    key = "organizations" if object_kind == "organization" else "technologies"
    name_key = "original_name" if object_kind == "organization" else "original_term"
    names = set()
    for item in event.get(key, []) or []:
        identity_id = item.get("identity_id")
        original = item.get(name_key) or item.get("name") or item.get("term")
        names.add(f"id:{identity_id}" if identity_id else f"name:{_normalise(original)}")
    return {name for name in names if name.rsplit(":", 1)[-1]}


def _actor_roles(event: dict[str, Any]) -> set[tuple[str, str]]:
    roles = set()
    for item in event.get("organizations", []) or []:
        identity_id = item.get("identity_id")
        actor = item.get("original_name") or item.get("name")
        role = item.get("role")
        actor_key = f"id:{identity_id}" if identity_id else f"name:{_normalise(actor)}"
        role_key = _normalise(role)
        if actor_key.rsplit(":", 1)[-1]:
            roles.add((actor_key, role_key))
    return roles


def _attribute_value(value: Any) -> Any:
    value = _value(value)
    if isinstance(value, list):
        return sorted(_normalise(item) for item in value)
    return _normalise(value)


def _attribute_conflicts(left: dict[str, Any], right: dict[str, Any]) -> list[dict[str, Any]]:
    differences = []
    keys = sorted(set(left) | set(right))
    for key in keys:
        left_value = left.get(key)
        right_value = right.get(key)
        if _attribute_value(left_value) == _attribute_value(right_value):
            continue
        differences.append({
            "field": f"attributes.{key}",
            "left": _display(left_value),
            "right": _display(right_value),
            "kind": "conflict",
        })
    return differences


def _matching_additional_evidence(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    matched = []
    for key in sorted(set(left) & set(right)):
        if _normalise(key) not in ADDITIONAL_EVIDENCE_KEYS:
            continue
        left_value = left.get(key)
        right_value = right.get(key)
        if _known(left_value) and _known(right_value) and _attribute_value(left_value) == _attribute_value(right_value):
            matched.append(key)
    return matched


def _field_difference(field: str, left: Any, right: Any, *, kind: str = "hard") -> dict[str, Any] | None:
    if not _known(left) or not _known(right) or _normalise(left) == _normalise(right):
        return None
    return {"field": field, "left": _display(left), "right": _display(right), "kind": kind}


def compare_event_mentions(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    """Vergelijk twee brongebonden vermeldingen zonder een modelcall te starten.

    Alleen een sterke combinatie van actor, rol, handeling en aanvullende
    overeenkomsten mag automatisch samenkomen. Conflicten blijven zichtbaar;
    publicatietijd is bewust geen onderdeel van de eventidentiteit.
    """
    if not isinstance(left, dict) or not isinstance(right, dict):
        raise ValueError("Eventvermeldingen moeten JSON-objecten zijn.")

    left_actors = _object_names(left, "organization")
    right_actors = _object_names(right, "organization")
    left_roles = _actor_roles(left)
    right_roles = _actor_roles(right)
    left_technologies = _object_names(left, "technology")
    right_technologies = _object_names(right, "technology")
    additional_evidence = _matching_additional_evidence(left.get("attributes") or {}, right.get("attributes") or {})

    matched = {
        "actor": bool(left_actors and left_actors == right_actors),
        "role": bool(left_roles and left_roles == right_roles),
        "event_type": _normalise(left.get("event_type")) == _normalise(right.get("event_type")) and _known(left.get("event_type")),
        "change": _normalise(left.get("change")) == _normalise(right.get("change")) and _known(left.get("change")),
        "object": bool(left_technologies and left_technologies == right_technologies)
        or (
            _known(left.get("application"))
            and _known(right.get("application"))
            and _normalise(left.get("application")) == _normalise(right.get("application"))
            and _known(left.get("scale"))
            and _known(right.get("scale"))
            and _normalise(left.get("scale")) == _normalise(right.get("scale"))
        ),
        "time": _known(left.get("event_time")) and _known(right.get("event_time")) and _normalise(left.get("event_time")) == _normalise(right.get("event_time")),
        "place": _known(left.get("place")) and _known(right.get("place")) and _normalise(left.get("place")) == _normalise(right.get("place")),
        "additional_evidence": bool(additional_evidence),
    }

    differences: list[dict[str, Any]] = []
    if not matched["actor"]:
        differences.append({"field": "actor", "left": sorted(left_actors), "right": sorted(right_actors), "kind": "hard"})
    if not matched["role"]:
        differences.append({"field": "role", "left": sorted(left_roles), "right": sorted(right_roles), "kind": "hard"})
    if not matched["event_type"]:
        differences.append(_field_difference("event_type", left.get("event_type"), right.get("event_type")) or {"field": "event_type", "kind": "hard"})
    if not matched["change"]:
        differences.append(_field_difference("change", left.get("change"), right.get("change")) or {"field": "change", "kind": "hard"})
    if not matched["object"] and (left_technologies or right_technologies or _known(left.get("application")) or _known(right.get("application"))):
        differences.append({"field": "object", "left": sorted(left_technologies), "right": sorted(right_technologies), "kind": "hard"})
    if not matched["time"]:
        differences.append(_field_difference("event_time", left.get("event_time"), right.get("event_time"), kind="hard") or {"field": "event_time", "kind": "unknown"})
    if not matched["place"]:
        differences.append(_field_difference("place", left.get("place"), right.get("place"), kind="hard") or {"field": "place", "kind": "unknown"})

    left_status = left.get("statement_status")
    right_status = right.get("statement_status")
    if _known(left_status) and _known(right_status) and _normalise(left_status) != _normalise(right_status):
        differences.append({"field": "statement_status", "left": _display(left_status), "right": _display(right_status), "kind": "hard"})

    differences.extend(_attribute_conflicts(left.get("attributes") or {}, right.get("attributes") or {}))
    hard_fields = {item["field"] for item in differences if item.get("kind") == "hard"}
    sufficient = matched["actor"] and matched["role"] and sum(bool(value) for value in matched.values()) >= 4
    if hard_fields or not sufficient:
        decision = "separate" if hard_fields else "review"
    else:
        decision = "auto_merge"
    return {
        "decision": decision,
        "matched_dimensions": matched,
        "score": sum(bool(value) for value in matched.values()),
        "differences": differences,
        "additional_evidence": additional_evidence,
        "rule_version": "event-linking-rules-v1",
        "technical_publication_deduplication_used": False,
    }


def event_selection_key(event: dict[str, Any]) -> tuple[str, tuple[str, ...]]:
    """Begrens een kandidatenlijst zonder te doen alsof de semantische dekking volledig is."""
    return (_normalise(event.get("event_type")), tuple(sorted(_object_names(event, "organization"))))


def reviewed_event(event_mention_id: str, original: Any, card_review: Any, event_review: Any) -> Any:
    """De gebeurtenis zoals zij nu geldt. De review van de gebeurtenis gaat voor die van haar kaart, die voor het origineel.

    `card_review` en `event_review` zijn de inhoud van de nieuwste reviewversie, of None zonder review.
    """
    if event_review is not None:
        return event_review
    if isinstance(card_review, dict):
        return next((item for item in card_review.get("event_mentions", []) if item.get("event_mention_id") == event_mention_id), original)
    return original
