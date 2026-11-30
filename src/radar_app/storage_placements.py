"""Opslag voor de plaatsing van signalen onder te volgen ontwikkelingen.

Iedere wijziging is een nieuwe versie per signaal (append-only). De laatste
versie is de actuele plaatsing. Een AI-toets schrijft alleen als de actuele
toestand nog dezelfde is als bij het starten; een menselijk oordeel wordt
nooit stilzwijgend overschreven.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from .inhoud_op_kaart import bewijsalineas, bewijsteksten
from .storage_core import StorageError, StorageValidationError, _json_value, _serializable


PLACEMENT_STATUSES = {"voorstel", "akkoord", "bak", "niet_relevant", "geen_ontwikkeling"}
PLACEMENT_ORIGINS = {"ai", "ai_patroon", "mens", "kandidaatroute"}
PLACEMENT_ROLES = {"supporting", "contradicting", "nuancing"}
# Wat de AI-toets over het signaal zei. Een besluit van een mens heeft geen uitkomst.
PLAATSING_UITKOMSTEN = {"past", "past_nergens", "onvoldoende_info", "toestand", "geen_verandering"}
# Vóór de kolom uitkomst stond de uitkomst alleen in het begin van de reden. Deze zinnen staan hier zoals ze toen waren.
# De volgorde telt: de toestandzin gaat vóór de algemene zin zonder ontwikkeling.
_OUDE_REDENEN = (
    ("voorstel", "", "past"),
    ("bak", "Toestand of knelpunt, geen stap. Blijft in de bak.", "toestand"),
    ("geen_ontwikkeling", "Hoort niet onder een ontwikkeling: toestand of knelpunt.", "toestand"),
    ("geen_ontwikkeling", "Hoort niet onder een ontwikkeling:", "geen_verandering"),
    ("bak", "Past onder geen bestaande ontwikkeling.", "past_nergens"),
    ("bak", "Er is nog geen te volgen ontwikkeling om tegen te toetsen.", "past_nergens"),
    ("bak", "Het signaal zegt te weinig voor een plaatsing.", "onvoldoende_info"),
)
# Soort AI-run op de pagina Te beoordelen. De oude patroon- en baselinestappen blijven leesbaar.
RUN_KINDS = {"signal-pattern-v1": "patroon", "baseline-from-signals-v1": "baseline", "baseline-merge-v1": "samenvoegen",
             "development-codebook-discovery-v1": "ontdekken", "development-codebook-merge-v1": "samenvoegen",
             "development-codebook-define-v1": "definitie", "signal-placement-jev-v1": "plaatsing (Jev)",
             "signal-placement-jev-v2": "plaatsing (Jev)", "signal-placement-jev-v3": "plaatsing (Jev)",
             "development-existing-check-jev-v1": "toets bestaand (Jev)"}
_COLUMNS = ("placement_id", "signal_card_id", "version_number", "status", "baseline_id", "role", "rationale", "passage",
            "confidence", "origin", "run_id", "changed_by", "reason", "knelpuntsoort", "uitkomst", "created_at")


def _row(row: tuple) -> dict[str, Any]:
    record = dict(zip(_COLUMNS, row))
    record["placement_id"] = str(record["placement_id"])
    record["run_id"] = str(record["run_id"]) if record["run_id"] else None
    record["confidence"] = float(record["confidence"]) if record["confidence"] is not None else None
    record["created_at"] = _serializable(record["created_at"])
    return record


def vul_oude_uitkomsten(cursor: Any) -> None:
    """Geef plaatsingen zonder uitkomst de uitkomst die in het begin van hun reden staat. Idempotent; draait bij de start en na herstel."""
    for status, begin, uitkomst in _OUDE_REDENEN:
        cursor.execute("UPDATE signal_placements SET uitkomst = %s WHERE uitkomst IS NULL AND origin <> 'mens' AND status = %s AND starts_with(coalesce(reason, ''), %s)",
                       (uitkomst, status, begin))


class PlacementStoreMixin:
    """Gebruikt de verbinding en schrijverslock van ResearchStore."""

    def current_placements(self, card_ids: list[str] | None = None) -> dict[str, dict[str, Any]]:
        where, params = ("WHERE signal_card_id = ANY(%s)", (list(card_ids),)) if card_ids is not None else ("", ())
        if card_ids is not None and not card_ids:
            return {}
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    f"""SELECT DISTINCT ON (signal_card_id) {', '.join(_COLUMNS)} FROM signal_placements {where}
                        ORDER BY signal_card_id, version_number DESC""",
                    params,
                )
                return {row[1]: _row(row) for row in cursor.fetchall()}
        except Exception as error:
            raise StorageError("De plaatsingen konden niet worden gelezen.") from error

    def placement_history(self, signal_card_id: str) -> list[dict[str, Any]]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(f"SELECT {', '.join(_COLUMNS)} FROM signal_placements WHERE signal_card_id = %s ORDER BY version_number",
                           (signal_card_id,))
            return [_row(row) for row in cursor.fetchall()]

    def placement_checks(self) -> dict[str, dict[str, Any]]:
        """Per signaal: aantal AI-toetsen, moment van de laatste toets en ontwikkelingen waar een mens het weghaalde."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT signal_card_id,
                          COUNT(*) FILTER (WHERE origin IN ('ai', 'ai_patroon')),
                          MAX(created_at) FILTER (WHERE origin IN ('ai', 'ai_patroon'))
                   FROM signal_placements GROUP BY signal_card_id"""
            )
            checks = {row[0]: {"ai_checks": row[1], "last_ai_check_at": _serializable(row[2]), "removed_from": []} for row in cursor.fetchall()}
            # Een mens haalde het signaal weg of verplaatste het: de vorige ontwikkeling mag de AI niet opnieuw voorstellen.
            cursor.execute(
                """SELECT cur.signal_card_id, prev.baseline_id
                   FROM signal_placements AS cur
                   JOIN signal_placements AS prev
                     ON prev.signal_card_id = cur.signal_card_id AND prev.version_number = cur.version_number - 1
                   WHERE cur.origin = 'mens' AND prev.baseline_id IS NOT NULL
                     AND (cur.baseline_id IS NULL OR cur.baseline_id <> prev.baseline_id)"""
            )
            for card_id, baseline_id in cursor.fetchall():
                entry = checks.setdefault(card_id, {"ai_checks": 0, "last_ai_check_at": None, "removed_from": []})
                if baseline_id not in entry["removed_from"]:
                    entry["removed_from"].append(baseline_id)
            return checks

    def save_placements(self, items: list[dict[str, Any]], *, only_if_current: dict[str, str | None] | None = None) -> list[dict[str, Any]]:
        """Schrijf nieuwe plaatsingsversies in één transactie.

        `only_if_current` koppelt een signaal aan de placement_id die bij het starten
        actueel was (of None). Is de actuele versie intussen veranderd, dan slaat de
        opslag dat signaal over. Zo overschrijft een AI-toets geen tussentijds oordeel.
        """
        saved = []
        for item in items:
            status, baseline_id = item.get("status"), item.get("baseline_id")
            if status not in PLACEMENT_STATUSES or item.get("origin") not in PLACEMENT_ORIGINS:
                raise StorageValidationError("Ongeldige status of herkomst voor een plaatsing.")
            if (status in {"voorstel", "akkoord"}) != bool(baseline_id):
                raise StorageValidationError("Een voorstel of akkoord hoort bij precies één ontwikkeling; de bak en 'niet relevant' niet.")
            if item.get("role") is not None and item["role"] not in PLACEMENT_ROLES:
                raise StorageValidationError("Kies de rol versterkt, spreekt tegen of nuanceert.")
            if not str(item.get("signal_card_id") or "").strip():
                raise StorageValidationError("Een plaatsing mist het signaal.")
            if item.get("uitkomst") is not None and item["uitkomst"] not in PLAATSING_UITKOMSTEN:
                raise StorageValidationError("Onbekende uitkomst voor een plaatsing.")
        with self._writer_lock:
            try:
                with self._connect() as connection, connection.cursor() as cursor:
                    for item in items:
                        card_id = str(item["signal_card_id"])
                        cursor.execute(
                            "SELECT placement_id, version_number FROM signal_placements WHERE signal_card_id = %s ORDER BY version_number DESC LIMIT 1 FOR UPDATE",
                            (card_id,),
                        )
                        current = cursor.fetchone()
                        if only_if_current is not None and card_id in only_if_current:
                            expected = only_if_current[card_id]
                            if (str(current[0]) if current else None) != expected:
                                continue
                        if item.get("baseline_id"):
                            cursor.execute("SELECT 1 FROM baseline_developments WHERE baseline_id = %s", (item["baseline_id"],))
                            if cursor.fetchone() is None:
                                raise StorageValidationError("De gekozen ontwikkeling bestaat niet.")
                        confidence = item.get("confidence")
                        if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
                            confidence = max(0.0, min(1.0, float(confidence)))
                        else:
                            confidence = None
                        values = (
                            str(uuid4()), card_id, (current[1] + 1) if current else 1, item["status"], item.get("baseline_id"),
                            item.get("role"), (item.get("rationale") or None) and str(item["rationale"])[:800],
                            (item.get("passage") or None) and str(item["passage"])[:800], confidence, item["origin"],
                            str(UUID(str(item["run_id"]))) if item.get("run_id") else None,
                            (str(item.get("changed_by") or "") or None) and str(item["changed_by"])[:120],
                            (item.get("reason") or None) and str(item["reason"])[:800],
                            (item.get("knelpuntsoort") or None) if status == "bak" else None,
                            item.get("uitkomst"),
                        )
                        cursor.execute(
                            f"""INSERT INTO signal_placements({', '.join(_COLUMNS[:-1])})
                                VALUES ({', '.join(['%s'] * (len(_COLUMNS) - 1))}) RETURNING {', '.join(_COLUMNS)}""",
                            values,
                        )
                        saved.append(_row(cursor.fetchone()))
            except (StorageValidationError, StorageError):
                raise
            except Exception as error:
                raise StorageError("De plaatsingen konden niet worden opgeslagen.") from error
        return saved

    def signal_card_relations(self, card_ids: list[str]) -> dict[str, Any]:
        """Welke signalen over dezelfde publicatie of gebeurtenis gaan. Geen modelaanroep.

        Geeft paren (a, b, grond) en per signaal de actuele canonieke events.
        Gronden: `zelfde_publicatie` (technisch duplicaat of dezelfde bronrecord),
        `zelfde_event` (canoniek event via vaste regels of menselijke samenvoeging)
        en `mogelijk_zelfde_event` (open koppelvoorstel na regelvergelijking).
        """
        ids = sorted({str(c) for c in card_ids if c})
        if not ids:
            return {"pairs": [], "events_by_card": {}}
        pairs: list[tuple[str, str, str]] = []
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """WITH v AS (
                       SELECT DISTINCT c.signal_card_id, c.source_version_id, s.record_id
                       FROM signal_card_versions AS c JOIN source_record_versions AS s ON s.version_id = c.source_version_id
                       WHERE c.signal_card_id = ANY(%s))
                   SELECT DISTINCT a.signal_card_id, b.signal_card_id FROM v AS a JOIN v AS b
                     ON a.signal_card_id < b.signal_card_id AND a.record_id = b.record_id
                   UNION
                   SELECT DISTINCT a.signal_card_id, b.signal_card_id FROM source_duplicate_links AS d
                     JOIN v AS a ON a.source_version_id = d.version_id
                     JOIN v AS b ON b.source_version_id = d.duplicate_of_version_id
                   WHERE a.signal_card_id <> b.signal_card_id""",
                (ids,),
            )
            pairs += [(a, b, "zelfde_publicatie") for a, b in cursor.fetchall()]
            cursor.execute(
                """WITH latest AS (
                       SELECT DISTINCT ON (event_mention_id) event_mention_id, canonical_event_id, status, decision
                       FROM canonical_event_membership_versions ORDER BY event_mention_id, membership_version DESC)
                   SELECT DISTINCT e.signal_card_id, l.canonical_event_id::text, l.decision
                   FROM latest AS l JOIN event_mentions AS e ON e.event_mention_id = l.event_mention_id
                   WHERE l.status = 'included' AND e.signal_card_id = ANY(%s)""",
                (ids,),
            )
            events_by_card: dict[str, list[str]] = {}
            cards_by_event: dict[str, set[str]] = {}
            for card_id, event_id, _decision in cursor.fetchall():
                events_by_card.setdefault(card_id, [])
                if event_id not in events_by_card[card_id]:
                    events_by_card[card_id].append(event_id)
                cards_by_event.setdefault(event_id, set()).add(card_id)
            for members in cards_by_event.values():
                ordered = sorted(members)
                pairs += [(a, b, "zelfde_event") for i, a in enumerate(ordered) for b in ordered[i + 1:]]
            cursor.execute(
                """SELECT DISTINCT a.signal_card_id, b.signal_card_id FROM event_link_proposals AS p
                   JOIN event_mentions AS a ON a.event_mention_id = p.left_event_mention_id
                   JOIN event_mentions AS b ON b.event_mention_id = p.right_event_mention_id
                   WHERE p.status = 'open' AND p.decision = 'review' AND a.signal_card_id <> b.signal_card_id
                     AND a.signal_card_id = ANY(%s) AND b.signal_card_id = ANY(%s)""",
                (ids, ids),
            )
            pairs += [(a, b, "mogelijk_zelfde_event") for a, b in cursor.fetchall()]
        return {"pairs": pairs, "events_by_card": events_by_card}

    def placement_pattern_seen(self) -> set[str]:
        """Signalen die al in een geslaagde patroonzoektocht zaten."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT frozen_input -> 'model_input' -> 'signalen' FROM signal_placement_runs
                   WHERE status = 'succeeded'
                     AND frozen_input -> 'procedure' ->> 'procedure_key' IN ('signal-pattern-v1', 'development-codebook-discovery-v1')"""
            )
            seen: set[str] = set()
            for (value,) in cursor.fetchall():
                for item in _json_value(value) or []:
                    if isinstance(item, dict) and item.get("id"):
                        seen.add(str(item["id"]))
            return seen

    def list_placement_runs(self, limit: int = 15) -> list[dict[str, Any]]:
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT run_id, status, frozen_input -> 'procedure' ->> 'procedure_key', result_payload, usage, cost_eur, error, created_at
                   FROM signal_placement_runs ORDER BY created_at DESC LIMIT %s""",
                (limit,),
            )
            return [{"run_id": str(r[0]), "status": r[1], "kind": RUN_KINDS.get(r[2], "plaatsing"),
                     "result": _json_value(r[3]), "usage": _json_value(r[4]), "cost_eur": str(r[5]) if r[5] is not None else None,
                     "error": r[6], "created_at": _serializable(r[7])} for r in cursor.fetchall()]

    def placement_card_passages(self, card_ids: list[str]) -> dict[str, list[dict[str, str]]]:
        """Hoogstens drie bronpassages per kaart: eerst die onder samenvatting en claims. Met inhoud zijn dat alinea's."""
        if not card_ids:
            return {}
        with self._connect() as connection, connection.cursor() as cursor:
            cards = self._cards_by_id_cursor(cursor, set(card_ids))
        result = {}
        for card_id, card in cards.items():
            card = card if isinstance(card, dict) else {}
            teksten = bewijsteksten(card)
            refs: list[str] = []
            summary = card.get("summary") if isinstance(card.get("summary"), dict) else {}
            refs += [str(r) for r in summary.get("evidence_refs", []) or []]
            for claim in card.get("claims", []) or []:
                if isinstance(claim, dict):
                    refs += [str(r) for r in claim.get("evidence_refs", []) or []]
            refs += [a["id"] for a in bewijsalineas(card)] + list(teksten)
            chosen = []
            for ref in dict.fromkeys(refs):
                text = teksten.get(ref)
                if isinstance(text, str) and text.strip():
                    chosen.append({"id": ref, "tekst": " ".join(text.split())[:500]})
                if len(chosen) == 3:
                    break
            result[card_id] = chosen
        return result

    # ------------------------------------------------------------ gevolgde ontwikkelingen
    def cards_by_id(self, card_ids: list[str]) -> dict[str, dict[str, Any]]:
        """Kaartinhoud per signaal-ID, in één verbinding."""
        if not card_ids:
            return {}
        with self._connect() as connection, connection.cursor() as cursor:
            return self._cards_by_id_cursor(cursor, set(card_ids))

    def card_event_mentions(self, card_ids: list[str]) -> dict[str, dict[str, Any]]:
        """Per signaal-ID alleen de eventvermeldingen, zonder passages en inhoud. Genoeg voor groepen en vensters (`kenmerken`)."""
        ids = sorted({str(c) for c in card_ids if c})
        if not ids:
            return {}
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT signal_card_id, payload -> 'event_mentions' FROM signal_card_versions WHERE signal_card_id = ANY(%s)", (ids,))
            cards = {row[0]: {"event_mentions": _json_value(row[1]) or []} for row in cursor.fetchall()}
            missing = sorted(set(ids) - set(cards))
            if missing:
                cursor.execute(
                    """SELECT result_payload ->> 'signal_card_id', result_payload -> 'event_mentions' FROM signal_card_runs
                       WHERE status = 'succeeded' AND result_payload ->> 'signal_card_id' = ANY(%s)""",
                    (missing,),
                )
                cards.update({row[0]: {"event_mentions": _json_value(row[1]) or []} for row in cursor.fetchall()})
        return cards

    def baseline_versions(self) -> list[dict[str, Any]]:
        """Alle versies van alle ontwikkelingen, oud naar nieuw. Niets wordt overschreven."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT baseline_id, version_number, status, origin, content ->> 'title', content ->> 'change_sentence', reason, created_at
                   FROM baseline_development_versions ORDER BY created_at, baseline_id, version_number"""
            )
            return [{"baseline_id": r[0], "version_number": r[1], "status": r[2], "origin": r[3], "title": r[4],
                     "change_sentence": r[5], "reason": r[6], "created_at": _serializable(r[7])} for r in cursor.fetchall()]

    def placement_events(self) -> list[dict[str, Any]]:
        """Iedere plaatsingsversie met de vorige toestand, oud naar nieuw."""
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT signal_card_id, version_number, status, baseline_id, role, origin, reason, created_at,
                          LAG(status) OVER w, LAG(baseline_id) OVER w
                   FROM signal_placements
                   WINDOW w AS (PARTITION BY signal_card_id ORDER BY version_number)
                   ORDER BY created_at, signal_card_id, version_number"""
            )
            return [{"signal_card_id": r[0], "version_number": r[1], "status": r[2], "baseline_id": r[3], "role": r[4],
                     "origin": r[5], "reason": r[6], "created_at": _serializable(r[7]),
                     "previous_status": r[8], "previous_baseline_id": r[9]} for r in cursor.fetchall()]
