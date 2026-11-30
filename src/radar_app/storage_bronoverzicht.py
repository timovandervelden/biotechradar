"""Leesroutes voor het bronoverzicht: tellingen per bron en de artikelen van één bron. Geen modelaanroep."""

from __future__ import annotations

from typing import Any

from .storage_core import StorageError, StorageValidationError, _serializable


class BronoverzichtStoreMixin:
    """Leest per bron de artikelen, de scope, de tekststatus en de verwerking."""

    def get_source_overview(self) -> dict[str, Any]:
        """Tel per bron de artikelen, scope, tekststatus en verwerking. Geen modelcall."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    WITH latest AS (
                        SELECT DISTINCT ON (v.record_id) v.record_id, v.version_id, v.meta, r.source_id
                        FROM source_record_versions AS v
                        JOIN source_records AS r ON r.record_id = v.record_id
                        ORDER BY v.record_id, v.version_number DESC
                    ), carded AS (
                        SELECT DISTINCT sv.record_id
                        FROM signal_card_runs AS c
                        JOIN source_record_versions AS sv ON sv.version_id = c.source_version_id
                        WHERE c.status = 'succeeded'
                    )
                    SELECT COALESCE(NULLIF(l.meta ->> 'publisher', ''), 'onbekend') AS publisher,
                           l.source_id,
                           COALESCE(l.meta ->> 'scope_status', 'unknown') AS scope_status,
                           COALESCE(l.meta ->> 'text_status', 'missing') AS text_status,
                           COUNT(*) AS articles,
                           COUNT(c.record_id) AS with_card,
                           MIN(LEFT(l.meta ->> 'published_at', 10)) AS first_published,
                           MAX(LEFT(l.meta ->> 'published_at', 10)) AS last_published
                    FROM latest AS l
                    LEFT JOIN carded AS c ON c.record_id = l.record_id
                    GROUP BY 1, 2, 3, 4
                    """
                )
                rows = cursor.fetchall()
                cursor.execute("SELECT MAX(observed_at), COUNT(*) FROM source_inventory_runs")
                inventory = cursor.fetchone()
                cursor.execute("SELECT status, finished_at FROM source_sync_runs ORDER BY started_at DESC LIMIT 1")
                last_sync = cursor.fetchone()
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("Het bronoverzicht kon niet worden gelezen.") from error
        empty = lambda: {"articles": 0, "with_card": 0, "scope": {k: 0 for k in ("in_scope", "borderline", "out_of_scope", "unknown")},
                         "text": {k: 0 for k in ("available", "limited", "missing")}, "feeds": {}, "first_published": None, "last_published": None}
        publishers: dict[str, dict[str, Any]] = {}
        totals = empty()
        for publisher, feed, scope, text, articles, with_card, first, last in rows:
            scope = scope if scope in totals["scope"] else "unknown"
            text = text if text in totals["text"] else "missing"
            for bucket in (publishers.setdefault(publisher, empty()), totals):
                bucket["articles"] += articles
                bucket["with_card"] += with_card
                bucket["scope"][scope] += articles
                bucket["text"][text] += articles
                bucket["feeds"][feed] = bucket["feeds"].get(feed, 0) + articles
                if first and (bucket["first_published"] is None or first < bucket["first_published"]):
                    bucket["first_published"] = first
                if last and (bucket["last_published"] is None or last > bucket["last_published"]):
                    bucket["last_published"] = last
        result = [{"publisher": name, **data, "feeds": [{"source_id": k, "articles": v} for k, v in sorted(data["feeds"].items(), key=lambda kv: -kv[1])]}
                  for name, data in publishers.items()]
        result.sort(key=lambda item: (-item["articles"], item["publisher"]))
        totals["feeds"] = len(totals["feeds"])
        return {
            "status": "ready",
            "publishers": result,
            "totals": {**totals, "publishers": len(result)},
            "inventory": {"last_observed_at": _serializable(inventory[0]) if inventory else None, "runs": inventory[1] if inventory else 0},
            "last_sync": {"status": last_sync[0], "finished_at": _serializable(last_sync[1])} if last_sync else None,
            "scope_note": "De scope komt uit de vaste scoperegels van de inname. Scope is geen relevantieoordeel voor de transitie.",
            "model_calls": 0,
        }

    def list_source_articles(self, publisher: str | None, scope: str | None, has_card: str | None, limit: int, offset: int) -> dict[str, Any]:
        if scope and scope not in {"in_scope", "borderline", "out_of_scope", "unknown"}:
            raise StorageValidationError("Kies een geldige scopestatus.")
        if has_card not in {None, "", "yes", "no"}:
            raise StorageValidationError("Kies ja of nee voor signaalkaart.")
        if not 1 <= limit <= 200 or offset < 0:
            raise StorageValidationError("Kies een limiet tussen 1 en 200.")
        conditions, params = [], []
        if publisher:
            conditions.append("COALESCE(NULLIF(l.payload ->> 'publisher', ''), 'onbekend') = %s")
            params.append(publisher)
        if scope == "unknown":
            conditions.append("COALESCE(l.payload ->> 'scope_status', '') NOT IN ('in_scope', 'borderline', 'out_of_scope')")
        elif scope:
            conditions.append("l.payload ->> 'scope_status' = %s")
            params.append(scope)
        if has_card == "yes":
            conditions.append("c.run_id IS NOT NULL")
        elif has_card == "no":
            conditions.append("c.run_id IS NULL")
        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    f"""
                    WITH latest AS (
                        SELECT DISTINCT ON (v.record_id) v.record_id, v.version_id, v.payload, r.record_key
                        FROM source_record_versions AS v
                        JOIN source_records AS r ON r.record_id = v.record_id
                        ORDER BY v.record_id, v.version_number DESC
                    ), cards AS (
                        SELECT DISTINCT ON (sv.record_id) sv.record_id, c.run_id, c.result_payload ->> 'signal_card_id' AS signal_card_id
                        FROM signal_card_runs AS c
                        JOIN source_record_versions AS sv ON sv.version_id = c.source_version_id
                        WHERE c.status = 'succeeded'
                        ORDER BY sv.record_id, c.created_at DESC
                    )
                    SELECT l.record_key, l.version_id, l.payload ->> 'title', l.payload ->> 'url', LEFT(l.payload ->> 'published_at', 10),
                           COALESCE(NULLIF(l.payload ->> 'publisher', ''), 'onbekend'), COALESCE(l.payload ->> 'scope_status', 'unknown'),
                           l.payload ->> 'scope_reason', COALESCE(l.payload ->> 'text_status', 'missing'), c.signal_card_id,
                           COUNT(*) OVER ()
                    FROM latest AS l LEFT JOIN cards AS c ON c.record_id = l.record_id
                    {where}
                    ORDER BY LEFT(l.payload ->> 'published_at', 10) DESC NULLS LAST, l.record_key
                    LIMIT %s OFFSET %s
                    """,
                    (*params, limit, offset),
                )
                rows = cursor.fetchall()
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De artikelen konden niet worden gelezen.") from error
        return {
            "status": "ready",
            "total": rows[0][10] if rows else 0,
            "articles": [{
                "record_key": r[0], "version_id": str(r[1]), "title": r[2], "url": r[3], "published_at": r[4], "publisher": r[5],
                "scope_status": r[6], "scope_reason": r[7], "text_status": r[8], "signal_card_id": r[9],
            } for r in rows],
            "model_calls": 0,
        }
