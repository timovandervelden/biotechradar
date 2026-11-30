"""Declaratieve scopebeslissing per artikel, overgenomen uit V3.

Deze module is een letterlijke overname van ``src/scope_engine.py`` uit
biotech-radarV3 (commit ``fb786e1``). Alleen het laden van de configuratie is
aangepast: de regels staan in het bestand ``scope`` uit de kaartenset, een omzetting van
V3 ``config/biotech_food/scope.yaml``. De beslislogica is gelijk aan die van V3.

V5-aanvullingen (versie 1.1): het bronfeit ``policy_source`` (een beleidsbron volgens
het bronregister), dat routes gebruiken zoals een trefwoordcategorie, en categorieën die
alleen in de titel zoeken (``title_only_categories``).

Dit is geen AI-stap: trefwoorden en routes bepalen de uitkomst.
"""

from __future__ import annotations

import json
import operator
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import source_register
from .kaartenset import pad

CONFIG_PATH = pad("scope")
DEFAULT_SCORE = 0.0
SOURCE_METADATA_CATEGORIES = {"source_exclusions"}

COMPARATORS = {
    ">=": operator.ge,
    "<=": operator.le,
    "==": operator.eq,
    ">": operator.gt,
    "<": operator.lt,
}


@lru_cache(maxsize=4)
def load_scope_config(path: str | None = None) -> dict[str, Any]:
    config_path = Path(path) if path else CONFIG_PATH
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    categories = payload.get("categories")
    routes = payload.get("routes")
    thresholds = payload.get("thresholds")
    if not isinstance(categories, dict) or not isinstance(routes, list) or not isinstance(thresholds, dict):
        raise ValueError(f"Ongeldig scopecontract: {config_path}")
    return payload


def config_version(path: str | None = None) -> str:
    """Versie van de regels, met de V3-herkomst. Komt bij ieder artikel mee."""
    payload = load_scope_config(path)
    provenance = payload.get("provenance") or {}
    commit = provenance.get("commit") or "UNKNOWN"
    return f"{payload.get('domain', 'UNKNOWN')}-{payload.get('version', 'UNKNOWN')}@v3-{commit}"


def rescore_key(path: str | None = None) -> str:
    """Verandert alleen als bestaande artikelen opnieuw beoordeeld moeten worden (``rescore_version``)."""
    payload = load_scope_config(path)
    commit = (payload.get("provenance") or {}).get("commit") or "UNKNOWN"
    return f"{payload.get('domain', 'UNKNOWN')}-{payload.get('rescore_version', payload.get('version', 'UNKNOWN'))}@v3-{commit}"


def thresholds(path: str | None = None) -> dict[str, float]:
    raw = load_scope_config(path)["thresholds"]
    return {
        "scope_in": float(raw["scope_in"]),
        "enrich_floor": float(raw["enrich_floor"]),
        "borderline_floor": float(raw["borderline_floor"]),
    }


def _term_pattern(term: str) -> str:
    normalized = re.sub(r"\s+", " ", term.strip().lower())
    pattern = re.escape(normalized).replace(r"\ ", r"\s+")
    if normalized and normalized[0].isalnum():
        pattern = r"(?<!\w)" + pattern
    if normalized and normalized[-1].isalnum():
        pattern += r"(?!\w)"
    return pattern


def _match_terms(text: str, terms: list[Any]) -> list[str]:
    hits: list[str] = []
    for raw_term in terms:
        term = str(raw_term).strip()
        if term and re.search(_term_pattern(term), text, flags=re.IGNORECASE):
            hits.append(term)
    return hits


def match_categories(text: str, path: str | None = None) -> dict[str, list[str]]:
    categories = load_scope_config(path)["categories"]
    matches: dict[str, list[str]] = {}
    for name, terms in categories.items():
        if not isinstance(terms, list):
            raise ValueError(f"Scopecategorie {name!r} moet een lijst zijn")
        if str(name) in SOURCE_METADATA_CATEGORIES:
            matches[str(name)] = []
        else:
            matches[str(name)] = _match_terms(text, terms)
    return matches


def match_source_metadata_exclusions(row: dict[str, Any], path: str | None = None) -> list[str]:
    categories = load_scope_config(path)["categories"]
    terms = categories.get("source_exclusions", [])
    if not isinstance(terms, list):
        raise ValueError("Scopecategorie 'source_exclusions' moet een lijst zijn")
    source_haystack = "\n".join(
        str(row.get(field) or "")
        for field in ("source_id", "source_name", "publisher", "url")
    )
    return _match_terms(source_haystack, terms)


def source_facts(row: dict[str, Any]) -> dict[str, list[str]]:
    """Feiten over de bron zelf, niet over de tekst. ``policy_source``: de bron heeft categorie beleid."""
    source_id = str(row.get("source_id") or "")
    return {"policy_source": [source_id] if source_id and source_register.category(source_id) == "beleid" else []}


def _condition_matches(actual: int, expression: str) -> bool:
    match = re.fullmatch(r"\s*(>=|<=|==|>|<)\s*(\d+)\s*", str(expression))
    if not match:
        raise ValueError(f"Ongeldige routevoorwaarde: {expression!r}")
    comparator, expected = match.groups()
    return COMPARATORS[comparator](actual, int(expected))


def evaluate_routes(category_hits: dict[str, list[str]], path: str | None = None) -> list[dict[str, Any]]:
    fired: list[dict[str, Any]] = []
    for route in load_scope_config(path)["routes"]:
        conditions = route.get("when") or {}
        if all(
            _condition_matches(len(category_hits.get(str(category), [])), str(expression))
            for category, expression in conditions.items()
        ):
            fired.append(
                {
                    "name": str(route["name"]),
                    "score": float(route["score"]),
                    "status": str(route["status"]),
                    "when": dict(conditions),
                }
            )
    return fired


def evaluate_document(row: dict[str, Any], *, enriched: bool = False, path: str | None = None) -> dict[str, Any]:
    """Zelfde uitkomst als V3 ``scope_engine.evaluate_document``, plus de configuratieversie."""
    payload = load_scope_config(path)
    content = row.get("clean_content") or row.get("content") or ""
    title = row.get("title") or ""
    haystack = f"{title}\n{content}"
    category_terms = match_categories(haystack, path)
    for name in payload.get("title_only_categories") or []:
        category_terms[str(name)] = _match_terms(title, payload["categories"][name])
    source_exclusion_hits = match_source_metadata_exclusions(row, path)
    if source_exclusion_hits:
        category_terms["source_exclusions"] = sorted(
            set(category_terms.get("source_exclusions", []) + source_exclusion_hits)
        )
    route_terms = {**category_terms, **source_facts(row)}
    counts = {name: len(hits) for name, hits in route_terms.items()}
    fired = evaluate_routes(route_terms, path)

    winner = max(fired, key=lambda route: route["score"]) if fired else None
    score = float(winner["score"]) if winner else DEFAULT_SCORE
    status = str(winner["status"]) if winner else "out_of_scope"
    configured_thresholds = thresholds(path)
    if status == "in_scope" and score < configured_thresholds["scope_in"]:
        status = (
            "needs_enrichment"
            if score >= configured_thresholds["enrich_floor"]
            else "borderline"
        )
    elif status == "needs_enrichment" and score < configured_thresholds["enrich_floor"]:
        status = "borderline"
    elif status == "borderline" and score < configured_thresholds["borderline_floor"]:
        status = "out_of_scope"

    exclusions = counts.get("exclusions", 0)
    hard_exclusion_override = counts.get("hard_exclusions", 0) >= 1
    source_exclusion_override = counts.get("source_exclusions", 0) >= 1
    exclusion_override = bool(
        exclusions >= 1
        and counts.get("food_anchor", 0) == 0
        and counts.get("self_sufficient", 0) == 0
        and counts.get("core_tech", 0) == 0
    )
    if hard_exclusion_override or source_exclusion_override:
        score = 0.0
        status = "out_of_scope"
    elif exclusion_override:
        score = 0.05
        status = "out_of_scope"

    if enriched and status == "needs_enrichment":
        status = "borderline"

    text_length = len(re.sub(r"\s+", " ", str(content)).strip())
    route_names = [route["name"] for route in fired]
    if source_exclusion_override:
        reason = "Out of scope via source metadata exclusion."
    elif hard_exclusion_override:
        reason = "Out of scope via hard content exclusion."
    elif exclusion_override:
        reason = "Out of scope via exclusion override."
    elif winner:
        reason = (
            f"{status} via {winner['name']} "
            f"({', '.join(f'{name}={counts.get(name, 0)}' for name in winner['when'])})."
        )
    else:
        reason = "Out of scope: no declarative admission route fired."

    return {
        "score": score,
        "scope_score": score,
        "status": status,
        "scope_status": status,
        "reason": reason,
        "decision": status,
        "scope_routes_hit": route_names,
        "category_hits": counts,
        "category_term_hits": category_terms,
        "enriched": bool(enriched),
        "exclusion_override": exclusion_override,
        "hard_exclusion_override": hard_exclusion_override,
        "source_exclusion_override": source_exclusion_override,
        "winning_route": (
            winner["name"]
            if winner and not (exclusion_override or hard_exclusion_override or source_exclusion_override)
            else None
        ),
        "domain": payload.get("domain"),
        "config_version": config_version(path),
        "thresholds": configured_thresholds,
        "content_length": text_length,
        "content_quality": (
            "missing" if text_length == 0 else
            "thin" if text_length < 280 else
            "partial" if text_length < 800 else
            "rich"
        ),
        "method": "declarative_rule",
        "review_required": status in {"needs_enrichment", "borderline"},
    }
