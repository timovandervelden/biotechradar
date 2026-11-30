"""Gezamenlijk budgetregister en pogingenboekhouding voor alle modelaanroepen.

Alle AI-stappen delen één register (`extraction_budget_register`, sleutel
`first-model-trial`). Dit bestand bevat de enige SQL die dat register wijzigt.

- Een poging reserveert vooraf de maximale profielkosten.
- Na afloop wordt de reservering vrijgegeven en het werkelijke bedrag geboekt.
- Is het bedrag onbekend, dan blijft de reservering als onbekend verbruik staan.
- Is de aanroep nooit gestart of weigerde de provider haar vóór verwerking (`not_started`), dan komt de reservering vrij.
- Bij een onzekere uitkomst (`uncertain`) blijft de reservering staan.

De functies werken op een open cursor, zodat de aanroeper budget en
stapspecifieke rijen in één transactie schrijft.
"""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from uuid import uuid4

from .storage_core import StorageBudgetError, StorageError, StorageValidationError
from .transport_errors import REFUSED_ERROR_PATTERN

BUDGET_KEY = "first-model-trial"
MISSING_REGISTER = "Het gezamenlijke kostenregister ontbreekt."

# Pogingentabellen per stap: (pogingentabel, runkolom, runtabel, runsleutel).
ATTEMPT_TABLES: dict[str, tuple[str, str, str, str]] = {
    "signal_card": ("signal_card_attempts", "run_id", "signal_card_runs", "run_id"),
}


# Een poging die niet als herstelpoging telt. Of de provider weigerde vóór verwerking: er is niets verwerkt en niets
# betaald (oudere pogingen met HTTP 402 of 429 zijn alleen aan de foutmelding te herkennen). Of de provider gaf een leeg
# antwoord: een storing, geen oordeel over de bron. Alleen voor `signal_card_attempts`.
REJECTED_ATTEMPT_SQL = (
    f"(status = 'uncertain' AND (cost_status = 'not_started' OR error ~ '{REFUSED_ERROR_PATTERN}'))"
    " OR EXISTS (SELECT 1 FROM signal_card_responses AS empty_response"
    " WHERE empty_response.attempt_id = signal_card_attempts.attempt_id"
    " AND btrim(empty_response.raw_response ->> 'content') IN ('', '{}'))"
)


def _tables(kind: str) -> tuple[str, str, str, str]:
    try:
        return ATTEMPT_TABLES[kind]
    except KeyError as error:
        raise StorageValidationError("Onbekende soort modelrun.") from error


def _dumps(value: Any) -> str | None:
    return json.dumps(value, ensure_ascii=False) if value is not None else None


def reserve(cursor, amount: Decimal, message: str) -> None:
    """Reserveer `amount`, of weiger met `message` als het budget op is."""
    if amount < 0:
        raise StorageValidationError("Een budgetreservering mag niet negatief zijn.")
    cursor.execute(
        "SELECT limit_eur, reserved_eur, spent_eur, unknown_eur FROM extraction_budget_register WHERE budget_key = %s FOR UPDATE",
        (BUDGET_KEY,),
    )
    budget = cursor.fetchone()
    if budget is None:
        raise StorageError(MISSING_REGISTER)
    used = sum(Decimal(str(value)) for value in budget[1:])
    if used + amount > Decimal(str(budget[0])):
        raise StorageBudgetError(message)
    cursor.execute(
        "UPDATE extraction_budget_register SET reserved_eur = reserved_eur + %s, updated_at = CURRENT_TIMESTAMP WHERE budget_key = %s",
        (str(amount), BUDGET_KEY),
    )


def settle(cursor, reserved: Decimal, actual: Decimal | None, cost_status: str) -> None:
    """Geef de reservering vrij en boek werkelijk of onbekend verbruik."""
    unknown = reserved if cost_status == "unknown" and actual is None else Decimal("0")
    cursor.execute(
        """UPDATE extraction_budget_register
           SET reserved_eur = GREATEST(0, reserved_eur - %s), spent_eur = spent_eur + %s,
               unknown_eur = unknown_eur + %s, updated_at = CURRENT_TIMESTAMP
           WHERE budget_key = %s""",
        (str(reserved), str(actual or Decimal("0")), str(unknown), BUDGET_KEY),
    )
    if cursor.rowcount != 1:
        raise StorageError(MISSING_REGISTER)


def cost_values(values: dict[str, Any]) -> tuple[Decimal | None, str]:
    """Lees `actual_cost_eur` en `cost_status` uit afsluitwaarden."""
    actual = values.get("actual_cost_eur")
    actual_decimal = Decimal(str(actual)) if actual is not None else None
    return actual_decimal, values.get("cost_status") or ("known" if actual_decimal is not None else "unknown")


def open_attempt(cursor, kind: str, run_id: str, amount: Decimal, message: str, *,
                 attempt_number: int | None = None, chunk_index: int | None = None) -> str:
    """Reserveer budget en leg een lopende poging vast. Geeft de poging-ID."""
    attempts, run_column, _, _ = _tables(kind)
    reserve(cursor, amount, message)
    if attempt_number is None:
        cursor.execute(f"SELECT COALESCE(MAX(attempt_number), 0) FROM {attempts} WHERE {run_column} = %s", (run_id,))
        attempt_number = int(cursor.fetchone()[0]) + 1
    attempt_id = str(uuid4())
    columns = f"attempt_id, {run_column}, attempt_number, status, reserved_eur, cost_status"
    params: tuple[Any, ...] = (attempt_id, run_id, attempt_number, str(amount))
    if chunk_index is not None:
        columns += ", chunk_index"
        params += (chunk_index,)
    placeholders = "%s, %s, %s, 'running', %s, 'unknown'" + (", %s" if chunk_index is not None else "")
    cursor.execute(f"INSERT INTO {attempts}({columns}) VALUES ({placeholders})", params)
    return attempt_id


def retry_gate(cursor, kind: str, run_id: str, max_retries: int, *, unknown_message: str,
               succeeded_status: str = "succeeded") -> dict[str, Any] | None:
    """Vergrendel de run. Geeft een eindstatus, of None als een nieuwe poging mag."""
    attempts, run_column, runs, run_key = _tables(kind)
    cursor.execute(f"SELECT status FROM {runs} WHERE {run_key} = %s FOR UPDATE", (run_id,))
    run = cursor.fetchone()
    if run is None:
        raise StorageValidationError(unknown_message)
    # Een poging die de provider vóór verwerking weigerde (HTTP 402 of 429) kostte niets en telt niet als herstelpoging.
    cursor.execute(f"SELECT COUNT(*) FROM {attempts} WHERE {run_column} = %s AND NOT ({REJECTED_ATTEMPT_SQL})", (run_id,))
    last_number = int(cursor.fetchone()[0])
    if run[0] == succeeded_status:
        return {"status": "succeeded", "run_id": run_id}
    if run[0] == "running":
        return {"status": "running", "run_id": run_id}
    if last_number >= max_retries + 1:
        return {"status": "blocked", "run_id": run_id}
    return None


def lock_attempt(cursor, kind: str, run_id: str, attempt_id: str) -> tuple[Decimal, str] | None:
    """Vergrendel een poging. Geeft (reservering, status) of None."""
    attempts, run_column, _, _ = _tables(kind)
    cursor.execute(
        f"SELECT reserved_eur, status FROM {attempts} WHERE attempt_id = %s AND {run_column} = %s FOR UPDATE",
        (attempt_id, run_id),
    )
    row = cursor.fetchone()
    return (Decimal(str(row[0])), row[1]) if row is not None else None


def settle_attempt(cursor, reserved: Decimal, status: str, actual: Decimal | None, cost_status: str) -> None:
    """Boek een afgesloten poging af; een onzekere poging houdt haar reservering, tenzij zij nooit is gestart."""
    if status != "uncertain" or cost_status == "not_started":
        settle(cursor, reserved, actual, cost_status)


def record_attempt(cursor, kind: str, attempt_id: str, *, status: str, actual: Decimal | None,
                   cost_status: str, raw_response: Any = None, error: str | None = None) -> None:
    """Schrijf de uitkomst van een poging."""
    attempts, _, _, _ = _tables(kind)
    cursor.execute(
        f"""UPDATE {attempts} SET status = %s, actual_cost_eur = %s, cost_status = %s, raw_response = %s::jsonb,
               error = %s, updated_at = CURRENT_TIMESTAMP WHERE attempt_id = %s""",
        (status, str(actual) if actual is not None else None, cost_status, _dumps(raw_response), error, attempt_id),
    )


def snapshot(cursor) -> dict[str, Any]:
    """Lees de actuele stand van het register."""
    cursor.execute(
        "SELECT limit_eur, reserved_eur, spent_eur, unknown_eur, updated_at FROM extraction_budget_register WHERE budget_key = %s",
        (BUDGET_KEY,),
    )
    row = cursor.fetchone()
    if row is None:
        raise StorageError(MISSING_REGISTER)
    return {
        "budget_key": BUDGET_KEY,
        "limit_eur": Decimal(str(row[0])),
        "reserved_eur": Decimal(str(row[1])),
        "spent_eur": Decimal(str(row[2])),
        "unknown_eur": Decimal(str(row[3])),
        "updated_at": row[4],
    }
