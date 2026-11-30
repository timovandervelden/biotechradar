"""Leesroute voor de pagina Signalen: verwerkte signalen per periode.

De periode volgt standaard de publicatiedatum van het artikel (besluit productontwerper,
26 september 2026). Binnenkomst (eerste keer in de eigen opslag) blijft als keuze. Per signaal toont de route titel, bron,
onderwerp en de laatste triage (menselijk oordeel gaat vóór het model).
Lezen start nooit een modelaanroep. De volgorde gebruikt geen modelkans.
"""

from __future__ import annotations

import re
from datetime import date
from threading import Lock
from typing import Any

from . import source_register
from .ontdubbelen import group_signals, signal_relations
from .regio import LABELS, RANG, SCOPES, regio
from .triage_regel import POORT_LEEG, TRIAGE_CATALOG
from .storage_core import StorageError, StorageValidationError, _json_value, _serializable


FEED_OUTCOMES = ("haakt_aan", "onvoldoende_informatie", "geen_aansluiting_aangetoond", "niet_getrieerd")
FEED_BASES = {"arrival", "published"}
FEED_SORTS = {"date_desc", "date_asc", "relevance", "nl_first"}
TOPIC_KINDS = ("topic", "technology", "application")
OUTCOME_RANK = {"haakt_aan": 0, "onvoldoende_informatie": 1, "niet_getrieerd": 2, "geen_aansluiting_aangetoond": 3}
DEELOPGAVE_OPGAVE = {item["id"]: item["opgave"] for item in TRIAGE_CATALOG}


def _geraakt(ids: list[str], opgaven: list[str]) -> set[str]:
    """De opgaven en deelopgaven die een triage raakt. Een deelopgave raakt ook haar opgave, ook als die in een andere transitie
    ligt en dus niet aan de poort stond."""
    return {*ids, *opgaven, *(DEELOPGAVE_OPGAVE[i] for i in ids if i in DEELOPGAVE_OPGAVE)}


def _text(value: Any, limit: int = 300) -> str:
    if isinstance(value, dict):
        value = value.get("value", value.get("text"))
    if not isinstance(value, str) or value.strip().upper() == "UNKNOWN":
        return ""
    return value.strip()[:limit]


def _date(value: Any, label: str) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as error:
        raise StorageValidationError(f"{label} is geen geldige datum (JJJJ-MM-DD).") from error


def _topics(card: dict[str, Any]) -> list[str]:
    seen: list[str] = []
    for kind in TOPIC_KINDS:
        for subject in card.get("subjects") or []:
            if isinstance(subject, dict) and subject.get("kind") == kind:
                value = _text(subject.get("value") or subject.get("original_term"), 80)
                if value and value.lower() not in {item.lower() for item in seen}:
                    seen.append(value)
    return seen


def _event_topics(events: list[dict[str, Any]]) -> list[str]:
    """Terugval voor oudere kaarten zonder onderwerpvelden: technologie en toepassing uit de events."""
    seen: list[str] = []
    for event in events:
        values = [item.get("term") or item.get("name") if isinstance(item, dict) else item for item in event.get("technologies") or []]
        values.append(event.get("application"))
        for value in values:
            text = _text(value, 80)
            if text and text.lower() not in {item.lower() for item in seen}:
                seen.append(text)
    return seen


STATUS_SUFFIX = re.compile(r"\s*\((realized|planned|announced|ongoing|gerealiseerd|gepland|aangekondigd|lopend)\)\s*$", re.IGNORECASE)


def _title(card: dict[str, Any]) -> str:
    title = _text(card.get("title"), 240)
    if not title or len(title) >= 160:
        title = _text((card.get("source") or {}).get("title"), 240) or title
    return STATUS_SUFFIX.sub("", title) or "Titel onbekend"


def _publisher(card: dict[str, Any], stored: str | None) -> str:
    source = card.get("source") if isinstance(card.get("source"), dict) else {}
    value = _text(source.get("publisher"), 120) or (stored or "")
    if value:
        return value.replace("www.", "")
    url = _text(source.get("url"), 400)
    return url.split("/")[2].replace("www.", "") if url.count("/") >= 2 else "onbekend"


def in_period(rows: list[dict[str, Any]], date_from: date | None, date_to: date | None, basis: str,
              card_id: str | None = None) -> list[dict[str, Any]]:
    """Signalen met een datum in de periode, op binnenkomst of publicatie. Zonder datum valt een signaal buiten een begrensde periode."""
    low, high = date_from.isoformat() if date_from else None, date_to.isoformat() if date_to else None
    picked = []
    for row in rows:
        day = str((row["arrived_at"] if basis == "arrival" else row["published_at"]) or "")[:10]
        if card_id and row["signal_card_id"] != card_id:
            continue
        if (low or high) and not day or (low and day < low) or (high and day > high):
            continue
        picked.append(row)
    return picked


# Verandert zodra een kaart, kaartoordeel, inhoudsrun of bronversie erbij komt of wijzigt. Plaatsingen en triage horen er niet bij.
_FEED_STAMP_SQL = """SELECT (SELECT COUNT(*) FROM signal_card_runs WHERE status = 'succeeded'),
                            (SELECT MAX(updated_at) FROM signal_card_runs),
                            (SELECT COUNT(*) FROM review_subject_versions WHERE subject_type = 'signal_card'),
                            (SELECT COUNT(*) FROM review_records WHERE subject_type = 'signal_card'),
                            (SELECT COUNT(*) FROM signal_inhoud_runs WHERE status = 'succeeded'),
                            (SELECT MAX(updated_at) FROM signal_inhoud_runs),
                            (SELECT COUNT(*) FROM source_record_versions)"""
_FEED_ROWS_LOCK = Lock()


class SignalFeedStoreMixin:
    """Verwerkte signalen met binnenkomst, bron, onderwerp en triage."""

    _feed_rows_cache: tuple[tuple, list[dict[str, Any]]] | None = None

    def all_signal_feed_rows(self) -> list[dict[str, Any]]:
        """Alle signalen, uit de buffer zolang de database niets nieuws heeft. Lezers krijgen een kopie per signaal.

        Onder de radar en Ontwikkelingen vragen dit tegelijk op; de lock laat één verzoek lezen en de rest de buffer gebruiken.
        """
        with _FEED_ROWS_LOCK:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute(_FEED_STAMP_SQL)
                    stamp = tuple(cursor.fetchone())
            except Exception as error:
                raise StorageError("De signalenlijst kon niet worden gelezen.") from error
            cached = self._feed_rows_cache
            if not cached or cached[0] != stamp:
                cached = (stamp, self._signal_feed_rows())
                self._feed_rows_cache = cached
        return [dict(item) for item in cached[1]]

    def signal_feed(self, filters: dict[str, Any], *, per_nieuwsfeit: bool = True) -> dict[str, Any]:
        """De pagina Signalen. `per_nieuwsfeit`: hetzelfde nieuws uit meer bronnen is één regel (`ontdubbelen`).
        Zonder: ieder signaal een eigen regel, voor wie elk signaal moet zien (de dagelijkse triage)."""
        allowed = {"date_from", "date_to", "basis", "outcome", "opgave", "mechanisme", "source", "topic", "region", "q", "sort",
                   "signal_card_id", "limit", "offset"}
        if set(filters) - allowed:
            raise StorageValidationError("Onbekend filter voor de signalenlijst.")
        date_from, date_to = _date(filters.get("date_from"), "Begindatum"), _date(filters.get("date_to"), "Einddatum")
        if date_from and date_to and date_from > date_to:
            raise StorageValidationError("De begindatum ligt na de einddatum.")
        basis = filters.get("basis") or "published"
        if basis not in FEED_BASES:
            raise StorageValidationError("Kies binnenkomst of publicatiedatum als basis voor de periode.")
        # Eén of meer uitkomsten, gescheiden door komma's. Leeg: alle uitkomsten.
        outcomes = {value for value in str(filters.get("outcome") or "").split(",") if value}
        if outcomes - set(FEED_OUTCOMES):
            raise StorageValidationError("Kies een geldige triage-uitkomst.")
        sort = filters.get("sort") or "date_desc"
        if sort not in FEED_SORTS:
            raise StorageValidationError("Kies een geldige sortering.")
        region = filters.get("region") or ""
        if region and region not in SCOPES:
            raise StorageValidationError("Kies een geldige regio.")
        try:
            limit, offset = int(filters.get("limit") or 50), int(filters.get("offset") or 0)
        except (TypeError, ValueError) as error:
            raise StorageValidationError("Limiet en positie moeten getallen zijn.") from error
        if not 1 <= limit <= 200 or offset < 0:
            raise StorageValidationError("Kies een limiet tussen 1 en 200.")

        rows = in_period(self.all_signal_feed_rows(), date_from, date_to, basis, filters.get("signal_card_id"))
        states = self.triage_state_for_cards([row["signal_card_id"] for row in rows]) if rows else {}
        query = str(filters.get("q") or "").strip().lower()[:120]
        base, sources, topics, regions = [], {}, {}, {key: 0 for key in SCOPES}
        # Per opgave en deelopgave, zonder het opgavefilter: zo houden alle opgaveknoppen hun aantal als er één gekozen is.
        opgave_counts, opgave_all = {}, 0
        for row in rows:
            state = states.get(row["signal_card_id"]) or {"outcome": "niet_getrieerd", "matched_ids": [], "opgaven": [], "source": None}
            ids, opgaven = state.get("matched_ids") or [], state.get("opgaven") or []
            outcome = state.get("outcome") or "niet_getrieerd"
            geraakt = _geraakt(ids, opgaven)
            in_opgave = not filters.get("opgave") or filters["opgave"] in geraakt
            if filters.get("mechanisme") and filters["mechanisme"] not in ids:
                continue
            if query and query not in f"{row['title']} {row['summary']} {row['publisher']} {' '.join(row['topics'])}".lower():
                continue
            if in_opgave:
                sources[row["publisher"]] = sources.get(row["publisher"], 0) + 1
                for topic in row["topics"]:
                    topics[topic] = topics.get(topic, 0) + 1
            if filters.get("source") and row["publisher"] != filters["source"]:
                continue
            if filters.get("topic") and filters["topic"] not in row["topics"]:
                continue
            if in_opgave:
                regions[row["region"]["scope"]] += 1
            if region and row["region"]["scope"] != region:
                continue
            if not outcomes or outcome in outcomes:
                opgave_all += 1
                for key in geraakt:
                    opgave_counts[key] = opgave_counts.get(key, 0) + 1
            if not in_opgave:
                continue
            model = state.get("model") or {}
            result = model.get("result") or {}
            base.append({**row, "triage": {
                "outcome": outcome,
                "source": state.get("source"),
                "matched_ids": ids,
                "opgaven": opgaven,
                "innovatie": (state.get("poort") or POORT_LEEG)["innovaties"],
                "uncertain_ids": result.get("uncertain_ids") or [],
                "model": model or None,
                "review": state.get("review"),
                "reference": state.get("reference"),
            }})
        counts = {key: 0 for key in FEED_OUTCOMES}
        for item in base:
            counts[item["triage"]["outcome"]] = counts.get(item["triage"]["outcome"], 0) + 1
        selected = [item for item in base if not outcomes or item["triage"]["outcome"] in outcomes]
        date_key = "arrived_at" if basis == "arrival" else "published_at"
        selected.sort(key=lambda item: (item.get(date_key) or "", item["signal_card_id"]), reverse=sort != "date_asc")
        if sort == "relevance":
            selected.sort(key=lambda item: OUTCOME_RANK.get(item["triage"]["outcome"], 9))
        if sort == "nl_first":
            selected.sort(key=lambda item: RANG.get(item["region"]["scope"], 9))
        bundels = self._signal_feed_bundels(selected) if per_nieuwsfeit else selected
        return {
            "status": "ready",
            "period": {"date_from": date_from.isoformat() if date_from else None, "date_to": date_to.isoformat() if date_to else None, "basis": basis},
            "total": len(bundels),
            "signalen": len(selected),
            "counts": {**counts, "all": len(base)},
            "facets": {
                "sources": sorted(({"value": k, "count": v} for k, v in sources.items()), key=lambda x: (-x["count"], x["value"]))[:60],
                "topics": sorted(({"value": k, "count": v} for k, v in topics.items()), key=lambda x: (-x["count"], x["value"]))[:60],
                "regions": [{"value": key, "label": LABELS[key], "count": regions[key]} for key in SCOPES],
                "opgaven": opgave_counts,
                "opgaven_alle": opgave_all,
            },
            "intake": self._signal_feed_intake(date_from, date_to, basis),
            "items": bundels[offset:offset + limit],
            "model_calls": 0,
        }

    def _signal_feed_bundels(self, selected: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Eén regel per nieuwsfeit, op de plek van het eerste lid. Hoofdsignaal: menselijk oordeel eerst, dan de eerste publicatie.

        Een open koppelvoorstel bundelt niet; dat is nog niet bevestigd.
        """
        if not selected:
            return []
        paren = [p for p in self.signal_card_relations([item["signal_card_id"] for item in selected])["pairs"] if p[2] != "mogelijk_zelfde_event"]
        return group_signals(selected, signal_relations(selected, paren),
                             hoofd=lambda item: (item["triage"]["source"] != "mens", item.get("published_at") or "9999", item["signal_card_id"]))

    def _signal_feed_rows(self) -> list[dict[str, Any]]:
        """Alle signalen uit de database. Lees via `all_signal_feed_rows`, dat de uitkomst buffert."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    WITH cards AS (
                        SELECT DISTINCT ON (r.result_payload ->> 'signal_card_id')
                               r.run_id, r.source_version_id, r.result_payload, r.created_at,
                               r.result_payload ->> 'signal_card_id' AS signal_card_id
                        FROM signal_card_runs AS r
                        WHERE r.status = 'succeeded' AND r.result_payload ? 'signal_card_id'
                        ORDER BY r.result_payload ->> 'signal_card_id', r.created_at DESC
                    )
                    SELECT c.run_id, c.source_version_id, c.signal_card_id, c.created_at, a.arrived_at, rec.source_id,
                           sv.payload ->> 'publisher', review.decision,
                           jsonb_build_object(
                               'title', content -> 'title',
                               'summary', CASE WHEN rv.review_content IS NULL AND inh.samenvatting IS NOT NULL
                                               THEN jsonb_build_object('value', inh.samenvatting) ELSE content -> 'summary' END,
                               'subjects', content -> 'subjects', 'title_parts', content -> 'title_parts',
                               'source', content -> 'source', 'knowledge_status', content -> 'knowledge_status',
                               'event_mentions', (SELECT COALESCE(jsonb_agg(jsonb_build_object(
                                              'event_mention_id', e -> 'event_mention_id', 'event_type', e -> 'event_type', 'change', e -> 'change', 'statement_status', e -> 'statement_status',
                                              'technologies', e -> 'technologies', 'application', e -> 'application',
                                              'organizations', e -> 'organizations', 'event_location', e -> 'event_location',
                                              'validity_area', e -> 'validity_area')), '[]'::jsonb)
                                          FROM jsonb_array_elements(CASE WHEN jsonb_typeof(content -> 'event_mentions') = 'array'
                                                                         THEN content -> 'event_mentions' ELSE '[]'::jsonb END) AS e)
                           )
                    FROM cards AS c
                    LEFT JOIN LATERAL (
                        SELECT content AS review_content FROM review_subject_versions
                        WHERE subject_type = 'signal_card' AND subject_id = c.signal_card_id
                        ORDER BY version_number DESC LIMIT 1
                    ) AS rv ON TRUE
                    CROSS JOIN LATERAL (SELECT COALESCE(rv.review_content, c.result_payload) AS content) AS pick
                    LEFT JOIN LATERAL (
                        SELECT (SELECT string_agg(z ->> 'zin', ' ' ORDER BY n)
                                FROM jsonb_array_elements(i.result_payload -> 'inhoud' -> 'samenvatting') WITH ORDINALITY AS t(z, n)) AS samenvatting
                        FROM signal_inhoud_runs AS i
                        WHERE i.signal_card_id = c.signal_card_id AND i.status = 'succeeded'
                        ORDER BY i.created_at DESC LIMIT 1
                    ) AS inh ON TRUE
                    LEFT JOIN LATERAL (
                        SELECT decision FROM review_records
                        WHERE subject_type = 'signal_card' AND subject_id = c.signal_card_id
                        ORDER BY review_revision DESC LIMIT 1
                    ) AS review ON TRUE
                    LEFT JOIN source_record_versions AS sv ON sv.version_id = c.source_version_id
                    LEFT JOIN source_records AS rec ON rec.record_id = sv.record_id
                    LEFT JOIN LATERAL (
                        SELECT MIN(created_at) AS arrived_at FROM source_record_versions WHERE record_id = sv.record_id
                    ) AS a ON TRUE
                    """
                )
                rows = cursor.fetchall()
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De signalenlijst kon niet worden gelezen.") from error
        items = []
        for run_id, source_version_id, card_id, created_at, arrived_at, source_id, stored_publisher, review_decision, compact in rows:
            card = _json_value(compact) if compact is not None else {}
            card = card if isinstance(card, dict) else {}
            source = card.get("source") if isinstance(card.get("source"), dict) else {}
            feed = source_register.feed(source_id) if source_id else None
            events = [e for e in card.get("event_mentions") or [] if isinstance(e, dict)]
            items.append({
                "run_id": str(run_id),
                "source_version_id": str(source_version_id),
                "signal_card_id": card_id,
                "title": _title(card),
                "summary": _text(card.get("summary"), 400),
                "publisher": _publisher(card, stored_publisher),
                "feed_name": (feed or {}).get("name"),
                "category": (feed or {}).get("category") or (source_register.UNKNOWN_CATEGORY if source_id else None),
                "url": _text(source.get("url"), 600) or None,
                "published_at": _text(source.get("published_at"), 40)[:10] or None,
                "arrived_at": _serializable(arrived_at or created_at),
                "arrival_known": arrived_at is not None,
                "carded_at": _serializable(created_at),
                "topics": (_topics(card) or _event_topics(events))[:4],
                "region": regio(card),
                "events": [{"type": _text(e.get("event_type"), 60), "change": _text(e.get("change"), 240), "status": _text(e.get("statement_status"), 40)}
                           for e in events[:3]],
                "event_count": len(events),
                "review_decision": review_decision,
                "knowledge_status": card.get("knowledge_status"),
            })
        return items

    def _signal_feed_intake(self, date_from: date | None, date_to: date | None, basis: str = "published") -> dict[str, Any]:
        """Artikelen in de periode (op publicatie of binnenkomst), en hoeveel daarvan een signaal werd."""
        conditions, params = [], []
        date_sql = "LEFT(l.meta ->> 'published_at', 10)" if basis == "published" else "LEFT(f.arrived_at::text, 10)"
        if date_from:
            conditions.append(f"{date_sql} >= %s")
            params.append(date_from.isoformat())
        if date_to:
            conditions.append(f"{date_sql} <= %s")
            params.append(date_to.isoformat())
        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    f"""
                    WITH firsts AS (
                        SELECT record_id, MIN(created_at) AS arrived_at FROM source_record_versions GROUP BY record_id
                    ), latest AS (
                        SELECT DISTINCT ON (record_id) record_id, meta FROM source_record_versions
                        ORDER BY record_id, version_number DESC
                    ), carded AS (
                        SELECT DISTINCT sv.record_id FROM signal_card_runs AS c
                        JOIN source_record_versions AS sv ON sv.version_id = c.source_version_id
                        WHERE c.status = 'succeeded'
                    )
                    SELECT COUNT(*),
                           COUNT(*) FILTER (WHERE l.meta ->> 'scope_status' = 'in_scope'),
                           COUNT(*) FILTER (WHERE cd.record_id IS NOT NULL),
                           COUNT(*) FILTER (WHERE l.meta ->> 'scope_status' = 'in_scope'
                                             AND COALESCE(l.meta ->> 'text_status', 'missing') <> 'missing'
                                             AND cd.record_id IS NULL)
                    FROM firsts AS f
                    JOIN latest AS l ON l.record_id = f.record_id
                    LEFT JOIN carded AS cd ON cd.record_id = f.record_id
                    {where}
                    """,
                    params,
                )
                arrived, in_scope, carded, waiting = cursor.fetchone()
        except Exception as error:
            raise StorageError("De inname voor deze periode kon niet worden geteld.") from error
        return {"basis": basis, "arrived": arrived, "in_scope": in_scope, "carded": carded, "waiting": waiting}
