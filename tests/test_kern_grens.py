"""Bewaakt de grens van het pakket radar_app.ontwikkelingen.

De kern (van signaal naar ontwikkeling) moet als geheel uit het prototype te halen zijn. Daarom mag zij niets
importeren uit de brede opslagklasse of de HTTP-laag. Deze test leest de imports met de
AST, zonder de modules uit te voeren.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

PAKKET = Path(__file__).resolve().parents[1] / "src" / "radar_app" / "ontwikkelingen"

# Brede opslag en HTTP-laag: hier mag de kern niet van afhangen.
VERBODEN = {
    "storage", "storage_ontwikkelingen", "storage_triage", "storage_ai_runs", "storage_bronoverzicht", "storage_review",
    "server", "server_routes", "http_routes",
    "daily_intake", "own_intake", "signal_extraction", "article_batches",
}

# Gedeelde bouwstenen die de kern wel mag gebruiken. Nieuwe afhankelijkheden hier bewust toevoegen.
TOEGESTAAN = {
    "taalmodel", "storage_core", "step_errors", "openrouter_transport", "jev_client", "signal_triage", "triage_regel",
    "kaartenset", "kaart_context", "context_cards", "configuration", "statussen", "regio", "ontdubbelen",
}


def imports_van(pad: Path) -> set[str]:
    """Alle radar_app-modules die dit bestand importeert, als naam zonder pakketpad."""
    boom = ast.parse(pad.read_text(encoding="utf-8"), filename=str(pad))
    namen: set[str] = set()
    for knoop in ast.walk(boom):
        if isinstance(knoop, ast.ImportFrom):
            module = knoop.module or ""
            if knoop.level == 2 or module.startswith("radar_app.") or module.startswith("src.radar_app."):
                namen.add(module.split(".")[-1] if knoop.level == 2 else module.split(".")[2 if module.startswith("src.") else 1])
            elif knoop.level == 1 and module:
                namen.add(f"./{module}")
        elif isinstance(knoop, ast.Import):
            for alias in knoop.names:
                if alias.name.startswith(("radar_app.", "src.radar_app.")):
                    namen.add(alias.name.split(".")[2 if alias.name.startswith("src.") else 1])
    return namen


class KernGrensTest(unittest.TestCase):
    def test_pakket_bestaat_met_de_verwachte_modules(self):
        bestanden = {p.name for p in PAKKET.glob("*.py")}
        for naam in ("kern.py", "definitie.py", "plaatsing.py", "plaatsing_jev.py", "jev.py", "ontwikkeling.py", "baseline.py", "poorten.py"):
            self.assertIn(naam, bestanden)

    def test_kern_importeert_niets_uit_legacy_opslag_of_http(self):
        for pad in sorted(PAKKET.glob("*.py")):
            namen = {n for n in imports_van(pad) if not n.startswith("./")}
            fout = namen & VERBODEN
            self.assertFalse(fout, f"{pad.name} importeert uit de verboden laag: {sorted(fout)}")

    def test_kern_gebruikt_alleen_bekende_gedeelde_bouwstenen(self):
        for pad in sorted(PAKKET.glob("*.py")):
            namen = {n for n in imports_van(pad) if not n.startswith("./")}
            onbekend = namen - TOEGESTAAN
            self.assertFalse(onbekend, f"{pad.name} importeert een module die niet in TOEGESTAAN staat: {sorted(onbekend)}. "
                                       "Voeg hem bewust toe aan de lijst, of houd hem buiten de kern.")

    def test_oude_paden_bestaan_niet_meer(self):
        app = PAKKET.parent
        for oud in ("development_kern", "development_codebook", "signal_placement", "placement_jev",
                    "followed_developments", "development_baseline"):
            self.assertFalse((app / f"{oud}.py").exists(), f"{oud}.py is terug; importeer uit radar_app.ontwikkelingen")
        self.assertFalse((PAKKET / "technologie.py").exists(), "technologie.py is terug; de innovatie van een ontwikkeling staat in innovatie.py")

    def test_een_definitie_heeft_geen_typen(self):
        definitie = (PAKKET / "definitie.py").read_text(encoding="utf-8")
        self.assertNotIn("typen", definitie.lower(), "een definitie heeft object, verandering, ankers en grenzen; geen typen")


if __name__ == "__main__":
    unittest.main()
