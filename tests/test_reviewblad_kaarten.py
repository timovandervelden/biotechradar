"""Reviewblad voor de contextkaarten: tabbladen, regels, herkomst en paden."""

from __future__ import annotations

import unittest

from scripts import maak_reviewblad_kaarten as reviewblad
from src.radar_app.kaart_context import deelopgaven, huidige_kaartenset
from tests.test_context_cards import all_cards


class ReviewbladTests(unittest.TestCase):
    def setUp(self):
        cards = all_cards()
        cards["transitiekaart"] = {"regels": [{"id": "R1", "tekst": "Een trefwoord alleen bewijst geen relatie.", "herkomst": "kaart"}],
                                   "codes": deelopgaven(huidige_kaartenset())}
        self.sheets = {sheet["name"]: sheet for sheet in reviewblad.build_sheets(cards)}

    def test_sheets_follow_the_review_order(self):
        self.assertEqual(list(self.sheets), ["Uitleg", "Opgaven", "Knelpunten voedsel", "Knelpunten overig", "Instrumenten"])

    def test_rules_come_first_and_have_a_path(self):
        first = self.sheets["Opgaven"]["rows"][1]
        self.assertEqual(first[2], "R1")
        self.assertEqual(first[-1], "transitiekaart/regels/R1")

    def test_rows_show_origin_and_a_path_per_field(self):
        rows = self.sheets["Opgaven"]["rows"][1:]
        by_path = {row[-1]: row for row in rows if row[-1]}
        self.assertEqual(by_path["transitiekaart/VT-EIWIT/bewijspunten/CON-02.B1"][4], "AI-voorstel")
        self.assertEqual(by_path["transitiekaart/VT-EIWIT/tegenvraag"][4], "bestaande kaart")
        self.assertIn("transitiekaart/VT-DIER/ja_als", by_path)

    def test_food_bottlenecks_are_separate(self):
        food = {row[0] for row in self.sheets["Knelpunten voedsel"]["rows"][1:] if row[0]}
        self.assertEqual(food, {"KG2"})


if __name__ == "__main__":
    unittest.main()
