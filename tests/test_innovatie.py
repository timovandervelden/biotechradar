"""De innovatie van een ontwikkeling: hoofd en raakt ook, voorstel, geldende waarde, filter, akkoord en het gemengd-filter met vrijstelling (innovatie.py)."""
from __future__ import annotations

import unittest

from src.radar_app.ontwikkelingen import innovatie
from src.radar_app.ontwikkelingen import plaatsing_jev as placement_jev
from src.radar_app.ontwikkelingen.plaatsing import SignalPlacementService

from fakes import Budget, FakeJev, poort

PRECISIE, BIOMASSA, OPSCHALING, TRUE_PRICING = "TF-07", "TF-16", "TF-14", "IN-04"
BELEID = "beleid"


def baseline(innovatie_waarde=None):
    return {"baseline_id": "b1", "content": {"title": "T", **({"innovatie": innovatie_waarde} if innovatie_waarde is not None else {})}}


class LijstTest(unittest.TestCase):
    def test_de_lijst_kent_technologieen_en_innovaties_van_andere_typen(self):
        self.assertEqual(innovatie.LIJST[TRUE_PRICING].type, "financieel_en_business")
        self.assertTrue(innovatie.LIJST[OPSCHALING].ondersteunend)
        self.assertEqual(innovatie.technologieen([PRECISIE, TRUE_PRICING, OPSCHALING, "TF-99"]), [PRECISIE, OPSCHALING])
        self.assertEqual(innovatie.inhoudelijk([PRECISIE, TRUE_PRICING, OPSCHALING, "TF-99"]), [PRECISIE, TRUE_PRICING])
        self.assertEqual(innovatie.namen([PRECISIE, "TF-99"]), ["Fermentatie-eiwit: precisiefermentatie", "TF-99"])
        self.assertIn("true pricing", innovatie.trefwoorden())
        self.assertTrue(all(i.type == "technologisch" for i in innovatie.lijst("technologisch")))
        self.assertTrue(innovatie.gedeeld([PRECISIE, OPSCHALING], [PRECISIE]))
        self.assertFalse(innovatie.gedeeld([OPSCHALING], [OPSCHALING]), "ondersteunend deelt niets")


class HoofdTest(unittest.TestCase):
    def test_de_eerste_inhoudelijke_id_is_de_hoofdinnovatie_de_rest_raakt_ook(self):
        self.assertEqual(innovatie.hoofd([PRECISIE, TRUE_PRICING, BIOMASSA]), PRECISIE)
        self.assertEqual(innovatie.raakt_ook([PRECISIE, TRUE_PRICING, BIOMASSA]), [TRUE_PRICING, BIOMASSA])
        self.assertEqual(innovatie.raakt_ook([PRECISIE, OPSCHALING]), [], "een ondersteunende technologie raakt niets ook")
        self.assertIsNone(innovatie.hoofd([OPSCHALING, PRECISIE]), "een ondersteunende technologie is nooit het anker")
        self.assertIsNone(innovatie.hoofd([]))
        self.assertEqual(innovatie.raakt_ook([]), [])


class VoorstelTest(unittest.TestCase):
    def test_voorstel_telt_inhoudelijke_innovatie_bij_minstens_een_derde_van_de_signalen(self):
        voorstel = innovatie.voorstel([poort([PRECISIE]), poort([PRECISIE, OPSCHALING]), poort([PRECISIE]), poort([BIOMASSA]), poort([OPSCHALING]), poort([])])
        self.assertEqual(voorstel["ids"], [PRECISIE])
        self.assertEqual(voorstel["basis"], {"signalen": 4, "stemmen": {PRECISIE: 3, BIOMASSA: 1}})
        self.assertIsNone(innovatie.voorstel([poort([PRECISIE]), poort([OPSCHALING])]), "opschalingscapaciteit telt niet mee")
        self.assertEqual(innovatie.voorstel([poort([TRUE_PRICING]), poort([TRUE_PRICING])])["ids"], [TRUE_PRICING], "een innovatie van een ander type ook")

    def test_geldend_is_het_oordeel_van_de_mens_anders_het_voorstel_anders_leeg(self):
        poorten = [poort([PRECISIE]), poort([PRECISIE])]
        self.assertEqual(innovatie.geldend(baseline(), poorten), [PRECISIE])
        self.assertEqual(innovatie.geldend(baseline({"ids": [BIOMASSA], "herkomst": "mens"}), poorten), [BIOMASSA])
        self.assertEqual(innovatie.geldend(baseline({"ids": [], "herkomst": "mens"}), poorten), [], "bewust geen wint van het voorstel")
        self.assertEqual(innovatie.geldend(baseline(), [poort([])]), [])

    def test_van_view_leest_bevestigd_voor_voorstel(self):
        self.assertEqual(innovatie.van_view({"innovatie": {"ids": [PRECISIE], "herkomst": "mens"}, "innovatie_voorstel": {"ids": [BIOMASSA]}})["ids"], [PRECISIE])
        self.assertEqual(innovatie.van_view({"innovatie": None, "innovatie_voorstel": {"ids": [BIOMASSA], "herkomst": "voorstel"}})["ids"], [BIOMASSA])
        self.assertIsNone(innovatie.van_view({}))

    def test_de_mens_kiest_uit_de_lijst(self):
        self.assertEqual(innovatie.normaliseer([BIOMASSA, BIOMASSA]), {"ids": [BIOMASSA], "herkomst": "mens"})
        self.assertEqual(innovatie.normaliseer([TRUE_PRICING]), {"ids": [TRUE_PRICING], "herkomst": "mens"})
        self.assertEqual(innovatie.normaliseer([TRUE_PRICING, PRECISIE, TRUE_PRICING, BIOMASSA])["ids"], [TRUE_PRICING, PRECISIE, BIOMASSA],
                         "de volgorde blijft: de eerste is de hoofdinnovatie")
        self.assertIsNone(innovatie.normaliseer([]))
        self.assertEqual(innovatie.normaliseer("geen"), {"ids": [], "herkomst": "mens"})
        with self.assertRaisesRegex(ValueError, "Onbekende innovatie: TF-99"):
            innovatie.normaliseer(["TF-99"])
        with self.assertRaisesRegex(ValueError, "Stuur de innovatie als lijst"):
            innovatie.normaliseer("TF-07")
        with self.assertRaisesRegex(ValueError, "één hoofdinnovatie en hoogstens 2"):
            innovatie.normaliseer([PRECISIE, BIOMASSA, TRUE_PRICING, "TF-12"])

    def test_bewust_geen_vaste_innovatie_zet_het_voorstel_uit_en_laat_ieder_signaal_toe(self):
        beleid = baseline(innovatie.normaliseer("geen"))
        self.assertEqual(innovatie.van(beleid), {"ids": [], "herkomst": "mens"})
        self.assertIsNone(innovatie.van({"content": {}}))
        self.assertEqual(innovatie.kandidaten([BIOMASSA], {"beleid": innovatie.van(beleid)["ids"], "precisie": [PRECISIE]}), ["beleid"])


class GemengdTest(unittest.TestCase):
    def test_een_voorstel_is_gemengd_als_geen_innovatie_twee_derde_van_de_kernsignalen_draagt(self):
        self.assertTrue(innovatie.gemengd([poort([PRECISIE]), poort([PRECISIE]), poort([BIOMASSA]), poort([BIOMASSA])]))
        self.assertFalse(innovatie.gemengd([poort([PRECISIE]), poort([PRECISIE]), poort([BIOMASSA])]), "twee van drie is genoeg")
        self.assertFalse(innovatie.gemengd([poort([PRECISIE]), poort([PRECISIE, BIOMASSA]), poort([BIOMASSA, PRECISIE])]), "één innovatie bij alle signalen")
        self.assertTrue(innovatie.gemengd([poort([PRECISIE]), poort([BIOMASSA]), poort([]), poort([])]), "signalen zonder innovatie tellen niet mee")
        self.assertFalse(innovatie.gemengd([poort([PRECISIE]), poort([]), poort([OPSCHALING])]), "één signaal met inhoudelijke innovatie is geen mix")
        self.assertTrue(innovatie.gemengd([poort([PRECISIE]), poort([TRUE_PRICING], innovatietype="financieel_en_business")]), "een technologie en een ander type")

    def test_kernsignalen_met_overwegend_beleidsinnovatie_mogen_gemengd_zijn_gelijke_stand_niet(self):
        beleid = lambda ids: poort(ids, innovatietype=BELEID)
        self.assertFalse(innovatie.gemengd([beleid([PRECISIE]), beleid([BIOMASSA]), poort([BIOMASSA])]), "twee van drie koos de poort beleid")
        self.assertTrue(innovatie.gemengd([beleid([PRECISIE]), poort([BIOMASSA])]), "gelijke stand is geen vrijstelling")
        self.assertTrue(innovatie.gemengd([poort([PRECISIE], innovatietype=None), poort([BIOMASSA], innovatietype="geen")]), "zonder type geen vrijstelling")
        self.assertFalse(innovatie.gemengd([beleid([PRECISIE]), beleid([BIOMASSA]), poort([BIOMASSA], innovatietype=None)]), "None telt niet mee in de stand")


class AkkoordTest(unittest.TestCase):
    def test_bij_volgen_krijgen_alleen_voorstellen_met_de_geldende_innovatie_akkoord(self):
        # Protein Brewery (biomassa) onder een precisieontwikkeling blijft een voorstel; zonder innovatie ook.
        signalen = {"verley": poort([PRECISIE]), "formo": poort([PRECISIE]), "perfect": poort([PRECISIE, OPSCHALING]), "brewery": poort([BIOMASSA]), "zonder": poort([])}
        self.assertEqual(innovatie.akkoord(baseline(), signalen, {"formo", "perfect", "brewery", "zonder"}), ["formo", "perfect"])

    def test_de_bevestigde_innovatie_wint_van_het_voorstel_en_bewust_geen_geeft_niemand_akkoord(self):
        signalen = {"a": poort([PRECISIE]), "b": poort([PRECISIE]), "c": poort([BIOMASSA])}
        self.assertEqual(innovatie.akkoord(baseline({"ids": [BIOMASSA], "herkomst": "mens"}), signalen, {"a", "b", "c"}), ["c"])
        self.assertEqual(innovatie.akkoord(baseline({"ids": [], "herkomst": "mens"}), signalen, {"a", "b", "c"}), [])

    def test_alleen_de_hoofdinnovatie_geeft_akkoord_raakt_ook_niet(self):
        signalen = {"kaas": poort([PRECISIE]), "prijs": poort([TRUE_PRICING]), "beide": poort([TRUE_PRICING, PRECISIE])}
        mens = baseline({"ids": [PRECISIE, TRUE_PRICING], "herkomst": "mens"})
        self.assertEqual(innovatie.akkoord(mens, signalen, {"kaas", "prijs", "beide"}), ["beide", "kaas"])

    def test_zonder_voorstel_krijgt_geen_signaal_akkoord(self):
        self.assertEqual(innovatie.akkoord(baseline(), {"a": poort([PRECISIE]), "b": poort([])}, {"a", "b"}), [])


class KandidatenTest(unittest.TestCase):
    def test_alleen_ontwikkelingen_met_dezelfde_innovatie_of_zonder_innovatie(self):
        per = {"precisie": [PRECISIE], "biomassa": [BIOMASSA], "zonder": [], "prijs": [TRUE_PRICING]}
        self.assertEqual(innovatie.kandidaten([BIOMASSA], per), ["biomassa", "zonder"])
        self.assertEqual(innovatie.kandidaten([TRUE_PRICING], per), ["zonder", "prijs"])
        self.assertEqual(innovatie.kandidaten([OPSCHALING], per), ["precisie", "biomassa", "zonder", "prijs"], "alleen ondersteunend filtert niet")
        self.assertEqual(innovatie.kandidaten([], per), ["precisie", "biomassa", "zonder", "prijs"])
        self.assertEqual(innovatie.kandidaten(["TF-12"], {"precisie": [PRECISIE]}), [])

    def test_alleen_de_hoofdinnovatie_van_de_ontwikkeling_telt_raakt_ook_niet(self):
        per = {"kaas": [PRECISIE, TRUE_PRICING], "prijs": [TRUE_PRICING, PRECISIE]}
        self.assertEqual(innovatie.kandidaten([PRECISIE], per), ["kaas"])
        self.assertEqual(innovatie.kandidaten([TRUE_PRICING], per), ["prijs"])
        self.assertEqual(innovatie.kandidaten([BIOMASSA, TRUE_PRICING], per), ["prijs"], "het signaal mag meer innovaties raken")


class GrensTest(unittest.TestCase):
    TARGET = {"id": "b1", "titel": "Opschaling precisiefermentatie", "verandering": "meer fabrieken", "object": "precisiefermentatie",
              "innovatie": ["Fermentatie-eiwit: precisiefermentatie"],
              "ankers": [{"id": "A1", "tekst": "nieuwe fermentatiefabriek"}], "grenzen": ["geen biomassafermentatie"]}

    def test_jev_ziet_innovatie_en_grenzen_en_een_grens_houdt_de_plaatsing_tegen(self):
        signaal = {"id": "s1", "titel": "Solar Foods bouwt een fabriek voor gasfermentatie", "innovatie": ["Fermentatie-eiwit: biomassafermentatie"],
                   "passages": [{"id": "p1", "tekst": "Solar Foods bouwt een fabriek voor gasfermentatie."}]}
        jev = FakeJev()
        grens = {"waarde": 0.9}

        def transport(frozen):
            antwoord = jev(frozen)
            if "grens" in frozen["request"]["questions"]:
                antwoord["answers"]["grens"] = {"type": "noul", "noul": grens["waarde"]}
            return antwoord

        dienst = placement_jev.JevPlacement(transport, Budget())
        uitkomst, _ = dienst.toets(signaal, [self.TARGET], {}, [], [])
        kiezen, toetsen = jev.requests[0], jev.requests[1]
        self.assertEqual(kiezen["state"]["signaal"]["innovatie"], signaal["innovatie"])
        self.assertEqual(kiezen["state"]["ontwikkelingen"]["b1"]["grenzen"], ["geen biomassafermentatie"])
        self.assertIn("grens", toetsen["questions"])
        self.assertEqual(uitkomst["outcome"], "past_nergens")
        self.assertIn("grens", uitkomst["notes"][0])
        grens["waarde"] = 0.1
        binnen, _ = dienst.toets(signaal, [self.TARGET], {}, [], [])
        self.assertEqual(binnen["outcome"], "past")


class FilterTest(unittest.TestCase):
    def test_zonder_ontwikkeling_met_die_innovatie_gaat_het_signaal_zonder_aanroep_naar_de_bak(self):
        class Store(Budget):
            def placement_checks(self):
                return {}
            def placement_events(self):
                return []
            def placement_card_passages(self, ids):
                return {i: [{"id": "p1", "tekst": "Een fabriek."}] for i in ids}
            def start_ai_run(self, *args):
                pass
            def finish_ai_run(self, *args, **kwargs):
                pass

        jev = FakeJev()
        dienst = SignalPlacementService(Store(), None, jev_transport=jev)
        targets = [{"baseline_id": "precisie", "status": "accepted", "content": {"title": "Opschaling precisiefermentatie", "innovatie": {"ids": [PRECISIE], "herkomst": "mens"}}},
                   {"baseline_id": "kweek", "status": "accepted", "content": {"title": "Kweekvlees"}}]
        rows = {"alg": {"signal_card_id": "alg", "title": "Algenkweker opent fabriek", "triage": {"poort": poort(["TF-12"])}},
                "pf": {"signal_card_id": "pf", "title": "Verley opent een fabriek voor precisiefermentatie", "triage": {"poort": poort([PRECISIE])}},
                "oud": {"signal_card_id": "oud", "title": "Kweekvleesfabriek", "triage": {"poort": poort(["TF-08"])}},
                "oud2": {"signal_card_id": "oud2", "title": "Kweekvlees toegelaten", "triage": {"poort": poort(["TF-08"])}}}
        placements = {"oud": {"status": "akkoord", "baseline_id": "kweek"}, "oud2": {"status": "voorstel", "baseline_id": "kweek"}}
        resultaten, stats = dienst._kies_jev(["alg", "pf"], rows, targets, placements)
        self.assertEqual(resultaten["alg"]["outcome"], "past_nergens")
        self.assertIn("Algen en zeewier", resultaten["alg"]["rationale"])
        kiezen = [r for r in jev.requests if "ontwikkelingen" in r["state"]]
        self.assertEqual(len(kiezen), 1, "alleen het signaal over precisiefermentatie gaat naar Jev")
        self.assertEqual(set(kiezen[0]["state"]["ontwikkelingen"]), {"precisie"}, "kweekvlees heeft via zijn signalen een andere innovatie")


if __name__ == "__main__":
    unittest.main()
