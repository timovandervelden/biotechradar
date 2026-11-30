"""Contextbibliotheek (transitie-, knelpunt- en instrumentkaarten, vragen) en contextonderzoek.

Kaarten en vragen zijn versieerbaar; runs bevriezen de gebruikte versies.

Deel van `ResearchStore`; gebruikt de verbinding en het schrijfslot daarvan.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from . import storage_budget
from .storage_core import StorageError, StorageValidationError, StorageConflictError, _json_value, _serializable
from .context_management import (
    CONTEXT_LABELS,
    CONTEXT_STATUS,
    CONTEXT_TYPES,
    QUESTION_PLACEHOLDER,
    QUESTION_SLOTS,
    context_question_status,
    validate_context_type,
)


class ContextStoreMixin:
    @staticmethod
    def _context_card_version_record(row: Any) -> dict[str, Any]:
        return {
            "version_id": str(row[0]),
            "card_id": str(row[1]),
            "version_number": row[2],
            "title": row[3],
            "administrator": row[4],
            "reference_date": _serializable(row[5]),
            "validity_area": row[6],
            "status": row[7],
            "local_concept": bool(row[8]),
            "content": _json_value(row[9]),
            "source_refs": _json_value(row[10]),
            "previous_version_id": str(row[11]) if row[11] is not None else None,
            "is_frozen": bool(row[12]),
            "created_at": _serializable(row[13]),
            "knowledge_boundary": "Context is geen eventbewijs, claim of instrumentfit.",
        }

    @staticmethod
    def _context_question_version_record(row: Any) -> dict[str, Any]:
        text = row[3]
        has_active_column = len(row) >= 10
        active = bool(row[5]) if has_active_column else row[4] == "available"
        frozen_index = 6 if has_active_column else 5
        previous_index = 7 if has_active_column else 6
        changed_index = 8 if has_active_column else 7
        created_index = 9 if has_active_column else 8
        return {
            "question_version_id": str(row[0]),
            "question_id": str(row[1]),
            "version_number": row[2],
            "text": text,
            "status": row[4],
            "is_active": active,
            "executable": row[4] == "available" and bool(text.strip()) and active,
            "is_frozen": bool(row[frozen_index]),
            "previous_version_id": str(row[previous_index]) if row[previous_index] is not None else None,
            "changed_by": row[changed_index],
            "created_at": _serializable(row[created_index]),
        }

    def _mark_context_reassessment_cursor(
        self, cursor, changed_type: str, previous_version_id: str, current_version_id: str, reason: str
    ) -> list[dict[str, Any]]:
        if previous_version_id == current_version_id:
            return []
        if changed_type not in {"card", "question"}:
            raise StorageValidationError("Een contextwijziging heeft een kaart- of vraagversie nodig.")
        column = "context_card_version_id" if changed_type == "card" else "question_version_id"
        cursor.execute(
            f"""
            SELECT dependency_id, target_type, target_id, target_version_id
            FROM context_downstream_dependencies
            WHERE {column} = %s
            ORDER BY created_at, dependency_id
            """,
            (previous_version_id,),
        )
        marks = []
        for dependency_id, target_type, target_id, target_version_id in cursor.fetchall():
            cursor.execute(
                """
                INSERT INTO context_reassessment_marks(
                    mark_id, dependency_id, changed_type, previous_version_id,
                    current_version_id, target_type, target_id, target_version_id, reason
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (dependency_id, changed_type, previous_version_id, current_version_id) DO NOTHING
                RETURNING mark_id, created_at
                """,
                (
                    str(uuid4()), dependency_id, changed_type, previous_version_id,
                    current_version_id, target_type, target_id, target_version_id, reason,
                ),
            )
            inserted = cursor.fetchone()
            if inserted is not None:
                marks.append(
                    {
                        "mark_id": str(inserted[0]),
                        "dependency_id": str(dependency_id),
                        "changed_type": changed_type,
                        "previous_version_id": str(previous_version_id),
                        "current_version_id": str(current_version_id),
                        "target_type": target_type,
                        "target_id": target_id,
                        "target_version_id": target_version_id,
                        "reason": reason,
                        "status": "pending",
                        "created_at": _serializable(inserted[1]),
                    }
                )
        return marks

    def _context_card_detail_cursor(self, cursor, card_id: str) -> dict[str, Any] | None:
        cursor.execute(
            """
            SELECT c.context_card_id, c.card_key, c.context_type,
                   v.context_card_version_id, v.version_number, v.title,
                   v.administrator, v.reference_date, v.validity_area, v.status,
                   v.local_concept, v.content, v.source_refs, v.previous_version_id,
                   v.is_frozen, v.created_at, (cc.context_card_version_id = v.context_card_version_id) AS is_current
            FROM context_cards AS c
            JOIN context_card_versions AS v ON v.context_card_id = c.context_card_id
            LEFT JOIN context_card_current AS cc ON cc.context_card_id = c.context_card_id
            WHERE c.context_card_id = %s
            ORDER BY v.version_number
            """,
            (card_id,),
        )
        rows = cursor.fetchall()
        if not rows:
            return None
        history = []
        current = None
        for row in rows:
            version = self._context_card_version_record((row[3], row[0], row[4], row[5], row[6], row[7], row[8], row[9], row[10], row[11], row[12], row[13], row[14], row[15]))
            version["is_current"] = bool(row[16])
            history.append(version)
            if row[16]:
                current = version
        return {
            "card_id": str(rows[0][0]),
            "card_key": rows[0][1],
            "context_type": rows[0][2],
            "label": CONTEXT_LABELS[rows[0][2]],
            "current": current,
            "history": history,
            "change_history": self._context_change_history_cursor(cursor, "card", str(rows[0][0])),
        }

    @staticmethod
    def _context_change_history_cursor(cursor, subject_type: str, subject_id: str) -> list[dict[str, Any]]:
        cursor.execute(
            """
            SELECT change_id, action, previous_version_id, current_version_id,
                   changed_by, reason, created_at
            FROM context_change_history
            WHERE subject_type = %s AND subject_id = %s
            ORDER BY created_at, change_id
            """,
            (subject_type, subject_id),
        )
        return [
            {
                "change_id": str(row[0]),
                "action": row[1],
                "previous_version_id": str(row[2]) if row[2] is not None else None,
                "current_version_id": str(row[3]),
                "changed_by": row[4],
                "reason": row[5],
                "created_at": _serializable(row[6]),
            }
            for row in cursor.fetchall()
        ]

    def _context_question_detail_cursor(self, cursor, context_type: str, slot_number: int) -> dict[str, Any] | None:
        cursor.execute(
            """
            SELECT q.question_id, q.question_key, q.context_type, q.slot_number,
                   v.question_version_id, v.version_number, v.text, v.status,
                   v.is_active, v.is_frozen, v.previous_version_id, v.changed_by, v.created_at,
                   (qc.question_version_id = v.question_version_id) AS is_current
            FROM context_questions AS q
            JOIN context_question_versions AS v ON v.question_id = q.question_id
            LEFT JOIN context_question_current AS qc ON qc.question_id = q.question_id
            WHERE q.context_type = %s AND q.slot_number = %s
            ORDER BY v.version_number
            """,
            (context_type, slot_number),
        )
        rows = cursor.fetchall()
        if not rows:
            return None
        history = []
        current = None
        for row in rows:
            version = self._context_question_version_record((row[4], row[0], row[5], row[6], row[7], row[8], row[9], row[10], row[11], row[12]))
            version["is_current"] = bool(row[13])
            history.append(version)
            if row[13]:
                current = version
        return {
            "question_id": str(rows[0][0]),
            "question_key": rows[0][1],
            "context_type": rows[0][2],
            "slot_number": rows[0][3],
            "current": current,
            "history": history,
            "executable": bool(current and current["executable"]),
            "change_history": self._context_change_history_cursor(cursor, "question", str(rows[0][0])),
        }

    def list_context_library(self) -> dict[str, Any]:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cards_by_type = {context_type: [] for context_type in CONTEXT_TYPES}
                cursor.execute("SELECT context_card_id FROM context_cards ORDER BY card_key")
                for (card_id,) in cursor.fetchall():
                    detail = self._context_card_detail_cursor(cursor, str(card_id))
                    if detail is not None:
                        cards_by_type[detail["context_type"]].append(detail)
                questions_by_type = {context_type: [] for context_type in CONTEXT_TYPES}
                for context_type in CONTEXT_TYPES:
                    for slot_number in QUESTION_SLOTS:
                        detail = self._context_question_detail_cursor(cursor, context_type, slot_number)
                        if detail is not None:
                            questions_by_type[context_type].append(detail)
                procedures = self.list_admin_procedures()
                procedure = next((item for item in procedures if item["document_key"] == "context_questions"), None)
                collections = []
                for context_type in CONTEXT_TYPES:
                    cards = cards_by_type[context_type]
                    collections.append(
                        {
                            "context_type": context_type,
                            "label": CONTEXT_LABELS[context_type],
                            "cards": cards,
                            "questions": questions_by_type[context_type],
                            "status": "missing" if not cards else "available",
                            "status_counts": {
                                status: sum(1 for card in cards if card.get("current", {}).get("status") == status)
                                for status in CONTEXT_STATUS
                            },
                        }
                    )
                questions = [
                    question
                    for context_type in CONTEXT_TYPES
                    for question in questions_by_type[context_type]
                ]
            try:
                budget = self.get_execution_overview()["budget"]
            except StorageError:
                budget = {"budget_key": storage_budget.BUDGET_KEY, "limit_eur": "5.000000", "note": "Budgetregister niet beschikbaar."}
            return {
                "status": "ready",
                "collections": collections,
                "questions": questions,
                "procedure": procedure,
                "budget": budget,
                "boundary": "Context is geen bronfeit, eventbewijs, claim, RVO-advies of instrumentfit.",
                "model_calls": 0,
            }
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De contextbibliotheek kon niet worden gelezen.") from error

    def _context_question_by_key(self, context_type: str, slot_number: int) -> tuple[str, str] | None:
        validate_context_type(context_type)
        if slot_number not in QUESTION_SLOTS:
            raise StorageValidationError("Een contextsoort heeft precies vraagplaats 1, 2 en 3.")
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT question_id, question_key FROM context_questions WHERE context_type = %s AND slot_number = %s", (context_type, slot_number))
            row = cursor.fetchone()
            return (str(row[0]), row[1]) if row else None

    def save_context_question_version(self, context_type: str, slot_number: int, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise StorageValidationError("Een contextvraagversie moet een object zijn.")
        try:
            context_type = validate_context_type(context_type)
            question_ref = self._context_question_by_key(context_type, slot_number)
        except ValueError as error:
            raise StorageValidationError(str(error)) from error
        if question_ref is None:
            raise StorageValidationError("Contextvraagplaats niet gevonden.")
        text = payload.get("text", QUESTION_PLACEHOLDER)
        if not isinstance(text, str):
            raise StorageValidationError("Vraagtekst moet tekst zijn.")
        text = text.strip() or QUESTION_PLACEHOLDER
        question_uuid = question_ref[0]
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute("SELECT c.question_version_id, v.version_number, v.is_active FROM context_question_current AS c JOIN context_question_versions AS v ON v.question_version_id = c.question_version_id WHERE c.question_id = %s FOR UPDATE", (question_uuid,))
                    current = cursor.fetchone()
                    if current is None:
                        raise StorageError("De contextvraag heeft geen actuele versie.")
                    expected = payload.get("expected_version_id")
                    if expected is not None and str(expected) != str(current[0]):
                        raise StorageConflictError("Vraagversieconflict: de vraag is sinds lezen gewijzigd.")
                    cursor.execute(
                        "SELECT version_number FROM context_question_versions WHERE question_id = %s ORDER BY version_number DESC LIMIT 1 FOR UPDATE",
                        (question_uuid,),
                    )
                    highest_version = cursor.fetchone()
                    if highest_version is None:
                        raise StorageError("De contextvraag heeft geen versiehistorie.")
                    version_id = str(uuid4())
                    status = context_question_status(text)
                    active = payload.get("active", current[2])
                    if not isinstance(active, bool):
                        raise StorageValidationError("active moet waar of onwaar zijn.")
                    cursor.execute(
                        "INSERT INTO context_question_versions(question_version_id, question_id, version_number, text, status, is_active, is_frozen, previous_version_id, changed_by) VALUES (%s, %s, %s, %s, %s, %s, FALSE, %s, %s)",
                        (version_id, question_uuid, highest_version[0] + 1, text, status, active, current[0], str(payload.get("changed_by") or "beheerder")),
                    )
                    cursor.execute("UPDATE context_question_current SET question_version_id = %s WHERE question_id = %s", (version_id, question_uuid))
                    marks = self._mark_context_reassessment_cursor(cursor, "question", str(current[0]), version_id, "Contextvraag gewijzigd sinds gebruikte versie.")
                    cursor.execute("INSERT INTO context_change_history(change_id, subject_type, subject_id, action, previous_version_id, current_version_id, changed_by, reason) VALUES (%s, 'question', %s, 'edit', %s, %s, %s, %s)", (str(uuid4()), question_uuid, current[0], version_id, str(payload.get("changed_by") or "beheerder"), str(payload.get("change_reason") or "Nieuwe contextvraagversie opgeslagen.")))
            except (StorageValidationError, StorageConflictError):
                raise
            except Exception as error:
                raise StorageError("De nieuwe contextvraagversie kon niet atomair worden opgeslagen.") from error
        with self._connect() as connection, connection.cursor() as cursor:
            result = self._context_question_detail_cursor(cursor, context_type, slot_number)
        return {"status": "stored", **result, "reassessment_marks": marks, "model_calls": 0}

    def freeze_context_question_version(self, context_type: str, slot_number: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._switch_context_question_version(context_type, slot_number, payload, "freeze")

    def rollback_context_question_version(self, context_type: str, slot_number: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._switch_context_question_version(context_type, slot_number, payload, "rollback")

    def _switch_context_question_version(self, context_type: str, slot_number: int, payload: dict[str, Any], action: str) -> dict[str, Any]:
        try:
            context_type = validate_context_type(context_type)
            target_id = str(UUID(str(payload.get("version_id"))))
        except (ValueError, TypeError, AttributeError) as error:
            raise StorageValidationError("Gebruik een geldige contextvraag- en versie-ID.") from error
        question_ref = self._context_question_by_key(context_type, slot_number)
        if question_ref is None:
            raise StorageValidationError("Contextvraagplaats niet gevonden.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute("SELECT question_version_id FROM context_question_current WHERE question_id = %s FOR UPDATE", (question_ref[0],))
                    current = cursor.fetchone()
                    if current is None:
                        raise StorageValidationError("Contextvraagplaats niet gevonden.")
                    expected = payload.get("expected_current_version_id")
                    if expected is not None and str(expected) != str(current[0]):
                        raise StorageConflictError("Vraagversieconflict: de actieve vraagversie is sinds lezen gewijzigd.")
                    cursor.execute("SELECT question_version_id FROM context_question_versions WHERE question_id = %s AND question_version_id = %s", (question_ref[0], target_id))
                    if cursor.fetchone() is None:
                        raise StorageValidationError("De gekozen contextvraagversie bestaat niet.")
                    if action == "freeze":
                        cursor.execute("UPDATE context_question_versions SET is_frozen = TRUE WHERE question_version_id = %s", (target_id,))
                    if str(current[0]) != target_id:
                        cursor.execute("UPDATE context_question_current SET question_version_id = %s WHERE question_id = %s", (target_id, question_ref[0]))
                    changed_by = str(payload.get("changed_by") or "beheerder")
                    reason = str(payload.get("reason") or ("Contextvraagversie bevroren." if action == "freeze" else "Contextvraagversie teruggezet."))
                    marks = self._mark_context_reassessment_cursor(cursor, "question", str(current[0]), target_id, reason)
                    cursor.execute("INSERT INTO context_change_history(change_id, subject_type, subject_id, action, previous_version_id, current_version_id, changed_by, reason) VALUES (%s, 'question', %s, %s, %s, %s, %s, %s)", (str(uuid4()), question_ref[0], action, current[0], target_id, changed_by, reason))
            except (StorageValidationError, StorageConflictError):
                raise
            except Exception as error:
                raise StorageError("De contextvraagactie kon niet atomair worden opgeslagen.") from error
        with self._connect() as connection, connection.cursor() as cursor:
            result = self._context_question_detail_cursor(cursor, context_type, slot_number)
        return {"status": "frozen" if action == "freeze" else "rolled_back", **result, "reassessment_marks": marks, "model_calls": 0}
