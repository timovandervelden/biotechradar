from __future__ import annotations

import unittest

from src.radar_app.ontwikkelingen.nieuw import eerste_keer


def signaal(sid, datum):
    return {"signal_card_id": sid, "published_at": datum}


def card(org, soort, trl=None):
    return {"event_mentions": [{"event_type": soort, "organizations": [{"original_name": org}],
                                "technologies": [{"term": "x", "trl": {"value": f"TRL {trl}"}}] if trl else []}]}


class EersteKeerTest(unittest.TestCase):
    def test_het_eerste_signaal_heeft_geen_oudere_en_dus_niets_nieuws(self):
        self.assertEqual(eerste_keer([signaal("a", "2026-01-01")], {"a": card("Alpha", "research", 3)}, {}), {})

    def test_alleen_wat_geen_ouder_signaal_heeft_telt_ongeacht_de_volgorde_van_de_lijst(self):
        signalen = [signaal("c", "2026-03-01"), signaal("a", "2026-01-01"), signaal("b", "2026-02-01")]
        cards = {"a": card("Alpha", "research", 4), "b": card("alpha", "research", 3), "c": card("Beta", "regulatory", 6)}
        uit = eerste_keer(signalen, cards, {"b": "KS-FINANCIERING", "c": "KS-FINANCIERING"})
        self.assertEqual(uit["b"], [{"kenmerk": "knelpunt", "waarde": "KS-FINANCIERING"}], "zelfde partij en soort, lagere TRL")
        self.assertEqual(uit["c"], [{"kenmerk": "partij", "waarde": "Beta"}, {"kenmerk": "gebeurtenis", "waarde": "regulatory"},
                                    {"kenmerk": "trl", "waarde": 6}])


if __name__ == "__main__":
    unittest.main()
