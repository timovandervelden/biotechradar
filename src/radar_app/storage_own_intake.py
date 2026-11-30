"""Opslag van de inname: artikelen per feed en een journaal per run."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from .storage_core import StorageError, StorageValidationError, _dumps, _json_value, _serializable


OWN_INTAKE_STATUSES = {"succeeded", "partial", "failed", "nothing_to_do"}
# Een run die langer dan een uur 'running' staat, is afgebroken (bijvoorbeeld door een herstart).
STALE_MINUTES = 60


class OwnIntakeStoreMixin:
    """Artikelen worden bijgewerkt bij een nieuwe feedtekst; het broncontract bewaart de versies."""

    def start_own_intake_run(self, trigger: str) -> str:
        if trigger not in {"manual", "auto"}:
            raise StorageValidationError("Gebruik trigger manual of auto.")
        run_id = str(uuid4())
        try:
            with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    f"""UPDATE own_intake_runs SET status = 'failed', finished_at = CURRENT_TIMESTAMP,
                            error = COALESCE(error, 'Run afgebroken, bijvoorbeeld door een herstart.')
                        WHERE status = 'running' AND started_at < CURRENT_TIMESTAMP - INTERVAL '{STALE_MINUTES} minutes'"""
                )
                cursor.execute("SELECT 1 FROM own_intake_runs WHERE status = 'running' LIMIT 1")
                if cursor.fetchone():
                    raise StorageValidationError("Er loopt al een eigen inname. Wacht tot die klaar is.")
                cursor.execute("INSERT INTO own_intake_runs(run_id, trigger, status) VALUES (%s, %s, 'running')", (run_id, trigger))
        except (StorageError, StorageValidationError):
            raise
        except Exception as error:
            raise StorageError("De eigen inname kon niet worden gestart.") from error
        return run_id

    def finish_own_intake_run(self, run_id: str, status: str, feeds: list[dict[str, Any]], totals: dict[str, Any], error: str | None) -> None:
        if status not in OWN_INTAKE_STATUSES:
            raise StorageValidationError("Onbekende status voor de eigen inname.")
        try:
            with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE own_intake_runs SET status = %s, feeds = %s::jsonb, totals = %s::jsonb, error = %s,
                              finished_at = CURRENT_TIMESTAMP
                       WHERE run_id = %s AND status = 'running'""",
                    (status, _dumps(feeds), _dumps(totals), error, run_id),
                )
        except Exception as error_:
            raise StorageError("De eigen inname kon niet worden afgerond.") from error_

    def list_own_intake_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT run_id, trigger, status, feeds, totals, error, started_at, finished_at
                       FROM own_intake_runs ORDER BY started_at DESC LIMIT %s""",
                    (max(1, min(int(limit), 50)),),
                )
                rows = cursor.fetchall()
        except Exception as error:
            raise StorageError("Het journaal van de eigen inname kon niet worden gelezen.") from error
        return [{
            "run_id": str(row[0]), "trigger": row[1], "status": row[2], "feeds": _json_value(row[3]),
            "totals": _json_value(row[4]), "error": row[5], "started_at": _serializable(row[6]), "finished_at": _serializable(row[7]),
        } for row in rows]

    def own_intake_hashes(self, article_keys: list[str]) -> dict[str, str]:
        if not article_keys:
            return {}
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT article_key, text_hash FROM own_intake_articles WHERE article_key = ANY(%s)", (list(article_keys),))
                return {row[0]: row[1] for row in cursor.fetchall()}
        except Exception as error:
            raise StorageError("De eigen inname kon bestaande artikelen niet lezen.") from error

    def save_own_intake_articles(self, run_id: str, source_id: str, articles: list[dict[str, Any]]) -> dict[str, int]:
        counts = {"new": 0, "updated": 0}
        if not articles:
            return counts
        try:
            with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
                for article in articles:
                    cursor.execute(
                        """INSERT INTO own_intake_articles(article_key, source_id, external_id, url, title, content, clean_content,
                                   published_at, text_hash, scope, extraction, first_run_id, last_run_id)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s)
                           ON CONFLICT (article_key) DO UPDATE SET
                               url = EXCLUDED.url, title = EXCLUDED.title, content = EXCLUDED.content,
                               clean_content = EXCLUDED.clean_content, published_at = EXCLUDED.published_at,
                               text_hash = EXCLUDED.text_hash, scope = EXCLUDED.scope, extraction = EXCLUDED.extraction,
                               last_run_id = EXCLUDED.last_run_id, last_fetched_at = CURRENT_TIMESTAMP
                           RETURNING (xmax = 0)""",
                        (article["article_key"], source_id, article["external_id"], article.get("url"), article.get("title"),
                         article.get("content"), article.get("clean_content"), article.get("published_at"), article["text_hash"],
                         _dumps(article["scope"]), _dumps(article.get("extraction") or {}), run_id, run_id),
                    )
                    counts["new" if cursor.fetchone()[0] else "updated"] += 1
        except Exception as error:
            raise StorageError("De artikelen van de eigen inname konden niet worden opgeslagen.") from error
        return counts

    def update_own_intake_scopes(self, scopes: dict[str, dict[str, Any]]) -> int:
        """Nieuwe scope voor opgeslagen artikelen (herbeoordeling). De tekst en de teksthash blijven gelijk."""
        try:
            with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
                for key, scope in scopes.items():
                    cursor.execute("UPDATE own_intake_articles SET scope = %s::jsonb WHERE article_key = %s", (_dumps(scope), key))
        except Exception as error:
            raise StorageError("De nieuwe scope van de eigen inname kon niet worden opgeslagen.") from error
        return len(scopes)

    def count_own_intake_articles(self) -> dict[str, Any]:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT source_id, COUNT(*), COUNT(*) FILTER (WHERE scope ->> 'scope_status' = 'in_scope'), MAX(published_at)
                       FROM own_intake_articles GROUP BY source_id ORDER BY source_id"""
                )
                rows = cursor.fetchall()
        except Exception as error:
            raise StorageError("De artikelen van de eigen inname konden niet worden geteld.") from error
        per_feed = {row[0]: {"articles": row[1], "in_scope": row[2], "last_published": (row[3] or "")[:10] or None} for row in rows}
        return {"total": sum(item["articles"] for item in per_feed.values()), "per_feed": per_feed}

    def list_own_intake_articles(self) -> list[dict[str, Any]]:
        """Alle opgeslagen artikelen van de eigen inname, voor de bronvoorraad."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT article_key, source_id, external_id, url, title, content, clean_content, published_at,
                              scope, extraction, first_fetched_at, last_fetched_at
                       FROM own_intake_articles ORDER BY first_fetched_at, article_key"""
                )
                rows = cursor.fetchall()
        except Exception as error:
            raise StorageError("De artikelen van de eigen inname konden niet worden gelezen.") from error
        return [{
            "article_key": row[0], "source_id": row[1], "external_id": row[2], "url": row[3], "title": row[4],
            "content": row[5], "clean_content": row[6], "published_at": row[7], "scope": _json_value(row[8]),
            "extraction": _json_value(row[9]), "first_fetched_at": _serializable(row[10]), "last_fetched_at": _serializable(row[11]),
        } for row in rows]

    def stock_dedupe_keys(self) -> list[dict[str, Any]]:
        """URL en titel van de laatste versie van elk artikel in de bronvoorraad, om nieuwe artikelen te ontdubbelen."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT DISTINCT ON (r.record_id) r.record_key, r.source_id, v.payload ->> 'url', v.payload ->> 'title'
                       FROM source_records AS r JOIN source_record_versions AS v ON v.record_id = r.record_id
                       ORDER BY r.record_id, v.version_number DESC"""
                )
                rows = cursor.fetchall()
        except Exception as error:
            raise StorageError("De bronvoorraad kon niet worden gelezen voor ontdubbelen.") from error
        return [{"record_key": row[0], "source_id": row[1], "url": row[2], "title": row[3]} for row in rows]
