"""Opslag van de indeling van de beleidsankers per knelpunt (pagina Beleid). Iedere indeling is een nieuwe versie;
eerdere versies blijven staan. Welke versie geldt, bepaalt `beleid.geldend`."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from .storage_core import StorageValidationError

HERKOMST = {"jev", "mens"}
_KOLOMMEN = "version_id, kernpunt, kop, version_number, keuze_uit, knelpunt, rol, lijn, schuurt, herkomst, kansen, verslag, changed_by, created_at"


def _rij(row: tuple) -> dict[str, Any]:
    item = dict(zip([k.strip() for k in _KOLOMMEN.split(",")], row))
    item["version_id"] = str(item["version_id"])
    item["created_at"] = item["created_at"].isoformat() if item["created_at"] else None
    return item


class BeleidIndelingStoreMixin:
    def beleid_indelingen(self) -> list[dict[str, Any]]:
        """Alle versies, per kernpunt oplopend."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"SELECT {_KOLOMMEN} FROM beleid_indeling ORDER BY kernpunt, version_number")
            return [_rij(row) for row in cursor.fetchall()]

    def save_beleid_indeling(self, kernpunt: str, kop: str, knelpunt: str | None, herkomst: str, *, schuurt: bool = False,
                             rol: str | None = None, kansen: dict[str, Any] | None = None, verslag: dict[str, Any] | None = None,
                             changed_by: str = "medewerker") -> dict[str, Any]:
        """Een nieuwe versie voor één kernpunt: het knelpunt (None: geen knelpunt), of het schuurt en een rol die afwijkt van de kaart."""
        if herkomst not in HERKOMST:
            raise StorageValidationError("Ongeldige herkomst voor een indeling.")
        if not str(kernpunt or "").strip() or not str(kop or "").strip():
            raise StorageValidationError("Een indeling hoort bij een kernpunt met een kop.")
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT COALESCE(MAX(version_number), 0) FROM beleid_indeling WHERE kernpunt = %s", (kernpunt,))
            number = cursor.fetchone()[0] + 1
            version_id = str(uuid4())
            cursor.execute(
                """INSERT INTO beleid_indeling(version_id, kernpunt, kop, version_number, keuze_uit, knelpunt, rol, schuurt, herkomst,
                                               kansen, verslag, changed_by)
                   VALUES (%s, %s, %s, %s, 'knelpunt', %s, %s, %s, %s, %s::jsonb, %s::jsonb, %s)""",
                (version_id, kernpunt, kop, number, knelpunt, rol, bool(schuurt), herkomst,
                 None if kansen is None else json.dumps(kansen),
                 None if verslag is None else json.dumps(verslag, ensure_ascii=False), str(changed_by)[:120]),
            )
            cursor.execute(f"SELECT {_KOLOMMEN} FROM beleid_indeling WHERE version_id = %s", (version_id,))
            return _rij(cursor.fetchone())
