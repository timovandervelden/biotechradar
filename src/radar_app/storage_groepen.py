"""Opslag van besluiten over signaalgroepen (Onder de radar, strook 3). Alleen het menselijke besluit staat hier, met versies;
de groep zelf wordt iedere keer opnieuw uit de signalen berekend."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from .storage_core import StorageValidationError
from .statussen import GROEP_SOORTEN, GROEP_STATUSSEN

_KOLOMMEN = "version_id, group_key, version_number, soort, naam, deelopgave, signal_card_ids, status, baseline_id, changed_by, reason, created_at"


def _rij(row: tuple) -> dict[str, Any]:
    keys = [k.strip() for k in _KOLOMMEN.split(",")]
    item = dict(zip(keys, row))
    item["version_id"] = str(item["version_id"])
    item["created_at"] = item["created_at"].isoformat() if item["created_at"] else None
    if isinstance(item["signal_card_ids"], str):
        item["signal_card_ids"] = json.loads(item["signal_card_ids"])
    return item


class SignalGroupStoreMixin:
    def current_signal_groups(self) -> dict[str, dict[str, Any]]:
        """De nieuwste versie per groep."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"SELECT DISTINCT ON (group_key) {_KOLOMMEN} FROM signal_groups ORDER BY group_key, version_number DESC")
            return {row[1]: _rij(row) for row in cursor.fetchall()}

    def signal_group_history(self, group_key: str) -> list[dict[str, Any]]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"SELECT {_KOLOMMEN} FROM signal_groups WHERE group_key = %s ORDER BY version_number DESC", (group_key,))
            return [_rij(row) for row in cursor.fetchall()]

    def save_signal_group(self, group_key: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Een nieuwe versie van het besluit over een groep. Eerdere versies blijven staan."""
        if payload.get("soort") not in GROEP_SOORTEN or payload.get("status") not in GROEP_STATUSSEN:
            raise StorageValidationError("Ongeldige soort of status voor een groep.")
        ids = [str(c) for c in payload.get("signal_card_ids") or []]
        if not str(group_key or "").strip() or not str(payload.get("naam") or "").strip():
            raise StorageValidationError("Een groep heeft een sleutel en een naam.")
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            if payload.get("baseline_id"):
                cursor.execute("SELECT 1 FROM baseline_developments WHERE baseline_id = %s", (payload["baseline_id"],))
                if cursor.fetchone() is None:
                    raise StorageValidationError("De gekozen ontwikkeling bestaat niet.")
            cursor.execute("SELECT COALESCE(MAX(version_number), 0) FROM signal_groups WHERE group_key = %s", (group_key,))
            number = cursor.fetchone()[0] + 1
            version_id = str(uuid4())
            cursor.execute(
                """INSERT INTO signal_groups(version_id, group_key, version_number, soort, naam, deelopgave, signal_card_ids, status, baseline_id, changed_by, reason)
                   VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)""",
                (version_id, group_key, number, payload["soort"], str(payload["naam"])[:200], payload.get("deelopgave"), json.dumps(ids),
                 payload["status"], payload.get("baseline_id"), str(payload.get("changed_by") or "medewerker")[:120], payload.get("reason")),
            )
            cursor.execute(f"SELECT {_KOLOMMEN} FROM signal_groups WHERE version_id = %s", (version_id,))
            return _rij(cursor.fetchone())
