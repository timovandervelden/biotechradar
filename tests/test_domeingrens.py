"""Bewaakt de grens tussen generieke code en domeininhoud.

De radar moet meer dan één domein aankunnen. Generieke code staat in `src/`. Alles wat bij een domein hoort, staat
in `kaarten/domeinen/<domein>/`. De code leest die kaarten alleen via `src/radar_app/kaartenset.py`, met
`load_kaartenset` of `pad(sleutel)`.

Twee tellingen houden die grens vast:

- **Domeinwoorden.** Hoe vaak een bestand in `src/` biotech, voedsel of landbouw noemt.
- **Kaartpaden.** Hoe vaak een Python-bestand in `src/` zelf een pad naar `kaarten/` of `domeinen/` maakt.

Domeinwoorden gaan stap voor stap uit `src/`. Daarom mag een telling dalen en mag een bestand verdwijnen. De
test faalt alleen als het erger wordt. Hij leest de bestanden als tekst en met de AST, zonder de modules uit te
voeren.
"""

from __future__ import annotations

import ast
import re
import unittest
from collections.abc import Callable
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"

DOMEINWOORD = re.compile(r"biotech|voedsel|landbouw", re.IGNORECASE)
SUFFIXEN = {".py", ".js", ".html", ".sql", ".css", ".json"}

KAARTENSET = "radar_app/kaartenset.py"

# Deze aantallen mogen alleen dalen. Haal je domeinwoorden weg, verlaag dan het getal.
# Een nieuw bestand of een hoger getal vraagt om domeininhoud in kaarten/domeinen/<domein>/.
DOMEINWOORDEN_NOG: dict[str, int] = {
    "radar_app/configuration.py": 1,
    "radar_app/content_cleaning.py": 1,
    "radar_app/content_extraction.py": 1,
    "radar_app/context_cards.py": 1,
    "radar_app/context_management.py": 3,
    "radar_app/guide.js": 10,
    "radar_app/index.html": 12,
    "radar_app/ontwikkelingen/baseline.py": 5,
    "radar_app/ontwikkelingen/ontwikkeling.py": 3,
    "radar_app/openrouter_transport.py": 2,
    "radar_app/own_intake.py": 2,
    "radar_app/prototype_pages.js": 26,
    "radar_app/public_gateway.py": 1,
    "radar_app/schema.sql": 4,
    "radar_app/scope_engine.py": 2,
    "radar_app/server.py": 1,
    "radar_app/source_scope_jev.py": 2,
    "radar_app/start.js": 7,
    "radar_app/transitie_demo.js": 42,
    "radar_app/writing_rules.py": 1,
}

# Ook deze aantallen mogen alleen dalen. Lees een kaart via kaartenset.pad(...) of load_kaartenset().
KAARTPADEN_NOG: dict[str, int] = {}

# Woorden uit de vorm van één verandertheorie (kanten, onderdelen en bakken van VT-SAMENVATTING). Code leest groepen, onderdelen en
# bakken uit de transitiekaart, zodat een andere transitie andere assen kan hebben. Ook deze aantallen mogen alleen dalen.
KANTWOORD = re.compile(r"\b(opbouw|afbouw|optimalisatie|productie|consumptie|keten|ecologisch|sociaal|economisch)\b", re.IGNORECASE)
KANTWOORDEN_NOG: dict[str, int] = {
    "radar_app/context_management.py": 1,
    "radar_app/feitenblad.py": 1,
    "radar_app/ontwikkelingen/baseline.py": 1,
    "radar_app/ontwikkelingen/definitie.py": 2,
    "radar_app/ontwikkelingen/feiten.py": 1,
    "radar_app/ontwikkelingen/plaatsing.py": 1,
    "radar_app/signaalkaart_contract.py": 1,
    "radar_app/storage_companies.py": 1,
}


def bronbestanden(suffixen: set[str]) -> list[tuple[str, Path]]:
    """Alle bestanden in src/ met een van deze extensies, als (pad ten opzichte van src/, pad)."""
    return [(p.relative_to(SRC).as_posix(), p) for p in sorted(SRC.rglob("*"))
            if p.is_file() and p.suffix in suffixen and "__pycache__" not in p.parts]


def tel_domeinwoorden(naam: str, tekst: str) -> int:
    """Hoe vaak het bestand een domeinwoord noemt."""
    return len(DOMEINWOORD.findall(tekst))


def tekstconstanten(naam: str, bron: str) -> list[str]:
    """De tekstconstanten in een Python-bestand, zonder docstrings."""
    boom = ast.parse(bron, filename=naam)
    docstrings: set[ast.AST] = set()
    for knoop in ast.walk(boom):
        if isinstance(knoop, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and knoop.body:
            eerste = knoop.body[0]
            if isinstance(eerste, ast.Expr) and isinstance(eerste.value, ast.Constant):
                docstrings.add(eerste.value)
    return [knoop.value for knoop in ast.walk(boom) if isinstance(knoop, ast.Constant) and isinstance(knoop.value, str) and knoop not in docstrings]


def tel_kaartpaden(naam: str, bron: str) -> int:
    """Hoeveel tekstconstanten zelf naar kaarten/ of domeinen/ wijzen. Docstrings tellen niet mee."""
    if naam == KAARTENSET:
        return 0
    return sum(1 for tekst in tekstconstanten(naam, bron) if tekst in {"kaarten", "domeinen"} or "kaarten/" in tekst or "domeinen/" in tekst)


def tel_kantwoorden(naam: str, bron: str) -> int:
    """Hoe vaak de tekstconstanten een kant, onderdeel of bak van de verandertheorie noemen. Docstrings tellen niet mee."""
    return sum(len(KANTWOORD.findall(tekst)) for tekst in tekstconstanten(naam, bron))


def overschrijdingen(
    suffixen: set[str], teller: Callable[[str, str], int], toegestaan: dict[str, int]
) -> list[tuple[str, int, int]]:
    """Bestanden die vaker treffen dan de lijst toestaat, als (pad, gemeten, toegestaan)."""
    uit = []
    for naam, pad in bronbestanden(suffixen):
        gemeten = teller(naam, pad.read_text(encoding="utf-8"))
        if gemeten > toegestaan.get(naam, 0):
            uit.append((naam, gemeten, toegestaan.get(naam, 0)))
    return uit


class DomeingrensTest(unittest.TestCase):
    def test_src_noemt_niet_vaker_een_domeinwoord(self):
        fouten = [
            f"{naam} noemt {gemeten} keer een domeinwoord, de lijst staat {maximum} toe. "
            "Zet domeininhoud in kaarten/domeinen/<domein>/ en lees die via de kaartenset."
            for naam, gemeten, maximum in overschrijdingen(SUFFIXEN, tel_domeinwoorden, DOMEINWOORDEN_NOG)
        ]
        if fouten:
            self.fail("\n".join(fouten))

    def test_alleen_de_kaartenset_maakt_paden_naar_de_kaarten(self):
        fouten = [
            f"{naam} maakt {gemeten} keer zelf een pad naar kaarten/ of domeinen/, de lijst staat {maximum} toe. "
            "Lees het bestand via kaartenset.pad(...) of load_kaartenset()."
            for naam, gemeten, maximum in overschrijdingen({".py"}, tel_kaartpaden, KAARTPADEN_NOG)
        ]
        if fouten:
            self.fail("\n".join(fouten))

    def test_src_noemt_niet_vaker_een_kant_onderdeel_of_bak(self):
        fouten = [
            f"{naam} noemt {gemeten} keer een kant, onderdeel of bak van de verandertheorie, de lijst staat {maximum} toe. "
            "Lees groepen, onderdelen en bakken uit de transitiekaart (fasen, paden_criteria.onderdelen, bakken)."
            for naam, gemeten, maximum in overschrijdingen({".py"}, tel_kantwoorden, KANTWOORDEN_NOG)
        ]
        if fouten:
            self.fail("\n".join(fouten))

    def test_de_tellers_zien_een_treffer(self):
        self.assertIn(KAARTENSET, {naam for naam, _ in bronbestanden({".py"})}, "De bestandslijst ziet src/ niet.")
        self.assertEqual(tel_domeinwoorden("radar_app/x.js", "Biotech en voedsel"), 2)
        bron = '"""Leest geen kaarten/ zelf."""\nx = ROOT / "kaarten" / "a.yaml"\n'
        self.assertEqual(tel_kaartpaden("radar_app/x.py", bron), 1)
        self.assertEqual(tel_kaartpaden("radar_app/x.py", 'p = f"domeinen/{d}/lens.yaml"\n'), 1)
        self.assertEqual(tel_kantwoorden("radar_app/x.py", '"""Opbouw in de docstring telt niet."""\nkant = "opbouw" if x else "Afbouw"\n'), 2)


if __name__ == "__main__":
    unittest.main()
