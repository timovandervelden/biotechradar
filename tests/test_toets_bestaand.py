"""Een voorgestelde ontwikkeling wordt eerst getoetst tegen de bestaande ontwikkelingen (Jev, `toets.bestaand`).

Voorbeeld uit de live data: de kandidaat "Opschaling van fermentatie voor eiwitproductie" is dezelfde ontwikkeling als
de gevolgde "Opschaling precisiefermentatie naar industriële productie". Er komt dan geen voorstel; de signalen gaan
als voorstel onder de bestaande ontwikkeling.
"""

from __future__ import annotations

import json
import os
import unittest

from src.radar_app.ontwikkelingen import definitie as codebook
from src.radar_app.ontwikkelingen.bestaand_jev import MIN_KANS, bestaand_question, lees_bestaand
from src.radar_app.ontwikkelingen.plaatsing import SignalPlacementService

import test_plaatsing as placement_tests
from fakes import FakeJev, choice, fake_model

BEKEND_TITEL = "Opschaling precisiefermentatie naar industriële productie"
KANDIDAAT_TITEL = "Opschaling van fermentatie voor eiwitproductie"
BEKEND = {"baseline_id": "b-pf", "status": "accepted",
          "content": {"title": BEKEND_TITEL, "change_sentence": "Precisiefermentatie gaat van proeffabriek naar industriële productie.",
                      "definitie": {"object": "precisiefermentatie voor eiwit", "verandering": "van proeffabriek naar fabrieksschaal",
                                    "ankers": [{"id": "A1", "tekst": "nieuwe of grotere fabriek voor fermentatie van eiwitten"}]}}}


def fermentatie_model(frozen):
    """Nepmodel: de ontdekstap vindt een fermentatievoorstel en een insectenvoorstel; de rest gaat naar het nepcodeboek."""
    if frozen["procedure"]["procedure_key"] != codebook.DISCOVERY_PROCEDURE:
        return fake_model(frozen)
    signalen = frozen["model_input"]["signalen"]
    met = lambda woord: [s["id"] for s in signalen if woord in s["samenvatting"].lower()]
    content = {"ontwikkelingen": [
        {"titel": KANDIDAAT_TITEL, "veranderingszin": "Bedrijven schalen fermentatie voor eiwit op naar fabrieksschaal.", "soort": "ontwikkeling",
         "object": "fermentatie voor eiwit", "verandering": "van pilot naar fabrieksschaal", "typen": ["capacity_infrastructure"],
         "ankers": ["nieuwe of grotere fabriek voor fermentatie van eiwitten"], "grenzen": ["niet precisiefermentatie voor caseïne"],
         "kern_signaal_ids": met("fermentatie"), "reden": "Drie signalen melden opschaling van eiwitfermentatie."},
        {"titel": "Insectenmeel gaat naar veevoer", "veranderingszin": "Veevoerbedrijven kopen meer insectenmeel.", "soort": "ontwikkeling",
         "object": "insectenmeel als veevoer", "verandering": "meer verkoop aan veehouders", "typen": ["market_commercialisation"],
         "ankers": ["verkoop of levering van insectenmeel aan veehouders"], "kern_signaal_ids": met("insect"), "reden": "Twee signalen."}]}
    return {"content": json.dumps(content), "usage": {"prompt_tokens": 900, "completion_tokens": 200}}


class VraagTest(unittest.TestCase):
    def test_question_offers_every_existing_development_and_nieuw_with_texts_from_the_kaart(self):
        questions = bestaand_question([BEKEND, {"baseline_id": "b-x", "content": {"title": "Zonder definitie", "change_sentence": "Zin."}}])
        criteria = questions["bestaand"]["criteria"]
        self.assertEqual(set(criteria), {"b-pf", "b-x", "nieuw"})
        self.assertIn(BEKEND_TITEL, criteria["b-pf"])
        self.assertIn("precisiefermentatie voor eiwit", criteria["b-pf"])
        self.assertIn("UNKNOWN", criteria["b-x"])
        self.assertIn("tegengestelde kant", questions["bestaand"]["instructions"])

    def test_an_existing_development_counts_only_from_the_threshold(self):
        labels = ["b-pf", "nieuw"]
        bekend = lees_bestaand({"bestaand": choice("b-pf", labels)}, [BEKEND])
        self.assertEqual((bekend["uitkomst"], bekend["baseline_id"], bekend["title"], bekend["kans"]), ("bestaand", "b-pf", BEKEND_TITEL, 0.9))
        twijfel = lees_bestaand({"bestaand": {"choice": "b-pf", "probabilities": {"b-pf": MIN_KANS - 0.1, "nieuw": 0.6}}}, [BEKEND])
        self.assertEqual((twijfel["uitkomst"], twijfel["baseline_id"]), ("nieuw", None))
        self.assertEqual(twijfel["dichtstbij"], {"baseline_id": "b-pf", "title": BEKEND_TITEL, "kans": 0.4})
        self.assertIsNone(lees_bestaand({"bestaand": {"choice": "onbekend"}}, [BEKEND]))

    def test_doubt_between_two_existing_developments_counts_as_existing(self):
        ander = {"baseline_id": "b-alt", "content": {"title": "Opschaling van productie voor alternatieve eiwitten"}}
        twee = lees_bestaand({"bestaand": {"choice": "nieuw", "probabilities": {"b-pf": 0.38, "b-alt": 0.22, "nieuw": 0.4}}}, [BEKEND, ander])
        self.assertEqual((twee["uitkomst"], twee["baseline_id"], twee["kans"], twee["kans_nieuw"]), ("bestaand", "b-pf", 0.38, 0.4))
        zonder_nieuw = lees_bestaand({"bestaand": {"choice": "b-pf", "probabilities": {"b-pf": 0.3, "b-alt": 0.1}}}, [BEKEND, ander])
        self.assertEqual((zonder_nieuw["uitkomst"], zonder_nieuw["kans_nieuw"]), ("nieuw", 0.6), "zonder kans op nieuw telt de rest als nieuw")

    def test_discovery_and_merge_prompts_read_the_identity_from_the_kaart(self):
        from src.radar_app.ontwikkelingen.kern import kaart
        for prompt in (codebook.discovery_instructions(), codebook.MERGE_INSTRUCTIONS):
            self.assertNotIn("dezelfde richting", prompt)
            self.assertIn(kaart()["identiteit"], prompt)


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class ToetsBestaandPostgreSQLTest(unittest.TestCase):
    TEXTS = {"s1": "Formo schaalt precisiefermentatie van caseïne op naar industriële productie.",
             "s2": "Het EcoFerm-consortium start continue precisiefermentatie voor eiwit.",
             "s3": "Gamma verkoopt insectenmeel aan veevoerbedrijven in Brabant.",
             "s4": "Delta levert insectenmeel aan varkenshouders.",
             "s5": "Epsilon opent een nieuw kantoor in Amsterdam.",
             "s6": "Al Ghurair levert dextrose aan een fabriek voor eiwitfermentatie van 4 miljoen liter."}
    setUp = placement_tests.PlacementPostgreSQLTest.setUp
    new_store = placement_tests.PlacementPostgreSQLTest.new_store
    drop = placement_tests.PlacementPostgreSQLTest.drop
    status = placement_tests.PlacementPostgreSQLTest.status

    def bak(self, jev=None):
        """Een gevolgde precisiefermentatie-ontwikkeling en alle relevante signalen in de bak. De insecten vallen onder een andere deelopgave."""
        for card_id in ("s3", "s4"):
            self.store.save_triage_label({"signal_card_id": card_id, "label_kind": "review", "outcome": "haakt_aan", "context_ids": ["VT-GEZOND"]})
        content = {**BEKEND["content"], "definitie": {**BEKEND["content"]["definitie"], "typen": [], "grenzen": [], "herkomst": "mens", "versie": "v"}}
        bekend = self.store.save_baseline(None, content, status="accepted", origin="manual")["baseline_id"]
        self.store.save_placements([{"signal_card_id": c, "status": "bak", "origin": "ai"} for c in self.TEXTS if c != "s5"])
        return bekend, SignalPlacementService(self.store, fermentatie_model, jev_transport=jev)

    def test_a_proposal_that_jev_matches_to_a_known_development_is_dropped_and_its_signals_go_under_it(self):
        jev = FakeJev()
        bekend, service = self.bak(jev)
        result = service.find_patterns(only_new=True)
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""SELECT frozen_input -> 'model_input' -> 'signalen' FROM signal_placement_runs
                              WHERE frozen_input -> 'procedure' ->> 'procedure_key' = %s""", (codebook.DISCOVERY_PROCEDURE,))
            runs = [row[0] for row in cursor.fetchall()]
        self.assertEqual(len(runs), 1, "één ontdekaanroep over de hele bak")
        self.assertEqual({code for s in runs[0] for code in s.get("opgaven_en_mechanismen") or []}, {"VT-EIWIT", "VT-GEZOND"},
                         "de ontdekaanroep leest signalen van twee deelopgaven samen")
        self.assertEqual(result["al_bekend"], [{"title": KANDIDAAT_TITEL, "baseline_id": bekend, "baseline_title": BEKEND_TITEL, "kans": 0.9}])
        self.assertNotIn(KANDIDAAT_TITEL, {(b.get("content") or {}).get("title") for b in self.store.list_baselines()})
        status = self.status()
        self.assertEqual({c: status[c] for c in ("s1", "s2", "s6")}, {c: ("voorstel", bekend) for c in ("s1", "s2", "s6")})
        self.assertIn(f"koppelde het voorstel '{KANDIDAAT_TITEL}' aan deze ontwikkeling", self.store.current_placements()["s1"]["reason"])
        self.assertEqual([p["title"] for p in result["patterns"]], ["Insectenmeel gaat naar veevoer"])
        nieuw = next(b for b in self.store.list_baselines() if b["baseline_id"] == result["patterns"][0]["baseline_id"])
        toets = nieuw["content"]["toets_bestaand"]
        self.assertEqual((toets["uitkomst"], toets["dichtstbij"]["baseline_id"], toets["model"]), ("nieuw", bekend, "typesafe/jev-1.13"))
        self.assertEqual({c: status[c] for c in ("s3", "s4")}, {c: ("voorstel", nieuw["baseline_id"]) for c in ("s3", "s4")})
        self.assertEqual(sum(1 for r in self.store.list_placement_runs(30) if r["kind"] == "toets bestaand (Jev)"), 2)
        from src.radar_app.ontwikkelingen.ontwikkeling import FollowedDevelopments
        wachtrij = FollowedDevelopments(self.store, service).overview()["proposals"]
        self.assertEqual(next(p for p in wachtrij if p["baseline_id"] == nieuw["baseline_id"])["toets_bestaand"]["uitkomst"], "nieuw")

    def test_jev_only_compares_with_developments_of_the_same_technology(self):
        placement_tests.met_poort(self.store, {c: placement_tests.poort(["TF-16"]) for c in ("s1", "s2", "s6")}, standaard=placement_tests.poort([]))
        jev = FakeJev()
        bekend, service = self.bak(jev)
        content = next(b for b in self.store.list_baselines() if b["baseline_id"] == bekend)["content"]
        self.store.save_baseline(bekend, {**content, "innovatie": {"ids": ["TF-07"], "herkomst": "mens"}}, status="accepted", origin="manual")
        result = service.find_patterns(only_new=True)
        self.assertEqual(result["al_bekend"], [], "een biomassavoorstel wordt niet aan precisiefermentatie gekoppeld")
        self.assertIn(KANDIDAAT_TITEL, [p["title"] for p in result["patterns"]])
        self.assertEqual(sum(1 for r in self.store.list_placement_runs(30) if r["kind"] == "toets bestaand (Jev)"), 1, "alleen het insectenvoorstel ziet Jev")

    def test_without_jev_every_proposal_stays_and_the_summary_says_the_check_did_not_run(self):
        _bekend, service = self.bak()
        result = service.find_patterns(only_new=True)
        self.assertEqual(result["al_bekend"], [])
        self.assertIn(KANDIDAAT_TITEL, [p["title"] for p in result["patterns"]])
        self.assertIn("De toets tegen bekende ontwikkelingen liep niet", result["message"])


if __name__ == "__main__":
    unittest.main()
