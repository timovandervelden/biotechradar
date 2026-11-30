"""Onder de radar, strook 3: drie vensters (wat stokt, beleid in beweging, nieuwe innovatie) en het oordeel van de specialist.

Het eerste deel draait zonder database op vaste kaarten. Het tweede deel draait de service tegen een tijdelijke PostgreSQL.
"""

from __future__ import annotations

import json
import os
import unittest

from src.radar_app.ontwikkelingen.kern import kaart as transitiekaart
from src.radar_app.ontwikkelingen.plaatsing import SignalPlacementService, is_toestand, placement_item
from src.radar_app.ontwikkelingen.vensters import OnderRadar, bouw_vensters, in_pool, term_bekend

import test_plaatsing as placement_tests
from test_ontwikkeling import fake_baseline_model
from test_signaal_groepen import kaart, rij


def met_regio(row, scope, label):
    return {**row, "region": {"scope": scope, "label": label}}


class VenstersTest(unittest.TestCase):
    def test_drie_vensters_uit_vaste_kaarten(self):
        pool = {
            "a": met_regio(rij("a", "Protix zoekt geld", publisher="a.nl", published="2026-10-01"), "nl", "Nederland"),
            "b": met_regio(rij("b", "Ynsect stopt", publisher="b.nl", published="2026-10-05"), "europa", "Europa"),
            "c": met_regio(rij("c", "Nieuwe wet voor novel food", publisher="c.nl", published="2026-09-01", soort="beleid_of_regel"), "europa", "Europa"),
            "d": met_regio(rij("d", "Kabinet komt met subsidie", publisher="d.nl", published="2026-08-01", con="VT-GEZOND", soort="instrument_of_regeling"),
                           "nl", "Nederland"),
            "e": met_regio(rij("e", "Allulose groeit", publisher="e.nl", published="2026-10-10"), "wereld", "Wereld"),
            "f": met_regio(rij("f", "Supermarkt promoot vlees", publisher="f.nl", published="2026-10-11"), "nl", "Nederland"),
            "g": met_regio(rij("g", "Zorg over de prijs van wei", publisher="g.nl", published="2026-10-12", soort="knelpunt_of_toestand"), "nl", "Nederland"),
            "h": met_regio(rij("h", "Supermarkt test een vleesvrij schap", publisher="h.nl", published="2026-10-13", innovaties=[],
                               innovatie_label="nieuw", innovatietype="consument"), "nl", "Nederland"),
            "i": met_regio(rij("i", "Bedrijf meldt kwartaalcijfers", publisher="i.nl", published="2026-10-14", innovaties=[],
                               innovatie_label="nieuw", innovatietype="geen"), "nl", "Nederland"),
        }
        cards = {
            "a": kaart(orgs=("Protix",)), "b": kaart(orgs=("Ynsect",)), "c": kaart(orgs=("EFSA",)),
            "d": kaart(orgs=("Ministerie",)),
            "e": kaart(techs=(("allulose", None), ("precisiefermentatie", None), ("true pricing", None))),
            "f": kaart(orgs=("Jumbo",)), "h": kaart(techs=(("precisiefermentatie", None),)),
        }
        placements = {
            "a": {"status": "bak", "reason": "x", "knelpuntsoort": "KS-FINANCIERING"},
            "b": {"status": "bak", "reason": "x", "knelpuntsoort": "KS-FINANCIERING"},
            "f": placement_item({"signal_card_id": "f", "outcome": "geen_ontwikkeling", "kind": "toestand_of_knelpunt"}, None),
        }
        uit = bouw_vensters(pool, cards, placements, set(), {"signaal:c": {"oordeel": "bekend", "version_number": 1}})
        v = uit["vensters"]
        self.assertEqual(set(v), {w["id"] for w in transitiekaart()["onder_de_radar"]["vensters"]}, "de vensters zijn die van de kaart")
        self.assertEqual([k["signal_card_id"] for k in v["stokt"]], ["b", "a", "g", "f"],
                         "een terugkerend knelpunt bij twee organisaties staat boven een losse toestand; binnen het terugkerend knelpunt nieuwste eerst; "
                         "een toestand volgens de poort telt zonder plaatsing")
        self.assertEqual((v["stokt"][0]["knelpuntsoort"]["id"], v["stokt"][0]["organisaties"], v["stokt"][0]["terugkerend"]), ("KS-FINANCIERING", 2, True))
        self.assertFalse(v["stokt"][2]["terugkerend"])
        self.assertIsNone(v["stokt"][2]["knelpuntsoort"])
        self.assertEqual([k["signal_card_id"] for k in v["beleid"]], ["d", "c"], "Nederland eerst, daarna Europa")
        self.assertEqual(v["beleid"][0]["deelopgaven"], [{"id": "VT-GEZOND", "naam": "Gezonde voeding"}])
        self.assertEqual(v["beleid"][1]["oordeel"]["oordeel"], "bekend")
        self.assertEqual(uit["counts"]["beleid"], {"aantal": 2, "open": 1})
        self.assertEqual([(k["kaartje"], k.get("signal_card_id") or k.get("term")) for k in v["innovatie"]], [("signaal", "h"), ("term", "allulose")],
                         "eerst het signaal met een nieuwe innovatie volgens de poort, dan de termen; type geen geeft geen kaartje")
        self.assertEqual((v["innovatie"][0]["sleutel"], v["innovatie"][0]["innovatietype"]), ("signaal:h", {"id": "consument", "naam": "Consumentinnovatie"}))
        self.assertEqual((v["innovatie"][0]["innovatie_label"], v["innovatie"][0]["termen"]), ("nieuw", ["precisiefermentatie"]),
                         "wat Jev koos en de termen uit de signaalkaart, zodat de specialist ziet wat de lens mist")
        termen = {o["term"]: o for o in v["innovatie"] if o["kaartje"] == "term"}
        self.assertNotIn("precisiefermentatie", termen, "een term uit de lijst is geen nieuwe innovatie")
        self.assertNotIn("true pricing", termen, "een innovatie van een ander type uit de lijst is bekend")
        self.assertEqual((termen["allulose"]["sleutel"], termen["allulose"]["aantal"], termen["allulose"]["eerste"]), ("onderwerp:allulose", 1, "2026-10-10"))

    def test_term_bekend_onder_een_gevolgde_ontwikkeling(self):
        self.assertTrue(term_bekend("Allulose", [], {"allulose"}))
        self.assertTrue(term_bekend("Precisiefermentatie van eiwit", ["precisiefermentatie"], set()))
        self.assertFalse(term_bekend("allulose", ["precisiefermentatie"], set()))
        self.assertTrue(term_bekend("Microbiële eiwitten", ["microbiele eiwit"], set()), "accenten tellen niet")
        self.assertFalse(term_bekend("mRNA-vaccin", ["rna"], set()), "een kort lenswoord midden in een woord telt niet")

    def test_onderwerp_vaker_gemeld_eerst(self):
        pool = {c: rij(c, f"Titel {c}", publisher=f"{c}.nl", published=d) for c, d in (("a", "2026-09-01"), ("b", "2026-09-02"), ("c", "2026-10-20"))}
        cards = {"a": kaart(techs=(("allulose", None),)), "b": kaart(techs=(("allulose", None),)), "c": kaart(techs=(("tagatose", None),))}
        termen = [o["term"] for o in bouw_vensters(pool, cards, {}, set(), {})["vensters"]["innovatie"]]
        self.assertEqual(termen, ["allulose", "tagatose"], "twee signalen uit twee bronnen gaan voor één nieuwere vermelding")

    def test_toestand_en_pool(self):
        toestand = placement_item({"signal_card_id": "x", "outcome": "toestand"}, None)
        geen_stap = placement_item({"signal_card_id": "x", "outcome": "geen_ontwikkeling", "kind": "geen_verandering"}, None)
        self.assertTrue(is_toestand(toestand))
        self.assertFalse(is_toestand(geen_stap))
        self.assertFalse(is_toestand(None))
        row = {"triage": {"outcome": "haakt_aan"}}
        self.assertTrue(in_pool(row, None, set()))
        self.assertTrue(in_pool(row, geen_stap, set()), "zonder concrete stap telt mee")
        self.assertFalse(in_pool(row, {"status": "niet_relevant"}, set()))
        self.assertFalse(in_pool(row, {"status": "akkoord", "baseline_id": "b1"}, {"b1"}))
        self.assertTrue(in_pool(row, {"status": "akkoord", "baseline_id": "b1"}, set()), "onder een ontwikkeling die we niet meer volgen")


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class VenstersPostgreSQLTest(unittest.TestCase):
    TEXTS = placement_tests.PlacementPostgreSQLTest.TEXTS
    setUp = placement_tests.PlacementPostgreSQLTest.setUp
    new_store = placement_tests.PlacementPostgreSQLTest.new_store
    drop = placement_tests.PlacementPostgreSQLTest.drop

    def test_vensters_en_oordeel_met_versies(self):
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE signal_card_versions SET payload = jsonb_set(payload, '{event_mentions,0,organizations}', %s::jsonb) WHERE signal_card_id = %s",
                           (json.dumps([{"name": "Gamma Insects"}]), "s3"))
        self.store.save_placements([{"signal_card_id": "s3", "status": "bak", "origin": "ai", "knelpuntsoort": "KS-FINANCIERING"}])
        service = OnderRadar(self.store, SignalPlacementService(self.store, fake_baseline_model))
        uit = service.vensters()
        self.assertEqual(uit["status"], "ready")
        self.assertEqual([v["id"] for v in uit["kaart"]["vensters"]], ["stokt", "beleid", "innovatie"])
        self.assertEqual([k["signal_card_id"] for k in uit["vensters"]["stokt"]], ["s3"])
        sleutel = uit["vensters"]["stokt"][0]["sleutel"]
        self.assertEqual(service.oordeel({"sleutel": sleutel, "oordeel": "nieuw"})["oordeel"]["version_number"], 1)
        self.assertEqual(service.vensters()["vensters"]["stokt"][0]["oordeel"]["oordeel"], "nieuw")
        self.assertEqual(service.vensters()["counts"]["stokt"], {"aantal": 1, "open": 0})
        # Intrekken is een nieuwe versie; het kaartje staat weer open.
        self.assertEqual(service.oordeel({"sleutel": sleutel, "oordeel": None})["oordeel"]["version_number"], 2)
        self.assertIsNone(service.vensters()["vensters"]["stokt"][0]["oordeel"])
        for fout in ({"sleutel": sleutel, "oordeel": "misschien"}, {"sleutel": "iets", "oordeel": "nieuw"}, {"sleutel": sleutel, "oordeel": "nieuw", "x": 1}):
            with self.assertRaises(ValueError):
                service.oordeel(fout)
