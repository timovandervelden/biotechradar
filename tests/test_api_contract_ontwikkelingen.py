"""Contract op de JSON-vorm die de frontend van de kern leest.

placement.js leest GET /api/research/placements; followed.js leest GET /api/research/followed-developments.
Deze test legt de sleutels vast die de browser gebruikt, zodat een wijziging in de kern niet stil een pagina breekt.
Het eerste deel draait zonder database op de pure overzichtsfunctie; het tweede deel draait de echte services
tegen een tijdelijke PostgreSQL.
"""

from __future__ import annotations

import os
import unittest
from datetime import date, timedelta

from src.radar_app.beleid import Beleid
from src.radar_app.ontwikkelingen.groepen import SignalGroups
from src.radar_app.ontwikkelingen.ontwikkeling import FollowedDevelopments
from src.radar_app.ontwikkelingen.plaatsing import SignalPlacementService, build_overview

import test_plaatsing as placement_tests
from fakes import FakeJev, fake_model
from test_ontwikkeling import fake_baseline_model

# Wat placement.js van het plaatsingsoverzicht leest.
PLAATSING_SLEUTELS = {"status", "targets", "candidates", "proposals", "bin", "unchecked", "not_relevant", "no_development", "counts"}
PLAATSING_TELLERS = {"candidates", "proposals", "bin", "unchecked", "not_relevant", "no_development", "accepted"}
DOEL_SLEUTELS = {"baseline_id", "title", "change_sentence", "status", "origin", "demo", "counts", "signals"}
SIGNAAL_SLEUTELS = {"signal_card_id", "title", "summary", "publisher", "url", "published_at", "placement", "related"}

# Wat followed.js van het overzicht van gevolgde ontwikkelingen leest.
GEVOLGD_SLEUTELS = {"followed", "proposals", "history", "counts", "kaart", "configured", "jev_configured", "deelopgaven", "jev_vragen"}
ONTWIKKELING_SLEUTELS = {"baseline_id", "title", "change_sentence", "status", "origin", "definitie", "kern", "kern_voorstel",
                         "knelpunt", "fase", "fase_voorstel", "beschrijving", "duiding", "bakscore", "richting", "signals", "counts", "requirement_check",
                         "version_number", "history", "herkomst", "stappen", "drempel", "blocked_reason", "feiten", "toets_bestaand",
                         "opgaven", "opgaven_afgewezen", "opgaven_jev", "beleid_jev", "briefing_jev", "per_deelopgave"}
# Wat placement.js van de groepen (strook 3) leest.
GROEPEN_SLEUTELS = {"groepen", "soorten", "filters", "deelopgaven", "counts", "configured"}
GROEP_SLEUTELS = {"groep_id", "soort", "naam", "deelopgave", "deelopgave_naam", "trl_max", "signal_card_ids", "signals", "eerste", "laatste",
                  "onderbouwing", "status", "teruggekomen", "besluit", "lijkt_op"}
KAART_SLEUTELS = {"deelopgaven", "paden", "richtingen", "knelpunten", "bakken", "fasen", "fase_betekenis", "overheidstaken", "uitgangspunten", "bijdrage_schaal", "regio"}
# Wat kaart.js voor het dossier van één ontwikkeling uit de kaart leest.
DOSSIER_KAART_SLEUTELS = {"technologieen", "mechanismen", "knelpuntsoorten", "doelen", "handelingsperspectief", "witte_vlekken", "veranderingen_rvo",
                          "instrumenten", "beleidsankers", "ontwikkelkaart"}
DOSSIER_SLEUTELS = {"ontwikkeling", "stand_op", "versies", "kop", "over", "beweging", "rvo", "stokt", "beleid", "bewijs", "duiding"}
# Wat followed.js en kaart.js van één opgave van een ontwikkeling lezen.
OPGAVE_SLEUTELS = {"deelopgave", "naam", "kans", "richting", "herkomst", "signalen"}


class OverzichtZonderDatabaseTest(unittest.TestCase):
    def test_leeg_overzicht_heeft_alle_sleutels_en_tellers(self):
        overzicht = build_overview([], {}, [], {})
        self.assertTrue(PLAATSING_SLEUTELS <= set(overzicht), PLAATSING_SLEUTELS - set(overzicht))
        self.assertTrue(PLAATSING_TELLERS <= set(overzicht["counts"]), PLAATSING_TELLERS - set(overzicht["counts"]))
        for sleutel in ("targets", "candidates", "proposals", "bin", "unchecked", "not_relevant", "no_development"):
            self.assertIsInstance(overzicht[sleutel], list, sleutel)


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class ContractPostgreSQLTest(unittest.TestCase):
    TEXTS = {**placement_tests.PlacementPostgreSQLTest.TEXTS,
             "s6": "Zeta breidt fermentatie van zuiveleiwit uit in Wageningen.",
             "s7": "Eta start fermentatie van eiwit in Eindhoven."}
    setUp = placement_tests.PlacementPostgreSQLTest.setUp
    new_store = placement_tests.PlacementPostgreSQLTest.new_store
    drop = placement_tests.PlacementPostgreSQLTest.drop

    def test_plaatsingsoverzicht_na_een_ronde(self):
        service = SignalPlacementService(self.store, fake_model)
        service.check(scope="nieuw")
        service.recheck_bin()
        overzicht = service.overview()
        self.assertTrue(PLAATSING_SLEUTELS <= set(overzicht), PLAATSING_SLEUTELS - set(overzicht))
        self.assertTrue(PLAATSING_TELLERS <= set(overzicht["counts"]))
        self.assertIn("runs", overzicht)
        self.assertIn("configured", overzicht)
        groepen = overzicht["targets"] + overzicht["candidates"]
        self.assertTrue(groepen, "de nepronde levert minstens één ontwikkeling of kandidaat")
        for doel in groepen:
            self.assertTrue(DOEL_SLEUTELS <= set(doel), (doel.get("title"), DOEL_SLEUTELS - set(doel)))
            for signaal in doel["signals"]:
                self.assertTrue(SIGNAAL_SLEUTELS <= set(signaal), SIGNAAL_SLEUTELS - set(signaal))
                self.assertIn("status", signaal["placement"])
        for signaal in overzicht["bin"]:
            self.assertTrue(SIGNAAL_SLEUTELS <= set(signaal), SIGNAAL_SLEUTELS - set(signaal))

    def test_groepenoverzicht_heeft_alle_sleutels(self):
        overzicht = SignalGroups(self.store, SignalPlacementService(self.store, fake_model)).overview()
        self.assertTrue(GROEPEN_SLEUTELS <= set(overzicht), GROEPEN_SLEUTELS - set(overzicht))
        for teller in ("groepen", "getoond", "signalen_in_pool", "los", "bedrijf", "technologie", "beleid", "geparkeerd", "drempel_gehaald"):
            self.assertIn(teller, overzicht["counts"])
        self.assertTrue(overzicht["groepen"], "de testsignalen vormen minstens één groep")
        for groep in overzicht["groepen"]:
            self.assertTrue(GROEP_SLEUTELS <= set(groep), (groep.get("naam"), GROEP_SLEUTELS - set(groep)))
            for sleutel in ("signalen", "bronnen", "drempel_signalen", "drempel_bronnen", "gehaald"):
                self.assertIn(sleutel, groep["onderbouwing"])
            for signaal in groep["signals"]:
                self.assertTrue({"signal_card_id", "title", "publisher", "published_at", "url"} <= set(signaal))

    def test_overzicht_gevolgde_ontwikkelingen_na_een_voorstel(self):
        plaatsing = SignalPlacementService(self.store, fake_baseline_model)
        service = FollowedDevelopments(self.store, plaatsing, fake_baseline_model, jev_transport=FakeJev())
        service.propose()
        overzicht = service.overview()
        self.assertTrue(GEVOLGD_SLEUTELS <= set(overzicht), GEVOLGD_SLEUTELS - set(overzicht))
        self.assertTrue(KAART_SLEUTELS <= set(overzicht["kaart"]), KAART_SLEUTELS - set(overzicht["kaart"]))
        for teller in ("followed", "proposals", "demo", "wacht", "opgaven_te_toetsen", "opgaven_onbevestigd"):
            self.assertIn(teller, overzicht["counts"])
        for rij in overzicht["deelopgaven"]:
            for sleutel in ("id", "naam", "bak", "ontwikkelingen", "signalen", "versterkt", "remt", "onbekend", "label", "ontwikkeling_ids"):
                self.assertIn(sleutel, rij)
        self.assertEqual(set(overzicht["kaart"]["fasen"]), {"opbouw", "afbouw"})
        self.assertEqual(set(overzicht["kaart"]["bijdrage_schaal"]), {"2", "1", "0", "-1"})
        for punt in overzicht["kaart"]["uitgangspunten"]:
            self.assertTrue({"id", "naam", "bak", "vraag"} <= set(punt))
        self.assertTrue(overzicht["proposals"], "het nepmodel levert één voorstel")
        for ontwikkeling in overzicht["proposals"] + overzicht["followed"]:
            self.assertTrue(ONTWIKKELING_SLEUTELS <= set(ontwikkeling), (ontwikkeling.get("title"), ONTWIKKELING_SLEUTELS - set(ontwikkeling)))
            self.assertIn("verdict", ontwikkeling["requirement_check"])
            for sleutel in ("versterkt", "remt", "onbekend", "totaal", "label", "kant", "herkomst"):
                self.assertIn(sleutel, ontwikkeling["richting"])
            for signaal in ontwikkeling["signals"]:
                for sleutel in ("signal_card_id", "placement_status", "role", "title", "publisher", "regio"):
                    self.assertIn(sleutel, signaal)
        # Na validatie verhuist het voorstel naar gevolgd en toetst Jev de opgaven; de vorm blijft gelijk.
        voorstel = overzicht["proposals"][0]
        service.validate(voorstel["baseline_id"], {})
        daarna = service.overview()
        self.assertEqual(daarna["counts"]["followed"], 1)
        gevolgd = daarna["followed"][0]
        self.assertTrue(ONTWIKKELING_SLEUTELS <= set(gevolgd))
        self.assertTrue(DOSSIER_KAART_SLEUTELS <= set(daarna["kaart"]), DOSSIER_KAART_SLEUTELS - set(daarna["kaart"]))
        self.assertTrue(DOSSIER_SLEUTELS <= set(gevolgd["dossier"]), DOSSIER_SLEUTELS - set(gevolgd["dossier"]))
        self.assertEqual([h["id"] for h in gevolgd["dossier"]["beweging"]["haakjes"]],
                         ["richting", "fase_stap", "tempo", "realisatie", "bewijspunten", "laatste_signaal"])
        self.assertTrue(gevolgd["opgaven"], "Jev vond minstens één opgave")
        for opgave in gevolgd["opgaven"]:
            self.assertTrue(OPGAVE_SLEUTELS <= set(opgave), OPGAVE_SLEUTELS - set(opgave))
        self.assertTrue({"kandidaten", "drempel", "signalen", "model", "kosten_usd", "bepaald_op"} <= set(gevolgd["opgaven_jev"]))
        self.assertTrue({"raakt", "richting"} <= set(daarna["jev_vragen"]["opgaven"]))

    def test_wat_beleid_wil_toont_het_dossier_van_het_knelpunt_en_beleid_ziet_de_ontwikkeling_als_markt(self):
        plaatsing = SignalPlacementService(self.store, fake_baseline_model)
        service = FollowedDevelopments(self.store, plaatsing, fake_baseline_model, jev_transport=FakeJev(),
                                       beleid_dossiers=lambda followed: beleid.per_knelpunt(followed))
        beleid = Beleid(self.store, lambda: service.overview()["followed"])
        service.propose()
        service.validate(service.overview()["proposals"][0]["baseline_id"], {})
        gevolgd = service.overview()["followed"][0]
        self.assertEqual(gevolgd["dossier"]["beleid"]["dossiers"], [], "nog geen kernpunt ingedeeld")
        knelpunt = gevolgd["dossier"]["stokt"]["knelpunten"][0]["id"]
        punt = next(p for p in beleid.overzicht()["zonder_knelpunt"] if p["regel"])
        self.store.save_beleid_indeling(punt["ref"], punt["kop"], knelpunt, "mens")
        dossiers = service.overview()["followed"][0]["dossier"]["beleid"]["dossiers"]
        self.assertEqual([(d["id"], [r["ref"] for r in d["regels"]]) for d in dossiers], [(knelpunt, [punt["ref"]])])
        markt = next(d for d in beleid.overzicht()["dossiers"] if d["id"] == knelpunt)["markt"]
        self.assertEqual([m["ontwikkeling"] for m in markt], [gevolgd["baseline_id"]])

    def test_de_richting_in_het_dossier_telt_alle_signalen_met_akkoord_niet_alleen_de_periode(self):
        # "Nieuw sinds" kiest de periode van het overzicht. Het oordeel "Zet het door?" mag daar niet van afhangen.
        plaatsing = SignalPlacementService(self.store, fake_baseline_model)
        service = FollowedDevelopments(self.store, plaatsing, fake_baseline_model, jev_transport=FakeJev())
        service.propose()
        service.validate(service.overview()["proposals"][0]["baseline_id"], {})
        for signaal in service.overview()["followed"][0]["signals"]:
            if signaal["placement_status"] == "voorstel":
                plaatsing.decide_many({"items": [{"signal_card_id": signaal["signal_card_id"], "action": "akkoord"}]})
        richting = lambda overzicht: next(h for h in overzicht["followed"][0]["dossier"]["beweging"]["haakjes"] if h["id"] == "richting")
        alles = richting(service.overview())
        self.assertTrue(alles["waarde"]["versterkt"] + alles["waarde"]["remt"], "de testsignalen noemen gebeurtenissen met een richting")
        self.assertEqual(richting(service.overview(since=date.today() + timedelta(days=1))), alles)


if __name__ == "__main__":
    unittest.main()
