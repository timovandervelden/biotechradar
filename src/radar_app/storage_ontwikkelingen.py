"""Opslag van ontwikkelingen: iedere wijziging is een nieuwe versie, en de status volgt de levensloop.

De tabellen heten `baseline_developments` en `baseline_development_versions`. De toegestane velden staan in
`ontwikkelingen/velden.py`, de toegestane overgangen in `ontwikkelingen/levensloop.py`.
"""

from __future__ import annotations

from typing import Any, Callable
from uuid import uuid4

from .ontwikkelingen.velden import BASELINE_CONTENT_KEYS
from .ontwikkelingen.levensloop import OntwikkelingStatus, is_gestopt, mag_overgaan
from .storage_core import StorageValidationError, _dumps, _json_value, _serializable


BASELINE_STATUSES = frozenset(OntwikkelingStatus)


class OntwikkelingStoreMixin:
    """Leest de nieuwste versie per ontwikkeling en schrijft een nieuwe versie bij."""

    def list_baselines(self) -> list[dict[str, Any]]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT DISTINCT ON (b.baseline_id) b.baseline_id, v.version_id, v.version_number, v.status, v.origin, v.content,
                          v.synthesis_run_id, v.changed_by, v.reason, v.created_at, b.created_at
                   FROM baseline_developments AS b JOIN baseline_development_versions AS v ON v.baseline_id = b.baseline_id
                   ORDER BY b.baseline_id, v.version_number DESC"""
            )
            rows = cursor.fetchall()
        result = [{
            "baseline_id": r[0], "version_id": str(r[1]), "version_number": r[2], "status": r[3], "origin": r[4], "content": _json_value(r[5]),
            "synthesis_run_id": str(r[6]) if r[6] else None, "changed_by": r[7], "reason": r[8], "updated_at": _serializable(r[9]),
            "created_at": _serializable(r[10]),
        } for r in rows]
        return sorted(result, key=lambda b: ({"accepted": 0, "proposed": 1, "rejected": 2, "retired": 3}[b["status"]], b["created_at"] or ""))

    def save_baseline(self, baseline_id: str | None, content: dict[str, Any], *, status: str, origin: str,
                      synthesis_run_id: str | None = None, changed_by: str | None = None, reason: str | None = None) -> dict[str, Any]:
        if status not in BASELINE_STATUSES or origin not in {"demo", "ai_synthesis", "manual", "ai_pattern", "ai_baseline"}:
            raise StorageValidationError("Ongeldige status of herkomst voor de baseline.")
        if not isinstance(content, dict) or not str(content.get("title") or "").strip() or not str(content.get("change_sentence") or "").strip():
            raise StorageValidationError("Een baseline heeft een titel en een veranderingszin nodig.")
        members = content.get("member_development_keys", [])
        if not isinstance(members, list) or any(not isinstance(m, str) for m in members):
            raise StorageValidationError("De leden van een baseline moeten ontwikkelings-ID's zijn.")
        baseline_id = baseline_id or f"baseline:{uuid4()}"
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO baseline_developments(baseline_id) VALUES (%s) ON CONFLICT DO NOTHING", (baseline_id,))
            cursor.execute("SELECT COALESCE(MAX(version_number), 0) FROM baseline_development_versions WHERE baseline_id = %s", (baseline_id,))
            number = cursor.fetchone()[0] + 1
            version_id = str(uuid4())
            cursor.execute(
                """INSERT INTO baseline_development_versions(version_id, baseline_id, version_number, status, origin, content,
                       synthesis_run_id, changed_by, reason)
                   VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)""",
                (version_id, baseline_id, number, status, origin, _dumps(content), synthesis_run_id, changed_by, reason),
            )
        return {"baseline_id": baseline_id, "version_id": version_id, "version_number": number, "status": status, "origin": origin, "content": content}

    def decide_baseline(self, baseline_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Lezen, de overgang toetsen en schrijven gebeuren onder één slot, zodat twee besluiten tegelijk elkaar niet overschrijven."""
        if not isinstance(payload, dict) or set(payload) - {"status", "reason", "changed_by", "content"}:
            raise StorageValidationError("Stuur status, reden en optioneel aangepaste inhoud.")
        with self._writer_lock:
            return self._nieuwe_versie(self._nieuwste(baseline_id), payload)

    def vul_baseline_aan(self, baseline_id: str, velden: Callable[[dict[str, Any]], dict[str, Any]], reason: str) -> dict[str, Any]:
        """Een AI-stap legt zijn uitkomst vast op de nieuwste versie. De status blijft wat zij is.

        `velden` krijgt de inhoud van de nieuwste versie en geeft de velden die veranderen. Lezen en schrijven gebeuren onder
        één slot: wat een mens tijdens de modelaanroep besliste, staat in de inhoud die `velden` krijgt.
        Een gestopte ontwikkeling krijgt geen nieuwe versie.
        """
        with self._writer_lock:
            current = self._nieuwste(baseline_id)
            if is_gestopt(current["status"]):
                raise StorageValidationError("Deze ontwikkeling is gestopt. De uitkomst van de AI-stap is niet opgeslagen.")
            return self._nieuwe_versie(current, {"status": current["status"], "content": velden(dict(current["content"])), "reason": reason})

    def _nieuwste(self, baseline_id: str) -> dict[str, Any]:
        current = next((b for b in self.list_baselines() if b["baseline_id"] == baseline_id), None)
        if current is None:
            raise StorageValidationError("Baseline niet gevonden.")
        return current

    def _nieuwe_versie(self, current: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        status = payload.get("status")
        if status not in BASELINE_STATUSES:
            raise StorageValidationError("Kies accepteren, afwijzen, voorstellen of intrekken.")
        if not mag_overgaan(current["status"], status):
            raise StorageValidationError(f"Een {OntwikkelingStatus(current['status']).name.lower()} ontwikkeling kan niet naar de status "
                                         f"{OntwikkelingStatus(status).name.lower()}.")
        content = dict(current["content"])
        if isinstance(payload.get("content"), dict):
            for key in BASELINE_CONTENT_KEYS:
                if key in payload["content"]:
                    content[key] = payload["content"][key]
        reason = payload.get("reason") if isinstance(payload.get("reason"), str) else ""
        return self.save_baseline(current["baseline_id"], content, status=status, origin=current["origin"] if current["origin"] in {"demo", "ai_pattern", "ai_baseline"} else "manual",
                                  synthesis_run_id=current.get("synthesis_run_id"), changed_by=str(payload.get("changed_by") or "medewerker")[:120],
                                  reason=reason[:1000] or None)
