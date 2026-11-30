"""Artikelbatches, proefmanifesten, ketenproeven en volledige corpusruns.

Deel van `ResearchStore`; gebruikt de verbinding en het schrijfslot daarvan.
"""

from __future__ import annotations

import json
from typing import Any

from . import storage_budget
from .storage_core import StorageError, _json_value, _serializable


class BatchStoreMixin:
    def create_article_batch(self, batch_id: str, manifest: dict, items: list[dict]) -> None:
        """Sla de volledige begrensde opdracht op in één transactie."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("INSERT INTO article_batches(batch_id, manifest, status) VALUES (%s, %s::jsonb, 'running')",
                               (batch_id, json.dumps(manifest, ensure_ascii=False)))
                for position, item in enumerate(items):
                    cursor.execute(
                        """INSERT INTO article_batch_items(batch_id, position, source_version_id, frozen_input, status, reason)
                           VALUES (%s, %s, %s, %s::jsonb, %s, %s)""",
                        (batch_id, position, item["source_version_id"],
                         json.dumps(item.get("frozen_input"), ensure_ascii=False), item["status"], item["reason"]))
        except Exception as error:
            raise StorageError("De batchselectie kon niet worden vastgelegd; er is geen verwerking gestart.") from error

    def get_article_batch(self, batch_id: str) -> dict | None:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT manifest, status, created_at, updated_at FROM article_batches WHERE batch_id = %s", (batch_id,))
                row = cursor.fetchone()
                if row is None:
                    return None
                cursor.execute(
                    """SELECT i.source_version_id, i.frozen_input, i.status, i.reason, i.run_id, v.payload->>'title'
                       FROM article_batch_items i JOIN source_record_versions v ON v.version_id = i.source_version_id
                       WHERE i.batch_id = %s ORDER BY i.position""", (batch_id,))
                items = [{"source_version_id": str(item[0]), "frozen_input": _json_value(item[1]),
                          "status": item[2], "reason": item[3], "run_id": str(item[4]) if item[4] else None,
                          "source_title": item[5]}
                         for item in cursor.fetchall()]
                register = storage_budget.snapshot(cursor)
                budget = {key: str(register[key]) for key in ("limit_eur", "spent_eur", "reserved_eur", "unknown_eur")}
                counts = {status: sum(item["status"] == status for item in items)
                          for status in ("succeeded", "error", "insufficient_text", "deferred", "not_processed")}
                return {"batch_id": batch_id, "manifest": _json_value(row[0]), "status": row[1],
                        "created_at": _serializable(row[2]), "updated_at": _serializable(row[3]),
                        "items": items, "counts": counts,
                        "budget": budget,
                        "remaining_source_version_ids": [item["source_version_id"] for item in items if item["status"] != "succeeded"]}
        except Exception as error:
            raise StorageError("De batchvoortgang kon niet worden gelezen.") from error

    def update_article_batch_item(self, batch_id: str, source_version_id: str, status: str, reason: str, run_id: str | None = None, frozen_input: dict | None = None) -> None:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE article_batch_items SET status = %s, reason = %s, run_id = %s,
                              frozen_input = COALESCE(%s::jsonb, frozen_input)
                       WHERE batch_id = %s AND source_version_id = %s""",
                    (status, reason, run_id, json.dumps(frozen_input, ensure_ascii=False) if frozen_input is not None else None, batch_id, source_version_id))
        except Exception as error:
            raise StorageError("De opgeslagen batchvoortgang kon niet worden bijgewerkt.") from error

    def set_article_batch_status(self, batch_id: str, status: str) -> None:
        try:
            with self._connect() as connection:
                connection.execute("UPDATE article_batches SET status = %s, updated_at = CURRENT_TIMESTAMP WHERE batch_id = %s",
                                   (status, batch_id))
        except Exception as error:
            raise StorageError("De batchstatus kon niet worden bijgewerkt.") from error

    def list_source_scope_configs(self) -> list[dict[str, Any]]:
        """Expose inherited V3 scope provenance; local concepts never alter it."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT source_database_id, config_version, status, payload, provenance, created_at
                       FROM source_scope_configs ORDER BY created_at DESC"""
                )
                return [
                    {
                        "source_database_id": row[0],
                        "config_version": row[1],
                        "status": row[2],
                        "config": _json_value(row[3]),
                        "provenance": _json_value(row[4]),
                        "created_at": _serializable(row[5]),
                        "local_concept_effect": "none",
                    }
                    for row in cursor.fetchall()
                ]
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De V3-scopeconfiguratie kon niet worden gelezen.") from error
