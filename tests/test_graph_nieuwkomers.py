"""Graph-lab, tweede graaf: nieuwkomers en hun koppelpunten, alleen lezen en zonder modelaanroep."""

from __future__ import annotations

import json
import re
import unittest
from datetime import date
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest import mock

from src.radar_app import graph_nieuwkomers as g
from src.radar_app.configuration import RadarConfig
from src.radar_app.kaartenset import KaartensetError
from src.radar_app.public_gateway import GET_ROUTES
from src.radar_app.server import RadarApplication

from test_companies import FakeStore

VANDAAG = date(2026, 11, 2)
KNELPUNTEN = {
    "KO1": {"id": "KO1", "naam": "Trage regelgeving", "mechanisme": ["regulatory"], "niveau": ["EU", "NL"], "mogelijke_rvo_rol": "RVO helpt met sandboxen.",
            "instrumenten": [{"naam": "Regulatory sandbox biotech", "relatie": "adresseert"}]},
    "KO3": {"id": "KO3", "naam": "Financiering scale-up", "mechanisme": ["money"], "instrumenten": [{"id": "RVO-INNOVATIEKREDIET"}]},
    "KG4": {"id": "KG4", "naam": "Hoge aanvangsinvesteringen", "mechanisme": ["money"], "mogelijke_rvo_rol": {"value_state": "NOT_SPECIFIED"}, "instrumenten": []},
    "KG6": {"id": "KG6", "naam": "Ketenaansluiting", "mechanisme": ["market"], "instrumenten": []},
}


def signaal(nr, datum, publisher="bron.nl"):
    return {"signal_card_id": f"s{nr}", "title": f"Titel s{nr}", "date": datum, "url": f"https://x.nl/s{nr}", "publisher": publisher}


def link(own, other, event, signal):
    return {"own_role": own, "other_role": other, "event_type": event, "date": "2026-10-10", "signal_card_id": signal, "title": f"Titel {signal}"}


def company(key, name, timeline, *, roles=(), events=(), technologies=(), developments=(), connections=()):
    return {"key": key, "name": name, "aliases": [], "signal_count": len(timeline), "last_date": max(s["date"] for s in timeline),
            "roles": [{"value": r, "label": r, "count": 1} for r in roles], "event_types": [{"value": e, "label": e, "count": 1} for e in events],
            "technologies": list(technologies), "developments": list(developments), "connections": list(connections), "timeline": list(timeline)}


def partner(key, name, *links):
    return {"key": key, "name": name, "dutch": True, "count": len(links), "links": list(links)}


DEV = {"baseline_id": "baseline:b1", "status": "accepted", "title": "Opschaling", "placement": "akkoord", "role": "supporting", "signals": 1}
DEV_VOORSTEL = {"baseline_id": "baseline:b2", "status": "proposed", "title": "Celmelk", "placement": "voorstel", "role": None, "signals": 1}
DEV_AFGEWEZEN = {"baseline_id": "baseline:b9", "status": "rejected", "title": "Weg", "placement": "voorstel", "role": None, "signals": 1}
BASELINES = [
    {"baseline_id": "baseline:b1", "status": "accepted", "content": {"title": "Opschaling precisiefermentatie",
                                                                     "opgaven": [{"deelopgave": "VT-EIWIT", "naam": "Eiwittransitie", "kans": 0.85, "richting": "versterkt", "herkomst": "mens"}]}},
    {"baseline_id": "baseline:b2", "status": "proposed", "content": {"title": "Opschaling van celgebaseerde melk", "opgaven": []}},
    {"baseline_id": "baseline:b9", "status": "rejected", "content": {"title": "Weg", "opgaven": [{"deelopgave": "VT-EIWIT", "naam": "x", "kans": 0.9}]}},
]
TECH = {"key": "precisiefermentatie", "term": "precisiefermentatie", "count": 1, "trl": ""}
BERICHT = signaal(7, "2026-10-16")  # één bericht met vijf nieuwkomers
MODEL = {
    "companies": {
        "foodvalley": company("foodvalley", "Foodvalley", [signaal(1, "2026-06-01"), BERICHT], roles=["other"], events=["facility_announcement"]),
        "vivici": company("vivici", "Vivici", [signaal(2, "2026-07-01"), signaal(3, "2026-10-07")], roles=["producer"], events=["research"]),
        "ecoferm": company("ecoferm", "EcoFerm", [signaal(3, "2026-10-07")], roles=["partner"], events=["research"], technologies=[TECH],
                           developments=[DEV, DEV_AFGEWEZEN], connections=[partner("vivici", "Vivici", link("partner", "producer", "research", "s3"))]),
        "senara": company("senara", "Senara", [signaal(4, "2026-10-30"), signaal(5, "2026-10-30")], roles=["recipient", "producer"],
                          events=["financing", "facility_announcement", "launch"], developments=[DEV_VOORSTEL]),
        "nvwa": company("nvwa", "NVWA", [signaal(6, "2026-10-14")], roles=["regulator"], events=["regulatory"]),
        "minister": company("minister", "Minister", [signaal(8, "2026-10-26")], roles=["other"], events=["other"],
                            connections=[partner("tweede-kamer-der-staten-generaal", "Tweede Kamer", link("other", "other", "other", "s8"))]),
        "tweede-kamer-der-staten-generaal": company("tweede-kamer-der-staten-generaal", "Tweede Kamer", [signaal(0, "2026-05-01"), signaal(8, "2026-10-26")]),
        "wakker-dier": company("wakker-dier", "Wakker Dier", [signaal(9, "2026-10-15")], roles=["other"], events=["other"]),
        **{f"merk{i}": company(f"merk{i}", f"Merk {i}", [BERICHT], roles=["producer"], events=["facility_announcement"],
                               connections=[partner("foodvalley", "Foodvalley", link("producer", "other", "facility_announcement", "s7"))]) for i in range(1, 6)},
    },
    "technologies": {"precisiefermentatie": {"key": "precisiefermentatie", "term": "precisiefermentatie", "aliases": [], "company_count": 1, "signal_count": 1,
                                             "developments": [DEV], "timeline": [{**signaal(3, "2026-10-07"), "companies": ["EcoFerm"]}]}},
}


def lijnen(graaf, relatie):
    return sorted((lijn["van"], lijn["naar"]) for lijn in graaf["lijnen"] if lijn["relatie"] == relatie)


def knoop(graaf, knoop_id):
    return next(k for k in graaf["knopen"] if k["id"] == knoop_id)


class GraafTest(unittest.TestCase):
    def setUp(self):
        self.sectie = g.opdracht(set(KNELPUNTEN))
        self.graaf = g.bouw_graaf(MODEL, BASELINES, self.sectie, KNELPUNTEN, VANDAAG, 30)

    def nieuwkomers(self):
        return sorted(k["label"] for k in self.graaf["knopen"] if k["soort"] == "nieuwkomer")

    def test_nieuw_is_eerste_signaal_in_de_periode_en_de_rest_is_bekende_speler(self):
        self.assertEqual(self.nieuwkomers(), ["EcoFerm", "Merk 1", "Merk 2", "Merk 3", "Merk 4", "Merk 5", "Minister", "NVWA", "Senara", "Wakker Dier"])
        self.assertEqual(self.graaf["periode"], {"dagen": 30, "vanaf": "2026-10-03", "tot": "2026-11-02", "keuzes": [30, 60, 90]})
        self.assertEqual(lijnen(self.graaf, "nieuwkomer_bekende_speler")[:2], [("nieuwkomer:ecoferm", "bekende_speler:vivici"), ("nieuwkomer:merk1", "bekende_speler:foodvalley")])
        self.assertEqual(sorted(k["label"] for k in self.graaf["knopen"] if k["soort"] == "bekende_speler"), ["Foodvalley", "Tweede Kamer", "Vivici"])
        langer = g.bouw_graaf(MODEL, BASELINES, self.sectie, KNELPUNTEN, VANDAAG, 180)
        self.assertIn("nieuwkomer:vivici", {k["id"] for k in langer["knopen"]})

    def test_van_nieuwkomer_via_ontwikkeling_naar_deelopgave_met_de_kans_als_gewicht(self):
        self.assertEqual(lijnen(self.graaf, "nieuwkomer_ontwikkeling"), [("nieuwkomer:ecoferm", "ontwikkeling:baseline:b1"), ("nieuwkomer:senara", "ontwikkeling:baseline:b2")])
        self.assertEqual(lijnen(self.graaf, "ontwikkeling_deelopgave"), [("ontwikkeling:baseline:b1", "deelopgave:VT-EIWIT")])
        deel = next(lijn for lijn in self.graaf["lijnen"] if lijn["relatie"] == "ontwikkeling_deelopgave")
        self.assertEqual((deel["gewicht"], deel["info"]["kans"], deel["herkomst"]), (8, 0.85, "bron"))
        self.assertEqual(knoop(self.graaf, "deelopgave:VT-EIWIT")["label"], "VT-EIWIT Eiwittransitie")
        self.assertEqual(knoop(self.graaf, "ontwikkeling:baseline:b2")["info"], {"status": "proposed", "beoordeeld": False})
        self.assertNotIn("ontwikkeling:baseline:b9", {k["id"] for k in self.graaf["knopen"]})
        ont = next(lijn for lijn in self.graaf["lijnen"] if lijn["relatie"] == "nieuwkomer_ontwikkeling")
        self.assertEqual([s["signal_card_id"] for s in ont["signalen"]], ["s3"])

    def test_groepen_volgen_de_regels_uit_de_kaart_in_volgorde(self):
        groep = {k["label"]: k["info"]["groep"] for k in self.graaf["knopen"] if k["soort"] == "nieuwkomer"}
        self.assertEqual(groep["EcoFerm"], "Draagt een ontwikkeling")
        self.assertEqual(groep["Senara"], "Draagt een ontwikkeling")
        self.assertEqual(groep["NVWA"], "Toezichthouder")
        self.assertEqual(groep["Minister"], "Politiek")
        self.assertEqual(groep["Merk 1"], "Vestiging, geld of overname")
        self.assertEqual(groep["Wakker Dier"], "Nog los")
        self.assertEqual(lijnen(self.graaf, "nieuwkomer_groep")[0], ("nieuwkomer:ecoferm", "groep:ontwikkeling"))
        self.assertEqual(g.groep_van([{"id": "a", "rollen": ["x"], "gebeurtenissen": ["y"]}, {"id": "rest"}], {"x"}, set(), set(), False), "rest")

    def test_ruis_is_een_signaal_uit_een_groot_bericht_of_zonder_koppelpunt(self):
        ruis = {k["label"]: k["info"]["ruis"] for k in self.graaf["knopen"] if k["soort"] == "nieuwkomer"}
        self.assertEqual(ruis["Merk 1"], "één signaal, uit een bericht met veel nieuwkomers")
        self.assertEqual(ruis["Wakker Dier"], "één signaal, geen enkel koppelpunt")
        self.assertEqual(ruis["NVWA"], "één signaal, geen enkel koppelpunt")
        self.assertIsNone(ruis["EcoFerm"])
        self.assertIsNone(ruis["Senara"])
        self.assertEqual(self.graaf["tellingen"]["ruis"], 7)
        self.assertEqual(lijnen(self.graaf, "nieuwkomer_bericht"), [(f"nieuwkomer:merk{i}", "bericht:s7") for i in range(1, 6)])
        self.assertEqual(knoop(self.graaf, "bericht:s7")["info"], {"datum": "2026-10-16", "url": "https://x.nl/s7", "nieuwkomers": 5})

    def test_knelpunt_via_gebeurtenis_is_afgeleid_en_brengt_instrument_en_rvo_rol_mee(self):
        self.assertEqual(lijnen(self.graaf, "nieuwkomer_knelpunt"), [("nieuwkomer:merk1", "knelpunt:KG4"), ("nieuwkomer:merk2", "knelpunt:KG4"), ("nieuwkomer:merk3", "knelpunt:KG4"),
                                                                     ("nieuwkomer:merk4", "knelpunt:KG4"), ("nieuwkomer:merk5", "knelpunt:KG4"), ("nieuwkomer:nvwa", "knelpunt:KO1"),
                                                                     ("nieuwkomer:senara", "knelpunt:KG4"), ("nieuwkomer:senara", "knelpunt:KG6"), ("nieuwkomer:senara", "knelpunt:KO3")])
        nvwa = next(lijn for lijn in self.graaf["lijnen"] if lijn["van"] == "nieuwkomer:nvwa" and lijn["relatie"] == "nieuwkomer_knelpunt")
        self.assertEqual((nvwa["herkomst"], nvwa["info"]), ("afgeleid", {"via_gebeurtenis": ["regulatory"]}))
        self.assertEqual(lijnen(self.graaf, "knelpunt_instrument"), [("knelpunt:KO1", "instrument:Regulatory sandbox biotech"), ("knelpunt:KO3", "instrument:RVO-INNOVATIEKREDIET")])
        self.assertEqual(knoop(self.graaf, "knelpunt:KO1")["info"], {"mechanisme": ["regulatory"], "niveau": ["EU", "NL"], "mogelijke_rvo_rol": "RVO helpt met sandboxen.",
                                                                     "instrumenten": ["Regulatory sandbox biotech"]})
        self.assertIsNone(knoop(self.graaf, "knelpunt:KG4")["info"]["mogelijke_rvo_rol"])
        self.assertEqual(knoop(self.graaf, "instrument:RVO-INNOVATIEKREDIET")["info"], {"gebruik_door_nieuwkomer": None})

    def test_gaten_tellen_wat_ontbreekt(self):
        gaten = {gat["id"]: (gat["aantal"], gat["totaal"], gat["voorbeelden"]) for gat in self.graaf["gaten"]}
        self.assertEqual(gaten["nieuwkomer_zonder_koppelpunt"], (2, 10, ["NVWA", "Wakker Dier"]))
        self.assertEqual(gaten["nieuwkomer_zonder_deelopgave"][:2], (9, 10))
        self.assertEqual(gaten["ontwikkeling_nog_voorstel"], (1, 2, ["Opschaling van celgebaseerde melk"]))
        self.assertEqual(gaten["nieuwkomer_ruis"][:2], (7, 10))
        self.assertEqual(gaten["knelpunt_zonder_instrument"], (2, 4, ["KG4 Hoge aanvangsinvesteringen", "KG6 Ketenaansluiting"]))
        self.assertEqual(self.graaf["model_calls"], 0)

    def test_technologie_alleen_uit_dezelfde_gebeurtenis(self):
        self.assertEqual(lijnen(self.graaf, "nieuwkomer_technologie"), [("nieuwkomer:ecoferm", "technologie:precisiefermentatie")])
        self.assertEqual(knoop(self.graaf, "nieuwkomer:ecoferm")["info"]["technologie"], ["precisiefermentatie"])
        self.assertEqual(knoop(self.graaf, "nieuwkomer:ecoferm")["info"]["bronnen"], ["bron.nl"])


class KaartTest(unittest.TestCase):
    def test_register_in_de_kaart_en_bouwers_in_de_code_zijn_gelijk(self):
        sectie = g.opdracht(set(KNELPUNTEN))
        self.assertEqual(g.controleer(sectie, set(KNELPUNTEN)), [])
        self.assertEqual({r["id"] for r in sectie["relaties"]}, set(g.RELATIES))
        self.assertEqual({gat["id"] for gat in sectie["gaten"]}, set(g.GATEN))
        self.assertEqual(len(sectie["voorbeelden"]), 5)
        self.assertEqual(sectie["herkomsten"].keys(), {"bron", "kaart", "afgeleid"})

    def test_fouten_in_de_sectie(self):
        sectie = g.opdracht(set(KNELPUNTEN))
        self.assertIn("gebeurtenis_knelpunt wijst naar onbekende knelpunten: ['KG4', 'KG6', 'KO3']", g.controleer(sectie, {"KO1"}))
        zonder_rest = {**sectie, "groepen": [{"id": "a", "rollen": ["x"]}]}
        self.assertIn("de laatste groepsregel moet zonder voorwaarden zijn", g.controleer(zonder_rest, set(KNELPUNTEN)))
        self.assertIn("relaties zonder kaart: ['nieuwkomer_groep']", g.controleer({**sectie, "relaties": [r for r in sectie["relaties"] if r["id"] != "nieuwkomer_groep"]}, set(KNELPUNTEN)))
        with mock.patch.dict(g.RELATIES, {"verzonnen": lambda b: iter(())}), self.assertRaises(KaartensetError):
            g.opdracht(set(KNELPUNTEN))

    def test_dagen_uit_de_url(self):
        self.assertEqual(g.dagen_uit(None, [30, 60]), 30)
        self.assertEqual(g.dagen_uit("90", [30, 60]), 90)
        for fout in ("0", "367", "x"):
            with self.assertRaises(ValueError):
                g.dagen_uit(fout, [30])


class RouteTest(unittest.TestCase):
    class Store(FakeStore):
        def initialize(self):
            return None

        def list_baselines(self):
            return [{"baseline_id": "b1", "status": "accepted", "content": {"title": "Kweekvlees schaalt op", "opgaven": []}},
                    {"baseline_id": "b2", "status": "proposed", "content": {"title": "Nieuwe financiering"}}]

    @staticmethod
    def request(server, path):
        connection = HTTPConnection(*server.server_address, timeout=5)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_api_zonder_modelaanroep_en_met_periode_uit_de_url(self):
        config = RadarConfig("postgresql://app@localhost/radar", None, "127.0.0.1", 0, Path("schema.sql"), Path(".tmp"))
        app = RadarApplication(config, store=self.Store(), model_transport=lambda _payload: (_ for _ in ()).throw(AssertionError("Geen modelaanroep")))
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with mock.patch.object(g, "date", mock.Mock(today=lambda: date(2026, 5, 20))):
                standaard = self.request(server, "/api/research/graph-lab/nieuwkomers")
                kort = self.request(server, "/api/research/graph-lab/nieuwkomers?dagen=7")
            fout = self.request(server, "/api/research/graph-lab/nieuwkomers?dagen=0")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual((standaard[0], standaard[1]["status"], standaard[1]["model_calls"], standaard[1]["kaart"]["titel"]), (200, "ready", 0, "Nieuwkomers"))
        self.assertEqual((standaard[1]["periode"]["dagen"], standaard[1]["periode"]["vanaf"]), (30, "2026-04-20"))
        self.assertEqual(standaard[1]["tellingen"]["knopen"]["nieuwkomer"], 2)
        self.assertEqual((kort[1]["periode"]["dagen"], kort[1]["tellingen"]["knopen"]["nieuwkomer"]), (7, 0))
        self.assertEqual(fout[0], 400)

    def test_de_openbare_gateway_laat_de_nieuwkomersgraaf_door(self):
        self.assertTrue(any(re.fullmatch(route, "/api/research/graph-lab/nieuwkomers") for route in GET_ROUTES))


if __name__ == "__main__":
    unittest.main()
