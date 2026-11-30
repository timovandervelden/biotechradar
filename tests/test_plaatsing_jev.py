"""Plaatsing met Jev (B4): de route uit de poort, de vragen, de beslisregels en de weg door de dienst."""

from __future__ import annotations

import os
import unittest
from decimal import Decimal

from src.radar_app.ontwikkelingen import plaatsing as signal_placement, plaatsing_jev as placement_jev
from src.radar_app.ontwikkelingen.plaatsing_jev import (JevPlacement, choice_questions, decide, frozen_for_run, toestand_questions,
                                                        toestand_uitkomst, toets_questions)
from src.radar_app.ontwikkelingen.plaatsing import SignalPlacementService, placement_item

import test_plaatsing as placement_tests
from fakes import Budget, FakeJev, choice, fake_model, met_poort, noul, poort


PASSAGES = [{"id": "p1", "tekst": "Alpha opent een fermentatiefabriek in Delft voor zuiveleiwit."}, {"id": "p2", "tekst": "De fabriek levert in 2027."}]
TARGET = {"id": "b1", "titel": "Fermentatiecapaciteit groeit", "verandering": "meer fabrieken", "object": "fermentatiecapaciteit voor eiwit",
          "ankers": [{"id": "A1", "tekst": "nieuwe of grotere fermentatiefabriek"}, {"id": "A2", "tekst": "uitbreiding van bestaande fabriek"}], "grenzen": []}
KNELPUNT = {"id": "KO3", "naam": "Biotechbedrijven vinden moeilijk financiering voor scale-up", "herkomst": "mens"}


TOESTAND = poort(soort="knelpunt_of_toestand")


def keuze(ontwikkeling="b1"):
    return {"ontwikkeling": choice(ontwikkeling, ["b1", "past_nergens", "onvoldoende_info"]), "_opties": ["b1"]}


def knelpuntsoort(label="geen"):
    return choice(label, list(placement_jev.KNELPUNTSOORT))


def toets(a1=0.8, a2=0.2, passage="p1", rol="supporting", knelpunt=None):
    answers = {"anker_A1": noul(a1), "anker_A2": noul(a2), "passage": choice(passage, ["p1", "p2", "geen"]), "rol": choice(rol, list(placement_jev.ROLLEN))}
    if knelpunt:
        answers["knelpunt"] = choice(knelpunt, list(placement_jev.KNELPUNT_TOETS))
    return answers


class QuestionsTest(unittest.TestCase):
    def test_choice_call_asks_one_choice_over_the_filtered_developments(self):
        questions = choice_questions([TARGET, {**TARGET, "id": "b2", "titel": "Ander"}])
        self.assertEqual(set(questions), {"ontwikkeling"})
        self.assertEqual(set(questions["ontwikkeling"]["criteria"]), {"b1", "b2", "past_nergens", "onvoldoende_info"})
        self.assertIn("fermentatiecapaciteit voor eiwit", questions["ontwikkeling"]["criteria"]["b1"])

    def test_toestand_call_asks_only_the_knelpuntsoort(self):
        questions = toestand_questions()
        self.assertEqual(set(questions), {"knelpuntsoort"})
        self.assertEqual(set(questions["knelpuntsoort"]["criteria"]), {"KS-REGELS", "KS-FINANCIERING", "KS-CAPACITEIT", "KS-TALENT", "KS-KETEN", "KS-REGIE", "geen"})

    def test_toets_call_asks_a_noul_per_anchor_the_passage_the_role_and_the_knelpunt(self):
        questions = toets_questions(TARGET, PASSAGES, KNELPUNT)
        self.assertEqual(set(questions), {"anker_A1", "anker_A2", "passage", "rol", "knelpunt"})
        self.assertEqual(set(questions["passage"]["criteria"]), {"p1", "p2", "geen"})
        self.assertIn("financiering", questions["knelpunt"]["instructions"])
        without = toets_questions({**TARGET, "ankers": []}, [], None)
        self.assertEqual(set(without), {"verandering", "rol"})


class DecideTest(unittest.TestCase):
    def test_placement_needs_an_anchor_above_the_threshold_and_a_passage_chosen_by_jev(self):
        result = decide("s1", keuze(), toets(), TARGET, PASSAGES, [], None, {"VT-EIWIT"})
        self.assertEqual((result["outcome"], result["baseline_id"], result["anchor_id"], result["role"], result["passage"], result["confidence"]),
                         ("past", "b1", "A1", "supporting", PASSAGES[0]["tekst"], 0.8))
        self.assertTrue(result["rationale"].startswith("Anker: nieuwe of grotere fermentatiefabriek. Jev: 0.80."))
        self.assertEqual(placement_item(result, None)["status"], "voorstel")
        low = decide("s1", keuze(), toets(a1=0.4, a2=0.5), TARGET, PASSAGES, [], None)
        self.assertEqual((low["outcome"], low["baseline_id"]), ("onvoldoende_info", None))
        self.assertIn("boven 60%", low["notes"][0])
        no_passage = decide("s1", keuze(), toets(passage="geen"), TARGET, PASSAGES, [], None)
        self.assertEqual(no_passage["outcome"], "onvoldoende_info")
        self.assertIn("bronpassage", no_passage["notes"][0])

    def test_toestand_comes_from_the_poort_and_stays_in_the_bin_of_its_kern(self):
        toestand = toestand_uitkomst("s1", TOESTAND, {"VT-EIWIT"})
        self.assertEqual((toestand["outcome"], toestand["confidence"], toestand["baseline_id"]), ("toestand", 0.9, None))
        self.assertEqual(toestand["rationale"], "Toestand of knelpunt volgens de poort bij deelopgave VT-EIWIT.")
        self.assertNotIn("jev", toestand, "zonder Jev geen antwoord om te bewaren")
        item = placement_item(toestand, None)
        self.assertEqual((item["status"], item["reason"], item["knelpuntsoort"]), ("bak", signal_placement.TOESTAND_REASON, None))
        self.assertEqual(toestand_uitkomst("s1", TOESTAND, set())["rationale"], "Toestand of knelpunt volgens de poort.")

    def test_toestand_carries_the_knelpuntsoort_above_the_threshold(self):
        hit = toestand_uitkomst("s1", TOESTAND, {"VT-EIWIT"}, knelpuntsoort("KS-FINANCIERING"))
        self.assertEqual(hit["knelpuntsoort"], {"id": "KS-FINANCIERING", "kans": 0.9})
        self.assertEqual(hit["rationale"], "Toestand of knelpunt volgens de poort bij deelopgave VT-EIWIT. Soort knelpunt: Financiering van opschaling (0.90).")
        self.assertEqual((placement_item(hit, None)["status"], placement_item(hit, None)["knelpuntsoort"]), ("bak", "KS-FINANCIERING"))
        twijfel = {"type": "choice", "choice": "KS-REGELS", "probabilities": {"KS-REGELS": 0.4, "KS-KETEN": 0.35, "geen": 0.25}}
        low = toestand_uitkomst("s1", TOESTAND, set(), twijfel)
        self.assertNotIn("knelpuntsoort", low)
        self.assertEqual(low["jev"]["knelpuntsoort"]["label"], "KS-REGELS", "de ruwe keuze blijft bewaard")
        self.assertIsNone(placement_item(low, None)["knelpuntsoort"])
        geen = toestand_uitkomst("s1", TOESTAND, set(), knelpuntsoort("geen"))
        self.assertNotIn("knelpuntsoort", geen)
        self.assertEqual(geen["rationale"], "Toestand of knelpunt volgens de poort.")
        stap = decide("s1", keuze(), toets(), TARGET, PASSAGES, [], None)
        self.assertNotIn("knelpuntsoort", stap)
        self.assertNotIn("knelpuntsoort", placement_item(stap, None))
        self.assertEqual(set(stap["jev"]), {"ontwikkeling", "ankers", "grens", "passage", "rol"})

    def test_no_match_excluded_and_unknown_choice(self):
        nowhere = decide("s1", keuze(ontwikkeling="past_nergens"), None, None, PASSAGES, [], None)
        self.assertEqual((nowhere["outcome"], nowhere["confidence"]), ("past_nergens", 0.9))
        self.assertEqual(placement_item(nowhere, None)["status"], "bak")
        excluded = decide("s1", keuze(), None, TARGET, PASSAGES, ["b1"], None)
        self.assertEqual(excluded["outcome"], "past_nergens")
        self.assertIn("haalde dit signaal", excluded["notes"][0])
        unknown = decide("s1", {**keuze(), "ontwikkeling": choice("bX", ["bX"])}, None, TARGET, PASSAGES, [], None)
        self.assertEqual(unknown["outcome"], "onvoldoende_info")

    def test_knelpunt_toets_lands_in_the_rationale_and_the_result(self):
        hit = decide("s1", keuze(), toets(knelpunt="vergroot"), TARGET, PASSAGES, [], KNELPUNT)
        self.assertEqual(hit["knelpunt_toets"], {"id": "KO3", "uitkomst": "vergroot", "kans": 0.9})
        self.assertIn("Knelpunt 'Biotechbedrijven vinden moeilijk financiering voor scale-up': vergroot (0.90).", hit["rationale"])
        silent = decide("s1", keuze(), toets(knelpunt="zegt_niets"), TARGET, PASSAGES, [], KNELPUNT)
        self.assertEqual(silent["knelpunt_toets"]["uitkomst"], "zegt_niets")
        self.assertIn("de bron zegt er niets over", silent["rationale"])

    def test_without_anchors_the_change_sentence_is_the_test(self):
        answers = {"verandering": noul(0.7), "passage": choice("p1", ["p1", "p2", "geen"]), "rol": choice("nuancing", list(placement_jev.ROLLEN))}
        result = decide("s1", keuze(), answers, {**TARGET, "ankers": []}, PASSAGES, [], None)
        self.assertEqual((result["outcome"], result["anchor_id"], result["role"], result["confidence"]), ("past", None, "nuancing", 0.7))
        self.assertTrue(result["rationale"].startswith("Veranderingszin: meer fabrieken."))


class ServiceLogicTest(unittest.TestCase):
    def test_two_calls_for_a_match_and_the_run_report(self):
        jev, budget = FakeJev(), Budget()
        service = JevPlacement(jev, budget)
        baselines = {"b1": {"baseline_id": "b1", "content": {"knelpunt": KNELPUNT}}}
        signal = {"id": "s1", "titel": "Alpha opent een fermentatiefabriek", "samenvatting": "Nieuwe fabriek in Delft.", "passages": PASSAGES}
        result, verslag = service.toets(signal, [TARGET], baselines, [], ["VT-EIWIT"])
        self.assertEqual((result["outcome"], result["baseline_id"], result["anchor_id"], result["knelpunt_toets"]["uitkomst"]), ("past", "b1", "A1", "vergroot"))
        self.assertEqual((verslag["model_calls"], [c["stap"] for c in verslag["aanroepen"]], verslag["kandidaten"]), (2, ["kiezen", "toetsen"], ["b1"]))
        self.assertEqual(verslag["aanroepen"][1]["ontwikkeling"], "b1")
        self.assertEqual(jev.requests[1]["state"]["knelpunt"]["naam"], KNELPUNT["naam"])
        self.assertEqual(budget.events, [("reserve", Decimal("0.001")), ("settle", "succeeded")] * 2)
        self.assertEqual(set(jev.requests[0]["questions"]), {"ontwikkeling"})

    def test_one_call_for_a_toestand_without_developments(self):
        jev, budget = FakeJev(), Budget()
        service = JevPlacement(jev, budget)
        signal = {"id": "s6", "titel": "Zorg over financiering van fermentatie", "samenvatting": "Geen kapitaal voor opschaling.", "passages": PASSAGES}
        result, verslag = service.toestand(signal, TOESTAND, ["VT-EIWIT"])
        self.assertEqual((result["outcome"], result["knelpuntsoort"]["id"], result["confidence"]), ("toestand", "KS-FINANCIERING", 0.9))
        self.assertEqual((verslag["model_calls"], [c["stap"] for c in verslag["aanroepen"]], verslag["kandidaten"]), (1, ["toestand"], []))
        self.assertEqual(set(jev.requests[0]["questions"]), {"knelpuntsoort"})
        self.assertNotIn("ontwikkelingen", jev.requests[0]["state"])
        self.assertEqual(budget.events, [("reserve", Decimal("0.001")), ("settle", "succeeded")])

    def test_frozen_input_carries_the_poort_and_the_route(self):
        toestand = frozen_for_run("s6", [], ["VT-EIWIT"], TOESTAND)
        self.assertEqual(toestand["schema_version"], placement_jev.PLACEMENT_JEV_PROCEDURE)
        self.assertEqual((toestand["model_input"]["route"], toestand["model_input"]["poort"]["soort"], toestand["model_input"]["deelopgaven"]),
                         ("toestand", "knelpunt_of_toestand", ["VT-EIWIT"]))
        kiezen = frozen_for_run("s1", [TARGET], [], poort())
        self.assertEqual((kiezen["model_input"]["route"], kiezen["model_input"]["ontwikkelingen"], kiezen["model_input"]["poort"]["innovaties"]),
                         ("kiezen", ["b1"], ["TF-07"]))

    def test_unreadable_answer_raises_and_never_counts_as_nee(self):
        service = JevPlacement(lambda frozen: {"answers": "kapot"}, Budget())
        with self.assertRaises(placement_jev.JevPlacementError):
            service.toets({"id": "s1", "titel": "x", "passages": []}, [TARGET], {}, [], [])


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class JevPlacementPostgreSQLTest(unittest.TestCase):
    TEXTS = {**placement_tests.PlacementPostgreSQLTest.TEXTS, "s6": "Zorg over de financiering van fermentatie van eiwit."}
    setUp = placement_tests.PlacementPostgreSQLTest.setUp
    new_store = placement_tests.PlacementPostgreSQLTest.new_store
    drop = placement_tests.PlacementPostgreSQLTest.drop
    status = placement_tests.PlacementPostgreSQLTest.status

    def test_jev_sees_every_development_places_tests_knelpunt_and_keeps_toestand_in_the_bin(self):
        jev = FakeJev()
        met_poort(self.store, per_kaart={"s6": TOESTAND})
        service = SignalPlacementService(self.store, fake_model, jev_transport=jev)
        definition = {"object": "fermentatiecapaciteit voor eiwit", "verandering": "meer fabrieken", "typen": [],
                      "ankers": [{"id": "A1", "tekst": "nieuwe of grotere fermentatiefabriek"}], "grenzen": [], "herkomst": "mens", "versie": "v"}
        eiwit = self.store.save_baseline(None, {"title": "Fermentatiecapaciteit groeit", "change_sentence": "Meer fabrieken.", "definitie": definition,
                                                "kern": {"deelopgave": "VT-EIWIT", "pad": "PAD-03", "onderwerp": "fermentatie", "herkomst": "mens"},
                                                "knelpunt": KNELPUNT}, status="accepted", origin="manual")["baseline_id"]
        gezond = self.store.save_baseline(None, {"title": "Minder suiker in frisdrank", "change_sentence": "Zin.",
                                                 "kern": {"deelopgave": "VT-GEZOND", "pad": "PAD-03", "onderwerp": "x", "herkomst": "mens"}},
                                          status="accepted", origin="manual")["baseline_id"]
        result = service.check(scope="nieuw")
        status = self.status()
        self.assertEqual((result["status"], result["checked"], result["placed"], result["bin"]), ("succeeded", 5, 2, 3))
        self.assertEqual(status["s1"], ("voorstel", eiwit))
        self.assertEqual(status["s3"], ("bak", None))
        self.assertEqual(status["s6"], ("bak", None))
        placements = self.store.current_placements()
        self.assertIn("Knelpunt 'Biotechbedrijven vinden moeilijk financiering voor scale-up': vergroot", placements["s1"]["rationale"])
        self.assertEqual(placements["s1"]["passage"], self.TEXTS["s1"])
        self.assertEqual((placements["s6"]["reason"], placements["s6"]["knelpuntsoort"]), (signal_placement.TOESTAND_REASON, "KS-FINANCIERING"))
        self.assertIsNone(placements["s3"]["knelpuntsoort"], "alleen een knelpuntsignaal krijgt een soort knelpunt")
        # Een mens die het signaal opnieuw in de bak zet, schrijft een versie zonder soort; buiten de bak telt de soort niet.
        self.store.save_placements([{"signal_card_id": "s6", "status": "bak", "origin": "mens"},
                                    {"signal_card_id": "s3", "status": "voorstel", "baseline_id": eiwit, "origin": "mens", "knelpuntsoort": "KS-REGELS"}])
        placements = self.store.current_placements()
        self.assertEqual((placements["s6"]["knelpuntsoort"], placements["s3"]["knelpuntsoort"]), (None, None))
        self.assertEqual([p["knelpuntsoort"] for p in self.store.placement_history("s6")], ["KS-FINANCIERING", None])
        keuzes = [r for r in jev.requests if "ontwikkelingen" in r["state"]]
        self.assertEqual(len(keuzes), 4, "de toestand kiest niet mee")
        self.assertTrue(all(set(r["state"]["ontwikkelingen"]) == {eiwit, gezond} for r in keuzes),
                        "Jev ziet bij ieder signaal ook de ontwikkeling met een andere deelopgave")
        self.assertEqual(len([r for r in jev.requests if set(r["questions"]) == {"knelpuntsoort"}]), 1)
        # Twee aanroepen voor een plaatsing, één voor de rest: 5 signalen, s1 en s2 passen, s6 is een toestand.
        self.assertEqual((result["model_calls"], len(result["run_ids"])), (7, 5))
        runs = self.store.list_placement_runs(10)
        self.assertEqual({r["kind"] for r in runs}, {"plaatsing (Jev)"})
        self.assertTrue(all(r["status"] == "succeeded" and r["cost_eur"] for r in runs))
        # De bak opnieuw: de toestand en het besluit van een mens worden niet opnieuw bevraagd.
        again = service.check(scope="bak")
        self.assertEqual((again["checked"], again["model_calls"]), (1, 1), "alleen s4: s6 is een besluit van een mens, s3 staat onder eiwit")
        self.assertEqual(len([r for r in jev.requests if set(r["questions"]) == {"knelpuntsoort"}]), 1)
        # De overzichtspagina Ontwikkelingen toont kern en knelpunt, en de kaartlijsten.
        from src.radar_app.ontwikkelingen.ontwikkeling import FollowedDevelopments
        overview = FollowedDevelopments(self.store, service).overview()
        dev = next(d for d in overview["followed"] if d["baseline_id"] == eiwit)
        self.assertEqual((dev["kern"]["deelopgave_naam"], dev["kern"]["pad_naam"], dev["knelpunt"]["id"]), ("Eiwittransitie", "Opbouw van duurzame consumptie", "KO3"))
        self.assertEqual(len(overview["kaart"]["deelopgaven"]), 15)

    def test_kern_proposal_and_human_confirmation_are_versioned(self):
        from src.radar_app.ontwikkelingen.ontwikkeling import FollowedDevelopments
        service = SignalPlacementService(self.store, fake_model)
        followed = FollowedDevelopments(self.store, service)
        dev = self.store.save_baseline(None, {"title": "Fermentatiecapaciteit groeit", "change_sentence": "Zin.",
                                              "definitie": {"object": "fermentatiecapaciteit", "verandering": "x", "typen": [], "ankers": [{"id": "A1", "tekst": "a"}],
                                                            "grenzen": [], "herkomst": "ai", "versie": "v"}}, status="accepted", origin="manual")["baseline_id"]
        self.store.save_placements([{"signal_card_id": c, "status": "akkoord", "baseline_id": dev, "origin": "mens"} for c in ("s1", "s2")])
        view = next(d for d in followed.overview()["followed"] if d["baseline_id"] == dev)
        self.assertIsNone(view["kern"])
        self.assertEqual((view["kern_voorstel"]["deelopgave"], view["kern_voorstel"]["pad"], view["kern_voorstel"]["onderwerp"]), ("VT-EIWIT", "PAD-01", "fermentatiecapaciteit"),
                         "productie uit de gebeurtenissen, opbouw als standaardkant")
        saved = followed.edit(dev, {"kern": {"deelopgave": "VT-EIWIT", "pad": "PAD-05", "onderwerp": "precisiefermentatie"}})
        self.assertEqual(saved["baseline"]["content"]["kern"]["herkomst"], "mens")
        followed.edit(dev, {"knelpunt": {"id": "KG4", "toelichting": "Twee meldingen."}})
        self.assertEqual(followed.edit(dev, {"knelpunt": {"id": "KG4", "toelichting": "Twee meldingen."}})["status"], "unchanged")
        with self.assertRaisesRegex(ValueError, "knelpuntenkaart"):
            followed.edit(dev, {"knelpunt": {"id": "KX1"}})
        followed.edit(dev, {"knelpunt": None})
        view = next(d for d in followed.overview()["followed"] if d["baseline_id"] == dev)
        self.assertEqual((view["kern"]["pad"], view["kern_voorstel"], view["knelpunt"], view["version_number"]), ("PAD-05", None, None, 4))
        self.assertEqual([v["reason"] for v in self.store.baseline_versions() if v["baseline_id"] == dev][1:],
                         ["Kern bevestigd: deelopgave, onderdeel en pad.", "Knelpunt gekoppeld door specialist.", "Knelpunt weggehaald."])

    def test_innovatie_is_a_versioned_human_judgment(self):
        from src.radar_app.ontwikkelingen.ontwikkeling import FollowedDevelopments
        followed = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_model))
        dev = self.store.save_baseline(None, {"title": "Precisiefermentatie schaalt op", "change_sentence": "Zin."}, status="accepted", origin="manual")["baseline_id"]
        saved = followed.edit(dev, {"innovatie": ["TF-07", "TF-07"]})
        self.assertEqual(saved["baseline"]["content"]["innovatie"], {"ids": ["TF-07"], "herkomst": "mens"})
        with self.assertRaisesRegex(ValueError, "Onbekende innovatie"):
            followed.edit(dev, {"innovatie": ["TF-99"]})
        overview = followed.overview()
        view = next(d for d in overview["followed"] if d["baseline_id"] == dev)
        self.assertEqual(view["innovatie"]["ids"], ["TF-07"])
        self.assertIn({"id": "IN-04", "naam": "True pricing en externe kosten in de prijs", "type": "financieel_en_business", "ondersteunend": False}, overview["kaart"]["innovaties"])
        self.assertIn("beleid", [t["id"] for t in overview["kaart"]["innovatietypen"]])
        self.assertEqual(followed.edit(dev, {"innovatie": ["IN-04"]})["baseline"]["content"]["innovatie"]["ids"], ["IN-04"], "een innovatie van een ander type")
        followed.edit(dev, {"innovatie": ["TF-07", "IN-04"]})
        followed.edit(dev, {"innovatie": "geen"})
        followed.edit(dev, {"innovatie": []})
        self.assertEqual([v["reason"] for v in self.store.baseline_versions() if v["baseline_id"] == dev][1:],
                         ["Innovatie bevestigd: TF-07.", "Innovatie bevestigd: IN-04.", "Innovatie bevestigd: TF-07; raakt ook IN-04.",
                          "Bewust geen vaste innovatie: beleid of regels die meer innovaties raken.", "Innovatie weggehaald."])


if __name__ == "__main__":
    unittest.main()
