"""Exporteer per vraagtype één echt Jev-antwoord uit de onderzoeksopslag (stap 1 van het stappenplan duiding).

Alleen-lezen. Draait op de VPS met de bestaande omgeving:

    .venv/bin/python /tmp/export_jev_testgevallen.py --uit /tmp/jev-testgevallen.json

- Noul: de laatste geslaagde triagerun (`signal_triage_runs`).
- Choice: de laatste geslaagde scope-run (`source_scope_jev_runs`), vraag `domein`.
- Daarnaast: aantallen en kosten van alle Jev-runs, als hulp bij de budgetstand.
Het script heeft alleen psycopg en de standaardbibliotheek nodig.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import sys

DEFAULT_ENV_FILE = Path.home() / ".config" / "biotech-radar-v5a-new-pipeline.env"


def database_url(env_file: Path) -> str:
    url = os.environ.get("RADAR_RESEARCH_DATABASE_URL", "").strip()
    if url:
        return url
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            if key.strip() == "RADAR_RESEARCH_DATABASE_URL":
                return value.strip().strip('"').strip("'")
    raise SystemExit(f"RADAR_RESEARCH_DATABASE_URL ontbreekt (omgeving of {env_file}).")


def connect(url: str):
    import psycopg

    connection = psycopg.connect(url)
    connection.read_only = True
    return connection


def _plain(value):
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _is_live(usage, cost) -> bool:
    """Een echte aanroep heeft tokengebruik of kosten; de nepserver niet."""
    tokens = 0
    if isinstance(usage, dict):
        for key in ("prompt_tokens", "input_tokens", "total_tokens", "completion_tokens"):
            if isinstance(usage.get(key), (int, float)):
                tokens += usage[key]
    return tokens > 0 or (cost is not None and Decimal(str(cost)) > 0)


def latest_run(cursor, table: str, question_type: str) -> dict | None:
    cursor.execute(
        f"""SELECT run_id, model_id, created_at, frozen_input, raw_response, usage, cost_usd, result_payload
            FROM {table}
            WHERE status = 'succeeded' AND raw_response IS NOT NULL AND model_id ILIKE '%%jev%%'
            ORDER BY created_at DESC LIMIT 25"""
    )
    for run_id, model_id, created_at, frozen, raw, usage, cost, result in cursor.fetchall():
        if not _is_live(usage, cost):
            continue
        request = (frozen or {}).get("request") or {}
        questions = request.get("questions") or {}
        if not any(isinstance(q, dict) and q.get("type") == question_type for q in questions.values()):
            continue
        return {
            "bron_tabel": table,
            "run_id": str(run_id),
            "model_id": model_id,
            "gemaakt_op": _plain(created_at),
            "verzoek": request,
            "ruw_antwoord": raw,
            "gebruik": usage,
            "kosten_usd": _plain(cost),
            "uitkomst_app": result,
        }
    return None


def totals(cursor, table: str) -> dict:
    cursor.execute(
        f"""SELECT status, count(*), coalesce(sum(cost_usd), 0), min(created_at), max(created_at)
            FROM {table} WHERE model_id ILIKE '%%jev%%' GROUP BY status ORDER BY status"""
    )
    rows = cursor.fetchall()
    return {
        "per_status": {status: {"runs": count, "kosten_usd": _plain(cost)} for status, count, cost, _, _ in rows},
        "eerste": _plain(min((row[3] for row in rows), default=None)),
        "laatste": _plain(max((row[4] for row in rows), default=None)),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--uit", type=Path, required=True, help="Pad voor het JSON-bestand.")
    parser.add_argument("--env-bestand", type=Path, default=DEFAULT_ENV_FILE)
    args = parser.parse_args(argv)

    with connect(database_url(args.env_bestand)) as connection, connection.cursor() as cursor:
        noul = latest_run(cursor, "signal_triage_runs", "noul")
        choice = latest_run(cursor, "source_scope_jev_runs", "choice")
        summary = {
            "triage": totals(cursor, "signal_triage_runs"),
            "scope": totals(cursor, "source_scope_jev_runs"),
        }
    export = {
        "doel": "Echte Jev-antwoorden als testgeval (stappenplan duiding, stap 1).",
        "gemaakt_op": datetime.now(timezone.utc).isoformat(),
        "noul": noul,
        "choice": choice,
        "totalen": summary,
    }
    args.uit.write_text(json.dumps(export, ensure_ascii=False, indent=2, default=_plain), encoding="utf-8")
    print(f"Geschreven: {args.uit}")
    print(f"- Noul gevonden: {'ja' if noul else 'nee'}; Choice gevonden: {'ja' if choice else 'nee'}")
    for name, block in summary.items():
        runs = sum(item["runs"] for item in block["per_status"].values())
        cost = sum(item["kosten_usd"] or 0 for item in block["per_status"].values())
        print(f"- {name}: {runs} Jev-runs, samen ${cost:.5f}, laatste {block['laatste']}")
    return 0 if noul and choice else 2


if __name__ == "__main__":
    sys.exit(main())
