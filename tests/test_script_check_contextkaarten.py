"""Basistests voor scripts/check_contextkaarten.py (CLI rond de contextkaart-validator)."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.radar_app.context_cards import Report

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_contextkaarten.py"


def laad_script():
    spec = importlib.util.spec_from_file_location("script_check_contextkaarten", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def draai(module, argv):
    uit = io.StringIO()
    with contextlib.redirect_stdout(uit):
        code = module.main(argv)
    return code, uit.getvalue()


class CheckContextkaartenTest(unittest.TestCase):
    def setUp(self):
        self.module = laad_script()

    def test_echte_kaarten_geven_exitcode_nul(self):
        code, uit = draai(self.module, [])
        self.assertEqual(code, 0, uit)
        self.assertIn("Uitslag: 0 fouten, 0 waarschuwingen.", uit)
        self.assertNotIn("- transitiekaart", uit)
        self.assertIn("- knelpuntenkaart:", uit)
        self.assertIn("- instrumentenkaart:", uit)

    def test_lege_map_geeft_exitcode_een_met_melding(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, uit = draai(self.module, ["--map", tmp])
        self.assertEqual(code, 1)
        self.assertIn("Geen kaarten gevonden in", uit)
        self.assertIn(tmp, uit)

    def test_niet_bestaande_map_geeft_exitcode_een(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, uit = draai(self.module, ["--map", str(Path(tmp) / "bestaat-niet")])
        self.assertEqual(code, 1)
        self.assertIn("Geen kaarten gevonden", uit)

    def test_onjuiste_kaart_geeft_fouten_en_exitcode_een(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "knelpuntenkaart.yaml").write_text("schema_versie: fout\nknelpunten: []\n", encoding="utf-8")
            code, uit = draai(self.module, ["--map", tmp])
        self.assertEqual(code, 1)
        self.assertIn("FOUT", uit)
        self.assertIn("- knelpuntenkaart: 0 objecten", uit)

    def test_alleen_een_deel_van_de_kaarten_wordt_geteld(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "instrumentenkaart.yaml").write_text("instrumenten:\n  - id: A\n  - id: B\n", encoding="utf-8")
            code, uit = draai(self.module, ["--map", tmp])
        self.assertIn("- instrumentenkaart: 2 objecten", uit)
        self.assertNotIn("- transitiekaart", uit)
        self.assertEqual(code, 1)  # de kaart voldoet niet aan het schema

    def test_geen_dict_als_kaartinhoud_telt_nul_objecten(self):
        rapport = self.module.validate_cards({})
        with mock.patch.object(self.module, "load_context_cards", return_value={"instrumentenkaart": ["geen", "dict"]}), \
                mock.patch.object(self.module, "validate_cards", return_value=rapport):
            code, uit = draai(self.module, [])
        self.assertEqual(code, 0)
        self.assertIn("- instrumentenkaart: 0 objecten", uit)

    def test_lege_yaml_en_lijst_none_tellen_nul_objecten(self):
        rapport = self.module.validate_cards({})
        cards = {"instrumentenkaart": None, "knelpuntenkaart": {"knelpunten": None}}
        with mock.patch.object(self.module, "load_context_cards", return_value=cards), \
                mock.patch.object(self.module, "validate_cards", return_value=rapport):
            code, uit = draai(self.module, [])
        self.assertEqual(code, 0)
        self.assertIn("- instrumentenkaart: 0 objecten", uit)
        self.assertIn("- knelpuntenkaart: 0 objecten", uit)

    def test_waarschuwing_is_alleen_fout_met_streng(self):
        rapport = Report(warnings=["let op: iets"])
        kaarten = {"instrumentenkaart": {"instrumenten": [{"id": "RVO-A"}]}}
        with mock.patch.object(self.module, "load_context_cards", return_value=kaarten), \
                mock.patch.object(self.module, "validate_cards", return_value=rapport):
            code_normaal, uit = draai(self.module, [])
            code_streng, _ = draai(self.module, ["--streng"])
        self.assertEqual(code_normaal, 0)
        self.assertEqual(code_streng, 1)
        self.assertIn("LET OP   let op: iets", uit)
        self.assertIn("- instrumentenkaart: 1 objecten", uit)
        self.assertIn("Uitslag: 0 fouten, 1 waarschuwingen.", uit)

    def test_fout_wordt_getoond_en_geeft_exitcode_een(self):
        rapport = Report(errors=["kapot"])
        with mock.patch.object(self.module, "load_context_cards", return_value={"knelpuntenkaart": {"knelpunten": []}}), \
                mock.patch.object(self.module, "validate_cards", return_value=rapport):
            code, uit = draai(self.module, [])
        self.assertEqual(code, 1)
        self.assertIn("FOUT     kapot", uit)

    def test_onleesbare_yaml_geeft_exception(self):
        """Huidig gedrag: een kapotte YAML-opmaak breekt het script met een parserfout, zonder nette melding."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "knelpuntenkaart.yaml").write_text("a: [onafgesloten\n", encoding="utf-8")
            with self.assertRaises(Exception):
                draai(self.module, ["--map", tmp])

    def test_herhaald_draaien_geeft_dezelfde_uitvoer(self):
        _, eerste = draai(self.module, [])
        _, tweede = draai(self.module, [])
        self.assertEqual(eerste, tweede)


if __name__ == "__main__":
    unittest.main()
