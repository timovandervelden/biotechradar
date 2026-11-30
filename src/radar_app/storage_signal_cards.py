"""Signaalkaarten: extractieruns, pogingen, deelinvoer en leesroutes.

Deel van `ResearchStore`; gebruikt de verbinding en het schrijfslot daarvan.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from uuid import uuid4

from . import storage_budget
from .inhoud_op_kaart import met_inhoud
from .signaalkaart_contract import extraction_fingerprint
from .storage_core import StorageError, StorageValidationError, StorageBudgetError, _json_value, _serializable


class SignalCardStoreMixin:
    def get_successful_signal_card(self, fingerprint: str) -> dict[str, Any] | None:
        """Lees een identieke geslaagde kaart zonder een modelcall te starten."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT run_id, result_payload
                    FROM signal_card_runs
                    WHERE extraction_fingerprint = %s AND status = 'succeeded'
                    LIMIT 1
                    """,
                    (fingerprint,),
                )
                row = cursor.fetchone()
                if row is None:
                    return None
                return {"run_id": str(row[0]), "card": _json_value(row[1])}
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De eerdere signaalkaart kon niet worden gelezen.") from error

    def find_signal_card_run(self, frozen_input: dict) -> dict | None:
        """Vergelijk ook historische runs van vóór de normalisatie van de sleutel."""
        fingerprint = extraction_fingerprint(frozen_input)
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("""SELECT run_id, status, frozen_input, result_payload, error FROM signal_card_runs
                                  WHERE source_version_id = %s ORDER BY (status = 'succeeded') DESC, created_at""",
                               (frozen_input["source_version_id"],))
                for row in cursor.fetchall():
                    if extraction_fingerprint(_json_value(row[2])) == fingerprint:
                        return {"run_id": str(row[0]), "status": row[1], "card": _json_value(row[3]), "error": row[4]}
            return None
        except Exception as error:
            raise StorageError("Eerdere extractie-invoer kon niet worden vergeleken.") from error

    def start_signal_card_run(self, frozen_input: dict[str, Any], fingerprint: str, reservation_eur: Decimal, *, chunk_index: int | None = None) -> dict[str, Any]:
        """Reserveer budget en leg run plus poging atomair vast vóór transport."""
        if reservation_eur < 0:
            raise StorageValidationError("Een budgetreservering mag niet negatief zijn.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT run_id, status, result_payload FROM signal_card_runs WHERE extraction_fingerprint = %s FOR UPDATE",
                        (fingerprint,),
                    )
                    existing = cursor.fetchone()
                    if existing is not None:
                        if existing[1] == "succeeded":
                            return {"status": "reused", "result": {"run_id": str(existing[0]), "card": _json_value(existing[2])}}
                        if existing[1] == "running":
                            return {"status": "running", "run_id": str(existing[0])}
                        return {"status": existing[1], "run_id": str(existing[0])}
                    run_id = str(uuid4())
                    cursor.execute(
                        """
                        INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input)
                        VALUES (%s, %s, %s, 'running', %s::jsonb)
                        """,
                        (run_id, frozen_input["source_version_id"], fingerprint, json.dumps(frozen_input, ensure_ascii=False)),
                    )
                    attempt_id = storage_budget.open_attempt(
                        cursor, "signal_card", run_id, reservation_eur,
                        "De conservatieve reservering overschrijdt het resterende gezamenlijke budget van €5.",
                        attempt_number=1, chunk_index=chunk_index,
                    )
                    return {"status": "started", "run_id": run_id, "attempt_id": attempt_id}
            except StorageValidationError:
                raise
            except StorageError:
                raise
            except Exception as error:
                raise StorageError("De extractierun en budgetreservering konden niet atomair worden gestart.") from error

    def retry_signal_card_run(self, run_id: str, reservation_eur: Decimal, max_retries: int) -> dict[str, Any]:
        """Reserveer hoogstens één technische herstelpoging met dezelfde bevroren invoer."""
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    final = storage_budget.retry_gate(cursor, "signal_card", run_id, max_retries, unknown_message="Onbekende extractierun.")
                    if final is not None:
                        return final
                    attempt_id = storage_budget.open_attempt(
                        cursor, "signal_card", run_id, reservation_eur,
                        "De reservering voor herstel past niet binnen het gezamenlijke budget van €5.",
                    )
                    cursor.execute("UPDATE signal_card_runs SET status = 'running', raw_response = NULL, result_payload = NULL, error = NULL, updated_at = CURRENT_TIMESTAMP WHERE run_id = %s", (run_id,))
                    return {"status": "started", "run_id": run_id, "attempt_id": attempt_id}
            except StorageValidationError:
                raise
            except StorageError:
                raise
            except Exception as error:
                raise StorageError("De herstelpoging en budgetreservering konden niet atomair worden gestart.") from error

    def save_signal_card_response(self, attempt_id: str, response: Any) -> None:
        """Bewaar het ontvangen antwoord duurzaam vóór validatie en kaartopslag."""
        try:
            with self._connect() as connection:
                connection.execute(
                    """INSERT INTO signal_card_responses(attempt_id, raw_response) VALUES (%s, %s::jsonb)
                       ON CONFLICT (attempt_id) DO NOTHING""", (attempt_id, json.dumps(response, ensure_ascii=False)))
        except Exception as error:
            raise StorageError("Het modelantwoord kon niet duurzaam worden opgeslagen; de reservering blijft staan.") from error

    def finish_signal_card_run(self, run_id: str, attempt_id: str, **values: Any) -> dict[str, Any]:
        """Sluit een poging af en schrijf een geslaagde kaart met voorstellen atomair."""
        status = values.get("status")
        if status not in {"succeeded", "invalid", "uncertain", "blocked"}:
            raise StorageValidationError("Ongeldige status voor een extractiepoging.")
        actual_decimal, cost_status = storage_budget.cost_values(values)
        revalidate_saved = values.get("revalidate_saved") is True
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    attempt = storage_budget.lock_attempt(cursor, "signal_card", run_id, attempt_id)
                    if attempt is None:
                        raise StorageValidationError("Onbekende extractiepoging.")
                    if attempt[1] != "running" and not (revalidate_saved and attempt[1] == "invalid" and status == "succeeded"):
                        raise StorageValidationError("Deze poging is al afgesloten; kosten worden niet opnieuw verrekend.")
                    if not revalidate_saved:
                        storage_budget.settle_attempt(cursor, attempt[0], status, actual_decimal, cost_status)
                    raw_response = values.get("raw_response")
                    result = values.get("result")
                    if status == "succeeded":
                        if not isinstance(result, dict) or not result.get("signal_card_id"):
                            raise StorageValidationError("Een geslaagde extractie mist een signaalkaart.")
                        cursor.execute(
                            """
                            INSERT INTO signal_card_versions(signal_card_id, run_id, source_version_id, extraction_fingerprint, version_number, payload)
                            SELECT %s, r.run_id, r.source_version_id, r.extraction_fingerprint, 1, %s::jsonb
                            FROM signal_card_runs AS r WHERE r.run_id = %s
                            ON CONFLICT (extraction_fingerprint) DO NOTHING
                            """,
                            (result["signal_card_id"], json.dumps(result, ensure_ascii=False), run_id),
                        )
                        self._persist_entity_projection_cursor(cursor, result)
                        cursor.execute("SELECT frozen_input FROM signal_card_runs WHERE run_id = %s", (run_id,))
                        frozen = _json_value(cursor.fetchone()[0])
                        original_ai_version = json.dumps({key: frozen.get(key) for key in ("model", "prompt", "procedure", "schema_version")}, ensure_ascii=False)
                        for proposal_type, items, key in (
                            ("claim", result.get("claims", []), "proposal_id"),
                            ("event_mention", result.get("event_mentions", []), "proposal_id"),
                            ("object_mention", result.get("object_mentions", []), "mention_id"),
                        ):
                            for item in items:
                                proposal_id = item.get(key)
                                if proposal_id:
                                    cursor.execute(
                                        """
                                        INSERT INTO extraction_proposals(proposal_id, signal_card_id, proposal_type, original_ai_version, payload)
                                        VALUES (%s, %s, %s, %s::jsonb, %s::jsonb)
                                        ON CONFLICT (proposal_id) DO NOTHING
                                        """,
                                        (proposal_id, result["signal_card_id"], proposal_type, original_ai_version, json.dumps(item, ensure_ascii=False)),
                                    )
                    if not revalidate_saved:
                        storage_budget.record_attempt(cursor, "signal_card", attempt_id, status=status, actual=actual_decimal,
                                                    cost_status=cost_status, raw_response=raw_response, error=values.get("error"))
                    cursor.execute(
                        """
                        UPDATE signal_card_runs
                        SET status = %s, result_payload = %s::jsonb, raw_response = %s::jsonb, error = %s, updated_at = CURRENT_TIMESTAMP
                        WHERE run_id = %s
                        """,
                        (status, json.dumps(result, ensure_ascii=False) if result is not None else None, json.dumps(raw_response, ensure_ascii=False) if raw_response is not None else None, values.get("error"), run_id),
                    )
                    return {"run_id": run_id, "status": status, "card": result}
            except StorageValidationError:
                raise
            except StorageError:
                raise
            except Exception as error:
                raise StorageError("De extractiepoging kon niet atomair worden afgerond.") from error

    def finish_revalidated_signal_card_run(self, run_id: str, attempt_id: str, *, result: dict[str, Any], raw_response: Any) -> dict[str, Any]:
        """Sla een eerder ontvangen, opnieuw geldig bevonden antwoord op zonder kosten opnieuw te boeken."""
        return self.finish_signal_card_run(
            run_id,
            attempt_id,
            status="succeeded",
            result=result,
            raw_response=raw_response,
            cost_status="known",
            revalidate_saved=True,
        )

    def list_signal_cards(self, limit: int = 50) -> list[dict[str, Any]]:
        """Lees geslaagde signaalkaarten voor de reviewbare startpagina."""
        if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 100:
            raise StorageValidationError("Kies een limiet tussen 1 en 100 signaalkaarten.")
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT run_id, source_version_id, status, result_payload, created_at, updated_at
                    FROM signal_card_runs
                    WHERE status = 'succeeded' AND result_payload IS NOT NULL
                    ORDER BY created_at DESC, run_id DESC
                    LIMIT %s
                    """,
                    (limit,),
                )
                cards = []
                for row in cursor.fetchall():
                    original = _json_value(row[3])
                    card_id = original.get("signal_card_id") if isinstance(original, dict) else None
                    review = self._latest_review_subject_version_cursor(cursor, "signal_card", str(card_id)) if card_id else None
                    review_records = self._review_records_cursor(cursor, "signal_card", str(card_id)) if card_id else []
                    inhoud = self._inhoud_cursor(cursor, [str(card_id)]).get(str(card_id)) if card_id else None
                    original = met_inhoud(original, inhoud)
                    cards.append({
                        "run_id": str(row[0]),
                        "source_version_id": str(row[1]),
                        "status": row[2],
                        "card": original,
                        "current_input": met_inhoud(review["content"], inhoud, gecorrigeerd=True) if review else original,
                        "current_input_version_id": review["version_id"] if review else card_id,
                        "review_version": review,
                        "review": review_records[-1] if review_records else None,
                        "created_at": _serializable(row[4]),
                        "updated_at": _serializable(row[5]),
                    })
                return cards
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De opgeslagen signaalkaarten konden niet worden gelezen.") from error

    def get_signal_card_run(self, run_id: str) -> dict[str, Any] | None:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT run_id, source_version_id, extraction_fingerprint, status, frozen_input, result_payload, raw_response, error, created_at, updated_at
                    FROM signal_card_runs WHERE run_id = %s
                    """,
                    (run_id,),
                )
                run = cursor.fetchone()
                if run is None:
                    return None
                cursor.execute(
                    """
                    SELECT attempt_id, attempt_number, status, reserved_eur, actual_cost_eur, cost_status, error, created_at, updated_at
                    FROM signal_card_attempts WHERE run_id = %s ORDER BY attempt_number
                    """,
                    (run_id,),
                )
                attempt_rows = cursor.fetchall()
                attempts = [dict(zip(("attempt_id", "attempt_number", "status", "reserved_eur", "actual_cost_eur",
                                      "cost_status", "error", "created_at", "updated_at"),
                                     (_serializable(value) for value in row))) for row in attempt_rows]
                attempt = attempt_rows[-1] if attempt_rows else None
                saved_response = None
                if attempt:
                    cursor.execute("SELECT raw_response FROM signal_card_responses WHERE attempt_id = %s", (attempt[0],))
                    saved_response = cursor.fetchone()
                card = _json_value(run[5]) if run[5] is not None else None
                card_id = card.get("signal_card_id") if isinstance(card, dict) else None
                card_review = self._latest_review_subject_version_cursor(cursor, "signal_card", str(card_id)) if card_id else None
                review_records = self._review_records_cursor(cursor, "signal_card", str(card_id)) if card_id else []
                inhoud = self._inhoud_cursor(cursor, [str(card_id)]).get(str(card_id)) if card_id else None
                card = met_inhoud(card, inhoud)
                return {
                    "run_id": str(run[0]),
                    "source_version_id": str(run[1]),
                    "extraction_fingerprint": run[2],
                    "status": run[3],
                    "frozen_input": _json_value(run[4]),
                    "card": card,
                    "current_input": met_inhoud(card_review["content"], inhoud, gecorrigeerd=True) if card_review else card,
                    "current_input_version_id": card_review["version_id"] if card_review else card_id,
                    "review_version": card_review,
                    "review": review_records[-1] if review_records else None,
                    # Psycopg heeft JSONB al gedecodeerd; tekst en JSON-null zijn ook antwoorden.
                    "raw_response": saved_response[0] if saved_response is not None else run[6],
                    "response_saved": saved_response is not None or run[6] is not None,
                    "error": run[7],
                    "attempt": attempts[-1] if attempts else None,
                    "attempts": attempts,
                    "created_at": _serializable(run[8]),
                    "updated_at": _serializable(run[9]),
                }
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De extractierun kon niet worden gelezen.") from error

    # RADAR-09: versiegebonden inspectie en menselijke beoordeling. Deze
    # route schrijft alleen de eigen reviewopslag en gebruikt nooit het model.
    def set_signal_card_chunk_index(self, run_id: str, attempt_id: str, chunk_index: int) -> None:
        if not isinstance(chunk_index, int) or chunk_index < 0:
            raise StorageValidationError("Ongeldige deelinvoerindex.")
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("UPDATE signal_card_attempts SET chunk_index = %s WHERE run_id = %s AND attempt_id = %s AND status = 'running'",
                               (chunk_index, run_id, attempt_id))
                if cursor.rowcount != 1:
                    raise StorageValidationError("De deelinvoerpoging ontbreekt of is al afgesloten.")
        except StorageValidationError:
            raise
        except Exception as error:
            raise StorageError("De deelinvoerindex kon niet worden opgeslagen.") from error

    def start_signal_card_chunk_attempt(self, run_id: str, chunk_index: int, reservation_eur: Decimal, max_retries: int) -> dict[str, Any]:
        """Reserveer atomair een poging voor één stuk van een logische kaart."""
        if not isinstance(chunk_index, int) or chunk_index < 0 or reservation_eur < 0:
            raise StorageValidationError("Ongeldige deelinvoerreservering.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    cursor.execute("SELECT status FROM signal_card_runs WHERE run_id = %s FOR UPDATE", (run_id,))
                    run = cursor.fetchone()
                    if run is None:
                        raise StorageValidationError("Onbekende extractierun.")
                    cursor.execute("SELECT status FROM signal_card_attempts WHERE run_id = %s AND chunk_index = %s ORDER BY attempt_number", (run_id, chunk_index))
                    statuses = [row[0] for row in cursor.fetchall()]
                    if "succeeded" in statuses:
                        return {"status": "succeeded", "run_id": run_id}
                    if "running" in statuses:
                        return {"status": "running", "run_id": run_id}
                    if len(statuses) >= max_retries + 1:
                        return {"status": "blocked", "run_id": run_id}
                    attempt_id = storage_budget.open_attempt(cursor, "signal_card", run_id, reservation_eur,
                                                           "De reservering voor deze deelinvoer past niet binnen het gezamenlijke budget van €5.",
                                                           chunk_index=chunk_index)
                    cursor.execute("UPDATE signal_card_runs SET status = 'running', error = NULL, updated_at = CURRENT_TIMESTAMP WHERE run_id = %s", (run_id,))
                    return {"status": "started", "run_id": run_id, "attempt_id": attempt_id}
            except (StorageValidationError, StorageBudgetError, StorageError):
                raise
            except Exception as error:
                raise StorageError("De deelinvoer en kostenreservering konden niet atomair worden gestart.") from error

    def finish_signal_card_chunk_attempt(self, run_id: str, attempt_id: str, *, status: str, raw_response: Any = None,
                                         actual_cost_eur: Decimal | None = None, cost_status: str = "unknown",
                                         error: str | None = None) -> None:
        """Boek een deelinvoer af; de logische run blijft open na succes."""
        if status not in {"succeeded", "invalid", "uncertain", "blocked"}:
            raise StorageValidationError("Ongeldige status voor een deelinvoer.")
        actual = Decimal(str(actual_cost_eur)) if actual_cost_eur is not None else None
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    attempt = storage_budget.lock_attempt(cursor, "signal_card", run_id, attempt_id)
                    if attempt is None or attempt[1] != "running":
                        raise StorageValidationError("De deelinvoerpoging ontbreekt of is al afgesloten.")
                    storage_budget.settle_attempt(cursor, attempt[0], status, actual, cost_status)
                    storage_budget.record_attempt(cursor, "signal_card", attempt_id, status=status, actual=actual, cost_status=cost_status,
                                                raw_response=raw_response, error=error)
                    encoded = json.dumps(raw_response, ensure_ascii=False) if raw_response is not None else None
                    if encoded is not None:
                        cursor.execute("INSERT INTO signal_card_responses(attempt_id, raw_response) VALUES (%s, %s::jsonb) ON CONFLICT (attempt_id) DO UPDATE SET raw_response = EXCLUDED.raw_response", (attempt_id, encoded))
                    if status != "succeeded":
                        cursor.execute("UPDATE signal_card_runs SET status = %s, error = %s, updated_at = CURRENT_TIMESTAMP WHERE run_id = %s", (status, error, run_id))
            except (StorageValidationError, StorageError):
                raise
            except Exception as error:
                raise StorageError("De deelinvoer kon niet atomair worden afgerond.") from error

    def get_signal_card_chunk_attempts(self, run_id: str) -> list[dict[str, Any]]:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT a.attempt_id, a.chunk_index, a.status, a.error, COALESCE(r.raw_response, a.raw_response) FROM signal_card_attempts a LEFT JOIN signal_card_responses r ON r.attempt_id = a.attempt_id WHERE a.run_id = %s AND a.chunk_index IS NOT NULL ORDER BY a.attempt_number", (run_id,))
                return [{"attempt_id": str(row[0]), "chunk_index": row[1], "status": row[2], "error": row[3], "raw_response": _json_value(row[4])} for row in cursor.fetchall()]
        except Exception as error:
            raise StorageError("De opgeslagen deelinvoerresultaten konden niet worden gelezen.") from error

    def get_signal_card_attempt_response(self, attempt_id: str) -> Any:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT raw_response FROM signal_card_responses WHERE attempt_id = %s", (attempt_id,))
                row = cursor.fetchone()
                return _json_value(row[0]) if row else None
        except Exception as error:
            raise StorageError("Het opgeslagen deelinvoerantwoord kon niet worden gelezen.") from error

    def update_signal_card_run_frozen_input(self, run_id: str, frozen_input: dict[str, Any]) -> None:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("UPDATE signal_card_runs SET frozen_input = %s::jsonb, updated_at = CURRENT_TIMESTAMP WHERE run_id = %s AND status <> 'succeeded'",
                               (json.dumps(frozen_input, ensure_ascii=False), run_id))
                if cursor.rowcount != 1:
                    raise StorageValidationError("De bevroren run ontbreekt of is al afgerond.")
        except StorageValidationError:
            raise
        except Exception as error:
            raise StorageError("De bevroren deelinvoer kon niet worden opgeslagen.") from error

    def _inhoud_cursor(self, cursor, card_ids: list[str]) -> dict[str, dict[str, Any]]:
        """De nieuwste geslaagde inhoud per kaart (tabel signal_inhoud_runs)."""
        if not card_ids:
            return {}
        cursor.execute(
            """SELECT DISTINCT ON (signal_card_id) signal_card_id, result_payload FROM signal_inhoud_runs
               WHERE status = 'succeeded' AND signal_card_id = ANY(%s) ORDER BY signal_card_id, created_at DESC""",
            (sorted(set(card_ids)),),
        )
        return {row[0]: _json_value(row[1]) for row in cursor.fetchall()}

    def signal_inhoud_for_cards(self, card_ids: list[str]) -> dict[str, dict[str, Any]]:
        with self._connect() as connection, connection.cursor() as cursor:
            return self._inhoud_cursor(cursor, card_ids)

    def _cards_by_id_cursor(self, cursor, card_ids: set[str]) -> dict[str, dict[str, Any]]:
        if not card_ids:
            return {}
        cursor.execute("SELECT signal_card_id, payload FROM signal_card_versions WHERE signal_card_id = ANY(%s)", (sorted(card_ids),))
        cards = {row[0]: _json_value(row[1]) for row in cursor.fetchall()}
        missing = sorted(card_ids - set(cards))
        if missing:
            cursor.execute(
                """SELECT DISTINCT ON (result_payload ->> 'signal_card_id') result_payload ->> 'signal_card_id', result_payload
                   FROM signal_card_runs WHERE status = 'succeeded' AND result_payload ->> 'signal_card_id' = ANY(%s)
                   ORDER BY result_payload ->> 'signal_card_id', created_at DESC""",
                (missing,),
            )
            cards.update({row[0]: _json_value(row[1]) for row in cursor.fetchall()})
        cursor.execute(
            """SELECT DISTINCT ON (subject_id) subject_id, content FROM review_subject_versions
               WHERE subject_type = 'signal_card' AND subject_id = ANY(%s) ORDER BY subject_id, version_number DESC""",
            (sorted(cards),),
        )
        gecorrigeerd = {row[0]: _json_value(row[1]) for row in cursor.fetchall()}
        inhoud = self._inhoud_cursor(cursor, list(cards))
        return {card_id: met_inhoud(gecorrigeerd.get(card_id, card), inhoud.get(card_id), gecorrigeerd=card_id in gecorrigeerd)
                for card_id, card in cards.items()}
