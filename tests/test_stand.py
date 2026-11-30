"""De stand van een signaal: Nederland of Internationaal. Alleen de Nederlandse stand bepaalt fase en richting."""

from __future__ import annotations

import unittest

from src.radar_app.regio import stand


def kaart(plek: str) -> dict:
    return {"event_mentions": [{"event_location": plek}]}


class StandTest(unittest.TestCase):
    def test_een_nederlands_signaal_telt_voor_nederland_wat_de_soort_ook_is(self):
        self.assertEqual(stand(kaart("Wageningen"), "stap"), "nederland")
        self.assertEqual(stand(kaart("Wageningen"), None), "nederland")

    def test_een_regel_van_de_eu_zelf_telt_voor_nederland(self):
        self.assertEqual(stand(kaart("Europese Unie"), "beleid_of_regel"), "nederland")

    def test_een_regeling_van_de_eu_zelf_telt_voor_nederland(self):
        self.assertEqual(stand(kaart("Europese Unie"), "instrument_of_regeling"), "nederland")

    def test_een_ander_bericht_van_de_eu_telt_internationaal(self):
        self.assertEqual(stand(kaart("Europese Unie"), "stap"), "internationaal")
        self.assertEqual(stand(kaart("Europese Unie"), None), "internationaal")

    def test_een_regel_van_een_lidstaat_telt_internationaal(self):
        self.assertEqual(stand(kaart("Duitsland"), "beleid_of_regel"), "internationaal")

    def test_buiten_europa_en_onbekend_tellen_internationaal(self):
        self.assertEqual(stand(kaart("Verenigde Staten"), "beleid_of_regel"), "internationaal")
        self.assertEqual(stand({}, "beleid_of_regel"), "internationaal")


if __name__ == "__main__":
    unittest.main()
