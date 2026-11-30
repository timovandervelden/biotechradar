"""Bewaakt de vorm van `src/radar_app`: de richting van de lagen, de grootte van bestanden en het contract van de opslag.

De richting is: kaarten, dan regels, dan opslag, dan diensten, dan HTTP. Een laag gebruikt alleen de lagen vóór zich.
De test leest de bestanden met de AST en voert de modules niet uit.

De tabel `GROTE_BESTANDEN` noemt de bestanden die de grens voor de grootte nog niet halen. De tabel wordt alleen korter.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "src" / "radar_app"

KAARTEN = {"kaartenset", "kaart_context", "context_cards"}
# Zuivere regels en begrippen: geen opslag, geen model, geen HTTP. Een dienst die een regel nodig heeft, importeert hem van hier.
REGELS = {
    "feitenblad", "inhoud_op_kaart", "ontdubbelen", "regio", "signaalkaart_contract", "source_register", "source_scope_regel",
    "step_errors", "text_quality", "triage_regel",
}

MAX_REGELS = 800
# Deze bestanden zijn groter dan MAX_REGELS. Het getal is hun plafond.
GROTE_BESTANDEN = {
    "signal_extraction.py": 2050,
    "storage_entities.py": 1500,
    "briefing_lab.py": 1450,
    "ontwikkelingen/plaatsing.py": 1250,
    "transitie_demo.js": 1950,
    "index.html": 1750,
    "radar.js": 1450,
    "prototype_pages.js": 1250,
    "kaart.js": 1000,
    "followed.js": 850,
}

# Zo heet de opslag in de code die haar gebruikt.
OPSLAGNAMEN = {"store", "store()", "self.store", "self._store", "application.store"}


def modules() -> dict[str, Path]:
    """Iedere module van de app, met een naam ten opzichte van `radar_app` (bijvoorbeeld `ontwikkelingen.kern`)."""
    return {".".join(pad.relative_to(APP).with_suffix("").parts): pad
            for pad in sorted(APP.rglob("*.py")) if pad.name != "__init__.py"}


def imports_van(naam: str, pad: Path, alle: dict[str, Path]) -> set[str]:
    """De modules van de app die dit bestand importeert, ook binnen een functie."""
    pakket = naam.split(".")[:-1]
    gevonden: set[str] = set()
    for knoop in ast.walk(ast.parse(pad.read_text(encoding="utf-8"), filename=str(pad))):
        if isinstance(knoop, ast.Import):
            gevonden |= {alias.name.split("radar_app.", 1)[1] for alias in knoop.names if "radar_app." in alias.name}
            continue
        if not isinstance(knoop, ast.ImportFrom):
            continue
        delen = (knoop.module or "").split(".") if knoop.module else []
        if knoop.level:
            stam = ".".join([*pakket[:len(pakket) - (knoop.level - 1)], *delen])
        elif "radar_app" in delen:
            stam = ".".join(delen[delen.index("radar_app") + 1:])
        else:
            continue
        namen = {f"{stam}.{alias.name}" if stam else alias.name for alias in knoop.names} & set(alle)
        gevonden |= namen or ({stam} if stam in alle else set())
    return gevonden - {naam}


def is_opslag(naam: str) -> bool:
    return naam.startswith("storage")


def is_http(naam: str) -> bool:
    return naam in {"server", "server_routes", "http_routes", "public_gateway"} or naam.startswith("routes_")


class LaagTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.alle = modules()
        cls.imports = {naam: imports_van(naam, pad, cls.alle) for naam, pad in cls.alle.items()}

    def test_de_lezer_vindt_de_imports(self):
        self.assertIn("storage_core", self.imports["storage_intake"])
        self.assertIn("kaart_context", self.imports["ontwikkelingen.kern"])
        self.assertIn("ontwikkelingen.kern", self.imports["ontwikkelingen.plaatsing"])

    def test_alleen_de_http_laag_gebruikt_de_http_laag(self):
        fout = {naam: sorted(filter(is_http, doelen)) for naam, doelen in self.imports.items() if not is_http(naam) and any(map(is_http, doelen))}
        self.assertEqual(fout, {})

    def test_de_kaarten_gebruiken_alleen_de_kaarten(self):
        fout = {naam: sorted(self.imports[naam] - KAARTEN) for naam in KAARTEN if self.imports[naam] - KAARTEN}
        self.assertEqual(fout, {})

    def test_de_regels_gebruiken_alleen_de_kaarten_en_de_regels(self):
        fout = {naam: sorted(self.imports[naam] - KAARTEN - REGELS) for naam in REGELS if self.imports[naam] - KAARTEN - REGELS}
        self.assertEqual(fout, {}, "Een regel kent geen opslag, model of dienst. Geef de dienst mee wat de regel nodig heeft.")

    def test_de_opslag_gebruikt_alleen_wat_onder_haar_ligt(self):
        """Onder de opslag liggen de kaarten, de regels en iedere module die zelf niets uit de app importeert."""
        onder = KAARTEN | REGELS | {naam for naam, doelen in self.imports.items() if not doelen}
        omhoog = {naam: sorted(doel for doel in doelen if not is_opslag(doel) and doel not in onder)
                  for naam, doelen in self.imports.items() if is_opslag(naam)}
        self.assertEqual({naam: doelen for naam, doelen in omhoog.items() if doelen}, {},
                         "De opslag gebruikt alleen de opslag, de kaarten, de regels en modules zonder eigen imports. "
                         "Een import omhoog hoort in de dienst.")


class GrootteTest(unittest.TestCase):
    def test_een_bestand_blijft_onder_zijn_plafond(self):
        bestanden = [pad for patroon in ("*.py", "*.js", "*.html") for pad in APP.rglob(patroon)]
        self.assertGreater(len(bestanden), 100)
        te_groot = {}
        for pad in bestanden:
            naam = pad.relative_to(APP).as_posix()
            regels = len(pad.read_text(encoding="utf-8").splitlines())
            if regels > GROTE_BESTANDEN.get(naam, MAX_REGELS):
                te_groot[naam] = regels
        self.assertEqual(te_groot, {}, f"Splits het bestand. Een nieuw bestand heeft hoogstens {MAX_REGELS} regels.")

    def test_de_tabel_noemt_alleen_bestanden_boven_de_grens(self):
        klein = {naam for naam in GROTE_BESTANDEN if len((APP / naam).read_text(encoding="utf-8").splitlines()) <= MAX_REGELS}
        self.assertEqual(klein, set(), "Dit bestand past onder de grens. Haal het uit GROTE_BESTANDEN.")


def proeven_op_de_opslag(bron: str, in_opslag: bool = False) -> list[int]:
    """Regels die vragen of de opslag een functie of veld heeft: `hasattr(store, ...)` of `getattr(store, ..., terugval)`."""
    doelen = OPSLAGNAMEN | ({"self"} if in_opslag else set())
    regels = []
    for knoop in ast.walk(ast.parse(bron)):
        if not (isinstance(knoop, ast.Call) and isinstance(knoop.func, ast.Name) and knoop.args):
            continue
        vraagt = (knoop.func.id == "hasattr" and len(knoop.args) == 2) or (knoop.func.id == "getattr" and len(knoop.args) == 3)
        if vraagt and ast.unparse(knoop.args[0]) in doelen:
            regels.append(knoop.lineno)
    return sorted(regels)


class OpslagContractTest(unittest.TestCase):
    def test_de_lezer_herkent_een_proef(self):
        dienst = 'a = store.x() if hasattr(store, "x") else []\nb = getattr(self.store, "y", None)\nc = getattr(fout, "code", None)\n'
        self.assertEqual(proeven_op_de_opslag(dienst), [1, 2])
        self.assertEqual(proeven_op_de_opslag('hasattr(self, "x")\n'), [])
        self.assertEqual(proeven_op_de_opslag('hasattr(self, "x")\n', in_opslag=True), [1])

    def test_geen_code_vraagt_of_de_opslag_een_functie_heeft(self):
        """De opslag is één klasse met een vast contract. Na een hernoeming moet de aanroep falen, niet stil een ander pad kiezen."""
        proeven = [f"{pad.relative_to(APP).as_posix()}:{regel}" for pad in sorted(APP.rglob("*.py"))
                   for regel in proeven_op_de_opslag(pad.read_text(encoding="utf-8"), is_opslag(pad.stem))]
        self.assertEqual(proeven, [], "Roep de functie van de opslag direct aan.")


if __name__ == "__main__":
    unittest.main()
