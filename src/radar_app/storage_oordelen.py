"""Opslag van het oordeel van de specialist op Onder de radar, strook 3: nieuw voor mij, ken ik al of ruis.
Ieder oordeel is een nieuwe versie; eerdere versies blijven staan."""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from .storage_core import StorageValidationError

OORDELEN = {"nieuw", "bekend", "ruis"}
_KOLOMMEN = "version_id, subject_key, version_number, oordeel, changed_by, created_at"


def _rij(row: tuple) -> dict[str, Any]:
    item = dict(zip([k.strip() for k in _KOLOMMEN.split(",")], row))
    item["version_id"] = str(item["version_id"])
    item["created_at"] = item["created_at"].isoformat() if item["created_at"] else None
    return item


class RadarOordeelStoreMixin:
    def current_radar_oordelen(self) -> dict[str, dict[str, Any]]:
        """Het nieuwste oordeel per kaartje. Een ingetrokken oordeel telt niet."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"SELECT DISTINCT ON (subject_key) {_KOLOMMEN} FROM radar_oordelen ORDER BY subject_key, version_number DESC")
            return {row[1]: _rij(row) for row in cursor.fetchall() if row[3] is not None}

    def save_radar_oordeel(self, subject_key: str, oordeel: str | None, changed_by: str = "medewerker") -> dict[str, Any]:
        if oordeel is not None and oordeel not in OORDELEN:
            raise StorageValidationError("Ongeldig oordeel.")
        if not str(subject_key or "").strip():
            raise StorageValidationError("Een oordeel hoort bij een kaartje.")
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT COALESCE(MAX(version_number), 0) FROM radar_oordelen WHERE subject_key = %s", (subject_key,))
            number = cursor.fetchone()[0] + 1
            version_id = str(uuid4())
            cursor.execute("INSERT INTO radar_oordelen(version_id, subject_key, version_number, oordeel, changed_by) VALUES (%s, %s, %s, %s, %s)",
                           (version_id, subject_key, number, oordeel, str(changed_by)[:120]))
            cursor.execute(f"SELECT {_KOLOMMEN} FROM radar_oordelen WHERE version_id = %s", (version_id,))
            return _rij(cursor.fetchone())
