"""Opslag van de runs van AI-stappen: start, afsluiting en lijst per procedure, en de gemeten tijd en tokens per model.

De stappen inhoud, plaatsing, beschrijving, duiding en summary bewaren hier hun runs: de bevroren invoer bij de start,
het antwoord, het gebruik en de kosten bij de afsluiting.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from .statussen import AiRunStatus
from .storage_core import StorageError, StorageValidationError, _dumps, _json_value, _serializable


AI_RUN_TABLES = {"baseline_synthesis_runs", "signal_inhoud_runs", "signal_placement_runs"}


class AiRunStoreMixin:
    """Schrijft een run bij de start en bij de afsluiting, en leest runs terug."""

    def start_ai_run(self, table: str, run_id: str, frozen: dict[str, Any]) -> None:
        if table not in AI_RUN_TABLES:
            raise StorageValidationError("Onbekende runtabel.")
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"INSERT INTO {table}(run_id, status, frozen_input) VALUES (%s, 'running', %s::jsonb)", (run_id, _dumps(frozen)))

    def finish_ai_run(self, table: str, run_id: str, status: AiRunStatus, *, result: Any = None, raw_response: Any = None,
                      usage: Any = None, cost: Decimal | None = None, error: str | None = None) -> None:
        if table not in AI_RUN_TABLES:
            raise StorageValidationError("Onbekende runtabel.")
        if status is AiRunStatus.RUNNING:
            raise StorageValidationError("Een run sluit af met een eindstatus, niet met running.")
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""UPDATE {table} SET status = %s, result_payload = %s::jsonb, raw_response = %s::jsonb, usage = %s::jsonb,
                        cost_eur = %s, error = %s, updated_at = CURRENT_TIMESTAMP WHERE run_id = %s AND status = 'running'""",
                (status, _dumps(result) if result is not None else None, _dumps(raw_response) if raw_response is not None else None,
                 _dumps(usage) if usage is not None else None, cost, error, run_id),
            )
            if cursor.rowcount != 1:
                raise StorageValidationError("De run is al afgerond of bestaat niet.")

    def list_ai_runs(self, table: str, procedure_key: str, baseline_id: str | None, *, limit: int = 20) -> list[dict[str, Any]]:
        """Runs van één procedure, over één ontwikkeling of zonder `baseline_id` alle, nieuwste eerst, met de instructie die het model kreeg."""
        if table not in AI_RUN_TABLES:
            raise StorageValidationError("Onbekende runtabel.")
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""SELECT run_id, status, frozen_input -> 'procedure' ->> 'fixed_instructions', frozen_input -> 'opdracht',
                           frozen_input -> 'model' ->> 'model_id', result_payload, usage, cost_eur, error, created_at
                    FROM {table}
                    WHERE frozen_input -> 'procedure' ->> 'procedure_key' = %s
                      AND (%s::text IS NULL OR frozen_input -> 'model_input' ->> 'baseline_id' = %s)
                    ORDER BY created_at DESC LIMIT %s""",
                (procedure_key, baseline_id, baseline_id, max(1, min(limit, 100))),
            )
            return [{"run_id": str(r[0]), "status": r[1], "instructie": r[2], "opdracht": _json_value(r[3]), "model_id": r[4],
                     "result": _json_value(r[5]), "usage": _json_value(r[6]), "cost_eur": _serializable(r[7]), "error": r[8],
                     "created_at": _serializable(r[9])} for r in cursor.fetchall()]

    def duiding_model_timings(self) -> list[dict[str, Any]]:
        """Mediane tijd van geslaagde duidingsruns met één modelaanroep (variant A en A'), per model en provider."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT frozen_input -> 'model' ->> 'model_id', frozen_input -> 'model' ->> 'provider_slug', COUNT(*),
                              percentile_cont(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM updated_at - created_at))
                       FROM development_duiding_runs
                       WHERE status = 'succeeded' AND variant IN ('A', 'A2') AND frozen_input -> 'model' ->> 'model_id' IS NOT NULL
                       GROUP BY 1, 2"""
                )
                return [{"model_id": row[0], "provider_slug": row[1], "runs": row[2], "mediaan_seconden": round(float(row[3]), 1)} for row in cursor.fetchall()]
        except Exception as error:
            raise StorageError("De gemeten tijden konden niet worden gelezen.") from error

    def duiding_token_usage(self) -> dict[str, Any]:
        """Mediaan tokens van de taalmodelaanroep in geslaagde duidingsruns, over alle modellen en varianten."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT COUNT(*),
                              percentile_cont(0.5) WITHIN GROUP (ORDER BY (usage ->> 'input_tokens')::numeric),
                              percentile_cont(0.5) WITHIN GROUP (ORDER BY (usage ->> 'output_tokens')::numeric)
                       FROM development_duiding_runs
                       WHERE status = 'succeeded' AND usage ->> 'input_tokens' IS NOT NULL AND usage ->> 'output_tokens' IS NOT NULL"""
                )
                runs, invoer, uitvoer = cursor.fetchone()
        except Exception as error:
            raise StorageError("Het tokengebruik kon niet worden gelezen.") from error
        if not runs:
            return {"runs": 0, "mediaan_invoer": None, "mediaan_uitvoer": None}
        return {"runs": runs, "mediaan_invoer": int(invoer), "mediaan_uitvoer": int(uitvoer)}
