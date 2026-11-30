"""Menselijke review: versieerbare oordelen, inspectie en herbeoordelingsmarkeringen.

Een review overschrijft nooit stil een eerdere versie.

Deel van `ResearchStore`; gebruikt de verbinding en het schrijfslot daarvan.
"""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any
from uuid import uuid4

from .storage_core import StorageError, StorageValidationError, StorageConflictError, _json_value, _serializable
from .review_versions import resolve_review_state
from .storage_definitions import _json_list


class ReviewStoreMixin:
    @staticmethod
    def _review_subject_type(subject_type: str) -> str:
        aliases = {"card": "signal_card", "event": "event_mention", "canonical-event": "canonical_event"}
        subject_type = aliases.get(subject_type, subject_type)
        if subject_type not in {"signal_card", "event_mention", "canonical_event"}:
            raise StorageValidationError("Een review moet een kaart of event noemen.")
        return subject_type

    @staticmethod
    def _review_passage_refs(value: Any) -> list[str]:
        refs: list[str] = []
        def visit(item: Any) -> None:
            if isinstance(item, dict):
                for key, child in item.items():
                    if str(key).endswith("evidence_refs") or key in {"passage_refs", "passage_ids", "context_refs"}:
                        values = child if isinstance(child, list) else [child]
                        for value in values:
                            if isinstance(value, str) and value not in refs:
                                refs.append(value)
                    else:
                        visit(child)
            elif isinstance(item, list):
                for child in item:
                    visit(child)
        visit(value)
        return refs

    @staticmethod
    def _review_version_dict(row) -> dict[str, Any]:
        return {
            "version_id": str(row[0]),
            "subject_type": row[1],
            "subject_id": row[2],
            "version_number": row[3],
            "based_on_version_id": row[4],
            "content": _json_value(row[5]),
            "provenance": _json_value(row[6]),
            "review_id": str(row[7]),
            "created_at": _serializable(row[8]),
            "origin": "human_correction",
        }

    def _latest_review_subject_version_cursor(self, cursor, subject_type: str, subject_id: str) -> dict[str, Any] | None:
        cursor.execute(
            """
            SELECT review_version_id, subject_type, subject_id, version_number,
                   based_on_version_id, content, provenance, review_id, created_at
            FROM review_subject_versions
            WHERE subject_type = %s AND subject_id = %s
            ORDER BY version_number DESC
            LIMIT 1
            """,
            (subject_type, subject_id),
        )
        row = cursor.fetchone()
        return self._review_version_dict(row) if row else None

    def _resolved_review_state_cursor(
        self,
        cursor,
        subject_type: str,
        subject_id: str,
        *,
        original: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """Lees één actuele reviewprojectie voor alle bestaande lezers.

        De projectie houdt de actuele conceptversie, de laatst bevestigde versie
        en hun bewijsverwijzingen los van elkaar. Daardoor hoeven kaart-,
        ontwikkelings- en contextroutes geen eigen versiebeleid te kopiëren.
        """
        original = original or self._subject_original_cursor(cursor, subject_type, subject_id)
        if original is None:
            return None
        reviews = self._review_records_cursor(cursor, subject_type, subject_id)
        cursor.execute(
            """
            SELECT review_version_id, subject_type, subject_id, version_number,
                   based_on_version_id, content, provenance, review_id, created_at
            FROM review_subject_versions
            WHERE subject_type = %s AND subject_id = %s
            ORDER BY version_number
            """,
            (subject_type, subject_id),
        )
        corrections = [self._review_version_dict(row) for row in cursor.fetchall()]
        state = resolve_review_state(
            original["original_version_id"],
            original["original_content"],
            reviews,
            corrections,
        )
        state["original"] = original
        state["reviews"] = reviews
        state["corrections"] = corrections
        state["current_evidence"]["source_version_ids"] = list(original.get("source_version_ids") or [])
        if state.get("confirmed_evidence") is not None:
            state["confirmed_evidence"]["source_version_ids"] = list(original.get("source_version_ids") or [])
        return state

    def _subject_original_cursor(self, cursor, subject_type: str, subject_id: str) -> dict[str, Any] | None:
        if subject_type == "signal_card":
            cursor.execute(
                """
                SELECT c.signal_card_id, c.run_id, c.source_version_id, c.payload,
                       r.status, r.error, r.frozen_input
                FROM signal_card_versions c
                JOIN signal_card_runs r ON r.run_id = c.run_id
                WHERE c.signal_card_id = %s
                """,
                (subject_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            content = _json_value(row[3])
            frozen = _json_value(row[6]) or {}
            passages = content.get("passages", []) if isinstance(content, dict) else []
            return {
                "subject_type": subject_type,
                "subject_id": str(row[0]),
                "original_version_id": str(row[0]),
                "original_content": content,
                "original_ai_version": {
                    "run_id": str(row[1]),
                    "source_version_id": str(row[2]),
                    "extraction_fingerprint": frozen.get("extraction_fingerprint"),
                    "model": frozen.get("model"),
                    "prompt": frozen.get("prompt"),
                    "procedure": frozen.get("procedure"),
                    "schema_version": frozen.get("schema_version"),
                },
                "source_passage_refs": self._review_passage_refs(content),
                "passages": passages,
                "source_version_ids": [str(row[2])],
                "errors": ([{"status": row[4], "message": row[5]}] if row[4] != "succeeded" or row[5] else []),
                "empty_output": {
                    "is_empty": not content or not content.get("event_mentions"),
                    "reason": "De opgeslagen kaart bevat geen eventvermeldingen." if content and not content.get("event_mentions") else None,
                },
                "frozen_input": frozen,
            }
        if subject_type == "event_mention":
            cursor.execute(
                """
                SELECT e.event_mention_id, e.signal_card_id, e.source_version_id, e.payload,
                       c.payload, r.run_id, r.status, r.error, r.frozen_input
                FROM event_mentions e
                JOIN signal_card_versions c ON c.signal_card_id = e.signal_card_id
                JOIN signal_card_runs r ON r.run_id = c.run_id
                WHERE e.event_mention_id = %s
                """,
                (subject_id,),
            )
            row = cursor.fetchone()
            if row is None:
                return None
            event = _json_value(row[3])
            card = _json_value(row[4])
            refs = self._event_passage_refs(event)
            passages = [passage for passage in (card.get("passages", []) if isinstance(card, dict) else []) if passage.get("id") in refs]
            frozen = _json_value(row[8]) or {}
            return {
                "subject_type": subject_type,
                "subject_id": str(row[0]),
                "original_version_id": str(row[0]),
                "original_content": event,
                "original_ai_version": {
                    "run_id": str(row[5]),
                    "source_version_id": str(row[2]),
                    "model": frozen.get("model"),
                    "prompt": frozen.get("prompt"),
                    "procedure": frozen.get("procedure"),
                    "schema_version": frozen.get("schema_version"),
                },
                "source_passage_refs": sorted(refs),
                "passages": passages,
                "source_version_ids": [str(row[2])],
                "errors": ([{"status": row[6], "message": row[7]}] if row[6] != "succeeded" or row[7] else []),
                "empty_output": {"is_empty": False, "reason": None},
                "signal_card_id": str(row[1]),
                "frozen_input": frozen,
            }
        cursor.execute("SELECT canonical_event_id FROM canonical_events WHERE canonical_event_id = %s", (subject_id,))
        if cursor.fetchone() is None:
            return None
        cursor.execute(
            """
            SELECT canonical_event_version_id, version_number, payload, provenance, source_dependency_status,
                   source_dependency_basis, change_reason, previous_version_id, created_at
            FROM canonical_event_versions
            WHERE canonical_event_id = %s
            ORDER BY version_number
            """,
            (subject_id,),
        )
        versions = [{
            "version_id": str(row[0]),
            "version_number": row[1],
            "content": _json_value(row[2]),
            "provenance": _json_value(row[3]),
            "source_dependency_status": row[4],
            "source_dependency_basis": _json_value(row[5]),
            "change_reason": row[6],
            "previous_version_id": str(row[7]) if row[7] else None,
            "created_at": _serializable(row[8]),
        } for row in cursor.fetchall()]
        if not versions:
            return None
        latest = versions[-1]
        mention_ids = [item["event_mention_id"] for item in self._current_event_memberships_cursor(cursor, subject_id)]
        details = self._event_mention_details_cursor(cursor, mention_ids)
        passages: list[dict[str, Any]] = []
        source_version_ids: list[str] = []
        for detail in details:
            source_version_ids.append(detail["source_version_id"])
            for passage in detail["passages"]:
                if passage not in passages:
                    passages.append(passage)
        return {
            "subject_type": subject_type,
            "subject_id": str(subject_id),
            "original_version_id": latest["version_id"],
            "original_content": latest["content"],
            "original_ai_version": {
                "canonical_event_version_id": latest["version_id"],
                "version_number": latest["version_number"],
                "provenance": latest["provenance"],
                "rule": "deterministische eventkoppeling",
            },
            "source_passage_refs": self._review_passage_refs(latest["content"]),
            "passages": passages,
            "source_version_ids": sorted(set(source_version_ids)),
            "errors": [],
            "empty_output": {"is_empty": not latest["content"], "reason": "Het canonieke event heeft geen opgeslagen inhoud." if not latest["content"] else None},
            "canonical_versions": versions,
        }

    def _review_records_cursor(self, cursor, subject_type: str, subject_id: str) -> list[dict[str, Any]]:
        cursor.execute(
            """
            SELECT review_id, subject_type, subject_id, reviewed_version_id, original_version_id,
                   review_revision, decision, original_ai_version, original_content,
                   source_passage_refs, correction, missing_information, corrected_version_id,
                   previous_review_id, created_at
            FROM review_records
            WHERE subject_type = %s AND subject_id = %s
            ORDER BY review_revision
            """,
            (subject_type, subject_id),
        )
        return [{
            "review_id": str(row[0]), "subject_type": row[1], "subject_id": row[2],
            "reviewed_version_id": row[3], "original_version_id": row[4],
            "review_revision": row[5], "decision": row[6],
            "original_ai_version": _json_value(row[7]), "original_content": _json_value(row[8]),
            "source_passage_refs": _json_list(row[9]), "correction": _json_value(row[10]) if row[10] is not None else None,
            "missing_information": row[11], "corrected_version_id": str(row[12]) if row[12] else None,
            "previous_review_id": str(row[13]) if row[13] else None, "created_at": _serializable(row[14]),
        } for row in cursor.fetchall()]

    def _review_marks_cursor(self, cursor, subject_type: str | None = None, subject_id: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT mark_id, review_id, target_type, target_id, reason, status, created_at FROM review_reassessment_marks"
        params: tuple[Any, ...] = ()
        if subject_type and subject_id:
            query += " WHERE review_id IN (SELECT review_id FROM review_records WHERE subject_type = %s AND subject_id = %s)"
            params = (subject_type, subject_id)
        query += " ORDER BY created_at, mark_id"
        cursor.execute(query, params)
        return [{"mark_id": str(row[0]), "review_id": str(row[1]), "target_type": row[2], "target_id": row[3], "reason": row[4], "status": row[5], "created_at": _serializable(row[6])} for row in cursor.fetchall()]

    def _unresolved_identities_cursor(self, cursor, signal_card_id: str | None = None, event_mention_id: str | None = None) -> list[dict[str, Any]]:
        query = """
            SELECT m.mention_id, m.object_type, m.original_text, m.event_mention_id,
                   l.status, l.identity_id, l.rationale
            FROM entity_mentions m
            JOIN LATERAL (
                SELECT status, identity_id, rationale
                FROM entity_identity_link_versions
                WHERE mention_id = m.mention_id
                ORDER BY link_version DESC LIMIT 1
            ) l ON TRUE
            WHERE l.status IN ('unresolved', 'candidate')
        """
        params: tuple[Any, ...] = ()
        if signal_card_id:
            query += " AND m.signal_card_id = %s"
            params = (signal_card_id,)
        elif event_mention_id:
            query += " AND m.event_mention_id = %s"
            params = (event_mention_id,)
        query += " ORDER BY m.mention_id"
        cursor.execute(query, params)
        return [{"mention_id": row[0], "object_type": row[1], "original_text": row[2], "event_mention_id": row[3], "status": row[4], "identity_id": str(row[5]) if row[5] else None, "rationale": row[6]} for row in cursor.fetchall()]

    def _review_current_cursor(self, cursor, subject_type: str, subject_id: str, original: dict[str, Any]) -> dict[str, Any]:
        state = self._resolved_review_state_cursor(cursor, subject_type, subject_id, original=original)
        return state["current"] if state else {
            "version_id": original["original_version_id"],
            "version_number": 1,
            "content": original["original_content"],
            "is_corrected": False,
            "source": "original_ai",
        }

    def get_review_inspection(self, subject_type: str, subject_id: str) -> dict[str, Any] | None:
        subject_type = self._review_subject_type(subject_type)
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                original = self._subject_original_cursor(cursor, subject_type, subject_id)
                if original is None:
                    return None
                state = self._resolved_review_state_cursor(cursor, subject_type, subject_id, original=original)
                reviews = state["reviews"]
                corrections = state["corrections"]
                current = state["current"]
                unresolved = self._unresolved_identities_cursor(
                    cursor,
                    signal_card_id=subject_id if subject_type == "signal_card" else original.get("signal_card_id"),
                    event_mention_id=subject_id if subject_type == "event_mention" else None,
                )
                return {
                    "status": "ready",
                    "subject_type": subject_type,
                    "subject_id": str(subject_id),
                    "current_revision": len(reviews),
                    "original": {
                        "version_id": original["original_version_id"],
                        "content": original["original_content"],
                        "ai_version": original["original_ai_version"],
                        "passage_refs": original["source_passage_refs"],
                        "passages": original["passages"],
                        "source_version_ids": original["source_version_ids"],
                    },
                    "current": current,
                    "versions": [{
                        "version_id": original["original_version_id"],
                        "version_number": 1,
                        "origin": "original_ai",
                        "content": original["original_content"],
                        "passage_refs": original["source_passage_refs"],
                    }, *corrections],
                    "reviews": reviews,
                    "errors": original["errors"],
                    "empty_output": original["empty_output"],
                    "unresolved_identities": unresolved,
                    "reassessment_marks": self._review_marks_cursor(cursor, subject_type, subject_id),
                    "canonical_versions": original.get("canonical_versions", []),
                }
        except StorageValidationError:
            raise
        except Exception as error:
            raise StorageError("De inspectie kon niet worden gelezen.") from error

    def get_signal_card_run_inspection(self, run_id: str) -> dict[str, Any] | None:
        """Lees ook mislukte of lege runs zonder een reviewobject te maken."""
        run = self.get_signal_card_run(run_id)
        if run is None:
            return None
        card = run.get("card") if isinstance(run.get("card"), dict) else None
        passages = card.get("passages", []) if card else []
        errors = []
        if run.get("status") != "succeeded" or run.get("error"):
            errors.append({"status": run.get("status"), "message": run.get("error")})
        return {
            "status": "ready",
            "subject_type": "signal_card_run",
            "subject_id": str(run_id),
            "current_revision": 0,
            "original": {
                "version_id": card.get("signal_card_id") if card else str(run_id),
                "content": card,
                "ai_version": run.get("frozen_input"),
                "passage_refs": self._review_passage_refs(card),
                "passages": passages,
                "source_version_ids": [run.get("source_version_id")],
            },
            "current": {
                "version_id": run.get("current_input_version_id"),
                "version_number": 1 if run.get("current_input_version_id") == (card or {}).get("signal_card_id") else 2,
                "content": run.get("current_input"),
                "is_corrected": run.get("current_input_version_id") != (card or {}).get("signal_card_id"),
                "source": "human_correction" if run.get("review_version") else "original_ai",
            },
            "versions": [],
            "reviews": [],
            "errors": errors,
            "empty_output": {
                "is_empty": not card or not card.get("event_mentions"),
                "reason": "Er is geen opgeslagen kaart of eventuitkomst." if not card or not card.get("event_mentions") else None,
            },
            "unresolved_identities": [],
            "reassessment_marks": [],
        }

    def _review_subject_dependencies_cursor(self, cursor, subject_type: str, subject_id: str) -> list[tuple[str, str]]:
        targets: set[tuple[str, str]] = {(subject_type, str(subject_id))}
        event_ids: set[str] = set()
        if subject_type == "signal_card":
            cursor.execute("SELECT event_mention_id FROM event_mentions WHERE signal_card_id = %s", (subject_id,))
            event_ids.update(row[0] for row in cursor.fetchall())
            cursor.execute("SELECT mention_id FROM entity_mentions WHERE signal_card_id = %s", (subject_id,))
            targets.update(("entity_mention", row[0]) for row in cursor.fetchall())
            targets.update(("event_mention", event_id) for event_id in event_ids)
        elif subject_type == "event_mention":
            event_ids.add(subject_id)
            cursor.execute("SELECT mention_id FROM entity_mentions WHERE event_mention_id = %s", (subject_id,))
            targets.update(("entity_mention", row[0]) for row in cursor.fetchall())
            cursor.execute("SELECT signal_card_id FROM event_mentions WHERE event_mention_id = %s", (subject_id,))
            card = cursor.fetchone()
            if card:
                targets.add(("signal_card", str(card[0])))
        elif subject_type == "canonical_event":
            cursor.execute(
                """
                WITH latest AS (
                    SELECT DISTINCT ON (event_mention_id) event_mention_id
                    FROM canonical_event_membership_versions
                    WHERE canonical_event_id = %s
                    ORDER BY event_mention_id, membership_version DESC
                )
                SELECT e.event_mention_id, e.signal_card_id
                FROM event_mentions e JOIN latest l ON l.event_mention_id = e.event_mention_id
                """,
                (subject_id,),
            )
            for event_id, card_id in cursor.fetchall():
                event_ids.add(event_id)
                targets.add(("event_mention", event_id))
                targets.add(("signal_card", str(card_id)))
            if event_ids:
                cursor.execute("SELECT mention_id FROM entity_mentions WHERE event_mention_id = ANY(%s)", (list(event_ids),))
                targets.update(("entity_mention", row[0]) for row in cursor.fetchall())
        if event_ids:
            cursor.execute(
                """
                WITH latest AS (
                    SELECT DISTINCT ON (event_mention_id) event_mention_id, canonical_event_id, status
                    FROM canonical_event_membership_versions
                    WHERE event_mention_id = ANY(%s)
                    ORDER BY event_mention_id, membership_version DESC
                )
                SELECT canonical_event_id FROM latest WHERE status = 'included'
                """,
                (list(event_ids),),
            )
            targets.update(("canonical_event", str(row[0])) for row in cursor.fetchall())
        affected_ids = event_ids | {str(subject_id)}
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
        for object_key, payload in cursor.fetchall():
            if self._event_references_in_development_payload(_json_value(payload)) & affected_ids:
                targets.add(("development", str(object_key)))
        return sorted(targets)

    def _insert_review_reassessment_marks_cursor(self, cursor, review_id: str, subject_type: str, subject_id: str, reason: str) -> list[dict[str, Any]]:
        marks = []
        for target_type, target_id in self._review_subject_dependencies_cursor(cursor, subject_type, subject_id):
            mark_id = str(uuid4())
            cursor.execute(
                "INSERT INTO review_reassessment_marks(mark_id, review_id, target_type, target_id, reason) VALUES (%s, %s, %s, %s, %s)",
                (mark_id, review_id, target_type, target_id, reason),
            )
            marks.append({"mark_id": mark_id, "review_id": review_id, "target_type": target_type, "target_id": target_id, "reason": reason, "status": "pending"})
        return marks

    # Bronidentiteit, passage-inhoud en uitvoeringsmetadata horen bij de
    # opgeslagen AI-uitkomst. Een reviewer mag de interpretatie corrigeren,
    # maar maakt geen nieuwe bronversie via de reviewroute.
    _REVIEW_IMMUTABLE_KEYS = frozenset({
        "source", "source_version_id", "source_version_ids", "source_id",
        "source_record_id", "source_raw_id", "record_key", "source_version",
        "content_hash", "metadata_hash", "scope_hash", "passages",
        "source_passages", "provenance", "coverage", "schema_version",
        "procedure_version", "procedure_version_id", "prompt_version_id",
        "model", "model_id", "run_id", "attempt_id", "extraction_fingerprint",
        "signal_card_id", "event_mention_id", "canonical_event_id",
    })
    _REVIEW_REFERENCE_KEYS = frozenset({"passage_refs", "passage_ids", "context_refs"})

    @classmethod
    def _review_protected_values(cls, value: Any, path: tuple[str, ...] = ()) -> dict[tuple[str, ...], Any]:
        protected: dict[tuple[str, ...], Any] = {}

        def visit(item: Any, item_path: tuple[str, ...]) -> None:
            if isinstance(item, dict):
                for raw_key, child in item.items():
                    key = str(raw_key)
                    child_path = (*item_path, key)
                    if key in cls._REVIEW_IMMUTABLE_KEYS or key.endswith("_passages"):
                        protected[child_path] = deepcopy(child)
                    visit(child, child_path)
            elif isinstance(item, list):
                for index, child in enumerate(item):
                    visit(child, (*item_path, str(index)))

        visit(value, path)
        return protected

    @classmethod
    def _review_evidence_references(cls, value: Any) -> list[tuple[tuple[str, ...], Any]]:
        references: list[tuple[tuple[str, ...], Any]] = []

        def visit(item: Any, item_path: tuple[str, ...] = ()) -> None:
            if isinstance(item, dict):
                for raw_key, child in item.items():
                    key = str(raw_key)
                    child_path = (*item_path, key)
                    if key.endswith("evidence_refs") or key in cls._REVIEW_REFERENCE_KEYS:
                        if not isinstance(child, list):
                            raise StorageValidationError(f"Bronverwijzingen bij {'.'.join(child_path)} moeten een lijst zijn.")
                        for index, reference in enumerate(child):
                            references.append(((*child_path, str(index)), reference))
                    visit(child, child_path)
            elif isinstance(item, list):
                for index, child in enumerate(item):
                    visit(child, (*item_path, str(index)))

        visit(value)
        return references

    @classmethod
    def _validate_review_source_integrity(cls, original: dict[str, Any], corrected: Any) -> None:
        """Houd bronbewijs en uitvoeringsversies vast bij een inhoudelijke correctie."""
        original_content = original.get("original_content")
        original_protected = cls._review_protected_values(original_content)
        corrected_protected = cls._review_protected_values(corrected)
        for path in set(original_protected) | set(corrected_protected):
            if path not in original_protected or path not in corrected_protected or original_protected[path] != corrected_protected[path]:
                label = ".".join(path) or "bronbewijs"
                raise StorageValidationError(f"{label} is niet wijzigbaar via een reviewcorrectie.")

        valid_passage_ids = {
            str(item.get("id"))
            for item in original.get("passages", [])
            if isinstance(item, dict) and item.get("id") is not None
        }
        frozen_passages = (original.get("frozen_input") or {}).get("passages", [])
        valid_passage_ids.update(
            str(item.get("id"))
            for item in frozen_passages
            if isinstance(item, dict) and item.get("id") is not None
        )
        valid_passage_ids.update(str(ref) for ref in original.get("source_passage_refs", []) if ref is not None)
        for path, reference in cls._review_evidence_references(corrected):
            if not isinstance(reference, str) or not reference.strip():
                raise StorageValidationError(f"De bronverwijzing bij {'.'.join(path)} is ongeldig.")
            if reference not in valid_passage_ids:
                raise StorageValidationError(f"De bronverwijzing {reference} bestaat niet in het opgeslagen bewijs.")

    @staticmethod
    def _apply_review_correction(content: Any, correction: dict[str, Any]) -> Any:
        if "content" in correction:
            if not isinstance(correction["content"], (dict, list)):
                raise StorageValidationError("De juiste inhoud moet een JSON-object of lijst zijn.")
            return json.loads(json.dumps(correction["content"], ensure_ascii=False))
        field = correction.get("field")
        if not isinstance(field, str) or not field.strip() or "value" not in correction:
            raise StorageValidationError("Correctie nodig vereist het veld en de juiste inhoud.")
        result = json.loads(json.dumps(content, ensure_ascii=False))
        target: Any = result
        parts = field.split(".")
        for part in parts[:-1]:
            if isinstance(target, list):
                if not part.isdigit() or int(part) >= len(target):
                    raise StorageValidationError("De correctie verwijst naar een onbekend veld.")
                target = target[int(part)]
            elif isinstance(target, dict) and part in target:
                target = target[part]
            else:
                raise StorageValidationError("De correctie verwijst naar een onbekend veld.")
        last = parts[-1]
        if isinstance(target, list):
            if not last.isdigit() or int(last) >= len(target):
                raise StorageValidationError("De correctie verwijst naar een onbekend veld.")
            target[int(last)] = correction["value"]
        elif isinstance(target, dict) and last in target:
            target[last] = correction["value"]
        else:
            raise StorageValidationError("De correctie verwijst naar een onbekend veld.")
        return result

    def save_review(
        self,
        subject_type: str,
        subject_id: str,
        subject_version_id: str,
        expected_revision: int = 0,
        decision: str = "",
        correction: dict[str, Any] | None = None,
        missing_information: str | None = None,
    ) -> dict[str, Any]:
        subject_type = self._review_subject_type(subject_type)
        if decision not in {"correct", "correction_needed", "not_assessable"}:
            raise StorageValidationError("Kies correct, correctie nodig of nog niet te beoordelen.")
        if isinstance(expected_revision, bool) or not isinstance(expected_revision, int) or expected_revision < 0:
            raise StorageValidationError("De verwachte reviewversie moet een niet-negatief getal zijn.")
        if decision == "correction_needed":
            if not isinstance(correction, dict):
                raise StorageValidationError("Correctie nodig vereist de juiste inhoud.")
            if "content" not in correction and (not isinstance(correction.get("field"), str) or "value" not in correction):
                raise StorageValidationError("Correctie nodig vereist het veld en de juiste inhoud.")
        elif correction is not None:
            raise StorageValidationError("Een correctieversie hoort alleen bij correctie nodig.")
        if decision == "not_assessable" and (not isinstance(missing_information, str) or not missing_information.strip()):
            raise StorageValidationError("Nog niet te beoordelen vereist ontbrekende informatie.")
        if decision != "not_assessable":
            missing_information = None
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    original = self._subject_original_cursor(cursor, subject_type, subject_id)
                    if original is None:
                        raise StorageValidationError("Het te beoordelen object bestaat niet.")
                    if subject_type == "signal_card":
                        cursor.execute("SELECT signal_card_id FROM signal_card_versions WHERE signal_card_id = %s FOR UPDATE", (subject_id,))
                    elif subject_type == "event_mention":
                        cursor.execute("SELECT event_mention_id FROM event_mentions WHERE event_mention_id = %s FOR UPDATE", (subject_id,))
                    elif subject_type == "canonical_event":
                        cursor.execute("SELECT canonical_event_id FROM canonical_events WHERE canonical_event_id = %s FOR UPDATE", (subject_id,))
                    if cursor.fetchone() is None:
                        raise StorageValidationError("Het te beoordelen object bestaat niet.")
                    cursor.execute("SELECT COALESCE(MAX(review_revision), 0) FROM review_records WHERE subject_type = %s AND subject_id = %s", (subject_type, subject_id))
                    current_revision = int(cursor.fetchone()[0])
                    latest = self._latest_review_subject_version_cursor(cursor, subject_type, subject_id)
                    current_version_id = latest["version_id"] if latest else original["original_version_id"]
                    current_version_number = latest["version_number"] if latest else 1
                    if current_revision != expected_revision or str(subject_version_id) != str(current_version_id):
                        raise StorageConflictError("Er is een versieconflict: dit reviewformulier is verouderd en is niet opgeslagen.")
                    current_content = latest["content"] if latest else original["original_content"]
                    corrected_content = None
                    correction_record = None
                    if decision == "correction_needed":
                        corrected_content = self._apply_review_correction(current_content, correction or {})
                        self._validate_review_source_integrity(original, corrected_content)
                        correction_record = json.loads(json.dumps(correction, ensure_ascii=False))
                        correction_record["based_on_version_id"] = current_version_id
                    review_id = str(uuid4())
                    previous_review_id = None
                    cursor.execute("SELECT review_id FROM review_records WHERE subject_type = %s AND subject_id = %s ORDER BY review_revision DESC LIMIT 1", (subject_type, subject_id))
                    previous = cursor.fetchone()
                    if previous:
                        previous_review_id = str(previous[0])
                    cursor.execute(
                        """
                        INSERT INTO review_records(
                            review_id, subject_type, subject_id, reviewed_version_id, original_version_id,
                            review_revision, decision, original_ai_version, original_content,
                            source_passage_refs, correction, missing_information, previous_review_id
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s, %s)
                        RETURNING created_at
                        """,
                        (review_id, subject_type, subject_id, subject_version_id, original["original_version_id"], current_revision + 1,
                         decision, json.dumps(original["original_ai_version"], ensure_ascii=False), json.dumps(original["original_content"], ensure_ascii=False),
                         json.dumps(original["source_passage_refs"], ensure_ascii=False), json.dumps(correction_record, ensure_ascii=False) if correction_record is not None else None,
                         missing_information.strip() if missing_information else None, previous_review_id),
                    )
                    created_at = _serializable(cursor.fetchone()[0])
                    current = {
                        "version_id": current_version_id,
                        "version_number": current_version_number,
                        "content": current_content,
                        "is_corrected": latest is not None,
                        "source": "human_correction" if latest else "original_ai",
                    }
                    marks: list[dict[str, Any]] = []
                    corrected_version_id = None
                    if corrected_content is not None:
                        corrected_version_id = str(uuid4())
                        cursor.execute(
                            """
                            INSERT INTO review_subject_versions(
                                review_version_id, subject_type, subject_id, version_number,
                                based_on_version_id, content, provenance, review_id
                            ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)
                            """,
                            (corrected_version_id, subject_type, subject_id, current_version_number + 1, current_version_id,
                             json.dumps(corrected_content, ensure_ascii=False), json.dumps({"origin": "menselijke_correctie", "review_id": review_id}, ensure_ascii=False), review_id),
                        )
                        cursor.execute("UPDATE review_records SET corrected_version_id = %s WHERE review_id = %s", (corrected_version_id, review_id))
                        marks = self._insert_review_reassessment_marks_cursor(cursor, review_id, subject_type, subject_id, "De bevestigde correctie heeft de onderbouwing gewijzigd.")
                        current = {
                            "version_id": corrected_version_id,
                            "version_number": current_version_number + 1,
                            "content": corrected_content,
                            "is_corrected": True,
                            "source": "human_correction",
                        }
                    review = {
                        "review_id": review_id,
                        "subject_type": subject_type,
                        "subject_id": str(subject_id),
                        "reviewed_version_id": subject_version_id,
                        "original_version_id": original["original_version_id"],
                        "review_revision": current_revision + 1,
                        "decision": decision,
                        "original_ai_version": original["original_ai_version"],
                        "source_passage_refs": original["source_passage_refs"],
                        "correction": correction_record,
                        "missing_information": missing_information.strip() if missing_information else None,
                        "corrected_version_id": corrected_version_id,
                        "previous_review_id": previous_review_id,
                        "created_at": created_at,
                    }
                    return {"status": "stored", "review": review, "current": current, "reassessment_marks": marks, "model_calls": 0}
            except StorageValidationError:
                raise
            except Exception as error:
                raise StorageError("De review en eventuele correctieversie konden niet atomair worden opgeslagen.") from error

    def list_reviews(self, subject_type: str | None = None, subject_id: str | None = None) -> list[dict[str, Any]]:
        if subject_type:
            subject_type = self._review_subject_type(subject_type)
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                if subject_type and subject_id:
                    return self._review_records_cursor(cursor, subject_type, subject_id)
                query = "SELECT review_id, subject_type, subject_id, reviewed_version_id, original_version_id, review_revision, decision, original_ai_version, original_content, source_passage_refs, correction, missing_information, corrected_version_id, previous_review_id, created_at FROM review_records"
                params: tuple[Any, ...] = ()
                if subject_type:
                    query += " WHERE subject_type = %s"
                    params = (subject_type,)
                query += " ORDER BY created_at, review_id"
                cursor.execute(query, params)
                rows = cursor.fetchall()
                return [{
                    "review_id": str(row[0]), "subject_type": row[1], "subject_id": row[2], "reviewed_version_id": row[3], "original_version_id": row[4], "review_revision": row[5], "decision": row[6], "original_ai_version": _json_value(row[7]), "original_content": _json_value(row[8]), "source_passage_refs": _json_list(row[9]), "correction": _json_value(row[10]) if row[10] is not None else None, "missing_information": row[11], "corrected_version_id": str(row[12]) if row[12] else None, "previous_review_id": str(row[13]) if row[13] else None, "created_at": _serializable(row[14])
                } for row in rows]
        except StorageValidationError:
            raise
        except Exception as error:
            raise StorageError("De reviews konden niet worden gelezen.") from error

    def list_review_reassessment_marks(self, status: str | None = None) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                query = "SELECT mark_id, review_id, target_type, target_id, reason, status, created_at FROM review_reassessment_marks"
                params: tuple[Any, ...] = ()
                if status:
                    query += " WHERE status = %s"
                    params = (status,)
                query += " ORDER BY created_at, mark_id"
                cursor.execute(query, params)
                return [{"mark_id": str(row[0]), "review_id": str(row[1]), "target_type": row[2], "target_id": row[3], "reason": row[4], "status": row[5], "created_at": _serializable(row[6])} for row in cursor.fetchall()]
        except Exception as error:
            raise StorageError("Herbeoordelingsmarkeringen konden niet worden gelezen.") from error
