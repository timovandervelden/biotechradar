import unittest

from src.radar_app.ontwikkelingen.beschrijving import BESCHRIJVING_PROCEDURE
from src.radar_app.ontwikkelingen.duiding_tekst import DUIDING_PROCEDURE, duiding_nodig, normalise_duiding, voeding
from src.radar_app.ontwikkelingen.teksten import NIEUW_VOOR_HERSCHRIJVEN, beschrijving_nodig, werk_bij
from src.radar_app.taalmodel import TaalmodelFout
from src.radar_app.storage_core import StorageBudgetError


def view(n_akkoord, beschrijving=None, baseline_id="b1", demo=False, **extra):
    signals = [{"signal_card_id": f"s{i}", "placement_status": "akkoord"} for i in range(n_akkoord)]
    signals.append({"signal_card_id": "v1", "placement_status": "voorstel"})
    return {"baseline_id": baseline_id, "title": baseline_id, "signals": signals, "beschrijving": beschrijving, "demo": demo, **extra}


BESCHREVEN = {"herkomst": "ai", "bronnen": ["s0", "s1"], "procedure": BESCHRIJVING_PROCEDURE, "geschreven_op": "2026-10-01T06:00:00+00:00"}


class BeschrijvingNodigTest(unittest.TestCase):
    def test_new_development_with_two_signals_gets_a_description(self):
        self.assertTrue(beschrijving_nodig(view(2)))
        self.assertFalse(beschrijving_nodig(view(1)), "te weinig signalen met akkoord")

    def test_rewrite_only_after_enough_new_signals_with_akkoord(self):
        oud = {"herkomst": "ai", "bronnen": ["s0", "s1"], "procedure": BESCHRIJVING_PROCEDURE}
        self.assertFalse(beschrijving_nodig(view(2 + NIEUW_VOOR_HERSCHRIJVEN - 1, oud)))
        self.assertTrue(beschrijving_nodig(view(2 + NIEUW_VOOR_HERSCHRIJVEN, oud)))

    def test_an_ai_text_from_an_older_procedure_is_rewritten_once(self):
        oud = {"herkomst": "ai", "bronnen": ["s0", "s1"], "procedure": "development-beschrijving-v2"}
        self.assertTrue(beschrijving_nodig(view(2, oud)))
        self.assertFalse(beschrijving_nodig(view(2, {**oud, "procedure": BESCHRIJVING_PROCEDURE})))

    def test_text_of_a_human_is_never_overwritten(self):
        self.assertFalse(beschrijving_nodig(view(40, {"herkomst": "mens", "bronnen": []})))


class DuidingNodigTest(unittest.TestCase):
    def test_de_duiding_volgt_de_beschrijving_en_bestaat_niet_zonder(self):
        self.assertFalse(duiding_nodig(view(3)), "zonder beschrijving geen duiding")
        self.assertTrue(duiding_nodig(view(3, BESCHREVEN)))

    def test_een_duiding_veroudert_als_de_beschrijving_of_een_jev_antwoord_jonger_is(self):
        v = view(3, BESCHREVEN, briefing_jev={"bepaald_op": "2026-10-02T06:00:00+00:00"})
        actueel = {"herkomst": "ai", "procedure": DUIDING_PROCEDURE, "voeding": voeding(v)}
        self.assertFalse(duiding_nodig({**v, "duiding": actueel}))
        self.assertTrue(duiding_nodig({**v, "duiding": actueel, "briefing_jev": {"bepaald_op": "2026-10-03T06:00:00+00:00"}}))
        self.assertTrue(duiding_nodig({**v, "duiding": actueel, "beschrijving": {**BESCHREVEN, "geschreven_op": "2026-10-04T06:00:00+00:00"}}))
        self.assertTrue(duiding_nodig({**v, "duiding": {**actueel, "procedure": "development-duiding-tekst-v0"}}), "oudere procedure")
        self.assertFalse(duiding_nodig({**v, "duiding": {"herkomst": "mens"}}), "tekst van een medewerker blijft")


class NormaliseDuidingTest(unittest.TestCase):
    VERWIJZINGEN = {"signalen": {"1": {"signal_card_id": "s-a"}, "2": {"signal_card_id": "s-b"}},
                    "kaart": {"OV-02": "Ruimte bieden voor experimenten", "VT-EIWIT": "Eiwittransitie"}}

    def test_zinnen_houden_alleen_bekende_verwijzingen_en_signaalnummers_worden_ids(self):
        uit = normalise_duiding({"doelen": [{"zin": "Helpt de eiwittransitie.", "refs": ["VT-EIWIT", 2]}, {"zin": "Zonder bron.", "refs": ["X-99"]}],
                                 "rvo": [{"zin": f"Mogelijk {n}.", "refs": ["OV-02"]} for n in range(5)]}, self.VERWIJZINGEN)
        self.assertEqual([(o["id"], o["kop"], len(o["zinnen"])) for o in uit["onderdelen"]],
                         [("plek", "Wat dit betekent voor de transitie", 0), ("doelen", "Bijdrage aan de doelen", 1), ("bewijs", "Wat het bewijst en niet", 0),
                          ("stokt", "Wat remt, en wat er al is", 0), ("beleid", "Toets aan het beleid", 0), ("samenhang", "Samenhang", 0),
                          ("rvo", "Duiding voor RVO", 3)])
        self.assertEqual(uit["onderdelen"][1]["zinnen"][0], {"zin": "Helpt de eiwittransitie.", "signaal_ids": ["s-b"], "kaart": ["VT-EIWIT"]})
        self.assertEqual(uit["onderdelen"][6]["label"], "interpretatie")

    def test_zonder_een_zin_met_verwijzing_is_het_antwoord_ongeldig(self):
        for fout in ({"doelen": [{"zin": "Los.", "refs": []}]}, {}, "tekst"):
            with self.subTest(fout=fout), self.assertRaises(TaalmodelFout):
                normalise_duiding(fout, self.VERWIJZINGEN)


MODEL = object()


class FakeFollowed:
    def __init__(self, views, transport=MODEL, fout=None, duid_fout=None):
        self.views, self.transport, self.fout, self.duid_fout = {v["baseline_id"]: v for v in views}, transport, fout, duid_fout
        self.beschreven, self.geduid = [], []

    def overview(self):
        return {"followed": list(self.views.values())}

    def _view(self, baseline_id):
        return self.views[baseline_id]

    def beschrijf(self, baseline_id):
        if baseline_id == self.fout:
            raise ValueError("Te weinig signalen met akkoord voor een beschrijving.")
        self.beschreven.append(baseline_id)
        self.views[baseline_id] = {**self.views[baseline_id], "beschrijving": {**BESCHREVEN, "geschreven_op": "2026-10-09T06:00:00+00:00"}}

    def duid(self, baseline_id):
        if self.duid_fout:
            raise self.duid_fout
        self.geduid.append(baseline_id)


class WerkBijTest(unittest.TestCase):
    def test_writes_what_is_needed_and_skips_demo_and_human_text(self):
        actueel = {"herkomst": "ai", "procedure": DUIDING_PROCEDURE, "voeding": voeding(view(3, BESCHREVEN))}
        views = [view(3, baseline_id="nieuw"), view(3, {"herkomst": "mens", "bronnen": []}, baseline_id="mens", duiding={"herkomst": "mens"}),
                 view(3, baseline_id="demo", demo=True), view(3, BESCHREVEN, baseline_id="bij", duiding=actueel)]
        followed = FakeFollowed(views)
        uit = werk_bij(followed)
        self.assertEqual(followed.beschreven, ["nieuw"])
        self.assertEqual(followed.geduid, ["nieuw"], "de duiding leest de ontwikkeling na de nieuwe beschrijving")
        self.assertEqual((uit["beschreven"], uit["geduid"], uit["model_calls"], uit["fouten"]), (["nieuw"], ["nieuw"], 2, []))

    def test_only_the_given_development(self):
        followed = FakeFollowed([view(3, baseline_id="a"), view(3, baseline_id="b")])
        werk_bij(followed, ["b"])
        self.assertEqual(followed.beschreven, ["b"])

    def test_error_at_one_development_does_not_stop_the_rest(self):
        followed = FakeFollowed([view(3, baseline_id="a"), view(3, baseline_id="b")], fout="a")
        uit = werk_bij(followed)
        self.assertEqual((followed.beschreven, [f["baseline_id"] for f in uit["fouten"]]), (["b"], ["a"]))

    def test_empty_budget_stops_the_round(self):
        with self.assertRaises(StorageBudgetError):
            werk_bij(FakeFollowed([view(3)], duid_fout=StorageBudgetError("Budget op.")))

    def test_without_model_nothing_runs(self):
        uit = werk_bij(FakeFollowed([view(3)], transport=None))
        self.assertEqual(uit["model_calls"], 0)


if __name__ == "__main__":
    unittest.main()
