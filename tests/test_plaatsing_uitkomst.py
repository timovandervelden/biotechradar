"""De uitkomst van de AI-toets staat in een eigen kolom. Oude rijen krijgen hem eenmalig uit de vaste redenzinnen."""

import unittest

from _storage_extra_support import IsolatedStoreCase

from src.radar_app.ontwikkelingen.plaatsing import is_toestand
from src.radar_app.storage import StorageValidationError
from src.radar_app.storage_placements import vul_oude_uitkomsten

OUDE_RIJEN = {
    "t1": ("bak", "Toestand of knelpunt, geen stap. Blijft in de bak. Toelichting.", "toestand"),
    "t2": ("geen_ontwikkeling", "Hoort niet onder een ontwikkeling: toestand of knelpunt.", "toestand"),
    "g1": ("geen_ontwikkeling", "Hoort niet onder een ontwikkeling: geen concrete stap. Toelichting.", "geen_verandering"),
    "n1": ("bak", "Past onder geen bestaande ontwikkeling.", "past_nergens"),
    "n2": ("bak", "Er is nog geen te volgen ontwikkeling om tegen te toetsen.", "past_nergens"),
    "o1": ("bak", "Het signaal zegt te weinig voor een plaatsing.", "onvoldoende_info"),
    "m1": ("bak", "Hoort niet onder deze ontwikkeling; terug in de bak.", None),
    "v1": ("voorstel", None, "past"),
}


class PlaatsingUitkomstTest(IsolatedStoreCase):
    def uitkomsten(self) -> dict[str, str | None]:
        return {c: p.get("uitkomst") for c, p in self.store.current_placements(list(OUDE_RIJEN)).items()}

    def vul(self) -> None:
        with self.store._connect() as connection, connection.cursor() as cursor:
            vul_oude_uitkomsten(cursor)

    def test_oude_rijen_krijgen_de_uitkomst_uit_hun_reden_en_een_tweede_ronde_verandert_niets(self):
        doel = self.store.save_baseline(None, {"title": "Fermentatie", "change_sentence": "Zin."}, status="accepted", origin="manual")["baseline_id"]
        self.store.save_placements([{"signal_card_id": c, "status": status, "origin": "ai", "reason": reden, "baseline_id": doel if status == "voorstel" else None}
                                    for c, (status, reden, _) in OUDE_RIJEN.items()]
                                   + [{"signal_card_id": "h1", "status": "bak", "origin": "mens", "reason": "Toestand of knelpunt, geen stap. Blijft in de bak."}])
        self.assertEqual(set(self.uitkomsten().values()), {None})
        self.vul()
        verwacht = {c: uitkomst for c, (_, _, uitkomst) in OUDE_RIJEN.items()}
        self.assertEqual(self.uitkomsten(), verwacht)
        self.vul()
        self.assertEqual(self.uitkomsten(), verwacht)
        self.assertEqual({c for c, p in self.store.current_placements(list(OUDE_RIJEN)).items() if is_toestand(p)}, {"t1", "t2"})
        self.assertIsNone(self.store.current_placements(["h1"])["h1"]["uitkomst"], "een besluit van een mens heeft geen uitkomst")

    def test_een_onbekende_uitkomst_wordt_geweigerd(self):
        with self.assertRaises(StorageValidationError):
            self.store.save_placements([{"signal_card_id": "x1", "status": "bak", "origin": "ai", "uitkomst": "misschien"}])


if __name__ == "__main__":
    unittest.main()
