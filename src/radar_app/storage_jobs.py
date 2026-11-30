"""Achtergrondtaken in de database: één actieve taak per soort, ook tussen processen, en een status die een herstart overleeft."""

from __future__ import annotations

import json
from typing import Any

from .statussen import JobStatus
from .storage_core import StorageError, _json_value, _serializable

# Een lopende taak schrijft iedere HEARTBEAT_SECONDS een teken van leven. Zonder teken van leven
# binnen STALE_SECONDS is de taak afgebroken (bijvoorbeeld door een herstart) en komt de soort weer vrij.
HEARTBEAT_SECONDS = 5
STALE_SECONDS = 120
INTERRUPTED_ERROR = "Taak afgebroken: geen teken van leven meer, bijvoorbeeld door een herstart van de server."

_EXPIRE_STALE = f"""UPDATE background_jobs SET status = 'failed', error = %s, finished_at = CURRENT_TIMESTAMP
    WHERE status IN ('queued', 'running') AND heartbeat_at < CURRENT_TIMESTAMP - INTERVAL '{STALE_SECONDS} seconds'"""


class JobStoreMixin:
    """Schrijft buiten de _writer_lock: een lange schrijfactie elders mag de heartbeat niet ophouden."""

    def _job_connection(self):
        connection = self._open_connection()
        connection.autocommit = True
        return connection

    def claim_job(self, job_id: str, kind: str) -> str:
        """Leg een nieuwe taak vast. Uitkomst: 'claimed', 'active' (deze taak loopt al) of 'busy' (een andere taak van deze soort loopt)."""
        from psycopg.errors import UniqueViolation

        try:
            with self._job_connection() as connection:
                connection.execute(_EXPIRE_STALE, (INTERRUPTED_ERROR,))
                try:
                    claimed = connection.execute(
                        """INSERT INTO background_jobs(job_id, kind, status) VALUES (%s, %s, 'queued')
                           ON CONFLICT (job_id) DO UPDATE SET kind = EXCLUDED.kind, status = 'queued', progress = DEFAULT,
                               result = NULL, error = NULL, heartbeat_at = CURRENT_TIMESTAMP,
                               created_at = CURRENT_TIMESTAMP, finished_at = NULL
                           WHERE background_jobs.status NOT IN ('queued', 'running')
                           RETURNING job_id""",
                        (job_id, kind),
                    ).fetchone()
                except UniqueViolation:
                    return "busy"
                return "claimed" if claimed else "active"
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("Het takenjournaal is niet beschikbaar.") from error

    def update_job(self, job_id: str, *, status: JobStatus | None = None, progress: dict[str, int] | None = None) -> None:
        """Teken van leven, met optioneel een nieuwe status of voortgang."""
        self._write_job(
            """UPDATE background_jobs SET heartbeat_at = CURRENT_TIMESTAMP,
                   status = COALESCE(%s, status), progress = COALESCE(%s::jsonb, progress)
               WHERE job_id = %s AND status IN ('queued', 'running')""",
            (status, json.dumps(progress) if progress is not None else None, job_id),
        )

    def finish_job(self, job_id: str, status: JobStatus, *, progress: dict[str, int] | None = None,
                   result: Any = None, error: str | None = None) -> None:
        if status not in (JobStatus.SUCCEEDED, JobStatus.FAILED):
            raise ValueError(f"Een taak eindigt als succeeded of failed, niet als {status}.")
        self._write_job(
            """UPDATE background_jobs SET status = %s, progress = COALESCE(%s::jsonb, progress), result = %s::jsonb,
                   error = %s, heartbeat_at = CURRENT_TIMESTAMP, finished_at = CURRENT_TIMESTAMP
               WHERE job_id = %s""",
            (status, json.dumps(progress) if progress is not None else None, json.dumps(result, default=_serializable), error, job_id),
        )

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        try:
            with self._job_connection() as connection:
                connection.execute(_EXPIRE_STALE, (INTERRUPTED_ERROR,))
                row = connection.execute(
                    "SELECT job_id, kind, status, progress, result, error FROM background_jobs WHERE job_id = %s", (job_id,),
                ).fetchone()
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("Het takenjournaal is niet beschikbaar.") from error
        if row is None:
            return None
        return {"job_id": row[0], "kind": row[1], "status": row[2], "progress": _json_value(row[3]),
                "result": _json_value(row[4]), "error": row[5]}

    def _write_job(self, sql: str, params: tuple) -> None:
        try:
            with self._job_connection() as connection:
                connection.execute(sql, params)
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("Het takenjournaal is niet beschikbaar.") from error
