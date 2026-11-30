"""Bronnen: broninventaris, bronversies, bronvoorraad, synchronisatie en herbeoordeling.

Deel van `ResearchStore`; gebruikt de verbinding en het schrijfslot daarvan.
"""

from __future__ import annotations

import json
import hashlib
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from . import text_quality
from .storage_core import StorageError, StorageValidationError, _json_value, _serializable


class SourceStoreMixin:
    @staticmethod
    def _contains_json_value(value: Any, expected: str) -> bool:
        if isinstance(value, dict):
            return any(SourceStoreMixin._contains_json_value(item, expected) for item in value.values())
        if isinstance(value, list):
            return any(SourceStoreMixin._contains_json_value(item, expected) for item in value)
        return str(value) == expected

    @staticmethod
    def _insert_source_reassessment_mark_cursor(cursor, previous_id: str, current_id: str, target_type: str, target_id: str, reason: str) -> bool:
        cursor.execute(
            """INSERT INTO source_reassessment_marks(
                mark_id, previous_source_version_id, source_version_id,
                target_type, target_id, reason
            ) VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (previous_source_version_id, source_version_id, target_type, target_id) DO NOTHING""",
            (str(uuid4()), previous_id, current_id, target_type, target_id, reason),
        )
        return cursor.rowcount == 1

    def _mark_source_reassessment_cursor(self, cursor, previous_id: str, current_id: str, record_key: str) -> int:
        """Markeer alleen objecten die aantoonbaar op de oude bronversie steunen."""
        target_ids: dict[str, set[str]] = {
            "signal_card": set(),
            "event_mention": set(),
            "entity_mention": set(),
            "canonical_event": set(),
        }
        cursor.execute("SELECT signal_card_id FROM signal_card_versions WHERE source_version_id = %s", (previous_id,))
        target_ids["signal_card"].update(str(row[0]) for row in cursor.fetchall())
        cursor.execute("SELECT event_mention_id FROM event_mentions WHERE source_version_id = %s", (previous_id,))
        target_ids["event_mention"].update(str(row[0]) for row in cursor.fetchall())
        cursor.execute("SELECT mention_id FROM entity_mentions WHERE source_version_id = %s", (previous_id,))
        target_ids["entity_mention"].update(str(row[0]) for row in cursor.fetchall())
        if target_ids["event_mention"]:
            cursor.execute(
                "SELECT DISTINCT canonical_event_id FROM canonical_event_membership_versions WHERE event_mention_id = ANY(%s::text[])",
                (list(target_ids["event_mention"],),),
            )
            target_ids["canonical_event"].update(str(row[0]) for row in cursor.fetchall())

        reason = f"Bronversie van {record_key} is gewijzigd; controleer de actuele onderbouwing en herbeoordeel zonder de historie te overschrijven."
        return sum(
            self._insert_source_reassessment_mark_cursor(cursor, previous_id, current_id, target_type, target_id, reason)
            for target_type, ids in target_ids.items()
            for target_id in sorted(ids)
        )

    def start_source_sync_run(self, source_kind: str) -> str:
        """Leg een automatische bron-sync vast voordat de alleen-lezen bron wordt gelezen."""
        value = str(source_kind or "UNKNOWN").strip() or "UNKNOWN"
        sync_run_id = str(uuid4())
        try:
            with self._connect() as connection:
                connection.execute(
                    "INSERT INTO source_sync_runs(sync_run_id, source_kind, status) VALUES (%s, %s, 'running')",
                    (sync_run_id, value),
                )
            return sync_run_id
        except Exception as error:
            raise StorageError("De bron-sync kon niet worden geregistreerd.") from error

    def finish_source_sync_run(
        self,
        sync_run_id: str,
        *,
        status: str,
        inventory_result: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> dict[str, Any]:
        """Sluit een bron-sync af zonder de broninventaris te wijzigen."""
        if status not in {"succeeded", "failed"}:
            raise StorageValidationError("Een bron-sync kan alleen geslaagd of mislukt worden afgesloten.")
        try:
            UUID(str(sync_run_id))
        except (ValueError, TypeError, AttributeError) as validation_error:
            raise StorageValidationError("Gebruik een geldige bron-sync-ID.") from validation_error
        summary = (inventory_result or {}).get("summary") if isinstance(inventory_result, dict) else {}
        summary = summary if isinstance(summary, dict) else {}
        inventory_run_id = (inventory_result or {}).get("run_id") if isinstance(inventory_result, dict) else None
        values = (
            status,
            inventory_run_id,
            summary.get("last_source_version_id"),
            summary.get("population_count"),
            summary.get("new_versions"),
            summary.get("changed_records"),
            str(error)[:2000] if error else None,
            str(sync_run_id),
        )
        try:
            with self._connect() as connection:
                connection.execute(
                    """UPDATE source_sync_runs
                       SET status = %s, finished_at = CURRENT_TIMESTAMP, inventory_run_id = %s,
                           last_source_version_id = %s, found_count = %s, new_versions = %s,
                           changed_records = %s, error = %s
                       WHERE sync_run_id = %s""",
                    values,
                )
            result = self.get_source_sync_run(str(sync_run_id))
            if result is None:
                raise StorageValidationError("Onbekende bron-sync.")
            return result
        except StorageValidationError:
            raise
        except Exception as storage_error:
            raise StorageError("De bron-sync kon niet worden afgesloten.") from storage_error

    def get_source_sync_run(self, sync_run_id: str) -> dict[str, Any] | None:
        try:
            UUID(str(sync_run_id))
        except (ValueError, TypeError, AttributeError) as validation_error:
            raise StorageValidationError("Gebruik een geldige bron-sync-ID.") from validation_error
        try:
            with self._connect() as connection:
                row = connection.execute(
                    """SELECT sync_run_id, source_kind, status, started_at, finished_at, inventory_run_id,
                              last_source_version_id, found_count, new_versions, changed_records, error, created_at
                       FROM source_sync_runs WHERE sync_run_id = %s""",
                    (str(sync_run_id),),
                ).fetchone()
            if row is None:
                return None
            return {
                "sync_run_id": str(row[0]),
                "source_kind": row[1],
                "status": row[2],
                "started_at": _serializable(row[3]),
                "finished_at": _serializable(row[4]),
                "inventory_run_id": str(row[5]) if row[5] else None,
                "last_source_version_id": str(row[6]) if row[6] else None,
                "found_count": row[7],
                "new_versions": row[8],
                "changed_records": row[9],
                "error": row[10],
                "created_at": _serializable(row[11]),
            }
        except StorageValidationError:
            raise
        except Exception as error:
            raise StorageError("De bron-sync kon niet worden gelezen.") from error

    def save_source_inventory(self, inventory: dict[str, Any]) -> dict[str, Any]:
        """Append one complete source inventory and return its auditable summary."""
        records = inventory.get("records") if isinstance(inventory, dict) else None
        source = inventory.get("source") if isinstance(inventory, dict) else None
        if not isinstance(records, list) or not isinstance(source, dict):
            raise StorageValidationError("De broninventaris mist records of bronidentiteit.")
        if not source.get("read_only"):
            raise StorageValidationError("Een broninventaris moet expliciet alleen-lezen zijn.")
        run_id = str(uuid4())
        observed_at = inventory.get("observed_at") or datetime.now().isoformat()
        summary = {
            "population_count": len(records),
            "scope_counts": inventory.get("scope_counts", {}),
            "text_counts": inventory.get("text_counts", {}),
            "processing_counts": inventory.get("processing_counts", {}),
            "scope_config": inventory.get("scope_config", {}),
            "new_versions": 0,
            "unchanged_versions": 0,
            "changed_records": 0,
            "reassessment_marks": 0,
            "technical_duplicates": 0,
            "duplicate_reasons": {
                "same_publication_reimport": 0,
                "same_text_different_source": 0,
                "same_url_different_text": 0,
            },
        }
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute(
                        """INSERT INTO source_inventory_runs(
                            run_id, source_database_id, source_database_path, observed_at,
                            population_count, source_identity, summary
                        ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)""",
                        (run_id, str(source.get("database_id") or "UNKNOWN"), str(source.get("database_path") or "UNKNOWN"), observed_at,
                         len(records), json.dumps(source, ensure_ascii=False), json.dumps(summary, ensure_ascii=False)),
                    )
                    payload_by_version: dict[str, dict[str, Any]] = {}
                    for payload in records:
                        if isinstance(payload, dict) and isinstance(payload.get("record"), dict):
                            wrapper = payload
                            payload = {
                                **wrapper["record"],
                                **{
                                    key: value
                                    for key, value in wrapper.items()
                                    if key not in {"record", "version_id", "version_number", "created_at"}
                                },
                            }
                        if not isinstance(payload, dict) or not str(payload.get("record_key") or "").strip():
                            raise StorageValidationError("Elke bronregel moet een stabiele record_key hebben.")
                        record_key = str(payload["record_key"])
                        source_id = str(payload.get("source_id") or "UNKNOWN")
                        raw_id = str(payload.get("source_raw_id") or "UNKNOWN")
                        item_id = payload.get("source_item_id")
                        observation = payload.get("scope_observation")
                        if isinstance(observation, dict):
                            # Scopeuitleg als los, herhaalbaar peilpunt; buiten de bronversie.
                            observation_text = json.dumps(observation, sort_keys=True, ensure_ascii=False)
                            cursor.execute(
                                """INSERT INTO source_scope_observations(record_key, details_hash, raw_status, observation, first_inventory_run_id)
                                   VALUES (%s, %s, %s, %s::jsonb, %s)
                                   ON CONFLICT (record_key, details_hash) DO UPDATE SET last_seen_at = CURRENT_TIMESTAMP""",
                                (record_key, "sha256:" + hashlib.sha256(observation_text.encode("utf-8")).hexdigest(),
                                 str(observation.get("raw_status") or "UNKNOWN"), observation_text, run_id),
                            )
                        cursor.execute("SELECT record_id FROM source_records WHERE record_key = %s FOR UPDATE", (record_key,))
                        record_row = cursor.fetchone()
                        if record_row is None:
                            record_id = str(uuid4())
                            cursor.execute(
                                """INSERT INTO source_records(record_id, record_key, source_id, source_raw_id, source_item_id)
                                   VALUES (%s, %s, %s, %s, %s)""",
                                (record_id, record_key, source_id, raw_id, item_id),
                            )
                            previous = None
                        else:
                            record_id = str(record_row[0])
                            cursor.execute(
                                """SELECT version_id, version_number, source_version
                                   FROM source_record_versions
                                   WHERE record_id = %s ORDER BY version_number DESC LIMIT 1 FOR UPDATE""",
                                (record_id,),
                            )
                            previous = cursor.fetchone()
                        source_version = str(payload.get("source_version") or "UNKNOWN")
                        cursor.execute(
                            "SELECT version_id, version_number FROM source_record_versions WHERE record_id = %s AND source_version = %s",
                            (record_id, source_version),
                        )
                        historical_match = cursor.fetchone()
                        if previous is not None and previous[2] == source_version:
                            version_id = str(previous[0])
                            summary["unchanged_versions"] += 1
                            summary["duplicate_reasons"]["same_publication_reimport"] += 1
                        elif historical_match is not None:
                            version_id = str(historical_match[0])
                            summary["unchanged_versions"] += 1
                            summary["duplicate_reasons"]["same_publication_reimport"] += 1
                        else:
                            version_id = str(uuid4())
                            version_number = (int(previous[1]) + 1) if previous is not None else 1
                            if previous is not None:
                                summary["changed_records"] += 1
                            cursor.execute(
                                """INSERT INTO source_record_versions(
                                    version_id, record_id, version_number, source_version,
                                    content_hash, metadata_hash, scope_hash, payload, inventory_run_id
                                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)""",
                                (version_id, record_id, version_number, source_version,
                                 str(payload.get("content_hash") or "UNKNOWN"), str(payload.get("metadata_hash") or "UNKNOWN"),
                                 str(payload.get("scope_hash") or "UNKNOWN"), json.dumps(payload, ensure_ascii=False), run_id),
                            )
                            summary["new_versions"] += 1
                            if previous is not None:
                                summary["reassessment_marks"] += self._mark_source_reassessment_cursor(cursor, str(previous[0]), version_id, record_key)
                                cursor.execute("SELECT payload FROM source_record_versions WHERE version_id = %s", (previous[0],))
                                previous_payload_row = cursor.fetchone()
                                previous_payload = _json_value(previous_payload_row[0]) if previous_payload_row else {}
                                if isinstance(previous_payload, dict) and previous_payload.get("url") and previous_payload.get("url") == payload.get("url") and previous_payload.get("content_hash") != payload.get("content_hash"):
                                    cursor.execute(
                                        """INSERT INTO source_duplicate_links(duplicate_id, version_id, duplicate_of_version_id, duplicate_kind, reason)
                                           VALUES (%s, %s, %s, 'same_url_different_text', %s)
                                           ON CONFLICT DO NOTHING""",
                                        (str(uuid4()), version_id, previous[0], "Dezelfde publicatie-URL kreeg gewijzigde tekst; beide bronversies blijven terugleesbaar."),
                                    )
                                    summary["technical_duplicates"] += 1
                                    summary["duplicate_reasons"]["same_url_different_text"] += 1
                        if previous is None or historical_match is None or str(historical_match[0]) == str(previous[0]):
                            cursor.execute("UPDATE source_records SET current_version_id = %s WHERE record_id = %s", (version_id, record_id))
                        cursor.execute(
                            "INSERT INTO source_inventory_members(run_id, version_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                            (run_id, version_id),
                        )
                        payload_by_version[version_id] = payload

                    # Technical duplicate detection is deliberately separate from event deduplication.
                    by_hash: dict[str, list[str]] = {}
                    by_url: dict[str, list[str]] = {}
                    for version_id, payload in payload_by_version.items():
                        if payload.get("content_hash") not in (None, "", "UNKNOWN"):
                            by_hash.setdefault(str(payload["content_hash"]), []).append(version_id)
                        if payload.get("url"):
                            by_url.setdefault(str(payload["url"]), []).append(version_id)
                    for version_ids in by_hash.values():
                        for index, version_id in enumerate(version_ids):
                            for other_id in version_ids[index + 1:]:
                                left = payload_by_version[version_id]
                                right = payload_by_version[other_id]
                                if left.get("record_key") == right.get("record_key"):
                                    continue
                                cursor.execute(
                                    """INSERT INTO source_duplicate_links(duplicate_id, version_id, duplicate_of_version_id, duplicate_kind, reason)
                                       VALUES (%s, %s, %s, 'same_text_different_source', %s)
                                       ON CONFLICT DO NOTHING""",
                                    (str(uuid4()), version_id, other_id, "Exacte teksthash bij verschillende bronrecords; geen onafhankelijke bevestiging."),
                                )
                                summary["technical_duplicates"] += 1
                                summary["duplicate_reasons"]["same_text_different_source"] += 1
                    for url, version_ids in by_url.items():
                        if len({str(payload_by_version[v].get("content_hash")) for v in version_ids}) > 1:
                            for index, version_id in enumerate(version_ids):
                                for other_id in version_ids[index + 1:]:
                                    cursor.execute(
                                        """INSERT INTO source_duplicate_links(duplicate_id, version_id, duplicate_of_version_id, duplicate_kind, reason)
                                           VALUES (%s, %s, %s, 'same_url_different_text', %s)
                                           ON CONFLICT DO NOTHING""",
                                        (str(uuid4()), version_id, other_id, "Dezelfde URL heeft verschillende bewaarde tekstversies; bronidentiteit blijft afzonderlijk."),
                                    )
                                    summary["duplicate_reasons"]["same_url_different_text"] += 1
                    scope_config = inventory.get("scope_config") or {}
                    cursor.execute(
                        """INSERT INTO source_scope_configs(scope_config_id, source_database_id, config_version, status, payload, provenance)
                           VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb)""",
                        (str(uuid4()), str(source.get("database_id") or "UNKNOWN"), str(scope_config.get("version") or "UNKNOWN"),
                         "available" if scope_config.get("status") == "available" else "unknown",
                         json.dumps(scope_config, ensure_ascii=False), json.dumps({"source": source, "observed_at": observed_at}, ensure_ascii=False)),
                    )
                    # The last row in this atomic import, not a timestamp-based resume cursor.
                    summary["last_source_version_id"] = next(reversed(payload_by_version), None)
                    cursor.execute("UPDATE source_inventory_runs SET summary = %s::jsonb WHERE run_id = %s", (json.dumps(summary, ensure_ascii=False), run_id))
                return {"run_id": run_id, "observed_at": observed_at, "source": source, "summary": summary}
            except StorageValidationError:
                raise
            except StorageError:
                raise
            except Exception as error:
                raise StorageError("De broninventaris kon niet atomair worden opgeslagen.") from error

    def get_latest_source_inventory(self, *, zonder_tekst: bool = False) -> dict | None:
        try:
            with self._connect() as connection:
                row = connection.execute("SELECT run_id FROM source_inventory_runs ORDER BY created_at DESC LIMIT 1").fetchone()
            return self.get_source_inventory(str(row[0]), zonder_tekst=zonder_tekst) if row else None
        except Exception as error:
            raise StorageError("De laatste broninventaris kon niet worden gelezen.") from error

    def get_source_inventory(self, run_id: str, *, zonder_tekst: bool = False) -> dict[str, Any] | None:
        """De inventaris met per bronversie het record. `zonder_tekst`: het record zonder artikeltekst; `content_chars` geeft dan de lengte van die tekst."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT run_id, source_database_id, source_database_path, observed_at, population_count, source_identity, summary FROM source_inventory_runs WHERE run_id = %s", (run_id,))
                run = cursor.fetchone()
                if run is None:
                    return None
                cursor.execute(
                    f"""SELECT v.version_id, r.record_key, v.version_number, {"v.meta, v.content_chars" if zonder_tekst else "v.payload, NULL"}
                       FROM source_inventory_members AS m
                       JOIN source_record_versions AS v ON v.version_id = m.version_id
                       JOIN source_records AS r ON r.record_id = v.record_id
                       WHERE m.run_id = %s ORDER BY r.record_key""",
                    (run_id,),
                )
                records = []
                for version_id, record_key, version_number, payload, content_chars in cursor.fetchall():
                    item = {"version_id": str(version_id), "record_key": record_key, "version_number": version_number, "record": _json_value(payload)}
                    records.append({**item, "content_chars": content_chars} if zonder_tekst else item)
                by_version = {item["version_id"]: item for item in records}
                if by_version:
                    cursor.execute(
                        """SELECT version_id, duplicate_of_version_id, duplicate_kind, reason
                           FROM source_duplicate_links
                           WHERE version_id = ANY(%s::uuid[]) OR duplicate_of_version_id = ANY(%s::uuid[])""",
                        ([item for item in by_version], [item for item in by_version]),
                    )
                    for version_id, other_id, kind, reason in cursor.fetchall():
                        if str(version_id) in by_version:
                            by_version[str(version_id)].setdefault("technical_duplicates", []).append({"kind": kind, "other_version_id": str(other_id), "reason": reason})
                        if str(other_id) in by_version:
                            by_version[str(other_id)].setdefault("technical_duplicates", []).append({"kind": kind, "other_version_id": str(version_id), "reason": reason})
                return {"run_id": str(run[0]), "source": _json_value(run[5]), "observed_at": _serializable(run[3]), "population_count": run[4], "summary": _json_value(run[6]), "records": records}
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De broninventaris kon niet worden gelezen.") from error

    def get_source_version(self, version_id: str) -> dict[str, Any] | None:
        """Read an exact historical source version by its immutable ID."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT r.record_key, v.version_id, v.version_number, v.payload, v.created_at
                       FROM source_record_versions AS v
                       JOIN source_records AS r ON r.record_id = v.record_id
                       WHERE v.version_id = %s""",
                    (version_id,),
                )
                row = cursor.fetchone()
                if row is None:
                    return None
                return {"record_key": row[0], "version_id": str(row[1]), "version_number": row[2], "record": _json_value(row[3]), "created_at": _serializable(row[4])}
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De historische bronversie kon niet worden gelezen.") from error

    def get_source_stock(self, inventory_run_id: str | None = None) -> dict[str, Any] | None:
        """Lees de expliciete voorraad sinds een bevroren broninventaris."""
        if inventory_run_id:
            try:
                UUID(inventory_run_id)
            except (ValueError, TypeError, AttributeError) as error:
                raise StorageValidationError("Gebruik een geldige inventaris-ID.") from error
        try:
            inventory = (self.get_source_inventory(inventory_run_id, zonder_tekst=True) if inventory_run_id
                         else self.get_latest_source_inventory(zonder_tekst=True))
            if inventory is None:
                return None
            version_ids = [item["version_id"] for item in inventory.get("records", [])]
            if not version_ids:
                return {
                    "status": "ready", "inventory_run_id": inventory["run_id"], "observed_at": inventory["observed_at"],
                    "source": inventory["source"], "population_count": inventory["population_count"], "items": [],
                    "pending_source_version_ids": [], "counts": {}, "coverage": {"population_count": 0}, "model_calls": 0,
                }
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT v.version_id, v.record_id, v.version_number, r.current_version_id,
                              EXISTS(SELECT 1 FROM signal_card_runs s WHERE s.source_version_id = v.version_id AND s.status = 'succeeded') AS current_processed,
                              EXISTS(SELECT 1 FROM signal_card_runs s JOIN source_record_versions older ON older.version_id = s.source_version_id
                                     WHERE older.record_id = v.record_id AND older.version_number < v.version_number AND s.status = 'succeeded') AS previous_processed,
                              v.created_at
                       FROM source_record_versions v
                       JOIN source_records r ON r.record_id = v.record_id
                       WHERE v.version_id = ANY(%s::uuid[])""",
                    (version_ids,),
                )
                status_by_version = {
                    str(row[0]): {"record_id": str(row[1]), "version_number": row[2], "current_version_id": str(row[3]) if row[3] else None,
                                  "current_processed": bool(row[4]), "previous_processed": bool(row[5]),
                                  "received_at": _serializable(row[6])}
                    for row in cursor.fetchall()
                }
            items = []
            for inventory_item in inventory.get("records", []):
                version_id = inventory_item["version_id"]
                record = inventory_item.get("record") or {}
                state = status_by_version.get(version_id, {})
                full_text = text_quality.has_full_text(record, inventory_item["content_chars"])
                current = state.get("current_version_id") == version_id
                if not current:
                    status = "version_conflict"
                    reason = "De bron is na deze inventaris opnieuw gewijzigd; maak een nieuwe inventaris voordat u start."
                elif state.get("current_processed"):
                    status = "processed"
                    reason = "Dezelfde inhoudelijke bronversie is al succesvol verwerkt en kan worden hergebruikt."
                elif record.get("scope_status") != "in_scope":
                    status = "deferred_scope"
                    reason = "De bron valt buiten de afbakening of de scope is nog onbekend."
                elif not full_text:
                    status = "insufficient_text"
                    reason = ("Er is te weinig tekst voor een signaalkaart, ook na een poging om de volledige tekst op te "
                              "halen. De bron blijft zichtbaar.")
                elif state.get("previous_processed"):
                    status = "new_version"
                    reason = "Deze bron heeft een nieuwe tekst-, metadata- of scopeversie sinds de laatste geslaagde verwerking."
                else:
                    status = "new_source"
                    reason = "Deze bronversie is nog niet succesvol verwerkt."
                items.append({
                    "record_key": inventory_item["record_key"], "source_version_id": version_id,
                    "version_number": inventory_item["version_number"], "status": status, "reason": reason,
                    "current": current, "previous_processed": state.get("previous_processed", False),
                    "scope_status": record.get("scope_status", "unknown"), "text_status": record.get("text_status", "missing"),
                    "full_text": full_text,
                    "title": record.get("title"), "published_at": record.get("published_at"),
                    "received_at": state.get("received_at"),
                    "technical_duplicates": inventory_item.get("technical_duplicates", []),
                })
            counts: dict[str, int] = {}
            for item in items:
                counts[item["status"]] = counts.get(item["status"], 0) + 1
            pending = [item["source_version_id"] for item in items if item["status"] != "processed"]
            return {
                "status": "ready", "inventory_run_id": inventory["run_id"], "observed_at": inventory["observed_at"],
                "source": inventory["source"], "population_count": inventory["population_count"], "items": items,
                "pending_source_version_ids": pending, "counts": counts,
                "coverage": {"population_count": inventory["population_count"], "inventory_record_count": len(items), "selection_is_explicit": True},
                "model_calls": 0,
            }
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De bronvoorraad kon niet worden gelezen.") from error
