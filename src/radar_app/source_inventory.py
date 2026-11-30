"""Broninventaris: zet artikelrijen om naar bronrecords met vaste hashes.

Een bronrecord bewaart tekst, metadata en scope van één artikel. De hashes
bepalen of een nieuwe inventaris een nieuwe bronversie maakt. Er komen geen
scores, claims, events, dossiers of organisaties mee.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit


def _json_value(value: Any) -> Any:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def _text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _date_value(value: Any) -> str | None:
    text = _text(value)
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(text)
        except (TypeError, ValueError, IndexError):
            return text
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def _sha256(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _publisher(url: str | None, source_family: str | None) -> tuple[str | None, str]:
    host = urlsplit(url or "").hostname
    if host:
        return host, "url.host"
    if source_family:
        return source_family, "source_family"
    return None, "UNKNOWN"


def _scope(row: dict[str, Any]) -> tuple[str, str, Any, str]:
    raw_status = _text(row.get("scope_status"))
    status = raw_status if raw_status in {"in_scope", "out_of_scope", "borderline"} else "unknown"
    if raw_status and raw_status not in {"in_scope", "out_of_scope", "borderline"}:
        reason = "ongeldige scopewaarde"
    elif not raw_status:
        reason = "geen scopebeslissing opgeslagen"
    else:
        reason = _text(row.get("scope_reason")) or _text(row.get("scope_details")) or "scopebeslissing zonder reden"
    scope_payload = {
        "status": status,
        "reason": reason,
        "routes_hit": _json_value(row.get("scope_routes_hit")),
        "domain": _text(row.get("scope_domain")),
        "raw_status": raw_status,
    }
    config_version = _text(row.get("scope_config_version")) or "UNKNOWN"
    return status, reason, scope_payload, config_version


SCOPE_CATEGORY_KEYS = (
    "self_sufficient", "core_tech", "groen_wit_tech", "groen_anker", "verwerking", "markt_acceptatie", "biosecurity", "food_anchor", "market_signal", "policy", "nl_relevance",
    "exclusions", "hard_exclusions", "source_exclusions",
)


def scope_observation(row: dict[str, Any]) -> dict[str, Any]:
    """Maak de scopeuitleg inspecteerbaar: ruwe status, route, score en termen.

    Dit veld valt bewust buiten de scope-, metadata- en inhoudshash. Een rijkere
    weergave maakt dus geen nieuwe bronversie en start geen herbeoordeling.
    """
    details = _json_value(row.get("scope_details"))
    details = details if isinstance(details, dict) else {}
    terms = details.get("category_term_hits") if isinstance(details.get("category_term_hits"), dict) else {}
    term_hits = {
        key: [str(term) for term in terms.get(key, []) if str(term).strip()][:12]
        for key in SCOPE_CATEGORY_KEYS
        if isinstance(terms.get(key), list) and terms.get(key)
    }
    score = details.get("scope_score", details.get("score"))
    routes = _json_value(row.get("scope_routes_hit"))
    if not isinstance(routes, list):
        routes = details.get("scope_routes_hit") if isinstance(details.get("scope_routes_hit"), list) else []
    if details.get("source_exclusion_override"):
        exclusion = "bronuitsluiting"
    elif details.get("hard_exclusion_override"):
        exclusion = "harde_uitsluiting"
    elif details.get("exclusion_override"):
        exclusion = "uitsluiting"
    else:
        exclusion = None
    return {
        "raw_status": _text(row.get("scope_status")) or "UNKNOWN",
        "score": float(score) if isinstance(score, (int, float)) and not isinstance(score, bool) else None,
        "winning_route": _text(details.get("winning_route")),
        "routes_hit": [str(route) for route in routes][:12],
        "term_hits": term_hits,
        "exclusion": exclusion,
        "manual_override": bool(details.get("manual_override")),
        "content_quality": _text(details.get("content_quality")),
        "method": _text(details.get("method")) or ("declarative_rule" if details else "UNKNOWN"),
        "details_available": bool(details),
    }


def _normalise_row(row: dict[str, Any]) -> dict[str, Any]:
    source_id = _text(row.get("source_id")) or "UNKNOWN"
    raw_id = _text(row.get("raw_id") or row.get("id")) or "UNKNOWN"
    item_id = _text(row.get("item_id"))
    url = _text(row.get("url"))
    title = _text(row.get("title"))
    source_family = _text(row.get("source_family"))
    publisher, publisher_provenance = _publisher(url, source_family)
    clean_content = _text(row.get("clean_content"))
    rss_content = _text(row.get("content"))
    exact_text = clean_content or rss_content
    if clean_content:
        text_status, text_reason, coverage = "available", "clean_content beschikbaar", "clean_content"
    elif rss_content:
        text_status, text_reason, coverage = "limited", "alleen beperkte RSS-inhoud beschikbaar", "rss_content"
    else:
        text_status, text_reason, coverage = "missing", "geen opgeslagen artikeltekst", "none"
    scope_status, scope_reason, scope_payload, scope_config_version = _scope(row)
    published_at = _date_value(row.get("published_at"))
    fetched_at = _date_value(row.get("fetched_at"))
    content_hash = _sha256(exact_text) if exact_text is not None else "UNKNOWN"
    metadata_material = json.dumps(
        {
            "source_id": source_id,
            "raw_id": raw_id,
            "item_id": item_id,
            "url": url,
            "title": title,
            "publisher": publisher,
            "source_family": source_family,
            "published_at": published_at,
            "fetched_at": fetched_at,
            "topics": row.get("topics"),
            "subjects": row.get("subjects"),
            "category": row.get("category"),
            "selection_bucket": row.get("selection_bucket"),
        }, sort_keys=True, ensure_ascii=False,
    )
    scope_material = json.dumps(
        {"status": scope_status, "reason": scope_reason, "config_version": scope_config_version, "payload": scope_payload},
        sort_keys=True, ensure_ascii=False,
    )
    metadata_hash = _sha256(metadata_material)
    scope_hash = _sha256(scope_material)
    fingerprint = _sha256(json.dumps({"content_hash": content_hash, "metadata_hash": metadata_hash, "scope_hash": scope_hash}, sort_keys=True))
    record_key = f"{source_id}:{raw_id}:{item_id or 'no-item'}"
    record = {
        "record_key": record_key,
        "source_id": source_id,
        "source_raw_id": raw_id,
        "source_item_id": item_id,
        "url": url,
        "title": title,
        "publisher": publisher,
        "publisher_provenance": publisher_provenance,
        "source_family": source_family,
        "published_at": published_at,
        "fetched_at": fetched_at,
        "content": exact_text,
        "clean_content": clean_content,
        "rss_content": rss_content,
        "content_hash": content_hash,
        "metadata_hash": metadata_hash,
        "scope_hash": scope_hash,
        "source_version": fingerprint,
        "scope_status": scope_status,
        "scope_reason": scope_reason,
        "scope_config_version": scope_config_version,
        "scope": scope_payload,
        "text_status": text_status,
        "text_reason": text_reason,
        "processing_status": "not_started",
        "processing_reason": "Inventarisatie start geen AI- of inhoudelijke verwerking",
        "content_coverage": coverage,
        "content_fetch_status": _text(row.get("content_fetch_status")) or "UNKNOWN",
        "content_fetched_at": _date_value(row.get("content_fetched_at")),
        "content_extraction_method": _text(row.get("content_extraction_method")) or "UNKNOWN",
        "content_extraction_provider": _text(row.get("content_extraction_provider")) or "UNKNOWN",
        "content_extraction_final_url": _text(row.get("content_extraction_final_url")),
        "content_extraction_http_status": row.get("content_extraction_http_status"),
        "content_extraction_error": _text(row.get("content_extraction_error")),
        "item_status": _text(row.get("item_status")) or "UNKNOWN",
        "scope_observation": scope_observation(row),
    }
    for key in ("topics", "subjects", "category", "selection_bucket"):
        if row.get(key) is not None:
            record[key] = row[key]
    return record


def inventory_from_rows(rows: list[dict[str, Any]], *, observed_at: str | None = None) -> dict[str, Any]:
    """Volledige inventaris uit artikelrijen, voor de demodatabase en tests."""
    records = [_normalise_row(row) for row in rows]
    counts = {"in_scope": 0, "out_of_scope": 0, "borderline": 0, "unknown": 0}
    text_counts = {"available": 0, "limited": 0, "missing": 0}
    for record in records:
        counts[record["scope_status"]] += 1
        text_counts[record["text_status"]] += 1
    return {
        "observed_at": observed_at or datetime.now(timezone.utc).isoformat(),
        "source": {"kind": "rows", "source_kind": "rows", "database_id": "rows", "database_path": "UNKNOWN",
                   "read_only": True, "schema": "source_rows"},
        "population_count": len(records),
        "scope_counts": counts,
        "text_counts": text_counts,
        "processing_counts": {"not_started": len(records)},
        "scope_config": {"status": "unknown", "version": "UNKNOWN", "provenance": "scope per artikelrij"},
        "records": records,
    }
