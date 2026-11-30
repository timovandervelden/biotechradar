"""Opslag en leesroutes voor de innamepagina: bronmix, scope en Jev-schaduwoordeel.

Lezen start nooit een modelaanroep. Jev-runs en menselijke labels zijn
append-only; een nieuw oordeel overschrijft geen oud oordeel.
"""

from __future__ import annotations

import hashlib
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
from threading import Lock
from typing import Any
from uuid import uuid4

from . import source_register, text_quality
from .source_scope_regel import DOMAIN_LABEL_IDS, combined_scope, evaluate, v3_scope
from .storage_core import StorageError, StorageValidationError, _dumps, _json_value, _serializable, parse_uuid


INTAKE_SCOPE_FILTERS = {"in_scope", "borderline", "needs_enrichment", "out_of_scope", "unknown"}
JEV_FILTERS = {"in_scope", "borderline", "out_of_scope", "none"}
SELECTION_MODES = {"unscored", "borderline", "in_scope", "out_of_scope", "proefset"}
EXCLUSION_CATEGORIES = ("exclusions", "hard_exclusions", "source_exclusions")
# Alleen gebruikt om rode kandidaten gericht in de proefset op te nemen; geen scopeoordeel.
RED_PROBE_TERMS = ("pharma", "vaccin", "vaccine", "therap", "clinical", "klinisch", "patient", "patiënt", "drug", "fda", "insulin", "oncolog", "medic")


def _uuid(value: Any, label: str) -> str:
    return parse_uuid(value, f"{label} is geen geldige ID.")


def _stable_order(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


AMSTERDAM = ZoneInfo("Europe/Amsterdam")
DAILY_DAYS = 14


def _moment(value: Any) -> datetime | None:
    """Tijdstip van binnenkomst als UTC; None als het ontbreekt of onleesbaar is."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)


def _local_day(value: Any) -> str | None:
    moment = _moment(value)
    return moment.astimezone(AMSTERDAM).date().isoformat() if moment else None


# De volledige innamelijst leest de payload van ieder artikel (ruim 10 s bij 12.000 artikelen). Iedere filterklik
# vroeg haar opnieuw op. Nu blijft de lijst staan tot een van deze tellers verandert.
_INTAKE_STAMP_SQL = """SELECT (SELECT COUNT(*) FROM source_record_versions),
                              (SELECT MAX(last_seen_at) FROM source_scope_observations),
                              (SELECT COUNT(*) FROM source_scope_jev_runs WHERE status = 'succeeded'),
                              (SELECT COUNT(*) FROM source_scope_labels),
                              (SELECT COUNT(*) FROM signal_card_runs WHERE status = 'succeeded')"""
_INTAKE_ROWS_LOCK = Lock()


class IntakeStoreMixin:
    """Leesroutes en append-only opslag voor inname en scope."""

    _intake_rows_cache: tuple[tuple, list[dict[str, Any]]] | None = None

    # ------------------------------------------------------------------ basis
    def _all_intake_rows(self) -> list[dict[str, Any]]:
        """Alle artikelen, uit de buffer zolang de database niets nieuws heeft. Lezers krijgen een kopie per artikel."""
        with _INTAKE_ROWS_LOCK:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute(_INTAKE_STAMP_SQL)
                    stamp = tuple(cursor.fetchone())
            except Exception as error:
                raise StorageError("De innamegegevens konden niet worden gelezen.") from error
            cached = self._intake_rows_cache
            if not cached or cached[0] != stamp:
                cached = (stamp, self._intake_rows())
                self._intake_rows_cache = cached
        return [dict(item) for item in cached[1]]

    def _intake_rows(self, *, source_id: str | None = None, record_key: str | None = None) -> list[dict[str, Any]]:
        """Laatste bronversie per artikel met scopeuitleg, Jev-oordeel, label en kaart. Zonder brontekst.

        Met source_id of record_key leest de query alleen die bron of dat artikel. Dat houdt het bron- en artikelvenster snel."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    WITH latest AS (
                        SELECT DISTINCT ON (v.record_id) v.record_id, v.version_id, r.record_key, r.source_id,
                               v.payload ->> 'title' AS title, v.payload ->> 'url' AS url,
                               COALESCE(NULLIF(v.payload ->> 'publisher', ''), 'onbekend') AS publisher,
                               LEFT(v.payload ->> 'published_at', 10) AS published_at,
                               v.payload ->> 'fetched_at' AS fetched_at,
                               COALESCE(v.payload ->> 'scope_status', 'unknown') AS scope_status,
                               v.payload ->> 'scope_reason' AS scope_reason,
                               COALESCE(v.payload ->> 'text_status', 'missing') AS text_status,
                               v.payload -> 'scope' AS scope_payload,
                               v.payload -> 'scope_observation' AS payload_observation,
                               v.created_at,
                               v.payload ->> 'content_fetch_status' AS content_fetch_status,
                               LENGTH(COALESCE(v.payload ->> 'content', '')) AS content_chars
                        FROM source_record_versions AS v
                        JOIN source_records AS r ON r.record_id = v.record_id
                        WHERE (%(source_id)s::text IS NULL OR r.source_id = %(source_id)s)
                          AND (%(record_key)s::text IS NULL OR r.record_key = %(record_key)s)
                        ORDER BY v.record_id, v.version_number DESC
                    ), observations AS (
                        SELECT DISTINCT ON (record_key) record_key, observation
                        FROM source_scope_observations WHERE record_key IN (SELECT record_key FROM latest)
                        ORDER BY record_key, last_seen_at DESC
                    ), jev AS (
                        SELECT DISTINCT ON (record_key) record_key, run_id, result_payload, created_at
                        FROM source_scope_jev_runs WHERE status = 'succeeded' AND record_key IN (SELECT record_key FROM latest)
                        ORDER BY record_key, created_at DESC
                    ), labels AS (
                        SELECT DISTINCT ON (record_key) record_key, label_id, domain_label, note, reviewer, created_at
                        FROM source_scope_labels WHERE record_key IN (SELECT record_key FROM latest) ORDER BY record_key, created_at DESC
                    ), cards AS (
                        SELECT DISTINCT ON (sv.record_id) sv.record_id, c.result_payload ->> 'signal_card_id' AS signal_card_id
                        FROM signal_card_runs AS c
                        JOIN source_record_versions AS sv ON sv.version_id = c.source_version_id
                        WHERE c.status = 'succeeded' AND sv.record_id IN (SELECT record_id FROM latest)
                        ORDER BY sv.record_id, c.created_at DESC
                    )
                    SELECT l.record_key, l.version_id, l.source_id, l.title, l.url, l.publisher, l.published_at, l.fetched_at,
                           l.scope_status, l.scope_reason, l.text_status, l.scope_payload,
                           COALESCE(o.observation, l.payload_observation), j.run_id, j.result_payload, j.created_at,
                           lb.label_id, lb.domain_label, lb.note, lb.reviewer, lb.created_at, c.signal_card_id, l.created_at,
                           l.content_fetch_status, l.content_chars
                    FROM latest AS l
                    LEFT JOIN observations AS o ON o.record_key = l.record_key
                    LEFT JOIN jev AS j ON j.record_key = l.record_key
                    LEFT JOIN labels AS lb ON lb.record_key = l.record_key
                    LEFT JOIN cards AS c ON c.record_id = l.record_id
                    """,
                    {"source_id": source_id, "record_key": record_key},
                )
                rows = cursor.fetchall()
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De innamegegevens konden niet worden gelezen.") from error
        result = []
        for row in rows:
            scope_payload = _json_value(row[11]) if row[11] is not None else {}
            scope_payload = scope_payload if isinstance(scope_payload, dict) else {}
            observation = _json_value(row[12]) if row[12] is not None else None
            observation = observation if isinstance(observation, dict) else {}
            raw_status = observation.get("raw_status") or scope_payload.get("raw_status") or row[8]
            jev = _json_value(row[14]) if row[14] is not None else None
            source_id = row[2] or "UNKNOWN"
            feed = source_register.feed(source_id) or {}
            result.append({
                "record_key": row[0], "version_id": str(row[1]), "source_id": source_id,
                "feed_name": feed.get("name") or source_id, "category": feed.get("category") or source_register.UNKNOWN_CATEGORY,
                "title": row[3], "url": row[4], "publisher": row[5], "published_at": row[6], "fetched_at": row[7],
                "scope_status": row[8], "v3_raw_status": raw_status or "UNKNOWN", "v3_reason": row[9],
                "text_status": row[10],
                "content_fetch_status": row[23],
                "v3": {
                    "score": observation.get("score"),
                    "winning_route": observation.get("winning_route"),
                    "routes_hit": observation.get("routes_hit") or scope_payload.get("routes_hit") or [],
                    "term_hits": observation.get("term_hits") or {},
                    "exclusion": observation.get("exclusion"),
                    "manual_override": bool(observation.get("manual_override")),
                    "details_available": bool(observation.get("details_available")),
                },
                "jev": ({**jev, "run_id": str(row[13]), "created_at": _serializable(row[15])} if isinstance(jev, dict) else None),
                "label": ({"label_id": str(row[16]), "domain_label": row[17], "note": row[18], "reviewer": row[19],
                           "created_at": _serializable(row[20])} if row[16] else None),
                "signal_card_id": row[21],
                "received_at": _serializable(row[22]),
            })
            # Binnenkomst: wanneer de inname het artikel ophaalde. Valt terug op de eerste opslag hier.
            result[-1]["arrived_at"] = result[-1]["fetched_at"] or result[-1]["received_at"]
            result[-1]["arrived_on"] = _local_day(result[-1]["arrived_at"])
            result[-1]["full_text"] = text_quality.has_full_text(result[-1], int(row[24] or 0))
        for item in result:
            item["combined_scope"] = combined_scope(item["v3_raw_status"], item["jev"])
            item["disagreement"] = bool(item["jev"]) and v3_scope(item["v3_raw_status"]) != item["jev"].get("scope_status")
        return result

    @staticmethod
    def _reason_key(item: dict[str, Any]) -> str:
        v3 = item["v3"]
        if v3.get("manual_override"):
            return "handmatig"
        if v3.get("exclusion"):
            return f"uitsluiting:{v3['exclusion']}"
        if v3.get("winning_route"):
            return f"route:{v3['winning_route']}"
        if not v3.get("details_available"):
            return "geen_details"
        return "geen_route"

    # ------------------------------------------------------------------ overzicht
    def get_intake_overview(self) -> dict[str, Any]:
        rows = self._all_intake_rows()
        register = source_register.load_register()
        labels = source_register.category_labels()
        empty = lambda: {"articles": 0, "in_scope": 0, "borderline": 0, "needs_enrichment": 0, "out_of_scope": 0, "unknown": 0,
                         "full_text": 0, "in_scope_full_text": 0, "with_card": 0, "relevant": 0, "jev_scored": 0, "disagreements": 0, "last_24h": 0, "last_24h_in_scope": 0}
        now = datetime.now(timezone.utc)
        today = now.astimezone(AMSTERDAM).date()
        days = [(today - timedelta(days=offset)).isoformat() for offset in range(DAILY_DAYS - 1, -1, -1)]
        daily = {day: {"day": day, "total": 0, "in_scope": 0, "borderline": 0, "out_of_scope": 0, "unknown": 0} for day in days}
        categories: dict[str, dict[str, Any]] = {key: {**empty(), "feeds_active": 0, "feeds_planned": 0} for key in labels}
        feeds: dict[str, dict[str, Any]] = {}
        for item in register.get("feeds", []):
            if not isinstance(item, dict) or not item.get("id"):
                continue
            key = item.get("category") or source_register.UNKNOWN_CATEGORY
            bucket = categories.setdefault(key, {**empty(), "feeds_active": 0, "feeds_planned": 0})
            if item.get("status") != "paused":
                bucket["feeds_planned" if item.get("status") == "gepland" else "feeds_active"] += 1
            feeds[item["id"]] = {"source_id": item["id"], "name": item.get("name"), "category": key, "status": item.get("status"),
                                 "type": item.get("type"),
                                 "language": item.get("language"), "geo": item.get("geo"), "url": item.get("url"), **empty(),
                                 "last_published": None, "last_arrived": None}
        funnel: dict[str, dict[str, Any]] = {}
        exclusion_terms: Counter = Counter()
        jev_matrix = {a: {b: 0 for b in ("in_scope", "borderline", "out_of_scope")} for a in ("in_scope", "borderline", "out_of_scope", "unknown")}
        jev_domains: Counter = Counter()
        totals = empty()
        outcomes = self._triage_outcomes(rows)
        for item in rows:
            status = item["v3_raw_status"] if item["v3_raw_status"] in INTAKE_SCOPE_FILTERS else "unknown"
            feed = feeds.setdefault(item["source_id"], {"source_id": item["source_id"], "name": item["feed_name"], "category": item["category"],
                                                        "status": "niet_in_register", "type": None, "language": None, "geo": None, "url": None, **empty(),
                                                        "last_published": None, "last_arrived": None})
            for bucket in (categories.setdefault(item["category"], {**empty(), "feeds_active": 0, "feeds_planned": 0}), feed, totals):
                bucket["articles"] += 1
                bucket[status] += 1
                bucket["with_card"] += bool(item["signal_card_id"])
                bucket["relevant"] += outcomes.get(item["signal_card_id"]) == "haakt_aan"
                bucket["full_text"] += item["full_text"]
                bucket["in_scope_full_text"] += item["full_text"] and status == "in_scope"
                bucket["jev_scored"] += bool(item["jev"])
                bucket["disagreements"] += item["disagreement"]
            if item["published_at"] and (feed["last_published"] is None or item["published_at"] > feed["last_published"]):
                feed["last_published"] = item["published_at"]
            arrived = _moment(item["arrived_at"])
            if arrived:
                if feed["last_arrived"] is None or arrived.isoformat() > feed["last_arrived"]:
                    feed["last_arrived"] = arrived.isoformat()
                if now - arrived <= timedelta(hours=24):
                    for bucket in (categories[item["category"]], feed, totals):
                        bucket["last_24h"] += 1
                        bucket["last_24h_in_scope"] += item["v3_raw_status"] == "in_scope"
            day = daily.get(item["arrived_on"] or "")
            if day:
                day["total"] += 1
                day[v3_scope(item["v3_raw_status"]) if v3_scope(item["v3_raw_status"]) in day else "unknown"] += 1
            step = funnel.setdefault(status, {"count": 0, "reasons": Counter()})
            step["count"] += 1
            step["reasons"][self._reason_key(item)] += 1
            if status == "out_of_scope":
                for key in EXCLUSION_CATEGORIES:
                    exclusion_terms.update(term.lower() for term in item["v3"]["term_hits"].get(key, []))
            if item["jev"]:
                jev_status = item["jev"].get("scope_status")
                if jev_status in jev_matrix["in_scope"]:
                    jev_matrix[v3_scope(item["v3_raw_status"])][jev_status] += 1
                jev_domains[item["jev"].get("domain_label") or "onbekend"] += 1
        order = ["in_scope", "needs_enrichment", "borderline", "out_of_scope", "unknown"]
        entries = [{"label": item["label"]["domain_label"], "v3_status": item["v3_raw_status"], "jev": item["jev"]} for item in rows if item["label"]]
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*), COUNT(*) FILTER (WHERE status = 'succeeded'), COALESCE(SUM(cost_usd), 0) FROM source_scope_jev_runs")
                runs = cursor.fetchone()
                cursor.execute("SELECT MAX(observed_at) FROM source_inventory_runs")
                observed = cursor.fetchone()[0]
                cursor.execute(
                    """SELECT status, started_at, finished_at, found_count, new_versions, changed_records, error
                       FROM source_sync_runs ORDER BY started_at DESC LIMIT 1"""
                )
                sync_row = cursor.fetchone()
        except Exception as error:
            raise StorageError("De Jev-runs konden niet worden geteld.") from error
        own_runs = self.list_own_intake_runs(14)
        for source_id, feed in feeds.items():
            history = [{"started_at": run.get("started_at"), **entry} for run in own_runs for entry in (run.get("feeds") or [])
                       if isinstance(entry, dict) and entry.get("source_id") == source_id]
            if feed.get("status") != "gepland":
                feed["health"] = self._health_summary(history)
        return {
            "status": "ready",
            "totals": {**totals, "feeds": sum(1 for f in feeds.values() if f["status"] != "gepland")},
            "categories": [{"category": key, "label": labels.get(key, key), **value} for key, value in categories.items()
                           if value["articles"] or value["feeds_active"] or value["feeds_planned"]],
            "feeds": sorted(feeds.values(), key=lambda f: (f["category"], -f["articles"], str(f["name"]))),
            "funnel": [{"status": key, "count": funnel[key]["count"], "reasons": [{"reason": r, "count": c} for r, c in funnel[key]["reasons"].most_common(8)]}
                       for key in order if key in funnel],
            "top_exclusion_terms": [{"term": t, "count": c} for t, c in exclusion_terms.most_common(12)],
            "jev": {
                "runs": runs[0], "succeeded": runs[1], "cost_usd": str(Decimal(str(runs[2]))),
                "scored_articles": totals["jev_scored"], "disagreements": totals["disagreements"],
                "matrix_v3_by_jev": jev_matrix, "domains": dict(jev_domains),
            },
            "evaluation": evaluate(entries),
            "register": {"version": register.get("version"), "provenance": register.get("provenance")},
            "inventory": {"last_observed_at": _serializable(observed)},
            "daily": list(daily.values()),
            "last_sync": ({"status": sync_row[0], "started_at": _serializable(sync_row[1]), "finished_at": _serializable(sync_row[2]),
                           "found_count": sync_row[3], "new_versions": sync_row[4], "changed_records": sync_row[5], "error": sync_row[6]}
                          if sync_row else None),
            "scope_note": "Eén vaste regel bepaalt de scope van ieder artikel. Jev draait in schaduwmodus en verandert de verwerking niet.",
            "model_calls": 0,
        }

    def list_intake_articles(self, filters: dict[str, Any]) -> dict[str, Any]:
        allowed = {"category", "source_id", "scope", "reason", "jev", "disagree", "labelled", "q", "sort", "limit", "offset", "date_from", "date_to",
                   "arrived_on"}
        if set(filters) - allowed:
            raise StorageValidationError("Onbekend filter voor de innamelijst.")
        date_from = self._intake_date_filter(filters.get("date_from"), "Van")
        date_to = self._intake_date_filter(filters.get("date_to"), "Tot en met")
        if date_from and date_to and date_from > date_to:
            raise StorageValidationError("De van-datum moet op of voor de tot-en-met-datum liggen.")
        arrived_on = self._intake_date_filter(filters.get("arrived_on"), "Binnenkomst")
        scope = filters.get("scope") or ""
        if scope and scope not in INTAKE_SCOPE_FILTERS:
            raise StorageValidationError("Kies een geldige V3-scopestatus.")
        jev = filters.get("jev") or ""
        if jev and jev not in JEV_FILTERS:
            raise StorageValidationError("Kies een geldig Jev-oordeel.")
        sort = filters.get("sort") or "received"
        if sort not in {"received", "published"}:
            raise StorageValidationError("Sorteer op binnenkomst of publicatiedatum.")
        try:
            limit, offset = int(filters.get("limit") or 50), int(filters.get("offset") or 0)
        except (TypeError, ValueError) as error:
            raise StorageValidationError("Limiet en positie moeten getallen zijn.") from error
        if not 1 <= limit <= 200 or offset < 0:
            raise StorageValidationError("Kies een limiet tussen 1 en 200.")
        query = str(filters.get("q") or "").strip().lower()[:120]
        rows = self._all_intake_rows()
        selected = []
        source_counts: Counter = Counter()
        scope_counts: Counter = Counter()
        for item in rows:
            published = item["published_at"] or ""
            if date_from and (not published or published < date_from):
                continue
            if date_to and (not published or published > date_to):
                continue
            if arrived_on and item["arrived_on"] != arrived_on:
                continue
            status = item["v3_raw_status"] if item["v3_raw_status"] in INTAKE_SCOPE_FILTERS else "unknown"
            if filters.get("category") and item["category"] != filters["category"]:
                continue
            if filters.get("reason") and self._reason_key(item) != filters["reason"]:
                continue
            if jev == "none" and item["jev"]:
                continue
            if jev and jev != "none" and (not item["jev"] or item["jev"].get("scope_status") != jev):
                continue
            if filters.get("disagree") in {"1", "true", True} and not item["disagreement"]:
                continue
            if filters.get("labelled") in {"1", "true", True} and not item["label"]:
                continue
            if filters.get("labelled") in {"0", "false"} and item["label"]:
                continue
            if query and query not in f"{item['title'] or ''} {item['feed_name']} {item['publisher']}".lower():
                continue
            # Bron en scope als laatste: zo telt iedere bron bij de gekozen scope en iedere scope bij de gekozen bron.
            source_ok = not filters.get("source_id") or item["source_id"] == filters["source_id"]
            scope_ok = not scope or status == scope
            if scope_ok:
                source_counts[item["source_id"]] += 1
            if source_ok:
                scope_counts[status] += 1
            if not (source_ok and scope_ok):
                continue
            item["reason_key"] = self._reason_key(item)
            selected.append(item)
        if sort == "published":
            selected.sort(key=lambda i: (i["published_at"] or "", i["record_key"]), reverse=True)
        else:
            selected.sort(key=lambda i: (i["arrived_at"] or "", i["published_at"] or "", i["record_key"]), reverse=True)
        page = selected[offset:offset + limit]
        outcomes = self._triage_outcomes(page)
        for item in page:
            item["triage_outcome"] = outcomes.get(item["signal_card_id"])
        return {"status": "ready", "total": len(selected), "articles": page,
                "facets": {"sources": [{"source_id": key, "count": count} for key, count in source_counts.most_common()],
                           "scopes": dict(scope_counts)},
                "model_calls": 0}

    def _triage_outcomes(self, rows: list[dict[str, Any]]) -> dict[str, str]:
        """Triage-uitkomst per signaalkaart (mens gaat vóór Jev). Artikelen zonder kaart ontbreken."""
        card_ids = sorted({item["signal_card_id"] for item in rows if item.get("signal_card_id")})
        states = self.triage_state_for_cards(card_ids) if card_ids else {}
        return {card: state.get("outcome") for card, state in states.items()}

    @staticmethod
    def _intake_date_filter(value: Any, label: str) -> str | None:
        if value in (None, ""):
            return None
        if not isinstance(value, str) or len(value) != 10:
            raise StorageValidationError(f"{label}-datum moet de vorm JJJJ-MM-DD hebben.")
        try:
            parsed = date.fromisoformat(value)
        except ValueError as error:
            raise StorageValidationError(f"{label}-datum is ongeldig.") from error
        if parsed.isoformat() != value:
            raise StorageValidationError(f"{label}-datum moet de vorm JJJJ-MM-DD hebben.")
        return value

    def intake_selection(self, mode: str, limit: int) -> list[str]:
        """Kies artikelen voor een Jev-batch. Dit is een selectie, geen oordeel."""
        if mode not in SELECTION_MODES:
            raise StorageValidationError("Kies een geldige selectie voor de Jev-batch.")
        rows = [item for item in self._all_intake_rows() if item["title"] or item["text_status"] != "missing"]
        if mode == "proefset":
            per_status = max(1, limit // 3)
            chosen: list[str] = []
            for status in ("in_scope", "borderline", "out_of_scope"):
                pool = [i for i in rows if v3_scope(i["v3_raw_status"]) == status and not i["label"]]
                red = [i for i in pool if any(term in (i["title"] or "").lower() for term in RED_PROBE_TERMS)]
                rest = [i for i in pool if i not in red]
                red.sort(key=lambda i: _stable_order(i["record_key"]))
                rest.sort(key=lambda i: _stable_order(i["record_key"]))
                # Maximaal een derde gerichte rode kandidaten; de rest volgt een vaste, willekeurige volgorde.
                picks = red[: per_status // 3] + rest
                chosen.extend(i["record_key"] for i in picks[:per_status])
            return chosen[:limit]
        if mode == "unscored":
            pool = [i for i in rows if not i["jev"]]
        else:
            pool = [i for i in rows if v3_scope(i["v3_raw_status"]) == mode]
        pool.sort(key=lambda i: (i["fetched_at"] or i["received_at"] or "", i["published_at"] or "", i["record_key"]), reverse=True)
        return [i["record_key"] for i in pool[:limit]]

    def get_intake_record(self, record_key: str) -> dict[str, Any] | None:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT v.version_id, v.payload FROM source_record_versions AS v
                       JOIN source_records AS r ON r.record_id = v.record_id
                       WHERE r.record_key = %s ORDER BY v.version_number DESC LIMIT 1""",
                    (record_key,),
                )
                row = cursor.fetchone()
        except Exception as error:
            raise StorageError("Het bronartikel kon niet worden gelezen.") from error
        return {"version_id": str(row[0]), "payload": _json_value(row[1])} if row else None

    # ------------------------------------------------------------------ Jev-runs
    _SCOPE_RUN_COLUMNS = "run_id, record_key, source_version_id, status, result_payload, usage, cost_usd, error, model_id, created_at"

    @staticmethod
    def _scope_run_row(row) -> dict[str, Any]:
        return {
            "run_id": str(row[0]), "record_key": row[1], "source_version_id": str(row[2]), "status": row[3],
            "result": _json_value(row[4]), "usage": _json_value(row[5]), "cost_usd": str(row[6]) if row[6] is not None else None,
            "error": row[7], "model_id": row[8], "created_at": _serializable(row[9]),
        }

    def find_source_scope_jev_run(self, reuse_fingerprint: str) -> dict[str, Any] | None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {self._SCOPE_RUN_COLUMNS} FROM source_scope_jev_runs WHERE reuse_fingerprint = %s AND status = 'succeeded' ORDER BY created_at DESC LIMIT 1",
                (reuse_fingerprint,),
            )
            row = cursor.fetchone()
            return self._scope_run_row(row) if row else None

    def start_source_scope_jev_run(self, run_id: str, record_key: str, source_version_id: str, reuse_fingerprint: str, frozen: dict[str, Any]) -> None:
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO source_scope_jev_runs(run_id, record_key, source_version_id, reuse_fingerprint, procedure_version, model_id, status, frozen_input)
                   VALUES (%s, %s, %s, %s, %s, %s, 'running', %s::jsonb)""",
                (run_id, record_key, source_version_id, reuse_fingerprint, frozen["procedure_version"], frozen["model"]["model_id"], _dumps(frozen)),
            )

    def finish_source_scope_jev_run(self, run_id: str, status: str, *, result: Any = None, raw_response: Any = None, usage: Any = None,
                                    cost_usd: Decimal | None = None, error: str | None = None) -> dict[str, Any]:
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""UPDATE source_scope_jev_runs SET status = %s, result_payload = %s::jsonb, raw_response = %s::jsonb, usage = %s::jsonb,
                        cost_usd = %s, error = %s, updated_at = CURRENT_TIMESTAMP
                    WHERE run_id = %s AND status = 'running' RETURNING {self._SCOPE_RUN_COLUMNS}""",
                (status, _dumps(result) if result is not None else None, _dumps(raw_response) if raw_response is not None else None,
                 _dumps(usage) if usage is not None else None, cost_usd, error, run_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise StorageValidationError("De Jev-scoperun is al afgerond of bestaat niet.")
            return self._scope_run_row(row)

    def get_source_scope_jev_run(self, run_id: str) -> dict[str, Any] | None:
        run_id = _uuid(run_id, "Jev-run")
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {self._SCOPE_RUN_COLUMNS}, frozen_input, raw_response FROM source_scope_jev_runs WHERE run_id = %s", (run_id,),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return {**self._scope_run_row(row), "frozen_input": _json_value(row[10]), "raw_response": _json_value(row[11])}

    # ------------------------------------------------------------------ labels
    def save_source_scope_label(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict) or set(payload) - {"record_key", "domain_label", "note", "reviewer", "jev_run_id"}:
            raise StorageValidationError("Het scopelabel bevat onbekende velden.")
        record_key = payload.get("record_key")
        domain_label = payload.get("domain_label")
        if domain_label not in DOMAIN_LABEL_IDS:
            raise StorageValidationError("Kies een geldig domeinlabel.")
        note = payload.get("note") or ""
        if not isinstance(note, str) or len(note) > 2000:
            raise StorageValidationError("De toelichting is te lang.")
        record = self.get_intake_record(str(record_key)) if isinstance(record_key, str) and record_key else None
        if record is None:
            raise StorageValidationError("Bronartikel niet gevonden.")
        label_id = str(uuid4())
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO source_scope_labels(label_id, record_key, source_version_id, domain_label, note, reviewer, jev_run_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING created_at""",
                (label_id, record_key, record["version_id"], domain_label, note.strip(), str(payload.get("reviewer") or "medewerker")[:120],
                 _uuid(payload["jev_run_id"], "Jev-run") if payload.get("jev_run_id") else None),
            )
            created = cursor.fetchone()[0]
        return {"status": "stored", "label_id": label_id, "record_key": record_key, "domain_label": domain_label,
                "source_version_id": record["version_id"], "created_at": _serializable(created)}


class IntakeDetailStoreMixin:
    """Doorklikken op de pagina Bronnen: één bron en één artikel. Geen modelaanroep."""

    def own_intake_feed_history(self, source_id: str, limit: int = 14) -> list[dict[str, Any]]:
        """Uitkomst per run van de inname voor één bron."""
        runs = self.list_own_intake_runs(limit)
        history = []
        for run in runs:
            for entry in run.get("feeds") or []:
                if isinstance(entry, dict) and entry.get("source_id") == source_id:
                    history.append({"started_at": run.get("started_at"), "trigger": run.get("trigger"), **entry})
        return history

    @staticmethod
    def _health_summary(history: list[dict[str, Any]]) -> dict[str, Any]:
        """Korte beoordeling: hoe vaak opgehaald, wat het opleverde en of het laatst lukte."""
        last = history[0] if history else None
        return {
            "runs": len(history),
            "new": sum(int(item.get("new") or 0) for item in history),
            "errors": sum(1 for item in history if item.get("status") == "failed"),
            "last_at": last.get("started_at") if last else None,
            "last_new": int(last.get("new") or 0) if last else None,
            "last_ok": (last.get("status") != "failed") if last else None,
            "last_error": last.get("error") if last and last.get("status") == "failed" else None,
            "last_new_at": next((item.get("started_at") for item in history if int(item.get("new") or 0) > 0), None),
        }

    def intake_feed_detail(self, source_id: str) -> dict[str, Any]:
        if not isinstance(source_id, str) or not source_id.strip():
            raise StorageValidationError("Kies een bron.")
        feed = source_register.feed(source_id)
        rows = self._intake_rows(source_id=source_id)
        if feed is None and not rows:
            raise StorageValidationError("Deze bron staat niet in het bronregister en heeft geen artikelen.")
        feed = feed or {"id": source_id, "name": source_id, "status": "niet_in_register"}
        own_history = self.own_intake_feed_history(source_id)
        counts = {"articles": len(rows), "in_scope": 0, "borderline": 0, "out_of_scope": 0, "other": 0, "with_card": 0}
        for item in rows:
            status = v3_scope(item["v3_raw_status"])
            counts[status if status in counts else "other"] += 1
            counts["with_card"] += bool(item["signal_card_id"])
        rows.sort(key=lambda item: (item["published_at"] or "", item["record_key"]), reverse=True)
        return {
            "status": "ready",
            "feed": {key: feed.get(key) for key in ("id", "name", "category", "type", "url", "language", "geo", "tier", "status",
                                                    "enabled", "query", "terms")},
            "category_label": source_register.category_labels().get(feed.get("category") or "", feed.get("category")),
            "counts": counts,
            "first_published": min((item["published_at"] for item in rows if item["published_at"]), default=None),
            "last_published": max((item["published_at"] for item in rows if item["published_at"]), default=None),
            "last_arrived": max((item["arrived_at"] for item in rows if item["arrived_at"]), default=None),
            "health": self._health_summary(own_history),
            "own_history": own_history,
            "articles": [{
                "record_key": item["record_key"], "title": item["title"], "url": item["url"], "published_at": item["published_at"],
                "arrived_at": item["arrived_at"], "scope": item["v3_raw_status"], "reason_key": self._reason_key(item),
                "signal_card_id": item["signal_card_id"],
            } for item in rows[:40]],
            "model_calls": 0,
        }

    def intake_article_detail(self, record_key: str) -> dict[str, Any]:
        if not isinstance(record_key, str) or not record_key.strip():
            raise StorageValidationError("Kies een artikel.")
        record = self.get_intake_record(record_key)
        if record is None:
            raise StorageValidationError("Artikel niet gevonden.")
        payload = record["payload"] if isinstance(record["payload"], dict) else {}
        row = next(iter(self._intake_rows(record_key=record_key)), None) or {}
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT COUNT(*), MIN(v.created_at) FROM source_record_versions AS v
                       JOIN source_records AS r ON r.record_id = v.record_id WHERE r.record_key = %s""",
                    (record_key,),
                )
                versions, first_seen = cursor.fetchone()
                cursor.execute(
                    """SELECT c.run_id, c.result_payload ->> 'signal_card_id' FROM signal_card_runs AS c
                       JOIN source_record_versions AS v ON v.version_id = c.source_version_id
                       JOIN source_records AS r ON r.record_id = v.record_id
                       WHERE r.record_key = %s AND c.status = 'succeeded' ORDER BY c.created_at DESC LIMIT 1""",
                    (record_key,),
                )
                card = cursor.fetchone()
        except Exception as error:
            raise StorageError("Het artikel kon niet worden gelezen.") from error
        text = payload.get("content") if isinstance(payload.get("content"), str) else ""
        text = " ".join(text.split())
        source_id = str(payload.get("source_id") or row.get("source_id") or "")
        feed = source_register.feed(source_id) or {}
        return {
            "status": "ready",
            "record_key": record_key,
            "title": payload.get("title"),
            "url": payload.get("url"),
            "publisher": payload.get("publisher"),
            "source_id": source_id,
            "feed_name": feed.get("name") or source_id,
            "category_label": source_register.category_labels().get(feed.get("category") or "", feed.get("category")),
            "published_at": payload.get("published_at"),
            "fetched_at": payload.get("fetched_at"),
            "first_seen_at": _serializable(first_seen),
            "versions": versions,
            "text_status": payload.get("text_status"),
            "text_reason": payload.get("text_reason"),
            "content_coverage": payload.get("content_coverage"),
            "extraction": {key: payload.get(key) for key in ("content_fetch_status", "content_extraction_method", "content_extraction_provider")},
            "text_length": len(text),
            "text_excerpt": text[:1200],
            "scope": row.get("v3_raw_status") or payload.get("scope_status"),
            "scope_reason": payload.get("scope_reason"),
            "reason_key": self._reason_key(row) if row else None,
            "term_hits": (row.get("v3") or {}).get("term_hits") or {},
            "score": (row.get("v3") or {}).get("score"),
            "signal_card_id": card[1] if card else None,
            "signal_card_run_id": str(card[0]) if card else None,
            "model_calls": 0,
        }
