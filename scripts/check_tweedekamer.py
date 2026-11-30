"""Alleen-lezen controle van de Tweede Kamer-API, rechtstreeks vanaf de runner (openbare gegevens).

Vraagt dezelfde zoektermen als de inname (`kaarten/domeinen/biotech/bronnen.json`) en toont hoeveel documenten de laatste 30 dagen
opleveren, per term en samen. Daarnaast tellen we een paar extra termen, om te zien wat de huidige termen missen.
Start niets en schrijft niets. Gebruik: python scripts/check_tweedekamer.py
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

BASE = "https://gegevensmagazijn.tweedekamer.nl/OData/v4/2.0/Document"
EXTRA_TERMS = ["eiwit", "fermentatie", "gentechnologie", "genetisch", "biotech", "alternatieve eiwit", "cellulaire landbouw",
               "kweekvis", "vleesvervang", "microalgen", "biobased", "bio-economie", "veehouderij", "voedselstrategie", "nieuwe genomische"]


def query(term: str, since: str, top: int = 100) -> tuple[int, list[dict[str, Any]], str | None]:
    term = term.replace("'", "''").lower()
    odata_filter = (f"Verwijderd eq false and Datum ge {since}T00:00:00Z and "
                    f"(contains(tolower(Onderwerp),'{term}') or contains(tolower(Titel),'{term}'))")
    url = f"{BASE}?$filter={urllib.parse.quote(odata_filter)}&$orderby=Datum%20desc&$top={top}&$count=true"
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "radar-diagnose"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8"))
        return response.status, data.get("value") or [], None
    except Exception as error:  # noqa: BLE001 - diagnose: toon iedere fout
        return getattr(error, "code", 0), [], f"{type(error).__name__}: {error}"[:200]


def main() -> int:
    terms = json.loads((Path(__file__).resolve().parents[1] / "kaarten/domeinen/biotech/bronnen.json").read_text(encoding="utf-8"))
    feed = next(item for item in terms["feeds"] if item["id"] == "v5_tweedekamer_eiwit_biotech") if "feeds" in terms else \
        next(item for item in terms if item.get("id") == "v5_tweedekamer_eiwit_biotech")
    since = (datetime.now(timezone.utc) - timedelta(days=30)).date().isoformat()
    report: dict[str, Any] = {"since": since, "huidige_termen": {}, "extra_termen": {}}
    union: dict[str, dict[str, Any]] = {}
    for term in feed["terms"]:
        status, rows, error = query(term, since)
        report["huidige_termen"][term] = {"http": status, "aantal": len(rows), **({"fout": error} if error else {})}
        for row in rows:
            union[row["Id"]] = {"datum": str(row.get("Datum"))[:10], "soort": row.get("Soort"), "onderwerp": str(row.get("Onderwerp") or "")[:110],
                                "dossier": str(row.get("Titel") or "")[:60], "term": term}
    report["huidige_termen_samen_uniek"] = len(union)
    report["nieuwste_documenten"] = sorted(union.values(), key=lambda item: item["datum"], reverse=True)[:15]
    current = set(union)
    for term in EXTRA_TERMS:
        status, rows, error = query(term, since)
        new = [row for row in rows if row["Id"] not in current]
        report["extra_termen"][term] = {"http": status, "aantal": len(rows), "niet_in_huidige_termen": len(new),
                                        "voorbeelden": [str(row.get("Onderwerp") or row.get("Titel") or "")[:100] for row in new[:3]],
                                        **({"fout": error} if error else {})}
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
