"""De opslag laat alleen de overgangen uit de levensloop van een ontwikkeling toe, ook via de open besluitroute."""

import unittest
from itertools import product

from _storage_extra_support import IsolatedStoreCase

from src.radar_app.storage import StorageValidationError

STATUSSEN = ("proposed", "accepted", "rejected", "retired")
TOEGESTAAN = {("proposed", "accepted"), ("proposed", "rejected"), ("accepted", "retired")}


class BesluitRouteTest(IsolatedStoreCase):
    def nieuwe(self, status: str) -> str:
        return self.store.save_baseline(None, {"title": "Fermentatie", "change_sentence": "Zin."}, status=status, origin="ai_pattern")["baseline_id"]

    def test_alleen_overgangen_uit_de_levensloop_slagen(self):
        for van, naar in product(STATUSSEN, STATUSSEN):
            with self.subTest(van=van, naar=naar):
                baseline_id = self.nieuwe(van)
                if van == naar or (van, naar) in TOEGESTAAN:
                    saved = self.store.decide_baseline(baseline_id, {"status": naar, "content": {"title": "Nieuwe titel"}})
                    self.assertEqual((saved["status"], saved["content"]["title"], saved["version_number"]), (naar, "Nieuwe titel", 2))
                else:
                    with self.assertRaises(StorageValidationError):
                        self.store.decide_baseline(baseline_id, {"status": naar})
                    current = next(b for b in self.store.list_baselines() if b["baseline_id"] == baseline_id)
                    self.assertEqual((current["status"], current["version_number"]), (van, 1))


if __name__ == "__main__":
    unittest.main()
