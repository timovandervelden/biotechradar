"""Opslag van de triage van signaalkaarten: de runs van Jev, het label van de specialist en de proef met labels.

Iedere run en ieder label is een nieuwe rij. Een nieuwe versie overschrijft geen oude.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import uuid4

from .inhoud_op_kaart import met_inhoud
from .triage_regel import OPGAVE_IDS, TRIAGE_CATALOG_IDS, TRIAGE_OUTCOMES, met_nieuwe_ids, nieuwe_ids, poort_uit, strongest_first
from .storage_core import StorageError, StorageValidationError, _dumps, _json_value, _serializable, parse_uuid
from .storage_signal_feed import in_period


def _uuid(value: Any, label: str) -> str:
    return parse_uuid(value, f"{label} is geen geldige ID.")


class TriageStoreMixin:
    """Bewaart en leest triageruns, labels en proeven."""

    def get_signal_card_for_triage(self, signal_card_id: str) -> dict[str, Any] | None:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT result_payload FROM signal_card_runs
                       WHERE status = 'succeeded' AND result_payload ->> 'signal_card_id' = %s
                       ORDER BY created_at DESC LIMIT 1""",
                    (signal_card_id,),
                )
                row = cursor.fetchone()
                if row is None:
                    return None
                original = _json_value(row[0])
                review = self._latest_review_subject_version_cursor(cursor, "signal_card", signal_card_id)
                inhoud = self._inhoud_cursor(cursor, [signal_card_id]).get(signal_card_id)
                return {"card": met_inhoud(review["content"] if review else original, inhoud, gecorrigeerd=review is not None),
                        "card_version_id": review["version_id"] if review else signal_card_id}
        except StorageError:
            raise
        except Exception as error:
            raise StorageError("De signaalkaart kon niet worden gelezen.") from error

    @staticmethod
    def _triage_run_row(row) -> dict[str, Any]:
        return {
            "run_id": str(row[0]), "signal_card_id": row[1], "card_version_id": row[2], "status": row[3],
            "result": met_nieuwe_ids(_json_value(row[4])), "usage": _json_value(row[5]), "cost_usd": str(row[6]) if row[6] is not None else None,
            "error": row[7], "trial_id": str(row[8]) if row[8] else None, "model_id": row[9], "created_at": _serializable(row[10]),
            "procedure_version": row[11] if len(row) > 11 else None,
        }

    _TRIAGE_RUN_COLUMNS = "run_id, signal_card_id, card_version_id, status, result_payload, usage, cost_usd, error, trial_id, model_id, created_at, procedure_version"

    def find_signal_triage_run(self, reuse_fingerprint: str) -> dict[str, Any] | None:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"SELECT {self._TRIAGE_RUN_COLUMNS} FROM signal_triage_runs WHERE reuse_fingerprint = %s AND status = 'succeeded' ORDER BY created_at DESC LIMIT 1",
                (reuse_fingerprint,),
            )
            row = cursor.fetchone()
            return self._triage_run_row(row) if row else None

    def latest_triage_run_for_version(self, signal_card_id: str, card_version_id: str, catalog_version: str,
                                      procedure_version: str) -> dict[str, Any] | None:
        """Laatste geslaagde run voor deze kaartversie met dezelfde vragen. Basis voor herberekenen zonder Jev."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""SELECT {self._TRIAGE_RUN_COLUMNS} FROM signal_triage_runs
                    WHERE signal_card_id = %s AND card_version_id = %s AND catalog_version = %s AND procedure_version = %s
                      AND status = 'succeeded' AND result_payload ? 'probabilities'
                    ORDER BY created_at DESC LIMIT 1""",
                (signal_card_id, card_version_id, catalog_version, procedure_version),
            )
            row = cursor.fetchone()
            return self._triage_run_row(row) if row else None

    def start_signal_triage_run(self, run_id: str, signal_card_id: str, card_version_id: str, reuse_fingerprint: str, frozen: dict[str, Any], trial_id: str | None) -> None:
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO signal_triage_runs(run_id, signal_card_id, card_version_id, reuse_fingerprint, catalog_version,
                       procedure_version, model_id, status, frozen_input, trial_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, 'running', %s::jsonb, %s)""",
                (run_id, signal_card_id, card_version_id, reuse_fingerprint, frozen["catalog_version"], frozen["procedure_version"],
                 frozen["model"]["model_id"], _dumps(frozen), _uuid(trial_id, "Proef") if trial_id else None),
            )

    def finish_signal_triage_run(self, run_id: str, status: str, *, result: Any = None, raw_response: Any = None, usage: Any = None,
                                 cost_usd: Decimal | None = None, error: str | None = None, frozen: dict[str, Any] | None = None) -> dict[str, Any]:
        """Sluit een triagerun af. `frozen` vervangt de bevroren invoer als de run na de start een tweede aanvraag kreeg."""
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""UPDATE signal_triage_runs SET status = %s, result_payload = %s::jsonb, raw_response = %s::jsonb, usage = %s::jsonb,
                        cost_usd = %s, error = %s, frozen_input = COALESCE(%s::jsonb, frozen_input), updated_at = CURRENT_TIMESTAMP
                    WHERE run_id = %s AND status = 'running' RETURNING {self._TRIAGE_RUN_COLUMNS}""",
                (status, _dumps(result) if result is not None else None, _dumps(raw_response) if raw_response is not None else None,
                 _dumps(usage) if usage is not None else None, cost_usd, error, _dumps(frozen) if frozen is not None else None, run_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise StorageValidationError("De triagerun is al afgerond of bestaat niet.")
            return self._triage_run_row(row)

    def save_triage_label(self, payload: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(payload, dict) or set(payload) - {"signal_card_id", "label_kind", "outcome", "context_ids", "note", "reviewer", "triage_run_id", "trial_id"}:
            raise StorageValidationError("Het label bevat onbekende velden.")
        card_id = payload.get("signal_card_id")
        kind = payload.get("label_kind", "review")
        outcome = payload.get("outcome")
        ids = payload.get("context_ids") or []
        if kind not in {"reference", "review"}:
            raise StorageValidationError("Kies referentie of review als soort label.")
        if outcome not in TRIAGE_OUTCOMES:
            raise StorageValidationError("Kies een geldige triage-uitkomst.")
        if not isinstance(ids, list) or any(i not in OPGAVE_IDS and i not in TRIAGE_CATALOG_IDS for i in ids):
            raise StorageValidationError("Gebruik alleen opgave- en deelopgave-ID's uit de triagecatalogus.")
        if outcome == "haakt_aan" and not ids:
            raise StorageValidationError("Noem bij 'haakt aan' minstens één geraakte opgave.")
        note = payload.get("note") or ""
        if not isinstance(note, str) or len(note) > 2000:
            raise StorageValidationError("De toelichting is te lang.")
        record = self.get_signal_card_for_triage(str(card_id)) if isinstance(card_id, str) else None
        if record is None:
            raise StorageValidationError("Signaalkaart niet gevonden.")
        label_id = str(uuid4())
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """INSERT INTO signal_triage_labels(label_id, signal_card_id, card_version_id, label_kind, outcome, context_ids, note,
                       reviewer, triage_run_id, trial_id)
                   VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s) RETURNING created_at""",
                (label_id, card_id, record["card_version_id"], kind, outcome, _dumps(sorted(set(ids))), note.strip(),
                 str(payload.get("reviewer") or "medewerker")[:120],
                 _uuid(payload["triage_run_id"], "Triagerun") if payload.get("triage_run_id") else None,
                 _uuid(payload["trial_id"], "Proef") if payload.get("trial_id") else None),
            )
            created = cursor.fetchone()[0]
        return {"status": "stored", "label_id": label_id, "signal_card_id": card_id, "label_kind": kind, "outcome": outcome,
                "context_ids": sorted(set(ids)), "created_at": _serializable(created)}

    def triage_state_for_cards(self, card_ids: list[str]) -> dict[str, dict[str, Any]]:
        """Laatste modelrun, review en referentie per kaart. Review gaat vóór model.

        De `matched_ids` (deelopgaven) staan op volgorde van de Jev-kans, sterkste eerst. Zo krijgen ook oude runs die volgorde.
        Bij een menselijk oordeel bepaalt de mens welke deelopgaven en opgaven meedoen; de kansen van de laatste run bepalen
        alleen de volgorde. `opgaven` zijn de opgaven aan de poort: uit de run, of uit het menselijke label.
        `poort` is wat de laatste run verder over het signaal zei (soort, innovatie, fase), als `Poort`; leeg zonder run.
        """
        if not card_ids:
            return {}
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""SELECT DISTINCT ON (signal_card_id) {self._TRIAGE_RUN_COLUMNS}
                    FROM signal_triage_runs WHERE signal_card_id = ANY(%s) AND status = 'succeeded'
                    ORDER BY signal_card_id, created_at DESC""",
                (card_ids,),
            )
            runs = {row[1]: self._triage_run_row(row) for row in cursor.fetchall()}
            cursor.execute(
                """SELECT DISTINCT ON (signal_card_id, label_kind) signal_card_id, label_kind, outcome, context_ids, note, reviewer, created_at, label_id
                   FROM signal_triage_labels WHERE signal_card_id = ANY(%s)
                   ORDER BY signal_card_id, label_kind, created_at DESC""",
                (card_ids,),
            )
            labels: dict[str, dict[str, Any]] = {}
            for card_id, kind, outcome, ids, note, reviewer, created, label_id in cursor.fetchall():
                labels.setdefault(card_id, {})[kind] = {"label_id": str(label_id), "outcome": outcome, "context_ids": nieuwe_ids(_json_value(ids)),
                                                        "note": note, "reviewer": reviewer, "created_at": _serializable(created)}
        result = {}
        for card_id in card_ids:
            run = runs.get(card_id)
            card_labels = labels.get(card_id, {})
            human = card_labels.get("review") or card_labels.get("reference")
            model = (run or {}).get("result") or {}
            if human:
                gekozen = strongest_first(human["context_ids"], model.get("probabilities"))
                outcome, source = human["outcome"], "mens"
                ids, opgaven = [i for i in gekozen if i not in OPGAVE_IDS], [i for i in gekozen if i in OPGAVE_IDS]
            elif model:
                outcome, ids, source = model.get("outcome"), strongest_first(model.get("matched_ids") or [], model.get("probabilities")), "model"
                opgaven = strongest_first(model.get("opgaven") or [], model.get("probabilities"))
            else:
                outcome, ids, opgaven, source = "niet_getrieerd", [], [], None
            result[card_id] = {"outcome": outcome, "matched_ids": ids, "opgaven": opgaven, "source": source, "model": run,
                               "poort": poort_uit(model),
                               "review": card_labels.get("review"), "reference": card_labels.get("reference")}
        return result

    def signal_card_ids_since(self, date_from: date | None) -> list[str]:
        """Alle signaalkaarten met publicatiedatum vanaf `date_from`, nieuwste eerst. Geen grens van 100."""
        rows = in_period(self.all_signal_feed_rows(), date_from, None, "published")
        rows.sort(key=lambda r: (str(r.get("published_at") or ""), r["signal_card_id"]), reverse=True)
        return [r["signal_card_id"] for r in rows]

    def trial_candidates_since(self, date_from: date | None) -> list[dict[str, Any]]:
        """Kaarten in de periode, in de vorm die `propose_trial_cards` verwacht."""
        return [{"card": {
            "signal_card_id": r["signal_card_id"], "title": r.get("title"), "summary": r.get("summary"),
            "source": {"url": r.get("url") or "", "published_at": r.get("published_at")},
            "event_mentions": [{"event_type": e.get("type"), "statement_status": e.get("status"), "change": e.get("change")} for e in r.get("events") or []],
        }} for r in in_period(self.all_signal_feed_rows(), date_from, None, "published")]

    def create_triage_trial(self, name: str, proposal: dict[str, Any]) -> dict[str, Any]:
        trial_id = str(uuid4())
        card_ids = [item["signal_card_id"] for item in proposal["cards"] if item.get("signal_card_id")]
        if not card_ids:
            raise StorageValidationError("Er zijn geen kaarten om een proef mee te maken.")
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO signal_triage_trials(trial_id, name, card_ids, selection_basis) VALUES (%s, %s, %s::jsonb, %s::jsonb)",
                (trial_id, name[:200], _dumps(card_ids), _dumps(proposal)),
            )
        return self.get_triage_trial(trial_id)

    def list_triage_trials(self) -> list[dict[str, Any]]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT trial_id, name, card_ids, created_at FROM signal_triage_trials ORDER BY created_at DESC")
            return [{"trial_id": str(r[0]), "name": r[1], "size": len(_json_value(r[2])), "created_at": _serializable(r[3])} for r in cursor.fetchall()]

    def get_triage_trial(self, trial_id: str) -> dict[str, Any] | None:
        trial_id = _uuid(trial_id, "Proef")
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT trial_id, name, card_ids, selection_basis, created_at FROM signal_triage_trials WHERE trial_id = %s", (trial_id,))
            row = cursor.fetchone()
        if row is None:
            return None
        card_ids = _json_value(row[2])
        states = self.triage_state_for_cards(card_ids)
        basis = _json_value(row[3])
        titles = {item.get("signal_card_id"): item for item in basis.get("cards", [])}
        entries = []
        for card_id in card_ids:
            state = states.get(card_id, {})
            reference = state.get("reference")
            model = state.get("model")
            entries.append({
                "signal_card_id": card_id,
                "title": titles.get(card_id, {}).get("title"),
                "stratum": {k: titles.get(card_id, {}).get(k) for k in ("source_host", "event_type", "statement_status", "keyword_hits")},
                "reference": reference,
                # Blind labelen: de modeluitkomst is pas zichtbaar na het eigen referentielabel.
                "model": model if reference else ({"hidden": True, "available": bool(model)} if model else None),
            })
        return {"trial_id": str(row[0]), "name": row[1], "created_at": _serializable(row[4]), "basis": basis.get("basis"), "entries": entries,
                "progress": {"cards": len(card_ids), "labelled": sum(1 for e in entries if e["reference"]),
                             "triaged": sum(1 for card_id in card_ids if states.get(card_id, {}).get("model"))}}

    def triage_trial_entries_for_evaluation(self, trial_id: str) -> list[dict[str, Any]]:
        trial = self.get_triage_trial(trial_id)
        if trial is None:
            raise StorageValidationError("Proef niet gevonden.")
        states = self.triage_state_for_cards([e["signal_card_id"] for e in trial["entries"]])
        entries = []
        for entry in trial["entries"]:
            model = (states.get(entry["signal_card_id"]) or {}).get("model") or {}
            result = model.get("result") or {}
            entries.append({"signal_card_id": entry["signal_card_id"], "title": entry.get("title"), "reference": entry["reference"],
                            "probabilities": result.get("probabilities"), "soort": (result.get("soort") or {}).get("label"),
                            "coverage": result.get("coverage")})
        return entries
