"""Vergelijkt de stand van EU-regels in de beleidsankers met de Legislative Observatory (OEIL) van het Europees Parlement.

Leest ieder kernpunt met `regel.procedure`, haalt de procedurepagina op en leidt de stand af met de `oeil`-gebeurtenissen uit
`standen` in de kaart. Toont per procedure de stand in de kaart en in OEIL, en de eerstvolgende geplande stap.
Schrijft niets: een verschil is een voorstel; de kaart bijwerken is handwerk met akkoord van productontwerper.
Gebruik: python3 scripts/check_beleidsstand.py   (exitcode 1 bij een verschil)
"""

from __future__ import annotations

import html
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.radar_app.kaartenset import load_kaartenset  # noqa: E402

OEIL = "https://oeil.europarl.europa.eu/oeil/en/procedure-file?reference="
DATUM = r"\d{2}/\d{2}/\d{4}"


def pagina_tekst(procedure: str) -> str:
    request = urllib.request.Request(OEIL + urllib.parse.quote(procedure), headers={"User-Agent": "radar-beleidsstand"})
    with urllib.request.urlopen(request, timeout=60) as response:
        ruw = response.read().decode("utf-8", "ignore")
    ruw = re.sub(r"<script.*?</script>|<style.*?</style>", "", ruw, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", ruw)))


def _gebeurtenissen(tekst: str, kop: str) -> list[tuple[str, str]]:
    begin = tekst.find(kop)
    if begin < 0:
        return []
    deel = tekst[begin + len(kop):tekst.find("Technical information", begin)]
    return [(datetime.strptime(d, "%d/%m/%Y").date().isoformat(), w.strip())
            for d, w in re.findall(rf"({DATUM}) (.*?)(?= {DATUM} |$)", deel)]


def stand_uit_oeil(tekst: str, standen: list[dict[str, Any]]) -> dict[str, Any]:
    """De verste stand waarvan de OEIL-gebeurtenis voorkomt, met haar datum, en de eerste geplande stap."""
    kop_gepland = "Forecasts pdf Forecasts Date Subject"
    gebeurd = _gebeurtenissen(tekst.split(kop_gepland)[0], "Key events")
    uit: dict[str, Any] = {"stand": None, "stand_datum": None, "volgende_stap": None}
    for stand in standen:
        treffers = [datum for datum, wat in gebeurd if stand.get("oeil") and wat.startswith(stand["oeil"])]
        if treffers:
            uit.update(stand=stand["id"], stand_datum=treffers[-1])
    gepland = _gebeurtenissen(tekst, kop_gepland)
    if gepland:
        uit["volgende_stap"] = {"datum": gepland[0][0], "wat": gepland[0][1]}
    return uit


def main() -> int:
    kaart = load_kaartenset().beleidsankers
    punten = [punt for anker in kaart["ankers"] for punt in anker["kernpunten"] if (punt.get("regel") or {}).get("procedure")]
    oeil_per_procedure: dict[str, dict[str, Any]] = {}
    verschil = False
    for punt in punten:
        regel, procedure = punt["regel"], punt["regel"]["procedure"]
        if procedure not in oeil_per_procedure:
            oeil_per_procedure[procedure] = stand_uit_oeil(pagina_tekst(procedure), kaart["standen"])
        oeil = oeil_per_procedure[procedure]
        in_kaart = (regel["stand"], regel["stand_datum"], (regel.get("volgende_stap") or {}).get("datum"))
        in_oeil = (oeil["stand"], oeil["stand_datum"], (oeil["volgende_stap"] or {}).get("datum"))
        teken = "=" if in_kaart == in_oeil else "≠"
        verschil |= teken == "≠"
        print(f"{teken} {procedure} | {punt['kop']}")
        print(f"    kaart: {in_kaart[0]} ({in_kaart[1]}), volgende stap {in_kaart[2]}")
        print(f"    OEIL:  {in_oeil[0]} ({in_oeil[1]}), volgende stap {in_oeil[2]}"
              + (f": {oeil['volgende_stap']['wat']}" if oeil["volgende_stap"] else ""))
    return 1 if verschil else 0


if __name__ == "__main__":
    raise SystemExit(main())
