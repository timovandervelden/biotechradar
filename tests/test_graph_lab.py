"""Graph-lab: graaf uit het bedrijfsmodel en de kaarten, alleen lezen en zonder modelaanroep."""

from __future__ import annotations

import json
import re
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest import mock

from src.radar_app import graph_lab
from src.radar_app.configuration import RadarConfig
from src.radar_app.graph_lab import bereik, bouw_graaf, controleer, deelopgaven_uit, opdracht
from src.radar_app.kaartenset import KaartensetError
from src.radar_app.pages import SCRIPTS
from src.radar_app.public_gateway import GET_ROUTES, UI_PAGES
from src.radar_app.server import RadarApplication

from test_companies import FakeStore


def link(own, other, event="financing", signal="s1"):
    return {"own_role": own, "other_role": other, "event_type": event, "date": "2026-09-01", "signal_card_id": signal, "title": f"Titel {signal}"}


def company(key, name, technologies=(), developments=(), connections=(), role="investeerder", events=()):
    return {"key": key, "name": name, "aliases": [], "signal_count": 1, "last_date": "2026-09-01",
            "roles": [{"value": "x", "label": role, "count": 1}], "event_types": [{"value": e, "label": e, "count": 1} for e in events],
            "technologies": list(technologies), "developments": list(developments), "connections": list(connections),
            "timeline": [{"signal_card_id": "s1", "title": "Titel s1", "date": "2026-09-01", "url": "https://x.nl/s1"}]}


def partner(key, name, *links, dutch=True):
    return {"key": key, "name": name, "dutch": dutch, "count": len(links), "links": list(links)}


B1 = {"baseline_id": "baseline:b1", "status": "accepted", "title": "Fermentatie schaalt op", "placement": "akkoord", "role": "supporting", "signals": 2}
B9 = {"baseline_id": "baseline:b9", "status": "rejected", "title": "Afgewezen", "placement": "voorstel", "role": None, "signals": 1}

MODEL = {
    "companies": {
        "alpha": company("alpha", "Alpha", [{"key": "precisiefermentatie", "term": "precisiefermentatie", "count": 2, "trl": ""}], [B1, B9],
                         [partner("beta", "Beta", link("investor", "recipient")), partner("gamma", "Gamma", link("investor", "investor")),
                          partner("buitenland", "Buitenland", link("investor", "recipient"), dutch=False)], events=("financing", "other")),
        "beta": company("beta", "Beta", developments=[B1], role="ontvanger",
                        connections=[partner("alpha", "Alpha", link("recipient", "investor")), partner("gamma", "Gamma", link("recipient", "investor"))]),
        "gamma": company("gamma", "Gamma", connections=[partner("alpha", "Alpha", link("investor", "investor")),
                                                        partner("beta", "Beta", link("investor", "recipient"))]),
    },
    "technologies": {
        "precisiefermentatie": {"key": "precisiefermentatie", "term": "precisiefermentatie", "aliases": [], "company_count": 1, "signal_count": 1,
                                "developments": [B1, B9], "timeline": [{"signal_card_id": "s1", "title": "Titel s1", "date": "2026-09-01",
                                                                        "url": "https://x.nl/s1", "companies": ["Alpha"]}]},
        "fermentatie": {"key": "fermentatie", "term": "fermentatie", "aliases": [], "company_count": 0, "signal_count": 0, "developments": [], "timeline": []},
    },
}
LENS = [{"id": "TF-07", "naam": "Fermentatie-eiwit", "opgaven": ["LV-01", "XX-99"], "trefwoorden": ["Precisiefermentatie"]}]
OPGAVEN = {"LV-01": {"id": "LV-01", "naam": "Duurzame landbouw", "eigenaar": "opgavemanager"}, "LV-06": {"id": "LV-06", "naam": "Landgebruik"}}
DEELOPGAVEN = {"VT-EIWIT": {"naam": "Eiwittransitie", "opgaven": ["LV-01"]}, "VT-BODEM": {"naam": "Gezonde bodems", "opgaven": ["LV-06"]}}
KNELPUNTEN = {
    "KO3": {"id": "KO3", "naam": "Financiering scale-up", "mechanisme": ["money"], "niveau": ["NL"], "mogelijke_rvo_rol": "RVO kan regelingen bundelen.",
            "instrumenten": [{"naam": "Innovatiekrediet", "relatie": "adresseert"}]},
    "KG4": {"id": "KG4", "naam": "Hoge aanvangsinvesteringen", "mechanisme": ["money"], "mogelijke_rvo_rol": {"value_state": "NOT_SPECIFIED"}, "instrumenten": []},
    "KO1": {"id": "KO1", "naam": "Trage regelgeving", "mechanisme": ["regulatory"], "instrumenten": []},
    "KG6": {"id": "KG6", "naam": "Ketenaansluiting", "mechanisme": ["market"], "instrumenten": []},
}
BASELINES = [
    {"baseline_id": "baseline:b1", "status": "accepted", "content": {"title": "Fermentatie schaalt op", "opgaven": [
        {"deelopgave": "VT-EIWIT", "naam": "Eiwittransitie", "kans": 0.85, "richting": "versterkt", "herkomst": "mens"}]}},
    {"baseline_id": "baseline:b2", "status": "proposed", "content": {"title": "Nog zonder bedrijf", "opgaven": []}},
    {"baseline_id": "baseline:b9", "status": "rejected", "content": {"title": "Afgewezen", "opgaven": []}},
]


def graaf_van(model, kaart):
    return bouw_graaf(model, BASELINES, kaart, LENS, OPGAVEN, DEELOPGAVEN, KNELPUNTEN)


def per_relatie(graaf, relatie):
    return sorted((lijn["van"], lijn["naar"]) for lijn in graaf["lijnen"] if lijn["relatie"] == relatie)


class GraafTest(unittest.TestCase):
    def setUp(self):
        self.kaart = opdracht()
        self.graaf = graaf_van(MODEL, self.kaart)

    def test_lijnen_per_relatie_volgen_de_bron_en_de_kaart(self):
        self.assertEqual(per_relatie(self.graaf, "bedrijf_technologie"), [("bedrijf:alpha", "technologie:precisiefermentatie")])
        self.assertEqual(per_relatie(self.graaf, "bedrijf_ontwikkeling"), [("bedrijf:alpha", "ontwikkeling:baseline:b1"), ("bedrijf:beta", "ontwikkeling:baseline:b1")])
        self.assertEqual(per_relatie(self.graaf, "technologie_ontwikkeling"), [("technologie:precisiefermentatie", "ontwikkeling:baseline:b1")])
        self.assertEqual(per_relatie(self.graaf, "technologie_soort"), [("technologie:precisiefermentatie", "soort_technologie:TF-07")])
        self.assertEqual(per_relatie(self.graaf, "soort_opgave"), [("soort_technologie:TF-07", "opgave:LV-01")])
        self.assertNotIn("ontwikkeling:baseline:b9", {k["id"] for k in self.graaf["knopen"]})
        lijn = next(lijn for lijn in self.graaf["lijnen"] if lijn["relatie"] == "bedrijf_technologie")
        self.assertEqual((lijn["herkomst"], lijn["signalen"]), ("bron", [{"signal_card_id": "s1", "title": "Titel s1", "date": "2026-09-01", "url": "https://x.nl/s1"}]))
        self.assertEqual({r["id"]: r["aantal"] for r in self.graaf["relaties"]}["samen_in_gebeurtenis"], 3)
        self.assertEqual(self.graaf["model_calls"], 0)

    def test_een_paar_bedrijven_krijgt_een_lijn_en_alleen_nederlandse_partners_tellen(self):
        self.assertEqual(per_relatie(self.graaf, "samen_in_gebeurtenis"),
                         [("bedrijf:alpha", "bedrijf:beta"), ("bedrijf:alpha", "bedrijf:gamma"), ("bedrijf:beta", "bedrijf:gamma")])

    def test_financiert_wijst_van_investeerder_naar_ontvanger_en_mede_investeerders_investeren_samen(self):
        self.assertEqual(per_relatie(self.graaf, "financiert"), [("bedrijf:alpha", "bedrijf:beta"), ("bedrijf:gamma", "bedrijf:beta")])
        self.assertEqual(per_relatie(self.graaf, "investeert_samen"), [("bedrijf:alpha", "bedrijf:gamma")])

    def test_afgeleid_alleen_voor_een_bedrijf_zonder_directe_technologie(self):
        self.assertEqual(per_relatie(self.graaf, "bedrijf_technologie_via_ontwikkeling"), [("bedrijf:beta", "technologie:precisiefermentatie")])
        lijn = next(lijn for lijn in self.graaf["lijnen"] if lijn["relatie"] == "bedrijf_technologie_via_ontwikkeling")
        self.assertEqual((lijn["herkomst"], lijn["info"]), ("afgeleid", {"via": ["Fermentatie schaalt op"]}))

    def test_gaten_tellen_wat_ontbreekt(self):
        gaten = {g["id"]: (g["aantal"], g["totaal"], g["voorbeelden"]) for g in self.graaf["gaten"]}
        self.assertEqual(gaten["bedrijf_zonder_technologie"], (2, 3, ["Beta", "Gamma"]))
        self.assertEqual(gaten["technologie_zonder_soort"], (1, 2, ["fermentatie"]))
        self.assertEqual(gaten["bedrijf_zonder_ontwikkeling"], (1, 3, ["Gamma"]))
        self.assertEqual(gaten["trl_ontbreekt"], (1, 1, ["Alpha en precisiefermentatie"]))
        self.assertEqual(gaten["organisatiesoort_onbekend"][:2], (3, 3))
        self.assertEqual(gaten["organisatiesoort_onbekend"][2][1], "Beta (rol: ontvanger)")
        self.assertEqual(gaten["mogelijk_zelfde_organisatie"], (0, 3, []))

    def test_mogelijk_dezelfde_organisatie_is_een_voorstel_zonder_samenvoegen(self):
        model = {"companies": {k: company(k, n) for k, n in [("nizo", "NIZO"), ("nizo-food-research", "NIZO Food Research"), ("bom", "BOM"),
                                                             ("brabant-development-agency-bom", "Brabant Development Agency (BOM)"),
                                                             ("amsterdam", "Amsterdam"), ("ggd-amsterdam", "GGD Amsterdam")]},
                 "technologies": {}}
        graaf = graaf_van(model, self.kaart)
        gat = next(g for g in graaf["gaten"] if g["id"] == "mogelijk_zelfde_organisatie")
        self.assertEqual(sorted(gat["voorbeelden"]), ["BOM / Brabant Development Agency (BOM)", "NIZO / NIZO Food Research"])
        self.assertEqual((gat["label"], len(graaf["knopen"])), ("voorstel", 6 + 1 + 2 + 2 + 2 + 4 + 1))

    def test_voorbeeld_met_ontbrekende_focus_is_niet_beschikbaar(self):
        self.assertTrue(all(v["beschikbaar"] for v in self.graaf["voorbeelden"]))
        kaart = {**self.kaart, "voorbeelden": [{"titel": "Alpha", "vraag": "?", "focus": "bedrijf:alpha", "relaties": ["financiert"], "diepte": 1},
                                               {"titel": "Weg", "vraag": "?", "focus": "bedrijf:weg", "relaties": ["financiert"], "diepte": 1}]}
        self.assertEqual([v["beschikbaar"] for v in graaf_van(MODEL, kaart)["voorbeelden"]], [True, False])

    def test_ontwikkeling_naar_deelopgave_naar_opgave_met_kans_als_gewicht(self):
        self.assertEqual(per_relatie(self.graaf, "ontwikkeling_deelopgave"), [("ontwikkeling:baseline:b1", "deelopgave:VT-EIWIT")])
        lijn = next(lijn for lijn in self.graaf["lijnen"] if lijn["relatie"] == "ontwikkeling_deelopgave")
        self.assertEqual((lijn["gewicht"], lijn["herkomst"], lijn["info"]), (8, "bron", {"kans": 0.85, "richting": "versterkt", "herkomst": "mens"}))
        self.assertEqual(per_relatie(self.graaf, "deelopgave_opgave"), [("deelopgave:VT-BODEM", "opgave:LV-06"), ("deelopgave:VT-EIWIT", "opgave:LV-01")])
        knopen = {k["id"]: k for k in self.graaf["knopen"]}
        self.assertEqual(knopen["ontwikkeling:baseline:b2"]["info"], {"status": "proposed", "beoordeeld": False, "plaatsing": None})
        self.assertEqual(knopen["ontwikkeling:baseline:b1"]["info"]["plaatsing"], "akkoord")
        self.assertEqual((knopen["opgave:LV-01"]["label"], knopen["deelopgave:VT-EIWIT"]["info"]), ("LV-01 Duurzame landbouw", {"opgave": ["LV-01"]}))

    def test_knelpunt_via_gebeurtenis_is_afgeleid_en_brengt_instrument_mee(self):
        self.assertEqual(per_relatie(self.graaf, "bedrijf_knelpunt"), [("bedrijf:alpha", "knelpunt:KO3")])
        lijn = next(lijn for lijn in self.graaf["lijnen"] if lijn["relatie"] == "bedrijf_knelpunt")
        self.assertEqual((lijn["herkomst"], lijn["info"]), ("afgeleid", {"via_gebeurtenis": ["financing"]}))
        self.assertEqual(per_relatie(self.graaf, "knelpunt_instrument"), [("knelpunt:KO3", "instrument:Innovatiekrediet")])
        knopen = {k["id"]: k for k in self.graaf["knopen"]}
        self.assertEqual(knopen["knelpunt:KO3"]["info"]["mogelijke_rvo_rol"], "RVO kan regelingen bundelen.")
        self.assertIsNone(knopen["knelpunt:KG4"]["info"]["mogelijke_rvo_rol"])
        self.assertEqual(sorted(k for k in knopen if k.startswith("knelpunt:")), ["knelpunt:KG4", "knelpunt:KG6", "knelpunt:KO1", "knelpunt:KO3"])

    def test_keuzelijst_telt_bedrijven_per_opgave_via_de_keten(self):
        keuze = self.graaf["keuze"]
        self.assertEqual((keuze["label"], keuze["soort"], keuze["standaard"]), ("Opgave", "opgave", "opgave:LV-01"))
        self.assertEqual([(o["id"], o["aantal"]) for o in keuze["opties"]], [("opgave:LV-01", 2), ("opgave:LV-06", 0)])
        self.assertEqual(bereik("opgave:LV-01", ["deelopgave_opgave", "ontwikkeling_deelopgave", "bedrijf_ontwikkeling"], self.graaf["lijnen"]),
                         {"opgave:LV-01", "deelopgave:VT-EIWIT", "ontwikkeling:baseline:b1", "bedrijf:alpha", "bedrijf:beta"})
        self.assertEqual(bereik("opgave:LV-01", ["deelopgave_opgave", "bedrijf_ontwikkeling"], self.graaf["lijnen"]), {"opgave:LV-01", "deelopgave:VT-EIWIT"})

    def test_nieuwe_gaten_opgave_deelopgave_en_ontwikkeling(self):
        gaten = {g["id"]: (g["aantal"], g["totaal"], g["voorbeelden"]) for g in self.graaf["gaten"]}
        self.assertEqual(gaten["ontwikkeling_zonder_deelopgave"], (1, 2, ["Nog zonder bedrijf"]))
        self.assertEqual(gaten["deelopgave_zonder_ontwikkeling"], (1, 2, ["VT-BODEM Gezonde bodems"]))
        self.assertEqual(gaten["opgave_zonder_bewijs"], (1, 2, ["LV-06 Landgebruik"]))

    def test_deelopgaven_uit_de_transitiekaart_met_verwijzing_naar_een_tweede_opgave(self):
        kaart = {"transities": [{"opgaven": [{"id": "LV-01", "deelopgaven": [{"id": "VT-KLIMAAT", "naam": "Klimaat"}]},
                                            {"id": "KE-01", "deelopgaven": ["VT-KLIMAAT", "VT-ONBEKEND"]}]}]}
        self.assertEqual(deelopgaven_uit(kaart), {"VT-KLIMAAT": {"naam": "Klimaat", "opgaven": ["LV-01", "KE-01"]}})


class KaartTest(unittest.TestCase):
    def test_register_in_de_kaart_en_bouwers_in_de_code_zijn_gelijk(self):
        kaart = opdracht()
        self.assertEqual(controleer(kaart), [])
        self.assertEqual({r["id"] for r in kaart["relaties"]}, set(graph_lab.RELATIES))
        self.assertEqual({g["id"] for g in kaart["gaten"]}, set(graph_lab.GATEN))
        self.assertEqual((kaart["review_status"], kaart["herkomst"]), ("concept", "voorstel"))

    def test_een_relatie_of_gat_zonder_bouwer_of_zonder_kaart_is_een_fout(self):
        kaart = opdracht()
        extra = {"id": "verzonnen", "label": "x", "uitleg": "x", "van": "bedrijf", "naar": "bedrijf", "herkomst": "bron", "standaard_aan": False}
        self.assertIn("relaties zonder bouwer in de code: ['verzonnen']", controleer({**kaart, "relaties": [*kaart["relaties"], extra]}))
        self.assertIn("relaties zonder kaart: ['financiert']", controleer({**kaart, "relaties": [r for r in kaart["relaties"] if r["id"] != "financiert"]}))
        self.assertIn("gaten zonder kaart: ['trl_ontbreekt']", controleer({**kaart, "gaten": [g for g in kaart["gaten"] if g["id"] != "trl_ontbreekt"]}))
        with mock.patch.dict(graph_lab.RELATIES, {"verzonnen": lambda b: iter(())}), self.assertRaises(KaartensetError):
            opdracht()

    def test_iedere_relatie_heeft_een_lijntekst_en_een_kleur_voor_het_beeld(self):
        kaart = opdracht()
        zonder = [{**r, "kleur": "blauw"} if r["id"] == "financiert" else r for r in kaart["relaties"]]
        self.assertIn("relatie financiert: lijntekst of kleur (#rrggbb) ontbreekt", controleer({**kaart, "relaties": zonder}))

    def test_iedere_vraag_heeft_een_uitleg_en_bekende_gaten_en_de_hoofdsoort_is_een_soort(self):
        kaart = opdracht()
        self.assertTrue(all(v["uitleg"] for v in kaart["voorbeelden"]))
        eerste = kaart["voorbeelden"][0]
        self.assertIn(f"voorbeeld {eerste['titel']!r}: uitleg ontbreekt of onbekend gat",
                      controleer({**kaart, "voorbeelden": [{**eerste, "gaten": ["verzonnen"]}, *kaart["voorbeelden"][1:]]}))
        self.assertIn(f"voorbeeld {eerste['titel']!r}: uitleg ontbreekt of onbekend gat",
                      controleer({**kaart, "voorbeelden": [{**eerste, "uitleg": ""}, *kaart["voorbeelden"][1:]]}))
        self.assertIn("hoofdsoort moet een van de soorten zijn", controleer({**kaart, "hoofdsoort": "nieuwkomer"})[0])
        self.assertIn("keuze: soort, telling (bekende relaties) en label zijn verplicht", controleer({**kaart, "keuze": {**kaart["keuze"], "telling": ["x"]}}))
        self.assertIn(f"voorbeeld {eerste['titel']!r}: focus {{keuze}} zonder keuze in de kaart", controleer({**kaart, "keuze": None}))
        self.assertIn(f"voorbeeld {eerste['titel']!r}: onbekende relatie of diepte (1 tot 6)",
                      controleer({**kaart, "voorbeelden": [{**eerste, "diepte": 7}, *kaart["voorbeelden"][1:]]}))


class RouteTest(unittest.TestCase):
    class Store(FakeStore):
        def initialize(self):
            return None

        def list_baselines(self):
            return BASELINES

    @staticmethod
    def request(server, path):
        connection = HTTPConnection(*server.server_address, timeout=5)
        try:
            connection.request("GET", path)
            response = connection.getresponse()
            return response.status, response.getheader("Content-Type", ""), response.read()
        finally:
            connection.close()

    def test_pagina_script_en_api_zonder_modelaanroep(self):
        config = RadarConfig("postgresql://app@localhost/radar", None, "127.0.0.1", 0, Path("schema.sql"), Path(".tmp"))
        app = RadarApplication(config, store=self.Store(), model_transport=lambda _payload: (_ for _ in ()).throw(AssertionError("Geen modelaanroep")))
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, soort, html = self.request(server, "/graph-lab")
            script = self.request(server, "/graph-lab.js")
            api = self.request(server, "/api/research/graph-lab")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual((status, soort.split(";")[0]), (200, "text/html"))
        self.assertIn(b'<script src="/graph-lab.js"></script>', html)
        self.assertEqual(script[0], 200)
        self.assertEqual(api[0], 200)
        data = json.loads(api[2])
        self.assertEqual((data["status"], data["model_calls"], data["kaart"]["titel"]), ("ready", 0, "Bedrijven en innovaties"))
        self.assertEqual(data["tellingen"]["knopen"]["bedrijf"], 2)
        self.assertIn(("bedrijf:bom", "bedrijf:meatable"), {(lijn["van"], lijn["naar"]) for lijn in data["lijnen"] if lijn["relatie"] == "financiert"})

    def test_de_openbare_gateway_laat_het_graph_lab_door(self):
        self.assertTrue(any(re.fullmatch(route, "/api/research/graph-lab") for route in GET_ROUTES))
        self.assertEqual((UI_PAGES["/graph-lab"], SCRIPTS["/graph-lab.js"]), ("graph_lab.html", "graph_lab.js"))


if __name__ == "__main__":
    unittest.main()
