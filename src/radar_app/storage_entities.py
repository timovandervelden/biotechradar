"""Objectidentiteiten, entiteitvermeldingen en canonieke events.

Alle wijzigingen zijn append-only; correcties en samenvoegingen maken een nieuwe versie
en markeren afhankelijke ontwikkelingen voor herbeoordeling.

Deel van `ResearchStore`; gebruikt de verbinding en het schrijfslot daarvan.
"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from .storage_core import StorageError, StorageValidationError, _json_value, _serializable
from .event_linking import UNKNOWN, compare_event_mentions, event_selection_key, reviewed_event
from .storage_definitions import _normalise_entity_name, _json_list


class EntityEventStoreMixin:
    @staticmethod
    def _validate_entity_input(object_type: str, preferred_name: str, meaning: str, provenance: dict[str, Any]) -> None:
        if object_type not in {"organization", "technology"}:
            raise StorageValidationError("Een identiteit moet een organisatie of technologie zijn.")
        if not isinstance(preferred_name, str) or not preferred_name.strip():
            raise StorageValidationError("Een identiteit heeft een voorkeursnaam nodig.")
        if not isinstance(meaning, str) or not meaning.strip():
            raise StorageValidationError("Een identiteit heeft een betekenis of UNKNOWN nodig.")
        if not isinstance(provenance, dict):
            raise StorageValidationError("Herkomst van een identiteit moet een JSON-object zijn.")

    @staticmethod
    def _validate_evidence(evidence_refs: Any, label: str = "Onderbouwing") -> list[str]:
        if not isinstance(evidence_refs, list) or not evidence_refs or any(not str(ref).strip() for ref in evidence_refs):
            raise StorageValidationError(f"{label} moet minimaal één passageverwijzing bevatten.")
        return [str(ref) for ref in evidence_refs]

    @staticmethod
    def _validate_mention_evidence_cursor(cursor, mention_id: str, evidence_refs: list[str]) -> None:
        cursor.execute("SELECT evidence_refs, role_evidence_refs FROM entity_mentions WHERE mention_id = %s", (mention_id,))
        row = cursor.fetchone()
        if row is None:
            raise StorageValidationError("Onbekende objectvermelding.")
        available = set(_json_list(row[0])) | set(_json_list(row[1]))
        if not set(evidence_refs).issubset(available):
            raise StorageValidationError("De koppeling verwijst naar een passage die niet bij deze objectvermelding hoort.")

    def create_entity_identity(
        self, object_type: str, preferred_name: str, meaning: str = "UNKNOWN", provenance: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        provenance = provenance or {}
        self._validate_entity_input(object_type, preferred_name, meaning, provenance)
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    identity_id = str(uuid4())
                    version_id = str(uuid4())
                    cursor.execute(
                        "INSERT INTO entity_identities(identity_id, object_type) VALUES (%s, %s)",
                        (identity_id, object_type),
                    )
                    cursor.execute(
                        """
                        INSERT INTO entity_identity_versions(
                            identity_version_id, identity_id, version_number, preferred_name, meaning, provenance
                        ) VALUES (%s, %s, 1, %s, %s, %s::jsonb)
                        RETURNING created_at
                        """,
                        (version_id, identity_id, preferred_name.strip(), meaning.strip(), json.dumps(provenance, ensure_ascii=False)),
                    )
                    created_at = cursor.fetchone()[0]
                    return {
                        "identity_id": identity_id,
                        "object_type": object_type,
                        "version_id": version_id,
                        "version_number": 1,
                        "preferred_name": preferred_name.strip(),
                        "meaning": meaning.strip(),
                        "provenance": provenance,
                        "created_at": _serializable(created_at),
                    }
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("De objectidentiteit kon niet worden aangemaakt.") from error

    def version_entity_identity(
        self, identity_id: str, preferred_name: str, meaning: str, provenance: dict[str, Any]
    ) -> dict[str, Any]:
        if not isinstance(preferred_name, str) or not preferred_name.strip() or not isinstance(meaning, str) or not meaning.strip() or not isinstance(provenance, dict):
            raise StorageValidationError("Een identiteitsversie mist naam, betekenis of herkomst.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute("SELECT object_type FROM entity_identities WHERE identity_id = %s FOR UPDATE", (identity_id,))
                    identity = cursor.fetchone()
                    if identity is None:
                        raise StorageValidationError("Onbekende objectidentiteit.")
                    cursor.execute(
                        "SELECT identity_version_id, version_number FROM entity_identity_versions WHERE identity_id = %s ORDER BY version_number DESC LIMIT 1 FOR UPDATE",
                        (identity_id,),
                    )
                    previous = cursor.fetchone()
                    version_number = (previous[1] + 1) if previous else 1
                    version_id = str(uuid4())
                    cursor.execute(
                        """
                        INSERT INTO entity_identity_versions(
                            identity_version_id, identity_id, version_number, preferred_name, meaning, provenance, previous_version_id
                        ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)
                        RETURNING created_at
                        """,
                        (version_id, identity_id, version_number, preferred_name.strip(), meaning.strip(), json.dumps(provenance, ensure_ascii=False), previous[0] if previous else None),
                    )
                    created_at = cursor.fetchone()[0]
                    return {
                        "identity_id": str(identity_id),
                        "object_type": identity[0],
                        "version_id": version_id,
                        "version_number": version_number,
                        "preferred_name": preferred_name.strip(),
                        "meaning": meaning.strip(),
                        "provenance": provenance,
                        "created_at": _serializable(created_at),
                    }
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("De identiteitsversie kon niet worden opgeslagen.") from error

    def _get_current_link_cursor(self, cursor, mention_id: str):
        cursor.execute(
            """
            SELECT link_id, identity_id, identity_version_id, link_version, status, candidate_label, rationale, evidence_refs, decision_source
            FROM entity_identity_link_versions
            WHERE mention_id = %s
            ORDER BY link_version DESC
            LIMIT 1
            """,
            (mention_id,),
        )
        return cursor.fetchone()

    def _append_identity_link_cursor(
        self,
        cursor,
        mention_id: str,
        identity_id: str | None,
        status: str,
        rationale: str,
        evidence_refs: list[str],
        decision_source: str,
        candidate_label: str | None = None,
    ) -> dict[str, Any]:
        if status not in {"unresolved", "candidate", "confirmed", "detached", "rejected"}:
            raise StorageValidationError("Ongeldige status voor een identiteitskoppeling.")
        if decision_source not in {"extractie", "regel", "menselijke_correctie"}:
            raise StorageValidationError("Ongeldige herkomst van een identiteitskoppeling.")
        if not isinstance(rationale, str) or not rationale.strip():
            raise StorageValidationError("Een identiteitskoppeling heeft een reden nodig.")
        current = self._get_current_link_cursor(cursor, mention_id)
        next_version = (int(current[3]) + 1) if current else 1
        link_id = str(uuid4())
        identity_version_id = None
        if identity_id is not None:
            cursor.execute(
                "SELECT identity_version_id FROM entity_identity_versions WHERE identity_id = %s ORDER BY version_number DESC LIMIT 1",
                (identity_id,),
            )
            identity_version = cursor.fetchone()
            if identity_version is None:
                raise StorageValidationError("De objectidentiteit heeft nog geen inhoudsversie.")
            identity_version_id = identity_version[0]
        cursor.execute(
            """
            INSERT INTO entity_identity_link_versions(
                link_id, mention_id, identity_id, identity_version_id, link_version, status, candidate_label,
                rationale, evidence_refs, decision_source
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
            """,
            (link_id, mention_id, identity_id, identity_version_id, next_version, status, candidate_label, rationale.strip(), json.dumps(evidence_refs, ensure_ascii=False), decision_source),
        )
        return {
            "link_id": link_id,
            "mention_id": mention_id,
            "identity_id": str(identity_id) if identity_id else None,
            "identity_version_id": str(identity_version_id) if identity_version_id else None,
            "link_version": next_version,
            "status": status,
            "candidate_label": candidate_label,
            "rationale": rationale.strip(),
            "evidence_refs": evidence_refs,
            "decision_source": decision_source,
        }

    def _insert_alias_cursor(
        self,
        cursor,
        identity_id: str,
        alias: str,
        rationale: str,
        evidence_refs: list[str],
        provenance: dict[str, Any],
        source_mention_id: str | None,
    ) -> dict[str, Any]:
        if not isinstance(alias, str) or not alias.strip() or not isinstance(rationale, str) or not rationale.strip():
            raise StorageValidationError("Een alias heeft een naam en onderbouwde reden nodig.")
        normalized = _normalise_entity_name(alias)
        if not normalized:
            raise StorageValidationError("Een alias levert geen bruikbare zoekvorm op.")
        if not isinstance(provenance, dict):
            raise StorageValidationError("Aliasherkomst moet een JSON-object zijn.")
        if source_mention_id is not None:
            self._validate_mention_evidence_cursor(cursor, source_mention_id, evidence_refs)
        alias_id = str(uuid4())
        cursor.execute(
            """
            INSERT INTO entity_identity_aliases(
                alias_id, identity_id, alias, normalized_alias, rationale, evidence_refs, provenance, source_mention_id
            ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
            ON CONFLICT (identity_id, normalized_alias) DO NOTHING
            RETURNING alias_id, identity_id, alias, normalized_alias, rationale, evidence_refs, provenance, source_mention_id, created_at
            """,
            (alias_id, identity_id, alias.strip(), normalized, rationale.strip(), json.dumps(evidence_refs, ensure_ascii=False), json.dumps(provenance, ensure_ascii=False), source_mention_id),
        )
        row = cursor.fetchone()
        if row is None:
            cursor.execute(
                "SELECT alias_id, identity_id, alias, normalized_alias, rationale, evidence_refs, provenance, source_mention_id, created_at FROM entity_identity_aliases WHERE identity_id = %s AND normalized_alias = %s",
                (identity_id, normalized),
            )
            row = cursor.fetchone()
        return {
            "alias_id": str(row[0]),
            "identity_id": str(row[1]),
            "alias": row[2],
            "normalized_alias": row[3],
            "rationale": row[4],
            "evidence_refs": _json_list(row[5]),
            "provenance": _json_value(row[6]),
            "source_mention_id": row[7],
            "created_at": _serializable(row[8]),
        }

    def add_entity_alias(
        self,
        identity_id: str,
        alias: str,
        rationale: str,
        evidence_refs: Any,
        provenance: dict[str, Any] | None = None,
        source_mention_id: str | None = None,
    ) -> dict[str, Any]:
        refs = self._validate_evidence(evidence_refs, "Een alias")
        provenance = provenance or {}
        if not source_mention_id:
            raise StorageValidationError("Een alias moet aan een brongebonden objectvermelding worden gekoppeld.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute("SELECT identity_id FROM entity_identities WHERE identity_id = %s", (identity_id,))
                    if cursor.fetchone() is None:
                        raise StorageValidationError("Onbekende objectidentiteit.")
                    if source_mention_id is not None:
                        self._check_mention_identity_cursor(cursor, source_mention_id, identity_id)
                    return self._insert_alias_cursor(cursor, identity_id, alias, rationale, refs, provenance, source_mention_id)
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("De alias kon niet worden opgeslagen.") from error

    def _record_correction_cursor(self, cursor, action: str, old_ids: list[str], new_ids: list[str], mention_ids: list[str], reason: str) -> str:
        if action not in {"confirm", "detach", "merge", "split", "reject"}:
            raise StorageValidationError("Ongeldige identiteitscorrectie.")
        if not isinstance(reason, str) or not reason.strip():
            raise StorageValidationError("Een identiteitscorrectie heeft een reden nodig.")
        correction_id = str(uuid4())
        cursor.execute(
            """
            INSERT INTO identity_corrections(
                correction_id, action, old_identity_ids, new_identity_ids, affected_mention_ids, reason
            ) VALUES (%s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s)
            """,
            (correction_id, action, json.dumps(old_ids, ensure_ascii=False), json.dumps(new_ids, ensure_ascii=False), json.dumps(mention_ids, ensure_ascii=False), reason.strip()),
        )
        for mention_id in mention_ids:
            cursor.execute(
                "SELECT signal_card_id, event_mention_id FROM entity_mentions WHERE mention_id = %s",
                (mention_id,),
            )
            mention = cursor.fetchone()
            if mention is None:
                continue
            targets = [("signal_card", str(mention[0]))]
            if mention[1]:
                targets.append(("event_mention", str(mention[1])))
            for target_type, target_id in targets:
                cursor.execute(
                    """
                    INSERT INTO identity_reassessment_marks(
                        mark_id, correction_id, mention_id, target_type, target_id, reason
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (str(uuid4()), correction_id, mention_id, target_type, target_id, reason.strip()),
                )
        return correction_id

    def _check_mention_identity_cursor(self, cursor, mention_id: str, identity_id: str | None = None):
        cursor.execute(
            "SELECT object_type, original_text, signal_card_id, event_mention_id FROM entity_mentions WHERE mention_id = %s",
            (mention_id,),
        )
        mention = cursor.fetchone()
        if mention is None:
            raise StorageValidationError("Onbekende objectvermelding.")
        identity = None
        if identity_id is not None:
            cursor.execute("SELECT object_type FROM entity_identities WHERE identity_id = %s", (identity_id,))
            identity = cursor.fetchone()
            if identity is None:
                raise StorageValidationError("Onbekende objectidentiteit.")
            if identity[0] != mention[0]:
                raise StorageValidationError("Een organisatievermelding kan niet aan een technologie worden gekoppeld, en omgekeerd.")
        return mention

    def propose_entity_link(
        self, mention_id: str, identity_id: str | None, rationale: str, candidate_label: str | None = None, evidence_refs: Any = None
    ) -> dict[str, Any]:
        if not identity_id and (not isinstance(candidate_label, str) or not candidate_label.strip()):
            raise StorageValidationError("Een kandidaat heeft een mogelijke identiteit of herkenbaar kandidaatlabel nodig.")
        refs = [str(ref) for ref in (evidence_refs or [])]
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    self._check_mention_identity_cursor(cursor, mention_id, identity_id)
                    link = self._append_identity_link_cursor(cursor, mention_id, identity_id, "candidate", rationale, refs, "regel", candidate_label)
                    return {"status": "candidate", "link": link}
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("De onzekere identiteitskandidaat kon niet worden opgeslagen.") from error

    def confirm_entity_link(
        self,
        mention_id: str,
        identity_id: str,
        reason: str,
        evidence_refs: Any,
        alias: str | None = None,
        alias_provenance: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        refs = self._validate_evidence(evidence_refs, "Een bevestigde koppeling")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    mention = self._check_mention_identity_cursor(cursor, mention_id, identity_id)
                    self._validate_mention_evidence_cursor(cursor, mention_id, refs)
                    previous = self._get_current_link_cursor(cursor, mention_id)
                    link = self._append_identity_link_cursor(cursor, mention_id, identity_id, "confirmed", reason, refs, "menselijke_correctie")
                    cursor.execute(
                        "INSERT INTO entity_identity_reviews(review_id, mention_id, link_id, decision, reason) VALUES (%s, %s, %s, 'confirmed', %s)",
                        (str(uuid4()), mention_id, link["link_id"], reason.strip()),
                    )
                    if alias:
                        self._insert_alias_cursor(cursor, identity_id, alias, reason, refs, alias_provenance or {}, mention_id)
                    old_ids = [str(previous[1])] if previous and previous[1] else []
                    correction_id = self._record_correction_cursor(cursor, "confirm", old_ids, [identity_id], [mention_id], reason)
                    return {"status": "confirmed", "link": link, "correction_id": correction_id, "mention": {"signal_card_id": str(mention[2]), "event_mention_id": mention[3]}}
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("De identiteitskoppeling kon niet worden bevestigd.") from error

    def detach_entity_link(self, mention_id: str, reason: str) -> dict[str, Any]:
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    self._check_mention_identity_cursor(cursor, mention_id)
                    previous = self._get_current_link_cursor(cursor, mention_id)
                    if previous is None or previous[1] is None:
                        raise StorageValidationError("Deze vermelding heeft geen gekozen identiteit om los te maken.")
                    link = self._append_identity_link_cursor(cursor, mention_id, str(previous[1]), "detached", reason, [], "menselijke_correctie")
                    cursor.execute(
                        "INSERT INTO entity_identity_reviews(review_id, mention_id, link_id, decision, reason) VALUES (%s, %s, %s, 'detached', %s)",
                        (str(uuid4()), mention_id, link["link_id"], reason.strip()),
                    )
                    correction_id = self._record_correction_cursor(cursor, "detach", [str(previous[1])], [], [mention_id], reason)
                    return {"status": "detached", "link": link, "correction_id": correction_id}
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("De identiteitskoppeling kon niet worden losgemaakt.") from error

    def merge_entity_identities(self, source_identity_id: str, target_identity_id: str, reason: str) -> dict[str, Any]:
        if source_identity_id == target_identity_id:
            raise StorageValidationError("Een identiteit kan niet met zichzelf worden samengevoegd.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute("SELECT object_type FROM entity_identities WHERE identity_id = %s", (source_identity_id,))
                    source = cursor.fetchone()
                    cursor.execute("SELECT object_type FROM entity_identities WHERE identity_id = %s", (target_identity_id,))
                    target = cursor.fetchone()
                    if source is None or target is None:
                        raise StorageValidationError("Onbekende objectidentiteit.")
                    if source[0] != target[0]:
                        raise StorageValidationError("Alleen identiteiten van dezelfde soort kunnen worden samengevoegd.")
                    cursor.execute(
                        """
                        WITH latest AS (
                            SELECT DISTINCT ON (mention_id) mention_id, identity_id, status, evidence_refs
                            FROM entity_identity_link_versions
                            ORDER BY mention_id, link_version DESC
                        )
                        SELECT mention_id, evidence_refs FROM latest
                        WHERE identity_id = %s AND status IN ('confirmed', 'candidate')
                        ORDER BY mention_id
                        """,
                        (source_identity_id,),
                    )
                    mentions = cursor.fetchall()
                    affected = []
                    for mention_id, evidence in mentions:
                        refs = _json_list(evidence)
                        self._append_identity_link_cursor(cursor, str(mention_id), target_identity_id, "confirmed", f"Samengevoegd: {reason}", refs, "menselijke_correctie")
                        affected.append(str(mention_id))
                    cursor.execute(
                        "SELECT alias, normalized_alias, evidence_refs, provenance, source_mention_id FROM entity_identity_aliases WHERE identity_id = %s",
                        (source_identity_id,),
                    )
                    for alias, normalized_alias, evidence_refs, provenance, source_mention_id in cursor.fetchall():
                        cursor.execute(
                            """
                            INSERT INTO entity_identity_aliases(
                                alias_id, identity_id, alias, normalized_alias, rationale, evidence_refs, provenance, source_mention_id
                            ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
                            ON CONFLICT (identity_id, normalized_alias) DO NOTHING
                            """,
                            (str(uuid4()), target_identity_id, alias, normalized_alias, f"Samengevoegd: {reason}", json.dumps(evidence_refs, ensure_ascii=False), json.dumps(provenance, ensure_ascii=False), source_mention_id),
                        )
                    correction_id = self._record_correction_cursor(cursor, "merge", [source_identity_id], [target_identity_id], affected, reason)
                    return {"status": "merged", "source_identity_id": source_identity_id, "target_identity_id": target_identity_id, "affected_mention_ids": affected, "correction_id": correction_id}
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("De identiteiten konden niet worden samengevoegd.") from error

    def split_entity_identity(self, identity_id: str, assignments: list[dict[str, str]], reason: str) -> dict[str, Any]:
        if not isinstance(assignments, list) or not assignments:
            raise StorageValidationError("Een splitsing heeft minimaal één vermelding en nieuwe identiteit nodig.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute("SELECT object_type FROM entity_identities WHERE identity_id = %s", (identity_id,))
                    source = cursor.fetchone()
                    if source is None:
                        raise StorageValidationError("Onbekende objectidentiteit.")
                    affected, new_ids = [], []
                    for assignment in assignments:
                        if not isinstance(assignment, dict) or not assignment.get("mention_id") or not assignment.get("new_identity_id"):
                            raise StorageValidationError("Iedere splitsingstoewijzing heeft mention_id en new_identity_id nodig.")
                        mention_id, new_identity_id = str(assignment["mention_id"]), str(assignment["new_identity_id"])
                        self._check_mention_identity_cursor(cursor, mention_id, new_identity_id)
                        current = self._get_current_link_cursor(cursor, mention_id)
                        if current is None or str(current[1]) != identity_id or current[4] not in {"confirmed", "candidate"}:
                            raise StorageValidationError("Een splitsingstoewijzing moet aan de bronidentiteit gekoppeld zijn.")
                        self._append_identity_link_cursor(cursor, mention_id, new_identity_id, "confirmed", f"Gesplitst: {reason}", _json_list(current[7]), "menselijke_correctie")
                        affected.append(mention_id)
                        new_ids.append(new_identity_id)
                    correction_id = self._record_correction_cursor(cursor, "split", [identity_id], sorted(set(new_ids)), affected, reason)
                    return {"status": "split", "identity_id": identity_id, "new_identity_ids": sorted(set(new_ids)), "affected_mention_ids": affected, "correction_id": correction_id}
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("De identiteit kon niet worden gesplitst.") from error

    def _mention_rows_cursor(self, cursor, identity_id: str | None, object_type: str | None, event_mention_id: str | None, historical: bool, include_candidates: bool) -> list[dict[str, Any]]:
        params: list[Any] = []
        if historical:
            join = "LEFT JOIN entity_identity_link_versions l ON l.mention_id = m.mention_id"
        else:
            join = "LEFT JOIN latest l ON l.mention_id = m.mention_id"
        query = f"""
            {'WITH latest AS (SELECT DISTINCT ON (mention_id) * FROM entity_identity_link_versions ORDER BY mention_id, link_version DESC)' if not historical else ''}
            SELECT m.mention_id, m.signal_card_id, m.source_version_id, m.object_type, m.original_text,
                   m.event_mention_id, m.role, m.role_evidence_refs, m.evidence_refs,
                   l.link_id, l.identity_id, l.identity_version_id, l.link_version, l.status, l.candidate_label,
                   l.rationale, l.evidence_refs, l.decision_source, e.payload, c.payload
            FROM entity_mentions m
            {join}
            LEFT JOIN event_mentions e ON e.event_mention_id = m.event_mention_id
            LEFT JOIN signal_card_versions c ON c.signal_card_id = m.signal_card_id
            WHERE 1=1
        """
        if identity_id:
            query += " AND l.identity_id = %s"
            params.append(identity_id)
        if object_type:
            query += " AND m.object_type = %s"
            params.append(object_type)
        if event_mention_id:
            query += " AND m.event_mention_id = %s"
            params.append(event_mention_id)
        if not historical:
            if include_candidates:
                query += " AND (l.status IN ('confirmed', 'candidate', 'unresolved') OR l.status IS NULL)"
            else:
                query += " AND (l.status IN ('confirmed', 'unresolved') OR l.status IS NULL)"
        query += " ORDER BY m.mention_id, l.link_version NULLS LAST"
        cursor.execute(query, tuple(params))
        rows = []
        for row in cursor.fetchall():
            status = row[13]
            rows.append({
                "mention_id": row[0],
                "signal_card_id": str(row[1]),
                "source_version_id": str(row[2]),
                "object_type": row[3],
                "original_text": row[4],
                "event_mention_id": row[5],
                "role": row[6],
                "role_evidence_refs": _json_list(row[7]),
                "evidence_refs": _json_list(row[8]),
                "event": _json_value(row[18]) if row[18] is not None else None,
                "source": (_json_value(row[19]) or {}).get("source", {}) if row[19] is not None else {},
                "subjects": (_json_value(row[19]) or {}).get("subjects", []) if row[19] is not None else [],
                "card_coverage": (_json_value(row[19]) or {}).get("coverage", {}) if row[19] is not None else {},
                "source_passages": [
                    passage for passage in (_json_value(row[19]) or {}).get("passages", [])
                    if passage.get("id") in set(_json_list(row[8]) + _json_list(row[7]))
                ] if row[19] is not None else [],
                "identity_link": {
                    "link_id": str(row[9]) if row[9] else None,
                    "identity_id": str(row[10]) if row[10] else None,
                    "identity_version_id": str(row[11]) if row[11] else None,
                    "link_version": row[12],
                    "status": status or "unresolved",
                    "candidate_label": row[14],
                    "rationale": row[15],
                    "evidence_refs": _json_list(row[16]),
                    "decision_source": row[17],
                },
            })
        return rows

    def _add_alias_candidates_cursor(self, cursor, mention: dict[str, Any]) -> list[dict[str, Any]]:
        cursor.execute(
            """
            SELECT a.identity_id, a.alias, a.rationale, a.evidence_refs, i.object_type
            FROM entity_identity_aliases a
            JOIN entity_identities i ON i.identity_id = a.identity_id
            WHERE i.object_type = %s AND a.normalized_alias = %s
            ORDER BY a.alias, a.identity_id
            """,
            (mention["object_type"], _normalise_entity_name(mention["original_text"])),
        )
        return [{"identity_id": str(row[0]), "alias": row[1], "rationale": row[2], "evidence_refs": _json_list(row[3]), "status": "candidate"} for row in cursor.fetchall()]

    def list_entity_mentions(
        self,
        identity_id: str | None = None,
        object_type: str | None = None,
        event_mention_id: str | None = None,
        historical: bool = False,
        include_candidates: bool = True,
    ) -> list[dict[str, Any]]:
        if object_type is not None and object_type not in {"organization", "technology"}:
            raise StorageValidationError("Ongeldige soort objectvermelding.")
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                rows = self._mention_rows_cursor(cursor, identity_id, object_type, event_mention_id, historical, include_candidates)
                if not historical:
                    for item in rows:
                        item["candidates"] = self._add_alias_candidates_cursor(cursor, item)
                return rows
        except StorageValidationError:
            raise
        except Exception as error:
            raise StorageError("De objectvermeldingen konden niet worden gelezen.") from error

    def _entity_identity_options_cursor(self, cursor, object_type: str | None = None) -> list[dict[str, Any]]:
        params: tuple[Any, ...] = ()
        query = """
            SELECT i.identity_id, i.object_type, i.created_at,
                   v.identity_version_id, v.version_number, v.preferred_name,
                   v.meaning, v.provenance, v.created_at,
                   COALESCE(m.mention_count, 0), COALESCE(m.confirmed_mention_count, 0)
            FROM entity_identities i
            LEFT JOIN LATERAL (
                SELECT identity_version_id, version_number, preferred_name, meaning, provenance, created_at
                FROM entity_identity_versions
                WHERE identity_id = i.identity_id
                ORDER BY version_number DESC
                LIMIT 1
            ) v ON TRUE
            LEFT JOIN LATERAL (
                SELECT COUNT(*) AS mention_count,
                       COUNT(*) FILTER (WHERE l.status = 'confirmed') AS confirmed_mention_count
                FROM entity_mentions m
                LEFT JOIN LATERAL (
                    SELECT status
                    FROM entity_identity_link_versions
                    WHERE mention_id = m.mention_id
                    ORDER BY link_version DESC
                    LIMIT 1
                ) l ON TRUE
                WHERE l.status IN ('confirmed', 'candidate')
                  AND EXISTS (
                      SELECT 1 FROM entity_identity_link_versions current_link
                      WHERE current_link.mention_id = m.mention_id
                        AND current_link.identity_id = i.identity_id
                        AND current_link.link_version = (
                            SELECT MAX(latest_link.link_version)
                            FROM entity_identity_link_versions latest_link
                            WHERE latest_link.mention_id = m.mention_id
                        )
                  )
            ) m ON TRUE
        """
        if object_type:
            query += " WHERE i.object_type = %s"
            params = (object_type,)
        query += " ORDER BY i.object_type, LOWER(COALESCE(v.preferred_name, 'UNKNOWN')), i.identity_id"
        cursor.execute(query, params)
        return [{
            "identity_id": str(row[0]),
            "object_type": row[1],
            "created_at": _serializable(row[2]),
            "version": {
                "version_id": str(row[3]) if row[3] else None,
                "version_number": row[4],
                "preferred_name": row[5] or UNKNOWN,
                "meaning": row[6] or UNKNOWN,
                "provenance": _json_value(row[7]) if row[7] is not None else {},
                "created_at": _serializable(row[8]) if row[8] else None,
            },
            "mention_count": int(row[9]),
            "confirmed_mention_count": int(row[10]),
        } for row in cursor.fetchall()]

    def list_entity_identities(self, object_type: str | None = None) -> list[dict[str, Any]]:
        if object_type is not None and object_type not in {"organization", "technology"}:
            raise StorageValidationError("Ongeldige soort objectidentiteit.")
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                return self._entity_identity_options_cursor(cursor, object_type)
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De objectidentiteiten konden niet worden gelezen.") from error

    def get_entity_identity(self, identity_id: str, historical: bool = False) -> dict[str, Any] | None:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT identity_id, object_type, created_at FROM entity_identities WHERE identity_id = %s", (identity_id,))
                identity = cursor.fetchone()
                if identity is None:
                    return None
                cursor.execute(
                    """
                    SELECT identity_version_id, version_number, preferred_name, meaning, provenance, created_at
                    FROM entity_identity_versions WHERE identity_id = %s ORDER BY version_number DESC
                    """,
                    (identity_id,),
                )
                versions = [{"version_id": str(row[0]), "version_number": row[1], "preferred_name": row[2], "meaning": row[3], "provenance": _json_value(row[4]), "created_at": _serializable(row[5])} for row in cursor.fetchall()]
                mentions = self._mention_rows_cursor(cursor, identity_id, identity[1], None, historical, True)
                if not historical:
                    for item in mentions:
                        item["candidates"] = self._add_alias_candidates_cursor(cursor, item)
                cursor.execute(
                    "SELECT alias_id, alias, normalized_alias, rationale, evidence_refs, provenance, source_mention_id, created_at FROM entity_identity_aliases WHERE identity_id = %s ORDER BY alias",
                    (identity_id,),
                )
                aliases = [{"alias_id": str(row[0]), "alias": row[1], "normalized_alias": row[2], "rationale": row[3], "evidence_refs": _json_list(row[4]), "provenance": _json_value(row[5]), "source_mention_id": row[6], "created_at": _serializable(row[7])} for row in cursor.fetchall()]
                cursor.execute(
                    "SELECT new_identity_ids, reason, created_at FROM identity_corrections WHERE action = 'merge' AND old_identity_ids @> %s::jsonb ORDER BY created_at DESC LIMIT 1",
                    (json.dumps([identity_id]),),
                )
                merged = cursor.fetchone()
                cursor.execute(
                    """
                    SELECT r.review_id, r.mention_id, r.link_id, r.decision, r.reason, r.created_at
                    FROM entity_identity_reviews r
                    JOIN entity_identity_link_versions l ON l.link_id = r.link_id
                    WHERE l.identity_id = %s
                    ORDER BY r.created_at, r.review_id
                    """,
                    (identity_id,),
                )
                reviews = [{"review_id": str(row[0]), "mention_id": row[1], "link_id": str(row[2]), "decision": row[3], "reason": row[4], "created_at": _serializable(row[5])} for row in cursor.fetchall()]
                return {
                    "identity_id": str(identity[0]),
                    "object_type": identity[1],
                    "created_at": _serializable(identity[2]),
                    "version": versions[0] if versions else None,
                    "versions": versions if historical else versions[:1],
                    "aliases": aliases,
                    "reviews": reviews,
                    "mentions": mentions,
                    "merged_into": _json_list(merged[0])[0] if merged and _json_list(merged[0]) else None,
                    "merge_reason": merged[1] if merged else None,
                    "historical": historical,
                }
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De objectidentiteit kon niet worden gelezen.") from error

    def list_identity_reassessment_marks(self, mention_id: str | None = None) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                query = "SELECT mark_id, correction_id, mention_id, target_type, target_id, reason, status, created_at FROM identity_reassessment_marks"
                params: tuple[Any, ...] = ()
                if mention_id:
                    query += " WHERE mention_id = %s"
                    params = (mention_id,)
                query += " ORDER BY created_at, mark_id"
                cursor.execute(query, params)
                return [{"mark_id": str(row[0]), "correction_id": str(row[1]), "mention_id": row[2], "target_type": row[3], "target_id": row[4], "reason": row[5], "status": row[6], "created_at": _serializable(row[7])} for row in cursor.fetchall()]
        except Exception as error:
            raise StorageError("Herbeoordelingsmarkeringen konden niet worden gelezen.") from error

    @staticmethod
    def _event_passage_refs(event: dict[str, Any]) -> set[str]:
        refs: set[str] = set()

        def visit(value: Any) -> None:
            if isinstance(value, dict):
                for key, child in value.items():
                    if (key == "evidence_refs" or str(key).endswith("_evidence_refs")) and isinstance(child, list):
                        refs.update(str(item) for item in child if isinstance(item, str))
                    visit(child)
            elif isinstance(value, list):
                for child in value:
                    visit(child)

        visit(event)
        return refs

    def _event_mention_detail_cursor(self, cursor, event_mention_id: str) -> dict[str, Any] | None:
        cursor.execute(
            """
            SELECT e.event_mention_id, e.signal_card_id, e.source_version_id, e.payload, c.payload
            FROM event_mentions e
            JOIN signal_card_versions c ON c.signal_card_id = e.signal_card_id
            WHERE e.event_mention_id = %s
            """,
            (event_mention_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        original_event = _json_value(row[3])
        card_review = self._latest_review_subject_version_cursor(cursor, "signal_card", str(row[1]))
        card = card_review["content"] if card_review and isinstance(card_review["content"], dict) else _json_value(row[4])
        event_review = self._latest_review_subject_version_cursor(cursor, "event_mention", event_mention_id)
        event = reviewed_event(event_mention_id, original_event, card_review and card_review["content"], event_review and event_review["content"])
        refs = self._event_passage_refs(event)
        return {
            "event_mention_id": row[0],
            "signal_card_id": str(row[1]),
            "source_version_id": str(row[2]),
            "event": event,
            "original_event": original_event,
            "current_review": event_review or card_review,
            "source": card.get("source", {}) if isinstance(card, dict) else {},
            "passages": [passage for passage in (card.get("passages", []) if isinstance(card, dict) else []) if passage.get("id") in refs],
        }

    def _included_events_cursor(self, cursor) -> list[dict[str, Any]]:
        """Iedere gebeurtenis die nu bij een canonieke gebeurtenis hoort, zoals zij na review geldt. Eén opdracht, ongeacht het aantal."""
        cursor.execute(
            """
            WITH membership AS (
                SELECT DISTINCT ON (event_mention_id) event_mention_id, canonical_event_id, status
                FROM canonical_event_membership_versions
                ORDER BY event_mention_id, membership_version DESC
            ), review AS (
                SELECT DISTINCT ON (subject_type, subject_id) subject_type, subject_id, content
                FROM review_subject_versions
                WHERE subject_type IN ('signal_card', 'event_mention')
                ORDER BY subject_type, subject_id, version_number DESC
            )
            SELECT e.event_mention_id, e.source_version_id, m.canonical_event_id, e.payload, card_review.content, event_review.content
            FROM membership m
            JOIN event_mentions e ON e.event_mention_id = m.event_mention_id
            LEFT JOIN review card_review ON card_review.subject_type = 'signal_card' AND card_review.subject_id = e.signal_card_id
            LEFT JOIN review event_review ON event_review.subject_type = 'event_mention' AND event_review.subject_id = e.event_mention_id
            WHERE m.status = 'included'
            ORDER BY e.event_mention_id
            """
        )
        return [
            {"event_mention_id": row[0], "source_version_id": str(row[1]), "canonical_event_id": row[2],
             "event": reviewed_event(row[0], _json_value(row[3]), _json_value(row[4]), _json_value(row[5]))}
            for row in cursor.fetchall()
        ]

    def _event_mention_details_cursor(self, cursor, event_mention_ids: list[str]) -> list[dict[str, Any]]:
        return [
            detail
            for event_mention_id in event_mention_ids
            if (detail := self._event_mention_detail_cursor(cursor, event_mention_id)) is not None
        ]

    @staticmethod
    def _event_membership_dict(row) -> dict[str, Any]:
        return {
            "membership_version_id": str(row[0]),
            "canonical_event_id": str(row[1]),
            "event_mention_id": row[2],
            "membership_version": row[3],
            "status": row[4],
            "decision": row[5],
            "match_basis": _json_value(row[6]),
            "differences": _json_value(row[7]),
            "created_at": _serializable(row[8]),
        }

    def _current_event_membership_cursor(self, cursor, event_mention_id: str):
        cursor.execute(
            """
            SELECT membership_version_id, canonical_event_id, event_mention_id, membership_version,
                   status, decision, match_basis, differences, created_at
            FROM canonical_event_membership_versions
            WHERE event_mention_id = %s
            ORDER BY membership_version DESC
            LIMIT 1
            """,
            (event_mention_id,),
        )
        row = cursor.fetchone()
        return self._event_membership_dict(row) if row else None

    def _active_event_mention_ids_cursor(self, cursor) -> list[str]:
        cursor.execute(
            """
            WITH latest AS (
                SELECT DISTINCT ON (event_mention_id) *
                FROM canonical_event_membership_versions
                ORDER BY event_mention_id, membership_version DESC
            )
            SELECT event_mention_id FROM latest WHERE status = 'included' ORDER BY event_mention_id
            """
        )
        return [row[0] for row in cursor.fetchall()]

    def _current_event_memberships_cursor(self, cursor, canonical_event_id: str) -> list[dict[str, Any]]:
        cursor.execute(
            """
            WITH latest AS (
                SELECT DISTINCT ON (event_mention_id) *
                FROM canonical_event_membership_versions
                ORDER BY event_mention_id, membership_version DESC
            )
            SELECT membership_version_id, canonical_event_id, event_mention_id, membership_version,
                   status, decision, match_basis, differences, created_at
            FROM latest
            WHERE canonical_event_id = %s AND status = 'included'
            ORDER BY event_mention_id
            """,
            (canonical_event_id,),
        )
        return [self._event_membership_dict(row) for row in cursor.fetchall()]

    def _all_event_memberships_cursor(self, cursor, canonical_event_id: str) -> list[dict[str, Any]]:
        cursor.execute(
            """
            SELECT membership_version_id, canonical_event_id, event_mention_id, membership_version,
                   status, decision, match_basis, differences, created_at
            FROM canonical_event_membership_versions
            WHERE canonical_event_id = %s
            ORDER BY event_mention_id, membership_version
            """,
            (canonical_event_id,),
        )
        return [self._event_membership_dict(row) for row in cursor.fetchall()]

    def _append_event_membership_cursor(
        self,
        cursor,
        canonical_event_id: str,
        event_mention_id: str,
        status: str,
        decision: str,
        match_basis: dict[str, Any],
        differences: list[dict[str, Any]],
    ) -> dict[str, Any]:
        if status not in {"included", "reassigned", "excluded"}:
            raise StorageValidationError("Ongeldige status voor een eventlidmaatschap.")
        if decision not in {"auto_merged", "manual_merged", "review_proposed", "separate", "split"}:
            raise StorageValidationError("Ongeldige beslissing voor een eventlidmaatschap.")
        cursor.execute(
            "SELECT 1 FROM canonical_events WHERE canonical_event_id = %s",
            (canonical_event_id,),
        )
        if cursor.fetchone() is None:
            raise StorageValidationError("Onbekend canoniek event.")
        cursor.execute(
            "SELECT 1 FROM event_mentions WHERE event_mention_id = %s",
            (event_mention_id,),
        )
        if cursor.fetchone() is None:
            raise StorageValidationError("Onbekende eventvermelding.")
        current = self._current_event_membership_cursor(cursor, event_mention_id)
        if current and current["canonical_event_id"] == canonical_event_id and current["status"] == status:
            return current
        next_version = (current["membership_version"] + 1) if current else 1
        membership_id = str(uuid4())
        cursor.execute(
            """
            INSERT INTO canonical_event_membership_versions(
                membership_version_id, canonical_event_id, event_mention_id, membership_version,
                status, decision, match_basis, differences
            ) VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
            """,
            (membership_id, canonical_event_id, event_mention_id, next_version, status, decision,
             json.dumps(match_basis, ensure_ascii=False), json.dumps(differences, ensure_ascii=False)),
        )
        return {
            "membership_version_id": membership_id,
            "canonical_event_id": canonical_event_id,
            "event_mention_id": event_mention_id,
            "membership_version": next_version,
            "status": status,
            "decision": decision,
            "match_basis": match_basis,
            "differences": differences,
        }

    def _source_dependency_cursor(self, cursor, source_version_ids: list[str]) -> tuple[str, dict[str, Any]]:
        source_ids: list[str] = []
        publishers: list[str] = []
        explicit_statuses: list[str] = []
        for source_version_id in sorted(set(source_version_ids)):
            cursor.execute("SELECT payload FROM source_record_versions WHERE version_id = %s", (source_version_id,))
            row = cursor.fetchone()
            record = _json_value(row[0]) if row else {}
            if isinstance(record, dict) and isinstance(record.get("record"), dict):
                record = record["record"]
            source_id = record.get("source_id") if isinstance(record, dict) else None
            publisher = record.get("publisher") if isinstance(record, dict) else None
            if source_id:
                source_ids.append(str(source_id))
            if publisher:
                publishers.append(str(publisher))
            for key in ("source_dependency_status", "dependency_status"):
                if isinstance(record, dict) and record.get(key):
                    explicit_statuses.append(str(record[key]))
        if any(status in {"established_dependent", "vastgesteld_afhankelijk"} for status in explicit_statuses):
            status = "established_dependent"
        elif len(source_ids) > 1 and len(set(source_ids)) == 1:
            status = "possible_dependent"
        elif len(publishers) > 1 and len(set(publishers)) == 1:
            status = "possible_dependent"
        else:
            status = "unknown"
        return status, {
            "source_version_ids": sorted(set(source_version_ids)),
            "source_ids": sorted(set(source_ids)),
            "publishers": sorted(set(publishers)),
            "independent_confirmation_proven": False,
            "basis": "zelfde bronfamilie of uitgever geeft hoogstens een aanwijzing; verschillende uitgevers bewijzen geen onafhankelijkheid.",
        }

    @staticmethod
    def _event_value(event: dict[str, Any], key: str) -> Any:
        value = event.get(key)
        if isinstance(value, dict):
            return value.get("value")
        return value

    @staticmethod
    def _attribute_identity(value: Any) -> str:
        if isinstance(value, list):
            return json.dumps([EntityEventStoreMixin._attribute_identity(item) for item in value], ensure_ascii=False, sort_keys=True)
        if isinstance(value, dict) and "value" in value:
            return EntityEventStoreMixin._attribute_identity(value["value"])
        return str(value).casefold().strip()

    def _build_canonical_event_payload(self, cursor, details: list[dict[str, Any]]) -> dict[str, Any]:
        events = [item["event"] for item in details]

        def values_for(key: str) -> list[dict[str, Any]]:
            values = []
            seen = set()
            for detail, event in zip(details, events):
                value = self._event_value(event, key)
                normalised = str(value).casefold().strip() if value is not None else ""
                marker = (normalised, detail["event_mention_id"])
                if normalised and marker not in seen:
                    values.append({"value": value, "event_mention_id": detail["event_mention_id"]})
                    seen.add(marker)
            return values

        conflicts: list[dict[str, Any]] = []
        for key in ("event_type", "change", "statement_status", "direction", "event_time", "publication_time", "place", "application", "scale", "event_location", "validity_area", "technical_stage", "production_status", "market_status", "authorization_status"):
            values = values_for(key)
            unique = {str(item["value"]).casefold().strip() for item in values if item["value"] not in (None, UNKNOWN, "unknown")}
            if len(unique) > 1:
                conflicts.append({"field": key, "values": values})
        attribute_values: dict[str, list[dict[str, Any]]] = {}
        for detail, event in zip(details, events):
            for key, value in (event.get("attributes") or {}).items():
                attribute_values.setdefault(key, []).append({"value": value, "event_mention_id": detail["event_mention_id"]})
        for key, values in attribute_values.items():
            unique = {self._attribute_identity(item["value"]) for item in values}
            if len(unique) > 1:
                conflicts.append({"field": f"attributes.{key}", "values": values})

        actors = []
        technologies = []
        for detail, event in zip(details, events):
            for key, target in (("organizations", actors), ("technologies", technologies)):
                for item in event.get(key, []) or []:
                    target.append({"event_mention_id": detail["event_mention_id"], **item})
        source_dependency, dependency_basis = self._source_dependency_cursor(cursor, [item["source_version_id"] for item in details])
        return {
            "event_type": self._event_value(events[0], "event_type") if events else UNKNOWN,
            "event_type_values": values_for("event_type"),
            "changes": values_for("change"),
            "statement_statuses": values_for("statement_status"),
            "directions": values_for("direction"),
            "event_times": values_for("event_time"),
            "publication_times": values_for("publication_time"),
            "places": values_for("place"),
            "applications": values_for("application"),
            "scales": values_for("scale"),
            "event_locations": values_for("event_location"),
            "validity_areas": values_for("validity_area"),
            "technical_stages": values_for("technical_stage"),
            "production_statuses": values_for("production_status"),
            "market_statuses": values_for("market_status"),
            "authorization_statuses": values_for("authorization_status"),
            "organizations": actors,
            "technologies": technologies,
            "products": [{"event_mention_id": detail["event_mention_id"], "items": event.get("products", [])} for detail, event in zip(details, events)],
            "applications_detail": [{"event_mention_id": detail["event_mention_id"], "items": event.get("applications", [])} for detail, event in zip(details, events)],
            "mechanisms": [{"event_mention_id": detail["event_mention_id"], "items": event.get("mechanism", [])} for detail, event in zip(details, events)],
            "magnitudes": [{"event_mention_id": detail["event_mention_id"], "items": event.get("magnitudes", [])} for detail, event in zip(details, events)],
            "attributes": attribute_values,
            "conflicts": conflicts,
            "source_dependency": {"status": source_dependency, **dependency_basis},
            "coverage": {
                "event_mention_count": len(details),
                "source_version_ids": sorted({item["source_version_id"] for item in details}),
                "exact_passage_count": sum(len(item["passages"]) for item in details),
            },
            "knowledge_status": "canoniek_event_herzienbare_afleiding",
        }

    def _append_canonical_event_version_cursor(self, cursor, canonical_event_id: str, reason: str) -> dict[str, Any]:
        current_memberships = self._current_event_memberships_cursor(cursor, canonical_event_id)
        details = self._event_mention_details_cursor(cursor, [item["event_mention_id"] for item in current_memberships])
        payload = self._build_canonical_event_payload(cursor, details)
        cursor.execute(
            "SELECT canonical_event_version_id, version_number FROM canonical_event_versions WHERE canonical_event_id = %s ORDER BY version_number DESC LIMIT 1",
            (canonical_event_id,),
        )
        previous = cursor.fetchone()
        version_number = previous[1] + 1 if previous else 1
        version_id = str(uuid4())
        dependency = payload["source_dependency"]
        provenance = {
            "source_fact": "eventvermeldingen en exacte passages",
            "derived_relation": "deterministische eventkoppeling",
            "human_judgement": "niet automatisch bevestigd",
        }
        cursor.execute(
            """
            INSERT INTO canonical_event_versions(
                canonical_event_version_id, canonical_event_id, version_number, payload, provenance,
                source_dependency_status, source_dependency_basis, change_reason, previous_version_id
            ) VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, %s::jsonb, %s, %s)
            """,
            (version_id, canonical_event_id, version_number, json.dumps(payload, ensure_ascii=False),
             json.dumps(provenance, ensure_ascii=False), dependency["status"], json.dumps(dependency, ensure_ascii=False),
             reason, previous[0] if previous else None),
        )
        return {"canonical_event_version_id": version_id, "version_number": version_number, "payload": payload}

    def _create_canonical_event_cursor(self, cursor, event_mention_id: str, decision: str, match_basis: dict[str, Any], differences: list[dict[str, Any]]) -> str:
        canonical_event_id = str(uuid4())
        cursor.execute("INSERT INTO canonical_events(canonical_event_id) VALUES (%s)", (canonical_event_id,))
        self._append_event_membership_cursor(cursor, canonical_event_id, event_mention_id, "included", decision, match_basis, differences)
        self._append_canonical_event_version_cursor(cursor, canonical_event_id, "Eerste eventvermelding gekoppeld.")
        return canonical_event_id

    def _upsert_event_link_proposal_cursor(self, cursor, left_id: str, right_id: str, comparison: dict[str, Any], selection: dict[str, Any]) -> None:
        left_id, right_id = sorted((left_id, right_id))
        pair_key = f"{left_id}:{right_id}"
        cursor.execute(
            """
            INSERT INTO event_link_proposals(
                proposal_id, left_event_mention_id, right_event_mention_id, pair_key, decision,
                similarities, differences, selection, status
            ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, 'open')
            ON CONFLICT (pair_key) DO UPDATE SET
                decision = EXCLUDED.decision,
                similarities = EXCLUDED.similarities,
                differences = EXCLUDED.differences,
                selection = EXCLUDED.selection,
                status = CASE WHEN event_link_proposals.status = 'accepted' THEN 'accepted' ELSE 'open' END
            """,
            (str(uuid4()), left_id, right_id, pair_key, comparison["decision"],
             json.dumps(comparison["matched_dimensions"], ensure_ascii=False),
             json.dumps(comparison["differences"], ensure_ascii=False), json.dumps(selection, ensure_ascii=False)),
        )

    def _accept_event_link_proposal_cursor(self, cursor, left_id: str, right_id: str) -> None:
        left_id, right_id = sorted((left_id, right_id))
        cursor.execute(
            "UPDATE event_link_proposals SET status = 'accepted' WHERE pair_key = %s",
            (f"{left_id}:{right_id}",),
        )

    def _link_event_mentions_cursor(self, cursor, event_mention_ids: list[str], selection_basis: str) -> dict[str, Any]:
        selected_ids = list(dict.fromkeys(event_mention_ids))
        details = self._event_mention_details_cursor(cursor, selected_ids)
        details_by_id = {item["event_mention_id"]: item for item in details}
        active_details = self._included_events_cursor(cursor)
        all_event_mention_ids = self._all_event_mention_ids_cursor(cursor)
        selection_excluded_count = len(set(all_event_mention_ids) - set(details_by_id))
        selection = {
            "basis": selection_basis,
            "event_mention_ids": selected_ids,
            "candidate_rule": "zelfde event_type en actorselectie; exacte actor/rol/handeling met contextvelden",
            "technical_publication_deduplication_used": False,
            "not_investigated_reason": "Paren buiten dezelfde eventsoort en actorselectie zijn niet onderzocht; dit is geen volledige semantische dekking.",
        }
        counts = {"selected": len(details), "auto_merged": 0, "new_events": 0, "proposals": 0, "already_linked": 0}
        pair_count = 0
        not_investigated_pair_count = 0
        for detail in details:
            mention_id = detail["event_mention_id"]
            current = self._current_event_membership_cursor(cursor, mention_id)
            if current and current["status"] == "included":
                counts["already_linked"] += 1
                continue
            linked = False
            for candidate in active_details:
                if candidate["event_mention_id"] == mention_id:
                    continue
                if event_selection_key(candidate["event"]) != event_selection_key(detail["event"]):
                    not_investigated_pair_count += 1
                    continue
                pair_count += 1
                comparison = compare_event_mentions(detail["event"], candidate["event"])
                if candidate["source_version_id"] == detail["source_version_id"] and comparison["decision"] == "auto_merge":
                    comparison["decision"] = "review"
                    comparison["differences"].append({"field": "source_version_id", "kind": "same_publication_scope", "left": detail["source_version_id"], "right": candidate["source_version_id"]})
                if comparison["decision"] == "auto_merge":
                    self._append_event_membership_cursor(cursor, candidate["canonical_event_id"], mention_id, "included", "auto_merged", comparison, comparison["differences"])
                    self._append_canonical_event_version_cursor(cursor, candidate["canonical_event_id"], "Nieuwe brongebonden vermelding automatisch volgens vaste regels gekoppeld.")
                    self._accept_event_link_proposal_cursor(cursor, mention_id, candidate["event_mention_id"])
                    counts["auto_merged"] += 1
                    linked = True
                    break
                self._upsert_event_link_proposal_cursor(cursor, mention_id, candidate["event_mention_id"], comparison, selection)
                counts["proposals"] += 1
            if not linked:
                canonical_event_id = self._create_canonical_event_cursor(cursor, mention_id, "separate", {"reason": "geen voldoende onderbouwde bestaande koppeling"}, [])
                counts["new_events"] += 1
                active_details.append({**detail, "canonical_event_id": canonical_event_id})
        selection["selection_excluded_event_mention_count"] = selection_excluded_count
        selection["not_investigated_pair_count"] = not_investigated_pair_count
        not_investigated = not_investigated_pair_count
        coverage_status = "complete_for_selection" if not_investigated == 0 and selection_excluded_count == 0 else "partial"
        linking_run_id = str(uuid4())
        cursor.execute(
            """
            INSERT INTO event_linking_runs(
                linking_run_id, selection, rule_version, investigated_event_mention_ids,
                investigated_pair_count, not_investigated_count, coverage_status
            ) VALUES (%s, %s::jsonb, 'event-linking-rules-v1', %s::jsonb, %s, %s, %s)
            """,
            (linking_run_id, json.dumps(selection, ensure_ascii=False), json.dumps([item["event_mention_id"] for item in details], ensure_ascii=False), pair_count, not_investigated, coverage_status),
        )
        return {"status": "completed", "linking_run_id": linking_run_id, "counts": counts, "coverage": {"status": coverage_status, "not_investigated_count": not_investigated, "not_investigated_pair_count": not_investigated_pair_count, "selection_excluded_event_mention_count": selection_excluded_count, "investigated_pair_count": pair_count}, "model_calls": 0}

    def _all_event_mention_ids_cursor(self, cursor) -> list[str]:
        cursor.execute("SELECT event_mention_id FROM event_mentions ORDER BY event_mention_id")
        return [row[0] for row in cursor.fetchall()]

    def link_event_mentions(self, event_mention_ids: list[str] | None = None, selection_basis: str = "expliciet gestarte eventkoppeling") -> dict[str, Any]:
        if event_mention_ids is not None and (not isinstance(event_mention_ids, list) or any(not isinstance(item, str) or not item.strip() for item in event_mention_ids)):
            raise StorageValidationError("Eventkoppeling verwacht een lijst met eventvermelding-ID's.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    selected = event_mention_ids if event_mention_ids is not None else self._all_event_mention_ids_cursor(cursor)
                    return self._link_event_mentions_cursor(cursor, selected, selection_basis)
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("De eventvermeldingen konden niet worden gekoppeld.") from error

    def _canonical_event_record_cursor(self, cursor, canonical_event_id: str, historical: bool = False) -> dict[str, Any] | None:
        cursor.execute("SELECT canonical_event_id, created_at FROM canonical_events WHERE canonical_event_id = %s", (canonical_event_id,))
        event_row = cursor.fetchone()
        if event_row is None:
            return None
        cursor.execute(
            """
            SELECT canonical_event_version_id, version_number, payload, provenance, source_dependency_status,
                   source_dependency_basis, change_reason, previous_version_id, created_at
            FROM canonical_event_versions WHERE canonical_event_id = %s ORDER BY version_number
            """,
            (canonical_event_id,),
        )
        versions = [{
            "canonical_event_version_id": str(row[0]), "version_number": row[1], "payload": _json_value(row[2]),
            "provenance": _json_value(row[3]), "source_dependency_status": row[4],
            "source_dependency_basis": _json_value(row[5]), "change_reason": row[6],
            "previous_version_id": str(row[7]) if row[7] else None, "created_at": _serializable(row[8]),
        } for row in cursor.fetchall()]
        memberships = self._all_event_memberships_cursor(cursor, canonical_event_id) if historical else self._current_event_memberships_cursor(cursor, canonical_event_id)
        mention_rows = []
        for membership in memberships:
            detail = self._event_mention_detail_cursor(cursor, membership["event_mention_id"])
            if detail:
                mention_rows.append({**membership, **detail})
        latest = versions[-1] if versions else None
        cursor.execute("SELECT action, old_event_ids, new_event_ids, reason, created_at FROM event_corrections ORDER BY created_at, correction_id")
        corrections = []
        for row in cursor.fetchall():
            old_ids, new_ids = _json_list(row[1]), _json_list(row[2])
            if canonical_event_id in old_ids or canonical_event_id in new_ids:
                corrections.append({"action": row[0], "old_event_ids": old_ids, "new_event_ids": new_ids, "reason": row[3], "created_at": _serializable(row[4])})
        return {
            "canonical_event_id": str(event_row[0]),
            "created_at": _serializable(event_row[1]),
            "version": latest,
            "versions": versions if historical else ([latest] if latest else []),
            "memberships": memberships,
            "mentions": mention_rows,
            "conflicts": (latest["payload"].get("conflicts", []) if latest else []),
            "source_dependency": (latest["payload"].get("source_dependency") if latest else None),
            "corrections": corrections,
            "historical": historical,
            "current": bool(memberships),
        }

    def list_canonical_events(self, historical: bool = False, event_type: str | None = None) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                if historical:
                    cursor.execute("SELECT canonical_event_id FROM canonical_events ORDER BY created_at, canonical_event_id")
                else:
                    cursor.execute(
                        """
                        WITH latest AS (
                            SELECT DISTINCT ON (event_mention_id) * FROM canonical_event_membership_versions
                            ORDER BY event_mention_id, membership_version DESC
                        )
                        SELECT DISTINCT canonical_event_id FROM latest WHERE status = 'included' ORDER BY canonical_event_id
                        """
                    )
                events = [self._canonical_event_record_cursor(cursor, str(row[0]), historical) for row in cursor.fetchall()]
                events = [event for event in events if event is not None]
                if event_type:
                    events = [event for event in events if (event["version"] or {}).get("payload", {}).get("event_type") == event_type]
                return events
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De canonieke events konden niet worden gelezen.") from error

    def get_canonical_event(self, canonical_event_id: str, historical: bool = False) -> dict[str, Any] | None:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                return self._canonical_event_record_cursor(cursor, canonical_event_id, historical)
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("Het canonieke event kon niet worden gelezen.") from error

    def list_event_link_proposals(self, status: str | None = None) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                query = "SELECT proposal_id, left_event_mention_id, right_event_mention_id, pair_key, decision, similarities, differences, selection, status, created_at FROM event_link_proposals"
                params: tuple[Any, ...] = ()
                if status:
                    query += " WHERE status = %s"
                    params = (status,)
                query += " ORDER BY created_at, proposal_id"
                cursor.execute(query, params)
                return [{"proposal_id": str(row[0]), "left_event_mention_id": row[1], "right_event_mention_id": row[2], "pair_key": row[3], "decision": row[4], "similarities": _json_value(row[5]), "differences": _json_value(row[6]), "selection": _json_value(row[7]), "status": row[8], "created_at": _serializable(row[9])} for row in cursor.fetchall()]
        except Exception as error:
            raise StorageError("De eventkoppelvoorstellen konden niet worden gelezen.") from error

    def list_event_linking_runs(self) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT linking_run_id, selection, rule_version, investigated_event_mention_ids, investigated_pair_count, not_investigated_count, coverage_status, created_at FROM event_linking_runs ORDER BY created_at, linking_run_id")
                return [{"linking_run_id": str(row[0]), "selection": _json_value(row[1]), "rule_version": row[2], "investigated_event_mention_ids": _json_list(row[3]), "investigated_pair_count": row[4], "not_investigated_count": row[5], "coverage_status": row[6], "created_at": _serializable(row[7])} for row in cursor.fetchall()]
        except Exception as error:
            raise StorageError("De eventkoppelruns konden niet worden gelezen.") from error

    @staticmethod
    def _event_references_in_development_payload(value: Any, context: str = "") -> set[str]:
        reference_keys = {
            "canonical_event_id", "canonical_event_ids", "canonical_event_key",
            "event_id", "event_ids", "event_mention_id", "event_mention_ids",
        }
        context_keys = {"event", "events", "event_link", "event_links", "event_reference", "event_references"}
        references: set[str] = set()
        if isinstance(value, dict):
            for key, child in value.items():
                normalised_key = str(key).casefold()
                if normalised_key in reference_keys or (context and normalised_key in {"id", "key"}):
                    values = child if isinstance(child, list) else [child]
                    references.update(str(item) for item in values if isinstance(item, (str, int)))
                next_context = "event" if normalised_key in context_keys or context else ""
                references.update(EntityEventStoreMixin._event_references_in_development_payload(child, next_context))
        elif isinstance(value, list):
            for child in value:
                references.update(EntityEventStoreMixin._event_references_in_development_payload(child, context))
        return references

    def _development_targets_for_event_correction_cursor(self, cursor, event_ids: list[str], mention_ids: list[str]) -> list[str]:
        cursor.execute(
            """
            SELECT o.object_key, v.payload
            FROM research_objects AS o
            JOIN LATERAL (
                SELECT payload FROM research_object_versions
                WHERE object_id = o.object_id ORDER BY version_number DESC LIMIT 1
            ) AS v ON TRUE
            WHERE o.object_type = 'development'
            ORDER BY o.object_key
            """
        )
        affected_ids = set(event_ids) | set(mention_ids)
        targets = []
        for object_key, payload in cursor.fetchall():
            references = self._event_references_in_development_payload(_json_value(payload))
            if references & affected_ids:
                targets.append(str(object_key))
        return targets

    def _record_event_correction_cursor(self, cursor, action: str, old_ids: list[str], new_ids: list[str], mention_ids: list[str], reason: str) -> str:
        if action not in {"merge", "split", "reassess"} or not isinstance(reason, str) or not reason.strip():
            raise StorageValidationError("Een eventcorrectie heeft een geldige handeling en reden nodig.")
        correction_id = str(uuid4())
        cursor.execute(
            """
            INSERT INTO event_corrections(correction_id, action, old_event_ids, new_event_ids, affected_event_mention_ids, reason)
            VALUES (%s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s)
            """,
            (correction_id, action, json.dumps(old_ids, ensure_ascii=False), json.dumps(new_ids, ensure_ascii=False), json.dumps(mention_ids, ensure_ascii=False), reason.strip()),
        )
        for target_id in sorted(set(old_ids + new_ids)):
            cursor.execute(
                "INSERT INTO event_reassessment_marks(mark_id, correction_id, target_type, target_id, reason) VALUES (%s, %s, 'canonical_event', %s, %s)",
                (str(uuid4()), correction_id, target_id, reason.strip()),
            )
        for mention_id in sorted(set(mention_ids)):
            cursor.execute(
                "INSERT INTO event_reassessment_marks(mark_id, correction_id, target_type, target_id, reason) VALUES (%s, %s, 'event_mention', %s, %s)",
                (str(uuid4()), correction_id, mention_id, reason.strip()),
            )
        for development_id in self._development_targets_for_event_correction_cursor(cursor, old_ids + new_ids, mention_ids):
            cursor.execute(
                "INSERT INTO event_reassessment_marks(mark_id, correction_id, target_type, target_id, reason) VALUES (%s, %s, 'development', %s, %s)",
                (str(uuid4()), correction_id, development_id, reason.strip()),
            )
        return correction_id

    def merge_canonical_events(self, source_event_id: str, target_event_id: str, reason: str) -> dict[str, Any]:
        if source_event_id == target_event_id:
            raise StorageValidationError("Een canoniek event kan niet met zichzelf worden samengevoegd.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    source_members = self._current_event_memberships_cursor(cursor, source_event_id)
                    target_members = self._current_event_memberships_cursor(cursor, target_event_id)
                    if not source_members or not target_members:
                        raise StorageValidationError("Samenvoegen vereist twee actuele canonieke events.")
                    mention_ids = [item["event_mention_id"] for item in source_members]
                    correction_id = self._record_event_correction_cursor(cursor, "merge", [source_event_id, target_event_id], [target_event_id], mention_ids, reason)
                    for membership in source_members:
                        self._append_event_membership_cursor(cursor, target_event_id, membership["event_mention_id"], "included", "manual_merged", {"correction_id": correction_id, "reason": reason}, membership["differences"])
                    self._append_canonical_event_version_cursor(cursor, target_event_id, "Menselijke mergecorrectie verwerkt.")
                    return {"status": "merged", "source_event_id": source_event_id, "target_event_id": target_event_id, "correction_id": correction_id, "affected_event_mention_ids": mention_ids}
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("De canonieke events konden niet worden samengevoegd.") from error

    def split_canonical_event(self, canonical_event_id: str, groups: list[dict[str, Any]], reason: str) -> dict[str, Any]:
        if not isinstance(groups, list) or len(groups) < 2:
            raise StorageValidationError("Een splitsing heeft minimaal twee groepen nodig.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    current = self._current_event_memberships_cursor(cursor, canonical_event_id)
                    current_ids = {item["event_mention_id"] for item in current}
                    if any(
                        not isinstance(group, dict)
                        or not isinstance(group.get("event_mention_ids"), list)
                        or any(not isinstance(mention_id, str) or not mention_id.strip() for mention_id in group["event_mention_ids"])
                        for group in groups
                    ):
                        raise StorageValidationError("Een splitsing verwacht per groep een lijst met eventvermelding-ID's.")
                    group_ids = [str(mention_id) for group in groups for mention_id in group["event_mention_ids"]]
                    if set(group_ids) != current_ids or len(group_ids) != len(set(group_ids)):
                        raise StorageValidationError("Een splitsing moet iedere actuele eventvermelding precies één keer indelen.")
                    new_ids = [str(uuid4()) for _ in groups]
                    for new_id in new_ids:
                        cursor.execute("INSERT INTO canonical_events(canonical_event_id) VALUES (%s)", (new_id,))
                    correction_id = self._record_event_correction_cursor(cursor, "split", [canonical_event_id], new_ids, sorted(current_ids), reason)
                    for new_id, group in zip(new_ids, groups):
                        for mention_id in group["event_mention_ids"]:
                            self._append_event_membership_cursor(cursor, new_id, mention_id, "included", "split", {"correction_id": correction_id, "reason": reason}, [])
                        self._append_canonical_event_version_cursor(cursor, new_id, "Menselijke splitcorrectie verwerkt.")
                    return {"status": "split", "source_event_id": canonical_event_id, "new_event_ids": new_ids, "correction_id": correction_id, "affected_event_mention_ids": sorted(current_ids)}
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("Het canonieke event kon niet worden gesplitst.") from error

    def list_event_reassessment_marks(self, status: str | None = None) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                query = "SELECT mark_id, correction_id, target_type, target_id, reason, status, created_at FROM event_reassessment_marks"
                params: tuple[Any, ...] = ()
                if status:
                    query += " WHERE status = %s"
                    params = (status,)
                query += " ORDER BY created_at, mark_id"
                cursor.execute(query, params)
                return [{"mark_id": str(row[0]), "correction_id": str(row[1]), "target_type": row[2], "target_id": row[3], "reason": row[4], "status": row[5], "created_at": _serializable(row[6])} for row in cursor.fetchall()]
        except Exception as error:
            raise StorageError("Eventherbeoordelingsmarkeringen konden niet worden gelezen.") from error

    def _persist_entity_projection_cursor(self, cursor, result: dict[str, Any]) -> None:
        signal_card_id = result["signal_card_id"]
        source_version_id = result["source_version_id"]
        event_mention_ids = []
        for event in result.get("event_mentions", []):
            event_mention_ids.append(event["event_mention_id"])
            cursor.execute(
                """
                INSERT INTO event_mentions(event_mention_id, signal_card_id, source_version_id, payload)
                VALUES (%s, %s, %s, %s::jsonb)
                ON CONFLICT (event_mention_id) DO NOTHING
                """,
                (event["event_mention_id"], signal_card_id, source_version_id, json.dumps(event, ensure_ascii=False)),
            )
        for mention in result.get("object_mentions", []):
            original_text = mention.get("original_name") or mention.get("original_term")
            if not original_text:
                continue
            cursor.execute(
                """
                INSERT INTO entity_mentions(
                    mention_id, signal_card_id, source_version_id, object_type, original_text,
                    event_mention_id, role, role_evidence_refs, evidence_refs
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)
                ON CONFLICT (mention_id) DO NOTHING
                """,
                (
                    mention["mention_id"], signal_card_id, source_version_id, mention["object_kind"], original_text,
                    mention.get("event_mention_id"), mention.get("role"), json.dumps(mention.get("role_evidence_refs", []), ensure_ascii=False), json.dumps(mention.get("evidence_refs", []), ensure_ascii=False),
                ),
            )
            cursor.execute("SELECT 1 FROM entity_identity_link_versions WHERE mention_id = %s LIMIT 1", (mention["mention_id"],))
            if cursor.fetchone() is None:
                self._append_identity_link_cursor(cursor, mention["mention_id"], None, "unresolved", "Herkenning is nog niet beoordeeld.", [], "extractie")
        if event_mention_ids:
            self._link_event_mentions_cursor(cursor, event_mention_ids, "automatische regels na succesvolle kaartopslag")

    def persist_entity_projection(self, card: dict[str, Any]) -> None:
        if not isinstance(card, dict) or not card.get("signal_card_id") or not card.get("source_version_id"):
            raise StorageValidationError("Een kaart voor objectprojectie mist signal_card_id of source_version_id.")
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM signal_card_versions WHERE signal_card_id = %s", (card["signal_card_id"],))
                if cursor.fetchone() is None:
                    raise StorageValidationError("De signaalkaart bestaat niet in de eigen opslag.")
                self._persist_entity_projection_cursor(cursor, card)
        except StorageValidationError:
            raise
        except Exception as error:
            raise StorageError("De objectvermeldingen konden niet atomair worden opgeslagen.") from error
