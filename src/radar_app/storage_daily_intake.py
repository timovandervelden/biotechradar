"""Journaal van de dagelijkse verwerking: welke bronnen, welke kaarten, welke triage."""

from __future__ import annotations

import json
from datetime import date
from typing import Any
from uuid import UUID

from .storage_budget import REJECTED_ATTEMPT_SQL
from .storage_core import StorageError, StorageValidationError, _dumps, _json_value, _serializable
from .transport_errors import REFUSED_ERROR_PATTERN, refused_by_provider


DAILY_STATUSES = {"succeeded", "partial", "budget_stop", "limit_reached", "nothing_new", "failed"}
# Een run die langer dan zes uur 'running' staat, is afgebroken (bijvoorbeeld door een herstart).
STALE_HOURS = 6
# Zelfde tekst als SignalExtractionError bij een uitgeputte herstelgrens (signal_extraction.py).
BLOCKED_REASON = "Het vastgelegde maximum aan herstelpogingen is bereikt"
# Bronnen die in een ronde niet aan de beurt kwamen omdat de provider aanvragen weigerde. Zij kostten niets.
NOT_REACHED_REASON = "Niet bereikt in deze ronde"
# Begin van de fouttekst bij een run die door een herstart of als verouderd is afgebroken.
INTERRUPTED_REASON = "Run afgebroken"


def _response_sample(row: Any) -> dict[str, Any] | None:
    """Begin en einde van het laatste ongeldige modelantwoord, om de fout te kunnen duiden."""
    if row is None:
        return None
    response = _json_value(row[1])
    content = response.get("content") if isinstance(response, dict) else response
    provider = response.get("provider") if isinstance(response, dict) and isinstance(response.get("provider"), dict) else {}
    sample: dict[str, Any] = {"error": row[0], "content_type": type(content).__name__,
                              "finish_reason": provider.get("finish_reason"), "model": provider.get("model"),
                              "upstream_provider": provider.get("upstream_provider"), "rate_limit_fallback": provider.get("rate_limit_fallback"),
                              "usage": response.get("usage") if isinstance(response, dict) else None}
    if isinstance(content, str):
        sample.update({"length": len(content), "start": content[:300], "end": content[-300:]})
        try:
            content = json.loads(content)
        except ValueError:
            pass
    if isinstance(content, dict):
        # Welke velden het model gaf. Bij "Modeluitvoer mist" laat dit zien of het antwoord anders is verpakt.
        sample["keys"] = sorted(content)[:20]
    return sample


class DailyIntakeStoreMixin:
    """Append-only journaal per run; alleen de eigen run wordt afgerond."""

    _DAILY_COLUMNS = "run_id, trigger, status, intake_date, inventory_run_id, limits, selected, carded, triaged, failed, note, error, started_at, finished_at"

    @staticmethod
    def _daily_row(row) -> dict[str, Any]:
        return {
            "run_id": str(row[0]), "trigger": row[1], "status": row[2], "intake_date": _serializable(row[3]),
            "inventory_run_id": str(row[4]) if row[4] else None, "limits": _json_value(row[5]),
            "selected": _json_value(row[6]), "carded": _json_value(row[7]), "triaged": _json_value(row[8]),
            "failed": _json_value(row[9]), "note": row[10], "error": row[11],
            "started_at": _serializable(row[12]), "finished_at": _serializable(row[13]),
        }

    def mark_stale_daily_intake_runs(self) -> int:
        try:
            with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    f"""UPDATE daily_intake_runs SET status = 'failed', finished_at = CURRENT_TIMESTAMP,
                            error = COALESCE(error, 'Run afgebroken, bijvoorbeeld door een herstart. Onverwerkte bronnen komen in de volgende run.')
                        WHERE status = 'running' AND started_at < CURRENT_TIMESTAMP - INTERVAL '{STALE_HOURS} hours'"""
                )
                return cursor.rowcount
        except Exception as error:
            raise StorageError("Het journaal van de dagelijkse verwerking is niet beschikbaar.") from error

    def mark_interrupted_daily_intake_runs(self) -> int:
        """Bij het starten van de server kan geen run meer lopen: een run op 'running' is door de herstart afgebroken."""
        try:
            with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """UPDATE daily_intake_runs SET status = 'failed', finished_at = CURRENT_TIMESTAMP,
                            error = COALESCE(error, 'Run afgebroken door een herstart van de server. Onverwerkte bronnen komen in de volgende run.')
                        WHERE status = 'running'"""
                )
                return cursor.rowcount
        except Exception as error:
            raise StorageError("Het journaal van de dagelijkse verwerking is niet beschikbaar.") from error

    def daily_intake_progress(self) -> dict[str, Any]:
        """Voortgang sinds de start van de laatste run: modelpogingen per status, de meest voorkomende fouten en het
        aantal kaarten dat in die tijd is opgeslagen. Alleen lezen; zo is een lopende run te volgen."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT run_id, status, started_at FROM daily_intake_runs ORDER BY started_at DESC LIMIT 1")
                last = cursor.fetchone()
                if last is None:
                    return {"since": None}
                since = last[2]
                cursor.execute("SELECT status, COUNT(*), MAX(updated_at) FROM signal_card_attempts WHERE created_at >= %s GROUP BY status", (since,))
                rows = cursor.fetchall()
                attempts = {row[0]: row[1] for row in rows}
                latest = max((row[2] for row in rows), default=None)
                cursor.execute(
                    """SELECT LEFT(error, 160), COUNT(*) FROM signal_card_attempts
                       WHERE created_at >= %s AND status <> 'succeeded' AND error IS NOT NULL
                       GROUP BY 1 ORDER BY 2 DESC LIMIT 8""",
                    (since,),
                )
                errors = {row[0]: row[1] for row in cursor.fetchall()}
                cursor.execute(
                    """SELECT DISTINCT ON (a.run_id) a.run_id, a.updated_at FROM signal_card_attempts AS a
                       WHERE a.created_at >= %s AND a.status <> 'succeeded' AND a.status <> 'running'
                       ORDER BY a.run_id, a.updated_at DESC""",
                    (since,),
                )
                failed_runs = [str(row[0]) for row in sorted(cursor.fetchall(), key=lambda row: row[1], reverse=True)[:5]]
                cursor.execute(
                    # Laatste ongeldige antwoord van de laatste week, niet alleen van deze run: zo blijft de fout te duiden.
                    """SELECT a.error, r.raw_response FROM signal_card_attempts AS a
                       JOIN signal_card_responses AS r ON r.attempt_id = a.attempt_id
                       WHERE a.created_at >= CURRENT_TIMESTAMP - INTERVAL '7 days' AND a.status = 'invalid'
                       ORDER BY a.updated_at DESC LIMIT 1""",
                )
                sample = cursor.fetchone()
                # Uitkomst per provider over de laatste 3 dagen: welke route levert bruikbare kaarten?
                cursor.execute(
                    """SELECT COALESCE(r.raw_response #>> '{provider,upstream_provider}', r.raw_response #>> '{provider_response,provider,upstream_provider}', 'onbekend'),
                              COALESCE(r.raw_response #>> '{provider,rate_limit_fallback}', r.raw_response #>> '{provider_response,provider,rate_limit_fallback}', 'onbekend'),
                              a.status, COUNT(*)
                       FROM signal_card_attempts AS a JOIN signal_card_responses AS r ON r.attempt_id = a.attempt_id
                       WHERE a.created_at >= CURRENT_TIMESTAMP - INTERVAL '3 days'
                       GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"""
                )
                by_provider: dict[str, dict[str, int]] = {}
                for upstream, fallback, status, count in cursor.fetchall():
                    by_provider.setdefault(f"{upstream} (terugval: {fallback})", {})[status] = count
                cursor.execute("SELECT COUNT(*) FROM signal_card_runs WHERE status = 'succeeded' AND updated_at >= %s", (since,))
                cards = cursor.fetchone()[0]
                cursor.execute("SELECT limit_eur, reserved_eur, spent_eur, unknown_eur FROM extraction_budget_register LIMIT 1")
                budget_row = cursor.fetchone()
                budget = ({"limit_eur": str(budget_row[0]), "reserved_eur": str(budget_row[1]), "spent_eur": str(budget_row[2]),
                           "unknown_eur": str(budget_row[3])} if budget_row else None)
                return {"since": _serializable(since), "run_id": str(last[0]), "run_status": last[1], "attempts": attempts, "budget": budget,
                        "last_attempt_at": _serializable(latest), "errors": errors, "cards_saved": cards,
                        "failed_run_ids": failed_runs, "last_invalid_response": _response_sample(sample),
                        "attempts_by_provider_3_days": by_provider}
        except Exception as error:
            raise StorageError("Het journaal van de dagelijkse verwerking is niet beschikbaar.") from error

    def signal_card_attempted(self, source_version_ids: list[str]) -> set[str]:
        """Bronversies waarvoor al een extractierun bestaat, geslaagd of niet."""
        if not source_version_ids:
            return set()
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT DISTINCT source_version_id FROM signal_card_runs WHERE source_version_id = ANY(%s::uuid[])",
                               (list(source_version_ids),))
                return {str(row[0]) for row in cursor.fetchall()}
        except Exception as error:
            raise StorageError("De extractieruns konden niet worden gelezen.") from error

    def signal_card_exhausted(self, source_version_ids: list[str]) -> set[str]:
        """Bronversies zonder kaart waarvan een run geen nieuwe poging meer krijgt (max_retries + 1).

        Dezelfde grens als de herstelpoging zelf: een onzekere run telt mee, en bij een run in delen is één deel op genoeg.
        Zonder deze gelijkheid kiest de inname zo'n bron iedere dag opnieuw en meldt zij steeds "herstelpogingen op"."""
        if not source_version_ids:
            return set()
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    f"""SELECT r.source_version_id FROM signal_card_runs AS r
                       WHERE r.source_version_id = ANY(%s::uuid[]) AND r.status IN ('invalid', 'blocked', 'uncertain')
                         AND NOT EXISTS (SELECT 1 FROM signal_card_runs AS s
                                         WHERE s.source_version_id = r.source_version_id AND s.status = 'succeeded')
                         AND CASE WHEN r.frozen_input ? 'chunked_execution' THEN EXISTS (
                                 SELECT 1 FROM signal_card_attempts AS a WHERE a.run_id = r.run_id GROUP BY a.chunk_index
                                 HAVING COUNT(*) >= COALESCE((r.frozen_input #>> '{{configuration,max_retries}}')::int, 1) + 1
                                    AND NOT bool_or(a.status = 'succeeded'))
                             ELSE (SELECT COUNT(*) FROM signal_card_attempts WHERE run_id = r.run_id AND NOT ({REJECTED_ATTEMPT_SQL}))
                                  >= COALESCE((r.frozen_input #>> '{{configuration,max_retries}}')::int, 1) + 1 END""",
                    (list(source_version_ids),),
                )
                return {str(row[0]) for row in cursor.fetchall()}
        except Exception as error:
            raise StorageError("De extractieruns konden niet worden gelezen.") from error

    def signal_card_failures(self, days: int) -> list[dict[str, Any]]:
        """Artikelen zonder signaalkaart waarvan de laatste run in de afgelopen `days` dagen mislukte, nieuwste eerst.

        Per artikel: titel, laatste fout, gebruikte en toegestane herstelpogingen, en of de inname het opgeeft."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    f"""SELECT DISTINCT ON (r.source_version_id) r.source_version_id, v.payload ->> 'title', v.payload ->> 'url',
                              v.payload ->> 'publisher', r.status, r.error, r.updated_at,
                              (SELECT COUNT(*) FROM signal_card_attempts WHERE run_id = r.run_id AND NOT ({REJECTED_ATTEMPT_SQL})),
                              COALESCE((r.frozen_input #>> '{{configuration,max_retries}}')::int, 1) + 1
                       FROM signal_card_runs AS r
                       JOIN source_record_versions AS v ON v.version_id = r.source_version_id
                       WHERE r.status IN ('invalid', 'blocked', 'uncertain')
                         AND r.updated_at >= CURRENT_TIMESTAMP - make_interval(days => %s)
                         AND NOT EXISTS (SELECT 1 FROM signal_card_runs AS s
                                         WHERE s.source_version_id = r.source_version_id AND s.status = 'succeeded')
                       ORDER BY r.source_version_id, r.updated_at DESC""",
                    (days,),
                )
                rows = cursor.fetchall()
        except Exception as error:
            raise StorageError("De mislukte extractieruns konden niet worden gelezen.") from error
        given_up = self.signal_card_exhausted([str(row[0]) for row in rows])
        failures = [{
            "source_version_id": str(row[0]), "title": row[1], "url": row[2], "publisher": row[3], "status": row[4],
            "error": row[5], "failed_at": _serializable(row[6]), "attempts_used": int(row[7]), "attempts_allowed": int(row[8]),
            "given_up": str(row[0]) in given_up,
        } for row in rows]
        return sorted(failures, key=lambda item: item["failed_at"] or "", reverse=True)

    def signal_card_rejected(self, source_version_ids: list[str]) -> set[str]:
        """Bronversies waarvan de laatste poging door de provider is geweigerd (HTTP 402 of 429). Er is niets verwerkt; ze tellen als nieuw."""
        if not source_version_ids:
            return set()
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    f"""SELECT DISTINCT ON (r.source_version_id) r.source_version_id, a.status, a.cost_status, a.error
                        FROM signal_card_runs AS r
                        JOIN LATERAL (SELECT status, cost_status, error FROM signal_card_attempts
                                      WHERE run_id = r.run_id ORDER BY attempt_number DESC LIMIT 1) AS a ON TRUE
                        WHERE r.source_version_id = ANY(%s::uuid[]) AND r.status <> 'succeeded'
                        ORDER BY r.source_version_id, r.created_at DESC""",
                    (list(source_version_ids),),
                )
                return {str(row[0]) for row in cursor.fetchall()
                        if row[1] == "uncertain" and (row[2] == "not_started" or refused_by_provider(row[3]))}
        except Exception as error:
            raise StorageError("De extractieruns konden niet worden gelezen.") from error

    def daily_intake_running(self) -> bool:
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM daily_intake_runs WHERE status = 'running' LIMIT 1")
                return cursor.fetchone() is not None
        except Exception as error:
            raise StorageError("Het journaal van de dagelijkse verwerking is niet beschikbaar.") from error

    def daily_intake_used(self, intake_date: date) -> int:
        """Aantal bronnen dat op deze dag al in een run is geselecteerd.

        Een bron die direct werd geweigerd omdat de herstelpogingen op waren, of die de provider weigerde (HTTP 402 of 429) of
        niet aan de beurt kwam omdat de provider aanvragen weigerde, kostte geen modelaanroep en telt niet mee.
        Bij een run die door een herstart is afgebroken, telt alleen een bron met een modelpoging tijdens die run."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """SELECT COALESCE(SUM(CASE WHEN r.status = 'failed' AND r.error LIKE %s THEN attempted.count
                                                ELSE jsonb_array_length(r.selected) END), 0)
                              - COALESCE(SUM(blocked.count), 0)
                       FROM daily_intake_runs AS r
                       CROSS JOIN LATERAL (
                           SELECT COUNT(*) AS count FROM jsonb_array_elements(COALESCE(r.failed, '[]'::jsonb)) AS f
                           WHERE f ->> 'reason' LIKE %s OR f ->> 'reason' LIKE %s OR f ->> 'reason' ~ %s
                       ) AS blocked
                       CROSS JOIN LATERAL (
                           SELECT COUNT(DISTINCT c.source_version_id) AS count
                           FROM signal_card_attempts AS a JOIN signal_card_runs AS c ON c.run_id = a.run_id
                           WHERE a.created_at >= r.started_at AND (r.finished_at IS NULL OR a.created_at <= r.finished_at)
                             AND c.source_version_id::text IN (SELECT jsonb_array_elements_text(COALESCE(r.selected, '[]'::jsonb)))
                       ) AS attempted
                       WHERE r.intake_date = %s""",
                    (INTERRUPTED_REASON + "%", BLOCKED_REASON + "%", NOT_REACHED_REASON + "%", REFUSED_ERROR_PATTERN, intake_date),
                )
                return max(0, int(cursor.fetchone()[0]))
        except Exception as error:
            raise StorageError("Het journaal van de dagelijkse verwerking is niet beschikbaar.") from error

    def start_daily_intake_run(self, run_id: str, trigger: str, intake_date: date, inventory_run_id: str | None,
                               limits: dict[str, Any], selected: list[str]) -> None:
        if trigger not in {"manual", "auto"}:
            raise StorageValidationError("Onbekende start van de dagelijkse verwerking.")
        try:
            with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO daily_intake_runs(run_id, trigger, status, intake_date, inventory_run_id, limits, selected)
                       VALUES (%s, %s, 'running', %s, %s, %s::jsonb, %s::jsonb)""",
                    (run_id, trigger, intake_date, inventory_run_id, _dumps(limits), _dumps(selected)),
                )
        except Exception as error:
            raise StorageError("De dagelijkse verwerking kon niet worden vastgelegd.") from error

    def finish_daily_intake_run(self, run_id: str, status: str, *, carded: list[Any] | None = None, triaged: list[Any] | None = None,
                                failed: list[Any] | None = None, note: str | None = None, error: str | None = None) -> dict[str, Any]:
        if status not in DAILY_STATUSES:
            raise StorageValidationError("Ongeldige eindstatus voor de dagelijkse verwerking.")
        with self._writer_lock, self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                f"""UPDATE daily_intake_runs SET status = %s, carded = %s::jsonb, triaged = %s::jsonb, failed = %s::jsonb,
                        note = %s, error = %s, finished_at = CURRENT_TIMESTAMP
                    WHERE run_id = %s AND status = 'running' RETURNING {self._DAILY_COLUMNS}""",
                (status, _dumps(carded or []), _dumps(triaged or []), _dumps(failed or []), note, (error or None) and error[:1000], run_id),
            )
            row = cursor.fetchone()
            if row is None:
                raise StorageValidationError("Deze run is al afgerond of bestaat niet.")
            return self._daily_row(row)

    def list_daily_intake_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        if not 1 <= int(limit) <= 50:
            raise StorageValidationError("Kies een limiet tussen 1 en 50 runs.")
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(f"SELECT {self._DAILY_COLUMNS} FROM daily_intake_runs ORDER BY started_at DESC LIMIT %s", (int(limit),))
                return [self._daily_row(row) for row in cursor.fetchall()]
        except Exception as error:
            raise StorageError("Het journaal van de dagelijkse verwerking is niet beschikbaar.") from error

    def daily_intake_history(self, since: date) -> dict[str, Any]:
        """Ruwe stof voor het innamelog per dag vanaf `since`: alle runs en de nieuwe artikelen per kalenderdag (Amsterdam)."""
        try:
            with self._connect() as connection, connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT {self._DAILY_COLUMNS} FROM daily_intake_runs WHERE intake_date >= %s ORDER BY started_at", (since,))
                runs = [self._daily_row(row) for row in cursor.fetchall()]
                cursor.execute(
                    """SELECT (r.created_at AT TIME ZONE 'Europe/Amsterdam')::date AS day, COUNT(*),
                              COUNT(*) FILTER (WHERE v.payload ->> 'scope_status' = 'in_scope')
                       FROM source_records AS r
                       LEFT JOIN LATERAL (SELECT payload FROM source_record_versions WHERE record_id = r.record_id
                                          ORDER BY version_number DESC LIMIT 1) AS v ON TRUE
                       WHERE (r.created_at AT TIME ZONE 'Europe/Amsterdam')::date >= %s
                       GROUP BY 1""",
                    (since,),
                )
                articles = {_serializable(row[0]): {"articles": int(row[1]), "in_scope": int(row[2])} for row in cursor.fetchall()}
        except Exception as error:
            raise StorageError("Het innamelog per dag is niet beschikbaar.") from error
        return {"runs": runs, "articles": articles}

    def signal_card_ids_for_runs(self, run_ids: list[str]) -> dict[str, str]:
        """Koppel extractieruns aan de signaalkaart-ID in hun resultaat."""
        ids = []
        for value in run_ids:
            try:
                ids.append(str(UUID(str(value))))
            except (TypeError, ValueError):
                continue
        if not ids:
            return {}
        with self._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                """SELECT run_id, result_payload ->> 'signal_card_id' FROM signal_card_runs
                   WHERE run_id = ANY(%s::uuid[]) AND status = 'succeeded' AND result_payload ? 'signal_card_id'""",
                (ids,),
            )
            return {str(row[0]): row[1] for row in cursor.fetchall() if row[1]}
