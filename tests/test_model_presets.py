"""Kant-en-klare modelprofielen voor de duiding: de kaart is geldig en Beheer toont ze met gemeten tijd."""
import unittest

from src.radar_app.model_presets import load_presets, overview
from src.radar_app.model_profiles import model_profile_block_reason, normalise_model_profile


class FakeStore:
    def duiding_model_timings(self):
        return [{"model_id": "deepseek/deepseek-v4-flash-0731", "provider_slug": "deepinfra", "runs": 63, "mediaan_seconden": 13.5}]

    def duiding_token_usage(self):
        return {"runs": 80, "mediaan_invoer": 4000, "mediaan_uitvoer": 600}


class StoreZonderRuns:
    def duiding_model_timings(self):
        return []

    def duiding_token_usage(self):
        return {"runs": 0, "mediaan_invoer": None, "mediaan_uitvoer": None}


class ModelPresetsTest(unittest.TestCase):
    def test_every_preset_passes_the_profile_check(self):
        for profiel in load_presets()["profielen"]:
            profile = normalise_model_profile(profiel["velden"], configuration_version="test")
            self.assertIsNone(model_profile_block_reason(profile), profiel["id"])

    def test_overview_adds_measured_time_per_model_and_provider(self):
        profielen = {item["id"]: item for item in overview(FakeStore())["profielen"]}
        self.assertEqual(profielen["huidig-deepinfra"]["gemeten"]["runs"], 63)
        self.assertIsNone(profielen["haiku-5-5"]["gemeten"])
        self.assertTrue(profielen["haiku-5-5"]["ongetest"])

    def test_cost_per_duiding_uses_median_tokens_and_profile_prices(self):
        profielen = {item["id"]: item for item in overview(FakeStore())["profielen"]}
        # 4000 x 0,06 + 600 x 0,18 per miljoen = 0,000348 euro
        self.assertEqual(profielen["huidig-deepinfra"]["kosten"]["per_duiding_eur"], "0.000348")
        self.assertEqual(profielen["gemma-4-31b-gratis"]["kosten"]["per_duiding_eur"], "0.000000")

    def test_overview_without_timings_still_lists_presets(self):
        result = overview(StoreZonderRuns())
        self.assertEqual((result["status"], result["step"], result["model_calls"]), ("ready", "context", 0))
        self.assertTrue(all(item["gemeten"] is None and item["kosten"]["per_duiding_eur"] is None for item in result["profielen"]))


if __name__ == "__main__":
    unittest.main()
