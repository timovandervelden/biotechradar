"""Briefing-lab: dossier uit de ontwikkeling en de kaarten (code), en één vastgelegde modelaanroep met verwijzingen."""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
import unittest
from datetime import date, datetime
from http.client import HTTPConnection
from threading import Thread
from pathlib import Path
from unittest import mock

import yaml

from src.radar_app import briefing_lab
from src.radar_app.briefing_keuze import Periode
from src.radar_app.briefing_lab import (BRIEFING, BriefingLab, bouw_briefing, bouw_dossier, knoppen, met_lengte, model_invoer, normaliseer,
                                        normaliseer_briefing, opdracht, per_ontwikkeling, standaard)
from src.radar_app.kaart_context import huidige_kaartenset
from src.radar_app.kaartenset import KaartensetError, pad
from src.radar_app.openrouter_transport import OpenRouterTransport
from src.radar_app.writing_rules import WRITING_RULES
from src.radar_app.ontwikkelingen.ontwikkeling import FollowedDevelopments
from src.radar_app.ontwikkelingen.plaatsing import SignalPlacementService
from src.radar_app.taalmodel import TaalmodelFout
from src.radar_app.server import RadarApplication

import test_plaatsing as placement_tests
from fakes import PROFILE, met_poort, poort
from test_ontwikkeling import fake_baseline_model


def beleid_jev():
    """Jev: het eerste kernpunt van ieder anker is in lijn, het tweede spanning boven de drempel voor spanning, het derde in lijn
    onder de drempel voor in lijn, de rest raakt niet."""
    oordelen = {}
    for anker in huidige_kaartenset().beleidsankers["ankers"]:
        for index, _punt in enumerate(anker["kernpunten"], start=1):
            oordeel, kans = {1: ("in_lijn", 0.8), 2: ("spanning", 0.6), 3: ("in_lijn", 0.6)}.get(index, ("raakt_niet", 0.9))
            oordelen[f"{anker['id']}-{index}"] = {"oordeel": oordeel, "kansen": {oordeel: kans}}
    return {"kernpunten": oordelen}


BRIEFING_JEV = {"bijdrage": {"VT-EIWIT": {"CON-02.B1": 0.9, "CON-02.B2": 0.2, "CON-02.B3": None}},
                "nodig": {"s-nieuw": {"soort": "niets_genoemd", "kans": 0.9}, "s-oud": {"soort": "KS-FINANCIERING", "kans": 0.8}},
                "regelingen": {"RVO-INNOVATIEKREDIET": 0.8, "RVO-WBSO": 0.1}, "nederlands": True, "gevraagd": 2}


def view(**extra):
    """Een gevolgde ontwikkeling zoals het overzicht haar geeft, met een kernvoorstel uit de triage."""
    signals = [
        {"signal_card_id": "s-nieuw", "placement_status": "akkoord", "title": "Vivici opent fabriek", "url": "https://x.org/2",
         "publisher": "x.org", "published_at": "2026-09-03", "passage": "Vivici opened its plant.", "statuses": ["realized"], "directions": ["growth"]},
        {"signal_card_id": "s-oud", "placement_status": "akkoord", "title": "Formo haalt geld op", "url": "https://y.org/1",
         "publisher": "y.org", "published_at": "2026-08-01", "passage": "Formo raised 35 million.", "statuses": ["announced"], "directions": ["growth"]},
        {"signal_card_id": "s-voorstel", "placement_status": "voorstel", "title": "Nog niet beoordeeld", "published_at": "2026-09-10"},
    ]
    base = {"baseline_id": "baseline:b1", "title": "Opschaling precisiefermentatie", "change_sentence": "Bedrijven schalen op.",
            "kern": None, "kern_voorstel": {"deelopgave": "VT-EIWIT", "pad": "PAD-03", "onderwerp": "precisiefermentatie", "herkomst": "voorstel"},
            "fase": {"fase": "versnellen", "kant": "opbouw", "herkomst": "mens", "toelichting": "Pilot naar demo."}, "fase_voorstel": None,
            "knelpunt": None, "richting": {"label": "versterkt", "versterkt": 3, "remt": 0, "onbekend": 1, "totaal": 4, "kant": "opbouw"},
            "signals": signals, "beleid_jev": beleid_jev(), "briefing_jev": BRIEFING_JEV}
    return {**base, **extra}


CARDS = {
    "s-nieuw": {"passages": [{"id": "p1", "text": "Vivici opened its first plant in the Netherlands. The plant makes whey protein."}],
                "event_mentions": [{"event_type": "production", "change": {"value": "fabriek open"}, "statement_status": {"value": "realized"},
                                    "direction": "growth", "organizations": [{"original_name": "Vivici", "dutch_involvement": {"value": "vestiging in Nederland", "availability": "present", "evidence_refs": ["p1"]}}],
                                    "technologies": []}]},
    "s-oud": {"event_mentions": [{"event_type": "financing", "change": {"value": "ronde van 35 miljoen"}, "statement_status": {"value": "announced"},
                                  "direction": "growth", "organizations": [{"original_name": "Vivici", "dutch_involvement": {"value": None}}],
                                  "technologies": [{"original_term": "precisiefermentatie", "term": {"value": "precisiefermentatie"}, "trl": {"value": "TRL 7"}}]}]},
}


def blok(dossier, blok_id):
    return next(b for b in dossier["blokken"] if b["id"] == blok_id)


class DossierTest(unittest.TestCase):
    def setUp(self):
        self.kaart = opdracht()
        self.dossier = bouw_dossier(view(), huidige_kaartenset(), self.kaart, CARDS)

    def test_blokken_volgen_de_kaart_en_dragen_hun_herkomst(self):
        self.assertEqual([b["id"] for b in self.dossier["blokken"]], [b["id"] for b in self.kaart["blokken"]])
        herkomst = {b["id"]: b.get("herkomst") for b in self.dossier["blokken"]}
        self.assertEqual(herkomst, {"definitie": None, "beschrijving": None, "uitgangspunten": "kaart", "technologie": "code", "opgave": "voorstel", "doelen": "kaart",
                                    "opgaven": None, "plek": "voorstel", "fase": "mens", "richting": "code",
                                    "gebeurtenissen": "code", "nieuw": "code", "niet_geplaatst": None, "partijen": "code", "nederland": "code", "bijdrage": "voorstel", "nodig": "voorstel",
                                    "knelpunt": None, "regeling": "voorstel", "wat_stopt": None, "beleid": "voorstel", "impact": "kaart", "overheidstaken": "kaart",
                                    "witte_vlekken": "code", "veranderingen_rvo": "kaart", "grenzen": "kaart"})
        self.assertEqual(blok(self.dossier, "knelpunt"), {"id": "knelpunt", "kop": "Knelpunt", "onbekend": True})
        self.assertEqual(blok(self.dossier, "impact")["label"], "interpretatie")

    def test_alleen_signalen_met_akkoord_krijgen_een_nummer_oudste_eerst(self):
        gebeurtenissen = blok(self.dossier, "gebeurtenissen")["inhoud"]
        self.assertEqual([(g["nr"], g["titel"]) for g in gebeurtenissen], [(1, "Formo haalt geld op"), (2, "Vivici opent fabriek")])
        self.assertEqual(gebeurtenissen[1]["gebeurtenissen"],
                         [{"wat": "fabriek open", "soort": "productie", "status": "gerealiseerd", "richting": "groei", "organisaties": ["Vivici"]}])
        self.assertEqual(gebeurtenissen[1]["bronfragmenten"], ["Vivici opened its first plant in the Netherlands. The plant makes whey protein."])
        self.assertEqual((gebeurtenissen[0]["bronfragmenten"], gebeurtenissen[0]["plaatsingspassage"]), (None, "Formo raised 35 million."))
        self.assertEqual(blok(self.dossier, "partijen")["inhoud"], [{"naam": "Vivici", "aantal": 2, "nederlands": True, "tegenslag": False, "signalen": [1, 2]}])
        self.assertEqual(blok(self.dossier, "technologie")["inhoud"], {"technologie": [], "termen": [{"term": "precisiefermentatie", "trl": 7, "signalen": [1]}]})

    def test_alle_gebeurtenissen_komen_mee_ook_boven_de_grens_van_het_overzicht(self):
        signals = [{"signal_card_id": f"s{n:02}", "placement_status": "akkoord", "title": f"S{n}", "published_at": f"2026-01-{n % 28 + 1:02}"} for n in range(30)]
        cards = {s["signal_card_id"]: {"event_mentions": [{"event_type": "production", "change": {"value": f"stap {k}"}} for k in range(2)]} for s in signals}
        dossier = bouw_dossier(view(signals=signals), huidige_kaartenset(), self.kaart, cards)
        self.assertTrue(all(len(g["gebeurtenissen"]) == 2 for g in blok(dossier, "gebeurtenissen")["inhoud"]))
        self.assertEqual(set(self.dossier["verwijzingen"]["signalen"]), {"1", "2"})

    def test_blok_nederland_telt_de_nederlandse_signalen_en_noemt_ze_met_nummer(self):
        self.assertEqual(blok(self.dossier, "nederland")["inhoud"], {"nederlands": 2, "totaal": 2, "signalen": [
            {"nr": 2, "titel": "Vivici opent fabriek", "datum": "2026-09-03", "bron": "x.org", "partijen": ["Vivici"],
             "regio": "Nederlandse betrokkenheid vastgelegd bij Vivici."},
            {"nr": 1, "titel": "Formo haalt geld op", "datum": "2026-08-01", "bron": "y.org", "partijen": ["Vivici"],
             "regio": "Bekende Nederlandse organisatie: Vivici"}]})

    def test_zonder_nederlandse_signalen_staat_het_blok_er_met_nul(self):
        buitenland = {"s-nieuw": {"event_mentions": [{"event_location": "Leuna, Germany", "organizations": [{"name": "MicroHarvest"}]}]}}
        dossier = bouw_dossier(view(), huidige_kaartenset(), self.kaart, buitenland)
        self.assertEqual(blok(dossier, "nederland"), {"id": "nederland", "kop": "Wat gebeurt in Nederland", "herkomst": "code",
                                                      "inhoud": {"nederlands": 0, "totaal": 2, "signalen": []}})

    def test_nederlandse_signalen_gaan_voor_binnen_de_grens(self):
        signals = [{"signal_card_id": f"s{n}", "placement_status": "akkoord", "title": f"S{n}", "published_at": f"2026-09-0{n}"} for n in range(1, 7)]
        cards = {"s1": {"event_mentions": [{"event_location": "Ede, Nederland"}]}, "s2": {"event_mentions": [{"event_location": "Delft"}]}}
        kaart = {**self.kaart, "max_signalen": 3, "nederland_signalen": 1}
        dossier = bouw_dossier(view(signals=signals), huidige_kaartenset(), kaart, cards, prefix="O1")
        nummers = {v["signal_card_id"]: nr for nr, v in dossier["verwijzingen"]["signalen"].items()}
        self.assertEqual(nummers, {"s1": "O1-1", "s2": "O1-2", "s6": "O1-3"})
        inhoud = blok(dossier, "nederland")["inhoud"]
        self.assertEqual((inhoud["nederlands"], inhoud["totaal"], [s["nr"] for s in inhoud["signalen"]]), (2, 6, ["O1-2"]))
        europa = {**cards, "s3": {"event_mentions": [{"event_location": "Berlin, Germany"}]}}
        dossier = bouw_dossier(view(signals=signals), huidige_kaartenset(), {**kaart, "nederland_signalen": 1}, europa, prefix="O1")
        self.assertEqual({v["signal_card_id"] for v in dossier["verwijzingen"]["signalen"].values()}, {"s1", "s2", "s3"})

    def test_een_nederlands_signaal_buiten_de_grens_krijgt_toch_een_nummer(self):
        signals = [{"signal_card_id": f"s{n}", "placement_status": "akkoord", "title": f"S{n}", "published_at": f"2026-09-0{n}"} for n in range(1, 7)]
        cards = {"s1": {"event_mentions": [{"event_location": "Ede, Nederland"}]}, "s2": {"event_mentions": [{"event_location": "Delft"}]}}
        kaart = {**self.kaart, "max_signalen": 1, "nederland_signalen": 2}
        dossier = bouw_dossier(view(signals=signals), huidige_kaartenset(), kaart, cards, prefix="O1")
        self.assertEqual({v["signal_card_id"] for v in dossier["verwijzingen"]["signalen"].values()}, {"s1", "s2"})
        zonder_blok = bouw_dossier(view(signals=signals), huidige_kaartenset(), {**kaart, "blokken": [b for b in kaart["blokken"] if b["id"] != "nederland"]},
                                   cards, prefix="O1")
        self.assertEqual(len(zonder_blok["verwijzingen"]["signalen"]), 1)

    def test_kaartinhoud_komt_uit_de_transitiekaart_en_de_beleidsankers(self):
        ks = huidige_kaartenset()
        deel = next(d for t in ks.transitiekaart["transities"] for o in t["opgaven"] for d in o.get("deelopgaven") or [] if d["id"] == "VT-EIWIT")
        opgave = blok(self.dossier, "opgave")["inhoud"]
        self.assertEqual((opgave["opgave"]["id"], opgave["betekenis"], opgave["doel"]["id"]), ("LV-01", deel["betekenis"], "D-EIWIT"))
        lv = next(t for t in ks.transitiekaart["transities"] if t["id"] == "LV")
        self.assertEqual((opgave["opgave"]["betekenis"], opgave["transitie"]), (ks.opgaven()["LV-01"]["betekenis"], {"id": "LV", "betekenis": lv["betekenis"]}))
        self.assertEqual(blok(self.dossier, "grenzen")["inhoud"]["tegenvraag"], deel["tegenvraag"])
        beleid = blok(self.dossier, "beleid")["inhoud"]
        verwacht = [(f"{a['id']}-{i}", oordeel) for a in ks.beleidsankers["ankers"] for i, oordeel in ((1, "in_lijn"), (2, "spanning"))
                    if len(a["kernpunten"]) >= i]
        self.assertEqual([(p["ref"], p["oordeel"]) for p in beleid], verwacht,
                         "in lijn en spanning vanaf hun eigen drempel uit de ontwikkelkaart, zoals de ontwikkelkaart ze toont")
        self.assertEqual(beleid[0]["passage"], ks.beleidsankers["ankers"][0]["kernpunten"][0]["passage"])
        self.assertTrue(all(p["passage"] and p["ref"] in self.dossier["verwijzingen"]["kaart"] for p in beleid))
        impact = blok(self.dossier, "impact")["inhoud"]
        self.assertEqual(impact["kolom"]["id"], "HP-2")
        self.assertEqual([r["id"] for r in impact["stuurt_op"]], ["HP-2.3"], "alleen de richting bij de deelopgave")
        taken = blok(self.dossier, "overheidstaken")["inhoud"]
        self.assertEqual([t["id"] for t in taken], ["OV-03", "OV-04", "OV-08"], "haak op fase versnellen en pad PAD-03")
        uit_kaart = {t["id"]: t for t in ks.transitiekaart["overheidstaken"]}
        self.assertEqual([(t["naam"], t["noot"]) for t in taken], [(uit_kaart[i]["naam"], uit_kaart[i].get("noot")) for i in ("OV-03", "OV-04", "OV-08")])
        self.assertTrue({"VT-EIWIT", "LV-01", "PAD-03", "HP-2", "HP-2.3", "OV-08"} <= set(self.dossier["verwijzingen"]["kaart"]))
        self.assertNotIn("verwijzingen", model_invoer(self.dossier))

    def test_zonder_pad_geeft_de_fase_de_overheidstaken_en_is_er_geen_handelingsperspectief(self):
        zonder_pad = {"deelopgave": "VT-EIWIT", "pad": None, "onderwerp": "precisiefermentatie", "herkomst": "voorstel"}
        dossier = bouw_dossier(view(kern_voorstel=zonder_pad), huidige_kaartenset(), self.kaart, CARDS)
        self.assertTrue(blok(dossier, "impact").get("onbekend"))
        self.assertEqual([t["id"] for t in blok(dossier, "overheidstaken")["inhoud"]], ["OV-03", "OV-04", "OV-08"])

    def test_zonder_kern_blijven_opgave_plek_doelen_impact_en_grenzen_onbekend(self):
        dossier = bouw_dossier(view(kern_voorstel=None), huidige_kaartenset(), self.kaart, CARDS)
        onbekend = {b["id"] for b in dossier["blokken"] if b.get("onbekend")}
        self.assertEqual(onbekend, {"definitie", "beschrijving", "opgave", "doelen", "opgaven", "plek", "impact", "uitgangspunten", "grenzen", "knelpunt",
                                    "wat_stopt", "niet_geplaatst"})

    def test_plek_toont_onderdeel_kant_pad_fase_en_het_oordeel_van_jev_over_de_kant(self):
        tk = huidige_kaartenset().transitiekaart
        plek = blok(self.dossier, "plek")["inhoud"]
        self.assertEqual((plek["onderdeel"], plek["kant"], plek["pad"]["id"], plek["fase"]), ("consumptie", "opbouw", "PAD-03", "versnellen"))
        self.assertEqual(plek["onderdeel_criterium"], tk["paden_criteria"]["onderdeel"])
        self.assertIsNone(plek["kant_jev"], "zonder antwoord van Jev geen oordeel")
        jev = {**BRIEFING_JEV, "kant": {"label": "optimalisatie", "kans": 0.7}}
        kern = {"deelopgave": "VT-EIWIT", "onderdeel": "productie", "pad": "PAD-01", "onderwerp": "precisiefermentatie", "herkomst": "voorstel",
                "basis": {"onderdeel_herkomst": "gebeurtenis"}}
        met = blok(bouw_dossier(view(briefing_jev=jev, kern_voorstel=kern), huidige_kaartenset(), self.kaart, CARDS), "plek")
        self.assertEqual((met["inhoud"]["onderdeel"], met["inhoud"]["onderdeel_herkomst"], met["inhoud"]["pad"]["naam"]),
                         ("productie", "gebeurtenis", tk["paden"][0]["naam"]))
        self.assertEqual(met["inhoud"]["kant_jev"], {"kant": "optimalisatie", "kans": 0.7, "criterium": tk["paden_criteria"]["optimalisatie"], "botst": True})
        self.assertEqual(met["inhoud"]["fase_betekenis"], next(o["tekst"] for o in tk["toets"]["triage"]["fasevraag"]["opties"] if o["id"] == "versnellen"))
        onder_drempel = blok(bouw_dossier(view(briefing_jev={**jev, "kant": {"label": "opbouw", "kans": 0.3}}), huidige_kaartenset(), self.kaart, CARDS), "plek")
        self.assertIsNone(onder_drempel["inhoud"]["kant_jev"])

    def test_doelen_zijn_de_kandidaten_met_het_oordeel_van_jev_en_de_score_per_bak(self):
        doelen = blok(self.dossier, "doelen")["inhoud"]
        self.assertEqual([d["id"] for d in doelen["kandidaten"]], ["D-VOETAFDRUK", "D-EIWIT", "D-GREEN-DEAL-EC"], "doelen van de deelopgave en van de transitie")
        self.assertEqual((doelen["gekozen"], doelen["per_bak"]), ([], []))
        jev = {**BRIEFING_JEV, "doelen": {"D-EIWIT": {"label": "dichterbij", "kans": 0.8}, "D-VOETAFDRUK": {"label": "niets", "kans": 0.9},
                                          "D-GREEN-DEAL-EC": {"label": "dichterbij", "kans": 0.8}}}
        score = {"scores": {"sociaal": {"label": "plus1", "score": 1, "kans": 0.6}}}
        met = blok(bouw_dossier(view(briefing_jev=jev, bakscore=score), huidige_kaartenset(), self.kaart, CARDS), "doelen")
        self.assertEqual(met["herkomst"], "voorstel")
        self.assertEqual([(d["id"], d["jaar"], d["label"]) for d in met["inhoud"]["gekozen"]], [("D-EIWIT", 2030, "dichterbij"), ("D-GREEN-DEAL-EC", None, "dichterbij")],
                         "bij gelijke kans gaat een doel met jaartal voor; niets telt niet")
        self.assertEqual([d["id"] for d in met["inhoud"]["kandidaten"]], ["D-VOETAFDRUK"])
        self.assertEqual(met["inhoud"]["per_bak"], [{"bak": "sociaal", "naam": "Sociaal-ethisch", "doelstelling": huidige_kaartenset().transitiekaart["bakken"]["sociaal"]["doelstelling"],
                                                    "score": 1, "kans": 0.6}])
        self.assertIn("D-EIWIT", bouw_dossier(view(briefing_jev=jev), huidige_kaartenset(), self.kaart, CARDS)["verwijzingen"]["kaart"])

    def test_zonder_antwoorden_van_jev_blijven_de_vijf_vragen_onbekend(self):
        dossier = bouw_dossier(view(beleid_jev=None, briefing_jev=None), huidige_kaartenset(), self.kaart, CARDS)
        onbekend = {b["id"] for b in dossier["blokken"] if b.get("onbekend")}
        self.assertTrue({"bijdrage", "nodig", "regeling", "beleid"} <= onbekend)

    def test_technologie_uit_de_lens_staat_bij_de_bijdrage_bevestigd_door_de_mens_of_als_voorstel(self):
        ks = huidige_kaartenset()
        tf = next(t for lens in ks.lenzen.values() for t in lens["technologieen"])
        lens = next(lens for lens in ks.lenzen.values() if tf in lens["technologieen"])
        mens_dossier = bouw_dossier(view(innovatie={"ids": [tf["id"]], "herkomst": "mens"}), ks, self.kaart, CARDS)
        mens = blok(mens_dossier, "technologie")
        mechanismen = [{"id": m, "naam": lens["mechanismen"][m]} for m in tf["bm"]]
        self.assertEqual((mens["herkomst"], mens["inhoud"]["technologie"]),
                         ("mens", [{"id": tf["id"], "naam": tf["naam"], "tegenvraag": tf["tegenvraag"], "mechanismen": mechanismen}]))
        self.assertTrue({m["id"] for m in mechanismen} <= set(mens_dossier["verwijzingen"]["kaart"]))
        voorstel = bouw_dossier(view(innovatie_voorstel={"ids": [tf["id"], "TF-ONBEKEND", "IN-04"], "herkomst": "voorstel"}), ks, self.kaart, CARDS)
        self.assertEqual((blok(voorstel, "technologie")["herkomst"], [t["id"] for t in blok(voorstel, "technologie")["inhoud"]["technologie"]]),
                         ("voorstel", [tf["id"]]))
        self.assertIn(tf["id"], voorstel["verwijzingen"]["kaart"])
        volgorde = [b["id"] for b in self.kaart["blokken"]]
        self.assertEqual(volgorde.index("technologie") + 1, volgorde.index("bijdrage"))

    def test_alle_geraakte_opgaven_komen_mee_met_hun_eigen_richting(self):
        opgaven = [{"deelopgave": "VT-EIWIT", "naam": "Eiwittransitie", "richting": "versterkt", "herkomst": "mens", "plek": {"fase": "versnellen"}},
                   {"deelopgave": "VT-GEZOND", "naam": "Gezond eten", "richting": "remt", "herkomst": "ai"}]
        uit = blok(bouw_dossier(view(opgaven=opgaven), huidige_kaartenset(), self.kaart, CARDS), "opgaven")
        self.assertEqual(uit["herkomst"], "voorstel")
        self.assertEqual([(o["deelopgave"], o["richting"], o["fase"], o["herkomst"]) for o in uit["inhoud"]],
                         [("VT-EIWIT", "versterkt", "versnellen", "mens"), ("VT-GEZOND", "remt", None, "voorstel")])

    def test_bijdrage_noemt_de_bewijspunten_die_de_signalen_tonen_en_die_ze_niet_tonen(self):
        inhoud = blok(self.dossier, "bijdrage")["inhoud"]
        deel = inhoud["deelopgaven"][0]
        self.assertEqual((inhoud["signalen"], deel["deelopgave"], [p["id"] for p in deel["getoond"]]), (2, "VT-EIWIT", ["CON-02.B1"]))
        self.assertEqual([p["id"] for p in deel["niet_getoond"]], ["CON-02.B2", "CON-02.B3", "CON-02.B4"])
        self.assertIn("CON-02.B1", self.dossier["verwijzingen"]["kaart"])

    def test_wat_nodig_is_telt_per_soort_en_een_knelpunt_vraagt_meer_bronnen(self):
        inhoud = blok(self.dossier, "nodig")["inhoud"]
        self.assertEqual(inhoud, {"gevraagd": 2, "soorten": [{"id": "KS-FINANCIERING", "naam": "Financiering van opschaling", "signalen": 1,
                                                              "bronnen": 1, "knelpunt": False, "nrs": [1]}]})
        beide = {**BRIEFING_JEV, "nodig": {"s-nieuw": {"soort": "KS-FINANCIERING", "kans": 0.7}, "s-oud": {"soort": "KS-FINANCIERING", "kans": 0.8},
                                           "s-voorstel": {"soort": "KS-REGELS", "kans": 0.3}}}
        uit = blok(bouw_dossier(view(briefing_jev=beide), huidige_kaartenset(), self.kaart, CARDS), "nodig")["inhoud"]
        self.assertEqual([(s["id"], s["bronnen"], s["knelpunt"]) for s in uit["soorten"]], [("KS-FINANCIERING", 2, True)], "onder de drempel telt niet")

    def test_regeling_sluit_aan_of_heeft_een_gat_en_zonder_nederlandse_partij_staat_dat_er(self):
        inhoud = blok(self.dossier, "regeling")["inhoud"]
        self.assertEqual(([r["id"] for r in inhoud["sluit_aan"]], inhoud["gat"]), (["RVO-INNOVATIEKREDIET"], []))
        veel = {**BRIEFING_JEV, "regelingen": {"RVO-WBSO": 0.6, "RVO-MIT-RD": 0.9, "RVO-INNOVATIEKREDIET": 0.7, "RVO-DEI-CIRC-BIO": 0.8, "RVO-STCB": 0.4}}
        top = blok(bouw_dossier(view(briefing_jev=veel, fase=None), huidige_kaartenset(), self.kaart, CARDS), "regeling")["inhoud"]["sluit_aan"]
        self.assertEqual([r["id"] for r in top], ["RVO-MIT-RD", "RVO-DEI-CIRC-BIO", "RVO-INNOVATIEKREDIET"], "hoogstens drie, hoogste kans eerst")
        self.assertEqual((top[2]["status"], top[2]["loket"]), ("open", "ja"), "status en loket uit de instrumentindex")
        regels = {**BRIEFING_JEV, "nodig": {"s-oud": {"soort": "KS-REGELS", "kans": 0.8}}}
        gat = blok(bouw_dossier(view(briefing_jev=regels), huidige_kaartenset(), self.kaart, CARDS), "regeling")["inhoud"]["gat"]
        self.assertEqual([(g["id"], g["instrumentsoorten"]) for g in gat], [("KS-REGELS", ["Certificering en vergunningen"])])
        zonder = blok(bouw_dossier(view(briefing_jev={**BRIEFING_JEV, "nederlands": False}), huidige_kaartenset(), self.kaart, CARDS), "regeling")
        self.assertEqual((zonder["herkomst"], zonder["inhoud"]), ("code", {"nederlandse_partij": False, "tekst": huidige_kaartenset().ontwikkelkaart["jev"]["geen_nederlandse_partij"]}))

    def test_regeling_houdt_alleen_instrumenten_voor_de_technologie_en_de_fase_van_de_ontwikkeling(self):
        veel = {**BRIEFING_JEV, "regelingen": {"RVO-WBSO": 0.8, "RVO-MIT-RD": 0.9, "RVO-INNOVATIEKREDIET": 0.7, "RVO-DEI-CIRC-BIO": 0.8}}
        def sluit_aan(**extra):
            uit = blok(bouw_dossier(view(briefing_jev=veel, **extra), huidige_kaartenset(), self.kaart, CARDS), "regeling")["inhoud"]
            return [r["id"] for r in uit["sluit_aan"]]
        self.assertEqual(sluit_aan(), ["RVO-DEI-CIRC-BIO", "RVO-INNOVATIEKREDIET"], "versnellen: alleen instrumenten voor opschalen")
        self.assertEqual(sluit_aan(innovatie={"ids": ["TF-07"], "herkomst": "mens"}), ["RVO-INNOVATIEKREDIET"], "DEI+ is voor een andere technologie")
        self.assertEqual(sluit_aan(fase={"fase": "institutionaliseren", "herkomst": "mens"}), [], "geen instrument voor de markt")

    def test_wat_de_ontwikkeling_is_en_wat_al_bekend_was_komen_uit_de_definitie_en_de_beschrijving(self):
        definitie = {"object": "precisiefermentatie", "verandering": "van pilot naar fabriek", "herkomst": "mens",
                     "ankers": [{"id": "A1", "tekst": "nieuwe fabriek"}], "grenzen": ["onderzoek in het lab"]}
        beschrijving = {"herkomst": "ai", "geschreven_op": "2026-09-02T06:00:00+00:00", "bronnen": ["s-oud"],
                        "secties": [{"id": "in_nederland", "kop": "In Nederland",
                                     "zinnen": [{"zin": "Vivici bouwt in Nederland.", "signaal_ids": ["s-nieuw", "s-elders"]}]}],
                        "tegenbewijs": [{"zin": "Formo stelt uit.", "signaal_ids": []}], "onbekend": ["De prijs."]}
        dossier = bouw_dossier(view(definitie=definitie, beschrijving=beschrijving), huidige_kaartenset(), self.kaart, CARDS)
        self.assertEqual((blok(dossier, "definitie")["herkomst"], blok(dossier, "definitie")["inhoud"]),
                         ("mens", {"object": "precisiefermentatie", "verandering": "van pilot naar fabriek", "ankers": ["nieuwe fabriek"],
                                   "grenzen": ["onderzoek in het lab"]}))
        self.assertEqual((blok(dossier, "beschrijving")["herkomst"], blok(dossier, "beschrijving")["inhoud"]),
                         ("voorstel", {"peildatum": "2026-09-02", "signalen": 1,
                                       "secties": [{"id": "in_nederland", "kop": "In Nederland", "zinnen": [{"zin": "Vivici bouwt in Nederland.", "signalen": [2]}]}],
                                       "tegenbewijs": [{"zin": "Formo stelt uit.", "signalen": []}], "onbekend": ["De prijs."]}))

    def test_een_signaal_is_bekend_als_de_beschrijving_het_verwerkte_en_anders_nieuw_sinds_de_stand(self):
        beschrijving = {"herkomst": "ai", "geschreven_op": "2026-09-02T06:00:00+00:00", "bronnen": ["s-oud"],
                        "secties": [{"id": "wat", "kop": "Wat verandert", "zinnen": [{"zin": "Formo haalt geld op.", "signaal_ids": ["s-oud"]}]}]}
        met_stand = blok(bouw_dossier(view(beschrijving=beschrijving), huidige_kaartenset(), self.kaart, CARDS), "gebeurtenissen")["inhoud"]
        self.assertEqual([(g["nr"], g["basis"]) for g in met_stand], [(1, "bekend"), (2, "nieuw")])
        zonder = blok(bouw_dossier(view(beschrijving=None), huidige_kaartenset(), self.kaart, CARDS), "gebeurtenissen")["inhoud"]
        self.assertEqual({g["basis"] for g in zonder}, {"nieuw"}, "zonder beschrijving is er geen stand: alles is nieuw")

    def test_uitgangspunten_zijn_een_haak_op_de_bak_met_kern_vraag_en_grens(self):
        tk = huidige_kaartenset().transitiekaart
        punten = {u["id"]: u for u in tk["uitgangspunten"]}
        inhoud = blok(self.dossier, "uitgangspunten")["inhoud"]
        self.assertEqual([(p["id"], p["kern"], p["vraag"], p["grens"]) for p in inhoud],
                         [(i, punten[i]["kern"], punten[i]["vraag"], punten[i]["grens"]) for i in tk["bakken"]["sociaal"]["uitgangspunten"]])
        self.assertEqual(set(inhoud[0]), {"id", "naam", "kern", "vraag", "grens"}, "alleen de velden die de haak noemt")
        self.assertIn("PR-10", self.dossier["verwijzingen"]["kaart"])

    def test_een_witte_vlek_past_volgens_de_regels_in_de_instrumentindex(self):
        vlekken = {v["id"]: v for v in blok(self.dossier, "witte_vlekken")["inhoud"]}
        self.assertEqual([i for i, v in vlekken.items() if v["past"]], ["WV-03"])
        self.assertEqual(vlekken["WV-03"]["waarom"], ["pad gericht op consumptie"])
        jev = {**BRIEFING_JEV, "nodig": {"s-oud": {"soort": "KS-KETEN", "kans": 0.8}}}
        markt = {"fase": "institutionaliseren", "kant": "opbouw", "herkomst": "mens"}
        vlekken = {v["id"]: v for v in blok(bouw_dossier(view(briefing_jev=jev, fase=markt), huidige_kaartenset(), self.kaart, CARDS),
                                             "witte_vlekken")["inhoud"]}
        self.assertEqual(vlekken["WV-02"]["waarom"], ["fase van de instrumenten: markt", "partijen noemen: Keten en markt"])
        self.assertEqual(vlekken["WV-05"]["waarom"], ["fase op de X-curve: institutionaliseren"])

    def test_witte_vlekken_en_veranderingen_bij_rvo_komen_uit_de_transitiekaart(self):
        tk = huidige_kaartenset().transitiekaart
        for blok_id, sectie in (("witte_vlekken", "witte_vlekken"), ("veranderingen_rvo", "benodigde_veranderingen_rvo")):
            self.assertEqual([i["id"] for i in blok(self.dossier, blok_id)["inhoud"]], [i["id"] for i in tk[sectie]])
        self.assertIn("WV-06", self.dossier["verwijzingen"]["kaart"])
        self.assertIn("VR-02", self.dossier["verwijzingen"]["kaart"])

    def test_gebeurtenissen_dragen_de_samenvatting_en_het_inhoudsblok_van_het_artikel(self):
        kaart = {**CARDS["s-nieuw"], "summary": {"value": "Vivici opent een fabriek voor wei-eiwit."},
                 "inhoud": {"innovatie": {"tekst": "Wei-eiwit uit precisiefermentatie.", "bewijs": ["a1"]},
                            "partij_soort": [{"tekst": "Vivici", "keuze": "startup", "bewijs": ["a1"]}], "volgende_stap": {"tekst": None, "bewijs": []}}}
        nieuw = blok(bouw_dossier(view(), huidige_kaartenset(), self.kaart, {**CARDS, "s-nieuw": kaart}), "gebeurtenissen")["inhoud"][1]
        self.assertEqual((nieuw["samenvatting"], nieuw["inhoud"]),
                         ("Vivici opent een fabriek voor wei-eiwit.", {"innovatie": "Wei-eiwit uit precisiefermentatie.", "partij_soort": ["Vivici (startup)"]}))
        oud = blok(self.dossier, "gebeurtenissen")["inhoud"][0]
        self.assertEqual((oud["samenvatting"], oud["inhoud"]), (None, None), "zonder inhoud blijft het leeg")

    def test_wat_stopt_komt_pas_mee_bij_genoeg_tegenslag_en_die_signalen_krijgen_een_nummer(self):
        signals = [{"signal_card_id": f"s{n}", "placement_status": "akkoord", "title": f"S{n}", "publisher": f"b{n}.nl", "published_at": f"2026-09-0{n}"}
                   for n in range(1, 7)]
        cards = {"s1": {"event_mentions": [{"direction": "stop"}]}, "s2": {"event_mentions": [{"direction": {"value": "delay"}}]},
                 "s3": {"event_mentions": [{"direction": "growth"}]}}
        nodig = {**BRIEFING_JEV, "nodig": {"s1": {"soort": "KS-FINANCIERING", "kans": 0.9}}}
        kaart = {**self.kaart, "max_signalen": 2}
        dossier = bouw_dossier(view(signals=signals, briefing_jev=nodig), huidige_kaartenset(), kaart, cards)
        inhoud = blok(dossier, "wat_stopt")["inhoud"]
        self.assertEqual((inhoud["signalen"], inhoud["van"]), (2, 6))
        self.assertEqual([(t["titel"], t["reden"]) for t in inhoud["tegenslag"]], [("S1", "Financiering van opschaling"), ("S2", None)])
        self.assertTrue(all(t["nr"] for t in inhoud["tegenslag"]), "tegenslag krijgt een nummer, ook boven het aantal signalen")
        self.assertTrue(blok(bouw_dossier(view(signals=signals), huidige_kaartenset(), kaart, {"s1": cards["s1"]}), "wat_stopt").get("onbekend"))

    def test_een_partij_bij_een_gebeurtenis_met_tegenslag_heeft_tegenslag(self):
        signals = [{"signal_card_id": f"s{n}", "placement_status": "akkoord", "title": f"S{n}", "published_at": f"2026-09-0{n}"} for n in (1, 2)]
        cards = {"s1": {"event_mentions": [{"direction": "stop", "organizations": [{"original_name": "Alpha"}]}]},
                 "s2": {"event_mentions": [{"direction": "growth", "organizations": [{"original_name": "Beta"}]}]}}
        partijen = blok(bouw_dossier(view(signals=signals), huidige_kaartenset(), self.kaart, cards), "partijen")["inhoud"]
        self.assertEqual({p["naam"]: p["tegenslag"] for p in partijen}, {"Alpha": True, "Beta": False})

    def test_wat_nieuw_is_noemt_wat_het_signaal_als_eerste_heeft_en_jev_filtert(self):
        labels = huidige_kaartenset().ontwikkelkaart["jev"]["nieuw_kenmerken"]
        inhoud = blok(self.dossier, "nieuw")["inhoud"]
        self.assertEqual([(s["nr"], s["titel"], s["kans"]) for s in inhoud], [(2, "Vivici opent fabriek", None)])
        # Vivici is een bekende Nederlandse organisatie en stond al in het oudere signaal: geen eerste Nederlandse partij.
        self.assertEqual(inhoud[0]["kenmerken"], [{"kenmerk": labels["gebeurtenis"], "waarde": "productie"}])
        ks = huidige_kaartenset()
        afgewezen = bouw_dossier(view(briefing_jev={**BRIEFING_JEV, "nieuw": {"s-nieuw": 0.2}}), ks, self.kaart, CARDS)
        self.assertTrue(blok(afgewezen, "nieuw").get("onbekend"), "Jev onder de drempel: niet nieuw, ook met nieuwe kenmerken")
        jev = bouw_dossier(view(briefing_jev={**BRIEFING_JEV, "nieuw": {"s-oud": 0.9, "s-nieuw": 0.6}}), ks, self.kaart, CARDS)
        self.assertEqual((blok(jev, "nieuw")["herkomst"], [(s["titel"], s["kans"]) for s in blok(jev, "nieuw")["inhoud"]]),
                         ("voorstel", [("Formo haalt geld op", 0.9), ("Vivici opent fabriek", 0.6)]))

    def test_wat_nieuw_is_toetst_tegen_signalen_van_voor_de_periode_en_krijgt_een_nummer(self):
        kaart = {**self.kaart, "max_signalen": 1}
        sept = Periode(date(2026, 9, 1), date(2026, 9, 30))
        dossier = bouw_dossier(view(signals=view()["signals"][:2]), huidige_kaartenset(), kaart, CARDS, sept)
        inhoud = blok(dossier, "nieuw")["inhoud"]
        self.assertEqual([s["titel"] for s in inhoud], ["Vivici opent fabriek"])
        self.assertNotIn(huidige_kaartenset().ontwikkelkaart["jev"]["nieuw_kenmerken"]["partij"], [k["kenmerk"] for k in inhoud[0]["kenmerken"]],
                         "Vivici stond al in een signaal van voor de periode")
        self.assertTrue(inhoud[0]["nr"])

    def test_bevestigde_kern_en_knelpunt_hebben_herkomst_mens(self):
        dossier = bouw_dossier(view(kern={"deelopgave": "VT-EIWIT", "pad": "PAD-03", "herkomst": "mens"},
                                    knelpunt={"id": None, "naam": "Toelating duurt lang", "herkomst": "mens"}), huidige_kaartenset(), self.kaart, CARDS)
        self.assertEqual((blok(dossier, "opgave")["herkomst"], blok(dossier, "knelpunt")["herkomst"]), ("mens", "mens"))


class UitvoerTest(unittest.TestCase):
    def setUp(self):
        self.kaart = opdracht()
        self.opdr = self.kaart["dieptes"]["verdieping"]
        self.dossier = bouw_dossier(view(), huidige_kaartenset(), self.kaart, CARDS)

    def test_onbekende_verwijzingen_vallen_weg_en_een_zin_zonder_bron_ook(self):
        beleid_ref = blok(self.dossier, "beleid")["inhoud"][0]["ref"]
        uit = normaliseer({"kop": "Fermentatie schaalt op.",
                           "wat_er_gebeurt": [{"text": "Vivici opent een fabriek.", "refs": [2, "#2", 99]},
                                              {"text": "Verzonnen zin.", "refs": [42]}],
                           "beleid": [{"text": "Raakt beleid.", "refs": beleid_ref.upper()}],
                           "impact_op_rvo": [{"text": "Mogelijk anders consumeren.", "refs": ["hp-2.3"]}],
                           "onzeker": [{"text": "Consumptie is onbekend.", "refs": []}]}, self.dossier, self.opdr)
        secties = {s["id"]: s for s in uit["secties"]}
        self.assertEqual(secties["wat_er_gebeurt"]["zinnen"][0]["refs"],
                         [{"nr": 2, "signal_card_id": "s-nieuw", "titel": "Vivici opent fabriek", "url": "https://x.org/2", "bron": "x.org", "datum": "2026-09-03",
                           "plaatsing": "akkoord"}])
        self.assertEqual(len(secties["wat_er_gebeurt"]["zinnen"]), 1)
        self.assertEqual(uit["weggelaten"], [{"sectie": "wat_er_gebeurt", "text": "Verzonnen zin.", "refs": [42], "reden": "geen bekende verwijzing"}])
        self.assertEqual(secties["beleid"]["zinnen"][0]["refs"][0]["kaart"], beleid_ref)
        self.assertEqual((secties["impact_op_rvo"]["label"], secties["impact_op_rvo"]["zinnen"][0]["refs"][0]["kaart"]), ("interpretatie", "HP-2.3"))
        self.assertEqual(secties["onzeker"]["zinnen"], [{"text": "Consumptie is onbekend.", "refs": []}])

    def test_een_antwoord_zonder_kop_of_zonder_bronzin_is_ongeldig(self):
        with self.assertRaises(TaalmodelFout):
            normaliseer({"wat_er_gebeurt": [{"text": "x", "refs": [1]}]}, self.dossier, self.opdr)
        with self.assertRaises(TaalmodelFout):
            normaliseer({"kop": "K", "wat_er_gebeurt": [{"text": "x", "refs": [7]}]}, self.dossier, self.opdr)
        with self.assertRaises(TaalmodelFout):
            normaliseer({"kop": "K", "onzeker": [{"text": "Alleen onzeker.", "refs": []}]}, self.dossier, self.opdr)

    def test_zinnen_boven_het_maximum_blijven_zichtbaar_als_weggelaten(self):
        sectie = next(s for s in self.opdr["uitvoer"]["secties"] if s["id"] == "wat_er_gebeurt")
        zinnen = [{"text": f"Zin {n}.", "refs": [1]} for n in range(sectie["max"] + 2)]
        uit = normaliseer({"kop": "K", "wat_er_gebeurt": zinnen}, self.dossier, self.opdr)
        self.assertEqual(len(next(s for s in uit["secties"] if s["id"] == "wat_er_gebeurt")["zinnen"]), sectie["max"])
        self.assertEqual([w["text"] for w in uit["weggelaten"]], [f"Zin {sectie['max']}.", f"Zin {sectie['max'] + 1}."])

    def test_een_unicode_cijfer_als_verwijzing_valt_weg_zonder_fout(self):
        uit = normaliseer({"kop": "K", "wat_er_gebeurt": [{"text": "Zin.", "refs": [1, "²"]}]}, self.dossier, self.opdr)
        self.assertEqual([r["nr"] for r in uit["secties"][0]["zinnen"][0]["refs"]], [1])

    def test_het_dossier_houdt_de_nieuwste_signalen_tot_het_maximum_uit_de_kaart(self):
        buitenland = {**CARDS, "s-oud": {"event_mentions": [{**CARDS["s-oud"]["event_mentions"][0], "organizations": [{"original_name": "Formo"}]}]}}
        dossier = bouw_dossier(view(), huidige_kaartenset(), {**self.kaart, "max_signalen": 1}, buitenland)
        self.assertEqual(dossier["ontwikkeling"]["signalen"], {"beschikbaar": 2, "in_dossier": 1, "voorstel": 0})
        self.assertEqual(list(dossier["verwijzingen"]["signalen"]), ["1"])
        self.assertEqual(dossier["verwijzingen"]["signalen"]["1"]["signal_card_id"], "s-nieuw")

    def test_zonder_keuze_is_de_diepte_de_eerste_uit_de_kaart_en_een_onbekende_diepte_is_een_fout(self):
        self.assertEqual(briefing_lab.diepte(self.kaart, None), ("overzicht", self.kaart["dieptes"]["overzicht"]))
        self.assertEqual(briefing_lab.diepte(self.kaart, "verdieping")[1], self.opdr)
        for fout in ("diep", 3):
            with self.assertRaises(ValueError):
                briefing_lab.diepte(self.kaart, fout)

    def test_het_overzicht_houdt_per_blokje_hoogstens_wat_de_kaart_toestaat(self):
        overzicht = self.kaart["dieptes"]["overzicht"]
        uit = normaliseer({"kop": "Fermentatie schaalt op.", "wat_er_gebeurt": [{"text": f"Zin {n}.", "refs": [1]} for n in range(4)],
                           "impact_op_rvo": [{"text": "Mogelijk anders consumeren.", "refs": ["HP-2.3"]}]}, self.dossier, overzicht)
        self.assertEqual([s["id"] for s in uit["secties"]], ["wat_er_gebeurt", "betekenis_voor_opgave", "beleid", "impact_op_rvo"])
        self.assertEqual(len(uit["secties"][0]["zinnen"]), 2)
        self.assertEqual(len(uit["weggelaten"]), 2)

    def test_de_schrijfopdracht_verbiedt_codes_in_de_tekst_en_de_onderdelen_noemen_er_zelf_geen(self):
        briefing = self.kaart["dieptes"][BRIEFING]
        self.assertIn("Noem nergens een code in de tekst", briefing["instructie"])
        teksten = [d.get("beschrijving", "") for d in briefing["uitvoer"]["delen"]]
        teksten += [s["beschrijving"] for d in briefing["uitvoer"]["delen"] for s in d.get("secties", [])]
        self.assertEqual([t for t in teksten if re.search(r"\b[KV]\d\b", t)], [])

    def test_instructie_komt_uit_de_kaart_tenzij_de_pagina_haar_aanpast(self):
        standaard = self.opdr["instructie"]
        self.assertEqual(briefing_lab._instructie(None, standaard), (standaard, "kaart"))
        self.assertEqual(briefing_lab._instructie(standaard + "\n", standaard), (standaard, "kaart"))
        self.assertEqual(briefing_lab._instructie("Schrijf kort.", standaard), ("Schrijf kort.", "aangepast"))
        for fout in ("", "  ", 3, "x" * (briefing_lab.MAX_INSTRUCTIE + 1)):
            with self.assertRaises(ValueError):
                briefing_lab._instructie(fout, standaard)


VANDAAG = date(2026, 10, 21)
JAAR = Periode(date(2026, 1, 1), date(2026, 12, 31))


def keuze():
    """De keuze 5 + 5 zoals `kies_overzicht` haar geeft: hier twee bekende en één voorgestelde ontwikkeling onder de radar."""
    return {"bekend": [{"baseline_id": "baseline:b1", "beweging": "versterkt", "waarom": "2 bronnen en 2 signalen in de periode.",
                        "aantallen": {"signalen": 2, "bronnen": 2}, "dragend": [{"signal_card_id": "s-oud"}], "niet_geplaatst": []},
                       {"baseline_id": "baseline:b2", "beweging": "nieuw", "waarom": "1 bron en 1 signaal in de periode.",
                        "aantallen": {"signalen": 1, "bronnen": 1}, "dragend": [{"signal_card_id": "t-1"}], "niet_geplaatst": []}],
            "onder_de_radar": [{"baseline_id": "baseline:zeta", "titel": "Zeta bouwt fabrieken", "beweging": "versterkt",
                                "waarom": "2 bronnen en 2 signalen in de periode.", "aantallen": {"signalen": 2, "bronnen": 2},
                                "dragend": [{"signal_card_id": "g-1"}]}]}


VIEWS = {"baseline:b1": view(),
         "baseline:b2": view(baseline_id="baseline:b2", title="Tweede ontwikkeling",
                             signals=[{"signal_card_id": "t-1", "placement_status": "akkoord", "title": "Eta start", "url": "https://z.org/1",
                                       "publisher": "z.org", "published_at": "2026-09-05"}])}
ZETA = view(baseline_id="baseline:zeta", title="Zeta bouwt fabrieken", change_sentence="Zeta bouwt fabrieken voor eiwit.", signals=[
    {"signal_card_id": "g-2", "placement_status": "voorstel", "title": "Zeta bouwt", "publisher": "a.nl", "published_at": "2026-09-02", "url": "https://a.nl/2"},
    {"signal_card_id": "g-1", "placement_status": "voorstel", "title": "Zeta haalt geld op", "publisher": "b.nl", "published_at": "2026-08-01", "url": "https://b.nl/1"},
    {"signal_card_id": "g-oud", "placement_status": "voorstel", "title": "Buiten de periode", "publisher": "c.nl", "published_at": "2025-01-01"}])


def kaart_met(test: unittest.TestCase, uit: set[str] = frozenset()) -> dict:
    """De kaart met ieder onderdeel aan, behalve `uit`, zolang de test loopt."""
    kaart = yaml.safe_load(pad("briefing").read_text(encoding="utf-8"))
    for d in kaart["dieptes"][BRIEFING]["uitvoer"]["delen"]:
        for x in [d, *d.get("secties", [])]:
            x["aan"] = x["id"] not in uit
    bestand = Path(test.enterContext(tempfile.TemporaryDirectory())) / "briefing.yaml"
    bestand.write_text(yaml.safe_dump(kaart, allow_unicode=True), encoding="utf-8")
    test.enterContext(mock.patch.object(briefing_lab, "pad", return_value=bestand))
    return opdracht()


def invoer(**payload):
    kaart = opdracht()
    k = knoppen(kaart, {"van": "2026-01-01", "tot": "2026-12-31", **payload}, VANDAAG)
    return bouw_briefing(keuze(), {**VIEWS, ZETA["baseline_id"]: ZETA}, huidige_kaartenset(), kaart, CARDS, k), k


class BriefingInvoerTest(unittest.TestCase):
    def test_nieuw_op_de_radar_krijgt_per_signaal_de_gebeurtenissen_en_bronfragmenten(self):
        kaart = opdracht()
        k = knoppen(kaart, {"van": "2026-01-01", "tot": "2026-12-31"}, VANDAAG)
        cards = {**CARDS, "g-2": CARDS["s-nieuw"]}
        briefing = bouw_briefing(keuze(), {**VIEWS, ZETA["baseline_id"]: ZETA}, huidige_kaartenset(), kaart, cards, k)
        signaal = next(s for s in briefing["model_invoer"]["onder_de_radar"][0]["signalen"] if s["titel"] == "Zeta bouwt")
        self.assertEqual([g["organisaties"] for g in signaal["gebeurtenissen"]], [["Vivici"]])
        self.assertIn("Vivici opened its first plant in the Netherlands.", " ".join(signaal["bronfragmenten"]))

    def test_verwijzingen_zijn_uniek_over_de_hele_invoer(self):
        briefing, _ = invoer()
        model = briefing["model_invoer"]
        self.assertEqual([(o["ref"], o["baseline_id"], o["beweging"]) for o in model["ontwikkelingen"]],
                         [("O1", "baseline:b1", "versterkt"), ("O2", "baseline:b2", "nieuw")])
        self.assertEqual(list(briefing["verwijzingen"]["signalen"]), ["O1-1", "O1-2", "O1-3", "O2-1", "R1-1", "R1-2"])
        self.assertEqual([g["nr"] for g in blok(model["ontwikkelingen"][0], "gebeurtenissen")["inhoud"]], ["O1-1", "O1-2", "O1-3"])
        self.assertEqual(blok(model["ontwikkelingen"][0], "partijen")["inhoud"][0]["signalen"], ["O1-1", "O1-2"])
        self.assertEqual(model["onder_de_radar"][0]["signalen"],
                         [{"nr": "R1-1", "titel": "Zeta haalt geld op", "bron": "b.nl", "datum": "2026-08-01", "plaatsing": "voorstel", "regio": "onbekend",
                           "gebeurtenissen": None, "bronfragmenten": None},
                          {"nr": "R1-2", "titel": "Zeta bouwt", "bron": "a.nl", "datum": "2026-09-02", "plaatsing": "voorstel", "regio": "onbekend",
                           "gebeurtenissen": None, "bronfragmenten": None}])
        self.assertEqual({k: model["onder_de_radar"][0][k] for k in ("ref", "baseline_id", "titel", "veranderingszin", "beweging")},
                         {"ref": "R1", "baseline_id": "baseline:zeta", "titel": "Zeta bouwt fabrieken",
                          "veranderingszin": "Zeta bouwt fabrieken voor eiwit.", "beweging": "versterkt"})
        self.assertEqual(briefing["verwijzingen"]["signalen"]["R1-2"]["url"], "https://a.nl/2")
        self.assertNotIn("verwijzingen", model)

    def test_een_blok_gelijk_aan_dat_van_een_eerdere_ontwikkeling_verwijst_ernaar(self):
        tweede = invoer()[0]["model_invoer"]["ontwikkelingen"][1]
        self.assertEqual(blok(tweede, "beleid"), {"id": "beleid", "kop": "Beleid", "herkomst": "voorstel", "zelfde_als": "O1"})
        self.assertIn("inhoud", blok(tweede, "gebeurtenissen"))

    def test_dragende_signalen_gaan_voor_de_nieuwste(self):
        briefing, _ = invoer(signalen=1)
        self.assertEqual(briefing["verwijzingen"]["signalen"]["O1-1"]["signal_card_id"], "s-oud")
        self.assertEqual([s["titel"] for s in briefing["model_invoer"]["onder_de_radar"][0]["signalen"]], ["Zeta haalt geld op"])

    def test_een_blok_dat_uit_staat_gaat_niet_mee_ook_niet_zijn_verwijzingen(self):
        briefing, _ = invoer(blokken=["gebeurtenissen", "impact"])
        self.assertEqual({b["id"] for o in briefing["model_invoer"]["ontwikkelingen"] for b in o["blokken"]}, {"gebeurtenissen", "impact"})
        beleid = {p["ref"] for p in blok(bouw_dossier(view(), huidige_kaartenset(), opdracht(), CARDS), "beleid")["inhoud"]}
        self.assertFalse(beleid & set(briefing["verwijzingen"]["kaart"]))
        self.assertIn("HP-2.3", briefing["verwijzingen"]["kaart"])

    def test_bronfragmenten_volgen_de_knop(self):
        def fragmenten(briefing):
            return blok(briefing["model_invoer"]["ontwikkelingen"][0], "gebeurtenissen")["inhoud"][1]["bronfragmenten"]
        self.assertEqual(len(fragmenten(invoer(bronfragmenten=1)[0])), 1)
        self.assertIsNone(fragmenten(invoer(bronfragmenten=0)[0]))


class KnoppenTest(unittest.TestCase):
    def setUp(self):
        self.kaart = kaart_met(self)

    def test_zonder_knoppen_geldt_de_kaart_en_is_niets_anders(self):
        k = knoppen(self.kaart, {}, VANDAAG)
        std = standaard(self.kaart)
        self.assertEqual((list(k.blokken), k.lengte, k.signalen, k.bronfragmenten, k.instructie, k.herkomst),
                         (std["blokken"], std["lengte"], std["signalen"], std["bronfragmenten"], std["instructie"], "kaart"))
        self.assertEqual(k.periode.tot, VANDAAG)
        self.assertEqual(k.afwijkend(std), {})
        self.assertEqual(std["lengte"]["kort_nieuw"], self.kaart["dieptes"][BRIEFING]["uitvoer"]["delen"][1]["secties"][0]["max"])
        self.assertEqual((k.ontwikkelingen, k.voorgesteld), (None, None))

    def test_afwijkend_noemt_iedere_knop_die_anders_staat(self):
        std = standaard(self.kaart)
        k = knoppen(self.kaart, {"blokken": [b for b in std["blokken"] if b != "beleid"], "lengte": {"kort_beweging": 0, "samenhang": std["lengte"]["samenhang"]},
                                 "signalen": std["signalen"] + 1, "bronfragmenten": 0, "instructie": "Schrijf kort.",
                                 "ontwikkelingen": ["baseline:b2"], "voorgesteld": []}, VANDAAG)
        self.assertEqual(k.afwijkend(std), {"blokken_uit": ["beleid"], "lengte": {"kort_beweging": 0}, "signalen": std["signalen"] + 1,
                                            "bronfragmenten": 0, "instructie": "aangepast"})
        self.assertEqual((k.ontwikkelingen, k.voorgesteld), (("baseline:b2",), ()))
        self.assertEqual(k.uit()["lengte"]["samenhang"], std["lengte"]["samenhang"])

    def test_een_foute_knop_is_een_fout(self):
        max_signalen = self.kaart["max_signalen"]
        for fout in ({"lengte": {"kort_beweging": -1}}, {"lengte": {"kort_beweging": briefing_lab.MAX_LENGTE + 1}}, {"lengte": {"onbekend": 2}},
                     {"lengte": {"kort_beweging": True}}, {"ontwikkelingen": "baseline:b1"}, {"ontwikkelingen": ["baseline:b1", "baseline:b1"]},
                     {"voorgesteld": [3]}, {"voorgesteld": [""]}, {"voorgesteld": [f"g{n}" for n in range(briefing_lab.MAX_KEUZE + 1)]},
                     {"lengte": [3]}, {"blokken": ["onbekend"]}, {"blokken": "opgave"}, {"signalen": 0}, {"signalen": max_signalen + 1},
                     {"signalen": "3"}, {"bronfragmenten": briefing_lab.MAX_FRAGMENTEN + 1}, {"instructie": "x" * (briefing_lab.MAX_INSTRUCTIE + 1)},
                     {"instructie": " "}, {"onbekend": 1}, {"van": "2026-10-22", "tot": "2026-10-21"}, {"opgave": ""}, {"opgave": ["LV-01"]}):
            with self.subTest(fout=fout), self.assertRaises(ValueError):
                knoppen(self.kaart, fout, VANDAAG)

    def test_de_briefing_is_geen_diepte_per_ontwikkeling(self):
        self.assertNotIn(BRIEFING, per_ontwikkeling(self.kaart))
        with self.assertRaises(ValueError):
            briefing_lab.diepte(self.kaart, BRIEFING)


class BriefingUitvoerTest(unittest.TestCase):
    def setUp(self):
        kaart_met(self)
        self.briefing, self.k = invoer()
        self.uitvoer = met_lengte(opdracht()["dieptes"][BRIEFING]["uitvoer"], {**self.k.lengte, "veranderd_elders": 1})

    def test_zinnen_zonder_bron_en_items_met_een_onbekende_sleutel_vallen_weg(self):
        uit = normaliseer_briefing({
            "kop": "Fermentatie schaalt op, de sector krimpt.",
            "samenvatting": [{"text": "Zeta bouwt als eerste een fabriek. " * 30, "refs": ["R1-2", "O1-2"]}, {"text": "Zonder bron.", "refs": []}],
            "kort_nieuw": [{"text": "Zeta bouwt als eerste.", "refs": ["R1-2"]}],
            "kort_remt": [{"text": "Financiering remt.", "refs": ["VT-EIWIT"]}],
            "kort_beweging": [{"text": "Bedrijven schalen op.", "refs": ["o1-2", "O2-1"]}, {"text": "Tweede zin.", "refs": ["O1-1"]}],
            "ontwikkelingen": [
                {"ref": "O2", "kop": "Eta start.", "veranderd_elders": [{"text": "Eta start.", "refs": ["O2-1"]}, {"text": "Te veel.", "refs": ["O2-1"]}],
                 "opgave": [{"text": "Losse zin.", "refs": [1]}], "helpt_remt": [{"text": "Eta mist geld.", "refs": ["O2-1"]}]},
                {"ref": "O9", "kop": "Bestaat niet.", "veranderd_elders": [{"text": "Verzonnen.", "refs": ["O1-1"]}]},
                {"ref": "O2", "veranderd_elders": [{"text": "Dubbel.", "refs": ["O2-1"]}]},
                {"ref": ["O1"], "veranderd_elders": [{"text": "Lijst als sleutel.", "refs": ["O1-1"]}]}, "geen item"],
            "onder_de_radar": [{"ref": "R9", "waarom_het_opvalt": [{"text": "Bestaat niet.", "refs": ["R1-1"]}]},
                               {"ref": "R1", "waarom_het_opvalt": [{"text": "Zeta bouwt, volgens het voorstel.", "refs": ["R1-2", "R9-9"]}]}],
            "samenhang": [{"text": "Beide raken eiwit.", "refs": ["VT-EIWIT"]}],
            "wat_we_niet_zien": [{"text": "Het knelpunt is onbekend.", "refs": []}]}, self.briefing, self.uitvoer)
        delen = {d["id"]: d for d in uit["delen"]}
        self.assertEqual(list(delen), ["samenvatting", "in_het_kort", "onder_de_radar", "ontwikkelingen", "beleid_periode", "samenhang", "wat_we_niet_zien"])
        alinea = delen["samenvatting"]["zinnen"][0]
        self.assertTrue(delen["samenvatting"]["alinea"])
        self.assertEqual((len(delen["samenvatting"]["zinnen"]), len(alinea["text"]) > briefing_lab.MAX_ZIN), (1, True))
        self.assertEqual([r["nr"] for r in alinea["refs"]], ["R1-2", "O1-2"])
        kort = {s["id"]: s for s in delen["in_het_kort"]["secties"]}
        self.assertEqual(list(kort), ["kort_nieuw", "kort_remt", "kort_beweging"])
        self.assertEqual([r["nr"] for r in kort["kort_beweging"]["zinnen"][0]["refs"]], ["O1-2", "O2-1"])
        self.assertEqual(kort["kort_beweging"]["zinnen"][0]["refs"][0]["signal_card_id"], "s-nieuw")
        self.assertEqual(kort["kort_remt"]["zinnen"][0]["refs"][0]["kaart"], "VT-EIWIT")
        items = delen["ontwikkelingen"]["items"]
        self.assertEqual([(i["id"], i["ref"], i["naam"], i["kop"]) for i in items],
                         [("baseline:b1", "O1", "Opschaling precisiefermentatie", None), ("baseline:b2", "O2", "Tweede ontwikkeling", "Eta start.")])
        self.assertFalse(any(s["zinnen"] for s in items[0]["secties"]))
        tweede = {s["id"]: s for s in items[1]["secties"]}
        self.assertEqual(list(tweede), ["wat_het_is", "veranderd_nederland", "veranderd_elders", "helpt_remt", "partijen_innovaties", "opgave", "rvo"])
        self.assertEqual([z["text"] for z in tweede["veranderd_elders"]["zinnen"]], ["Eta start."])
        self.assertEqual([z["text"] for z in tweede["helpt_remt"]["zinnen"]], ["Eta mist geld."])
        self.assertEqual((tweede["rvo"]["label"], tweede["opgave"]["zinnen"]), ("interpretatie", []))
        voorgesteld = delen["onder_de_radar"]["items"][0]
        self.assertEqual((voorgesteld["id"], voorgesteld["naam"], [r["nr"] for r in voorgesteld["secties"][0]["zinnen"][0]["refs"]]),
                         ("baseline:zeta", "Zeta bouwt fabrieken", ["R1-2"]))
        self.assertEqual(delen["samenhang"]["zinnen"][0]["refs"][0]["kaart"], "VT-EIWIT")
        self.assertEqual(delen["wat_we_niet_zien"]["zinnen"], [{"text": "Het knelpunt is onbekend.", "refs": []}])
        self.assertEqual([(w["sectie"], w["text"], w["reden"]) for w in uit["weggelaten"]],
                         [("samenvatting", "Zonder bron.", "geen bekende verwijzing"),
                          ("kort_beweging", "Tweede zin.", "meer dan 1 zinnen"),
                          ("onder_de_radar R9", "Bestaat niet.", "onbekende ref"),
                          ("ontwikkelingen O9", "Verzonnen.", "onbekende ref"),
                          ("ontwikkelingen O2", "Dubbel.", "dubbele ref"),
                          ("ontwikkelingen ['O1']", "Lijst als sleutel.", "onbekende ref"),
                          ("ontwikkelingen O2 veranderd_elders", "Te veel.", "meer dan 1 zinnen"),
                          ("ontwikkelingen O2 opgave", "Losse zin.", "geen bekende verwijzing")])

    def test_een_antwoord_zonder_bronzin_is_ongeldig(self):
        for output in ({"kort_beweging": [{"text": "x", "refs": ["O1-1"]}]},
                       {"kop": "K", "kort_beweging": [{"text": "x", "refs": [1, "O7-1"]}], "wat_we_niet_zien": [{"text": "Onbekend.", "refs": []}]}):
            with self.subTest(output=output), self.assertRaises(TaalmodelFout):
                normaliseer_briefing(output, self.briefing, self.uitvoer)

    def test_het_schema_noemt_de_bekende_en_voorgestelde_ontwikkelingen_en_de_lengte(self):
        schema = briefing_lab.schema_briefing(self.uitvoer, self.briefing["model_invoer"])
        items = schema["properties"]["ontwikkelingen"]["items"]["properties"]
        self.assertEqual(items["ref"]["enum"], ["O1", "O2"])
        self.assertEqual(items["veranderd_elders"]["maxItems"], 1)
        self.assertEqual(schema["properties"]["onder_de_radar"]["items"]["properties"]["ref"]["enum"], ["R1"])
        self.assertEqual(schema["required"], ["kop", "samenvatting", "kort_nieuw", "kort_remt", "kort_beweging", "onder_de_radar", "ontwikkelingen",
                                              "beleid_periode", "samenhang", "wat_we_niet_zien"])
        self.assertNotIn("in_het_kort", schema["properties"])


class NietGezienTest(unittest.TestCase):
    def test_voor_de_lezer_stille_ontwikkelingen_beleid_zonder_toets_en_de_vaste_grenzen(self):
        kaart = opdracht()
        tekst = kaart["dieptes"][BRIEFING]["document"]["niet_gezien"]
        uit = briefing_lab.niet_gezien(kaart, ["Stille ontwikkeling"], beleid_getoetst=False)
        self.assertEqual(uit, ["Geen signaal in de periode: Stille ontwikkeling.", tekst["beleid"], *tekst["vast"]])
        self.assertEqual(briefing_lab.niet_gezien(kaart, []), list(tekst["vast"]), "zonder stille ontwikkeling alleen de vaste grenzen")


class Opslag:
    """Wat het Briefing-lab van de opslag gebruikt, in geheugen."""

    def __init__(self):
        self.runs = []

    def cards_by_id(self, ids):
        return {i: CARDS[i] for i in ids if i in CARDS}

    def signal_card_relations(self, ids):
        return {"pairs": []}

    def start_ai_run(self, table, run_id, frozen):
        self.runs.append({"run_id": run_id, "frozen": frozen, "status": "running", "created_at": datetime.now().isoformat()})

    def list_ai_runs(self, table, procedure, baseline_id):
        return [r for r in self.runs if r["frozen"]["procedure"]["procedure_key"] == procedure]

    def finish_ai_run(self, table, run_id, status, **velden):
        next(r for r in self.runs if r["run_id"] == run_id).update(status=str(status), **velden)

    def reserve_model_budget(self, amount):
        pass

    def settle_model_budget(self, *args, **kwargs):
        pass


class Plaatsingen:
    def __init__(self, rijen=()):
        self.rijen = list(rijen)

    def _relevant_rows(self):
        return self.rijen


class Overzicht:
    def __init__(self, followed, proposals=(), los=(), jev_transport=None):
        self.followed, self.proposals, self.placements = list(followed), list(proposals), Plaatsingen(los)
        self.jev_transport = jev_transport

    def overview(self):
        return {"followed": self.followed, "proposals": self.proposals}

    def _view(self, baseline_id):
        return next(v for v in [*self.followed, *self.proposals] if v["baseline_id"] == baseline_id)

    def bereid_voor(self, alleen):
        self.voorbereid = [*getattr(self, "voorbereid", []), list(alleen)]
        return {"model_calls": 0, "jev": False}


class BasisDocumentTest(unittest.TestCase):
    """Onderdeel 1 komt letterlijk uit de blokken van de ontwikkelkaart; de code zet het in het document."""

    BLOKKEN = [{"id": "definitie", "inhoud": {"object": "precisiefermentatie", "verandering": "van pilot naar fabriek"}},
               {"id": "beschrijving", "inhoud": {"peildatum": "2026-09-02", "signalen": 4, "secties": [
                   {"id": "wat", "kop": "Wat verandert", "zinnen": [{"zin": "Bedrijven bouwen fabrieken.", "signalen": [1]}]},
                   {"id": "in_nederland", "kop": "In Nederland", "zinnen": [{"zin": "Vivici bouwt.", "signalen": []}]}]}},
               {"id": "technologie", "inhoud": {"technologie": [{"id": "TF-07", "naam": "Precisiefermentatie", "mechanismen": [{"id": "BM-01", "naam": "Vervanging"}]}]}}]

    def test_object_verandering_stand_en_technologie_zonder_de_andere_secties(self):
        self.assertEqual(briefing_lab._basis_document(self.BLOKKEN),
                         {"object": "precisiefermentatie", "verandering": "van pilot naar fabriek", "peildatum": "2026-09-02", "signalen": 4,
                          "wat": ["Bedrijven bouwen fabrieken."], "technologie": [{"naam": "Precisiefermentatie", "mechanismen": ["Vervanging"]}]})

    def test_zonder_blokken_of_met_alleen_verwijzingen_is_er_geen_basis(self):
        self.assertIsNone(briefing_lab._basis_document([]))
        self.assertIsNone(briefing_lab._basis_document([{"id": "definitie", "zelfde_als": "O1"}, {"id": "nieuw", "inhoud": []}]))


class DuidingDocumentTest(unittest.TestCase):
    """Onderdeel 6 en 7 komen letterlijk uit de duiding in de ontwikkelkaart, met dezelfde verwijzingen als de modeltekst."""

    DUIDING = {"herkomst": "ai", "geschreven_op": "2026-10-30T06:00:00+00:00", "onderdelen": [
        {"id": "opgave", "kop": "Wat betekent dit voor de opgave?", "zinnen": [{"zin": "Het raakt de eiwittransitie.", "signaal_ids": ["s-nieuw", "s-weg"], "kaart": ["VT-EIWIT"]}]},
        {"id": "rvo", "kop": "Wat betekent dit voor RVO?", "label": "interpretatie", "zinnen": []}]}

    def test_zinnen_met_signaal_en_kaartverwijzing_koppen_en_herkomst(self):
        uit = briefing_lab._duiding_document(view(duiding=self.DUIDING), {"VT-EIWIT": "Eiwittransitie"})
        self.assertEqual((uit["herkomst"], uit["geschreven_op"]), ("ai", "2026-10-30T06:00:00+00:00"))
        self.assertEqual([(o["id"], o["kop"], o.get("label")) for o in uit["onderdelen"]],
                         [("opgave", "Wat betekent dit voor de opgave?", None), ("rvo", "Wat betekent dit voor RVO?", "interpretatie")])
        zin = uit["onderdelen"][0]["zinnen"][0]
        self.assertEqual(zin["text"], "Het raakt de eiwittransitie.")
        self.assertEqual([r.get("nr") for r in zin["refs"] if "nr" in r], ["s-nieuw"], "een signaal buiten de ontwikkeling valt weg")
        self.assertEqual(zin["refs"][0]["titel"], "Vivici opent fabriek")
        self.assertEqual(zin["refs"][-1], {"kaart": "VT-EIWIT", "tekst": "Eiwittransitie"})

    def test_zonder_duiding_of_zonder_zinnen_is_er_niets(self):
        self.assertIsNone(briefing_lab._duiding_document(view(), {}))
        self.assertIsNone(briefing_lab._duiding_document(view(duiding={"onderdelen": [{"id": "opgave", "kop": "x", "zinnen": []}]}), {}))


class KaartOnderdelenTest(unittest.TestCase):
    """In de kaart zet `aan` een onderdeel van de briefing aan of uit."""

    def kaart_met(self, uit: set[str]):
        return kaart_met(self, uit)

    def test_een_onderdeel_dat_uit_staat_staat_niet_in_het_schema_en_een_leeg_deel_valt_weg(self):
        kaart = self.kaart_met({"samenhang", "regeling", "kort_nieuw", "kort_remt", "kort_beweging"})
        schema = briefing_lab.schema_briefing(kaart["dieptes"][BRIEFING]["uitvoer"], {"ontwikkelingen": [], "onder_de_radar": []})
        self.assertEqual(schema["required"], ["kop", "samenvatting", "onder_de_radar", "ontwikkelingen", "beleid_periode", "wat_we_niet_zien"])
        self.assertNotIn("regeling", schema["properties"]["ontwikkelingen"]["items"]["properties"])
        self.assertNotIn("samenhang", standaard(kaart)["lengte"])

    def test_in_de_kaart_schrijft_het_model_onderdeel_1_niet_want_dat_komt_uit_de_ontwikkelkaart(self):
        secties = next(d for d in opdracht()["dieptes"][BRIEFING]["uitvoer"]["delen"] if d["id"] == "ontwikkelingen")["secties"]
        self.assertEqual([s["id"] for s in secties], ["veranderd_nederland", "veranderd_elders", "partijen_innovaties"],
                         "wat de ontwikkeling is, wat remt en wat zij betekent komen uit de ontwikkelkaart")
        document = opdracht()["dieptes"][BRIEFING]["document"]
        self.assertEqual(set(document["basis"]), {"stand_onbekend", "technologie", "mechanismen", "onderdeel"}, "geen kopje boven de beschrijving")
        self.assertIn(document["basis"]["onderdeel"], [s["id"] for s in secties], "de technologieregel staat onder een onderdeel dat aan staat")
        self.assertEqual(set(document["delen"]), {"kern", "gebeurde", "betekent"})
        self.assertEqual(set(document["duiding"]), {"eerst", "stand", "stand_mens", "onbekend"})
        self.assertEqual(document["duiding"]["eerst"], ["plek", "doelen"], "de kern staat direct onder de beschrijving")
        self.assertNotIn("data", document, "geen cijfers onder de kop van een ontwikkeling")

    def test_wat_we_niet_zien_blijft_aan(self):
        with self.assertRaises(KaartensetError):
            self.kaart_met({"wat_we_niet_zien"})


class DienstTest(unittest.TestCase):
    """De dienst van begin tot eind zonder database: keuze, omvang, één modelaanroep en het document bij de run."""

    PERIODE = {"van": "2026-01-01", "tot": "2026-12-31"}

    def setUp(self):
        self.enterContext(mock.patch.object(briefing_lab, "resolve_profile", return_value=dict(PROFILE)))
        stil = view(baseline_id="baseline:stil", title="Stille ontwikkeling",
                    signals=[{"signal_card_id": "x-1", "placement_status": "akkoord", "title": "Oud", "publisher": "q.nl", "published_at": "2025-03-01"}])
        self.opslag = Opslag()
        self.lab = BriefingLab(self.opslag, Overzicht([*VIEWS.values(), stil], [ZETA]), lambda frozen: model(frozen))

    def test_het_overzicht_geeft_alle_bekende_en_voorgestelde_ontwikkelingen_met_het_voorstel(self):
        data = self.lab.overzicht(**self.PERIODE)
        self.assertEqual([(b["baseline_id"], b["beweging"], b["voorstel_radar"], b["te_kiezen"]) for b in data["ontwikkelingen"]],
                         [("baseline:b1", "nieuw", True, True), ("baseline:b2", "nieuw", True, True), ("baseline:stil", "stil", False, False)])
        self.assertEqual([(v["baseline_id"], v["voorstel_radar"], v["aantallen"]["signalen"]) for v in data["voorgesteld"]], [("baseline:zeta", True, 2)])
        self.assertEqual(data["model_calls"], 0)
        self.assertEqual({b["baseline_id"]: b["nederland"] for b in data["ontwikkelingen"]},
                         {"baseline:b1": {"nederlands": 2, "totaal": 3}, "baseline:b2": {"nederlands": 0, "totaal": 1},
                          "baseline:stil": {"nederlands": 0, "totaal": 0}})

    def test_signalen_over_dezelfde_technologie_zonder_plaatsing_gaan_mee_in_overzicht_dossier_en_invoer(self):
        los = [{"signal_card_id": "los-1", "title": "Better Dairy krijgt GRAS", "publisher": "q.org", "url": "https://q.org/1",
                "published_at": "2026-09-20", "triage": {"outcome": "haakt_aan", "poort": poort(["TF-07"])}}]
        b1 = {**VIEWS["baseline:b1"], "innovatie": {"ids": ["TF-07"], "herkomst": "mens"}}
        lab = BriefingLab(self.opslag, Overzicht([b1, VIEWS["baseline:b2"]], los=los), lambda frozen: model(frozen))
        rij = next(b for b in lab.overzicht(**self.PERIODE)["ontwikkelingen"] if b["baseline_id"] == "baseline:b1")
        self.assertEqual((rij["aantallen"]["niet_geplaatst"], [s["signal_card_id"] for s in rij["niet_geplaatst"]]), (1, ["los-1"]))
        lab.followed._view = lambda baseline_id: b1
        blok = next(b for b in lab.dossier("baseline:b1", **self.PERIODE)["dossier"]["blokken"] if b["id"] == "niet_geplaatst")
        self.assertEqual([s["nr"] for s in blok["inhoud"]], ["L1"])
        lab.briefing(lab.plan(self.PERIODE))
        invoer = self.opslag.runs[0]["frozen"]["model_input"]["ontwikkelingen"][0]
        self.assertEqual([s["titel"] for s in next(b for b in invoer["blokken"] if b["id"] == "niet_geplaatst")["inhoud"]], ["Better Dairy krijgt GRAS"])

    def test_de_duiding_uit_de_ontwikkelkaart_staat_in_het_document_en_niet_in_het_schema_van_het_model(self):
        b1 = {**VIEWS["baseline:b1"], "duiding": DuidingDocumentTest.DUIDING}
        lab = BriefingLab(self.opslag, Overzicht([b1, VIEWS["baseline:b2"]]), lambda frozen: model(frozen))
        uit = lab.briefing(lab.plan(self.PERIODE))
        schema = self.opslag.runs[0]["frozen"]["schema"]
        velden = set(schema["properties"]["ontwikkelingen"]["items"]["properties"])
        self.assertFalse(velden & {"wat_het_is", "opgave", "rvo"}, f"het model schrijft onderdeel 1, 6 en 7 niet: {velden}")
        per_id = {o["id"]: o["duiding"] for o in uit["uitvoer"]["overzicht"]["ontwikkelingen"]}
        self.assertIsNone(per_id["baseline:b2"])
        zin = per_id["baseline:b1"]["onderdelen"][0]["zinnen"][0]
        self.assertEqual((zin["text"], zin["refs"][0]["nr"], zin["refs"][-1]["kaart"]), ("Het raakt de eiwittransitie.", "s-nieuw", "VT-EIWIT"))
        self.assertEqual(zin["refs"][-1]["tekst"], "Eiwittransitie", "de naam van de kaartverwijzing komt uit de invoer van de briefing")

    def test_het_document_toont_dezelfde_nederlandse_telling_als_het_dossier(self):
        uit = self.lab.briefing(self.lab.plan(self.PERIODE))
        invoer = {o["baseline_id"]: next(b for b in o["blokken"] if b["id"] == "nederland")["inhoud"]
                  for o in self.opslag.runs[0]["frozen"]["model_input"]["ontwikkelingen"]}
        document = {o["id"]: o["nederland"] for o in uit["uitvoer"]["overzicht"]["ontwikkelingen"]}
        self.assertEqual(document, {"baseline:b1": {"nederlands": 2, "totaal": 3}, "baseline:b2": {"nederlands": 0, "totaal": 1}})
        self.assertEqual({k: (v["nederlands"], v["totaal"]) for k, v in invoer.items()}, {k: (v["nederlands"], v["totaal"]) for k, v in document.items()})

    def test_met_een_opgave_alleen_de_ontwikkelingen_met_die_hoofdopgave_ook_in_het_document(self):
        eiwit = [{"deelopgave": "VT-EIWIT", "naam": "Eiwittransitie", "richting": "versterkt", "herkomst": "mens"}]
        b1 = {**VIEWS["baseline:b1"], "opgaven": eiwit}
        # Zonder opgaven geldt de deelopgave van het voorstel voor de kern: VT-BODEM valt onder LV-06, VT-EIWIT (Zeta) onder LV-01.
        b2 = {**VIEWS["baseline:b2"], "kern_voorstel": {**VIEWS["baseline:b2"]["kern_voorstel"], "deelopgave": "VT-BODEM"}}
        lab = BriefingLab(self.opslag, Overzicht([b1, b2], [ZETA]), lambda frozen: model(frozen))
        data = lab.overzicht(**self.PERIODE, opgave="LV-01")
        self.assertEqual(([b["baseline_id"] for b in data["ontwikkelingen"]], [b["baseline_id"] for b in data["voorgesteld"]], data["opgave"]),
                         (["baseline:b1"], ["baseline:zeta"], "LV-01"))
        self.assertEqual(next(o for o in data["opgaven"] if o["id"] == "LV-01"), {"id": "LV-01", "naam": "Duurzame landbouw en voedselzekerheid",
                                                                                    "bekend": 1, "onder_de_radar": 1})
        bodem = lab.overzicht(**self.PERIODE, opgave="LV-06")
        self.assertEqual(([b["baseline_id"] for b in bodem["ontwikkelingen"]], bodem["voorgesteld"]), (["baseline:b2"], []))
        self.assertEqual(len(lab.overzicht(**self.PERIODE)["ontwikkelingen"]), 2)
        uit = lab.briefing(lab.plan({**self.PERIODE, "opgave": "LV-01"}))
        self.assertEqual(uit["uitvoer"]["overzicht"]["opgave"], {"id": "LV-01", "naam": "Duurzame landbouw en voedselzekerheid"})
        self.assertEqual(self.opslag.runs[0]["frozen"]["opdracht"]["knoppen"]["opgave"], "LV-01")
        for fout in ("LV-99", "KE-02"):
            with self.subTest(opgave=fout), self.assertRaises(ValueError):
                lab.overzicht(**self.PERIODE, opgave=fout)

    def test_de_keuze_van_de_specialist_gaat_mee_in_de_invoer_de_run_en_het_document(self):
        uit = self.lab.briefing(self.lab.plan({**self.PERIODE, "ontwikkelingen": ["baseline:b2"], "voorgesteld": []}))
        run = self.opslag.runs[0]
        self.assertEqual([o["baseline_id"] for o in run["frozen"]["model_input"]["ontwikkelingen"]], ["baseline:b2"])
        self.assertEqual(run["frozen"]["model_input"]["onder_de_radar"], [])
        self.assertEqual(run["frozen"]["procedure"]["procedure_key"], briefing_lab.PROCEDURE_BRIEFING)
        keuze = run["frozen"]["opdracht"]["keuze"]
        self.assertEqual((keuze["ontwikkelingen"], keuze["voorgesteld"], keuze["door"]), (["baseline:b2"], [], "specialist"))
        self.assertEqual(keuze["anders"], {"ontwikkelingen": {"erbij": [], "eruit": [{"id": "baseline:b1", "naam": "Opschaling precisiefermentatie"}]},
                                           "voorgesteld": {"erbij": [], "eruit": [{"id": "baseline:zeta", "naam": "Zeta bouwt fabrieken"}]}})
        document = uit["uitvoer"]["overzicht"]
        self.assertEqual(run["result"]["overzicht"], document)
        self.assertEqual(document["keuze"], {"door": keuze["door"], "anders": keuze["anders"]})
        self.assertEqual([(o["ref"], o["titel"], o["beweging"], o["aantallen"]["signalen"]) for o in document["ontwikkelingen"]],
                         [("O1", "Tweede ontwikkeling", "nieuw", 1)])
        self.assertEqual([d["signal_card_id"] for d in document["ontwikkelingen"][0]["dragend"]], ["t-1"])
        self.assertIsNone(document["ontwikkelingen"][0]["basis"], "zonder definitie, beschrijving of technologie is er geen basis")
        self.assertIsNone(document["ontwikkelingen"][0]["duiding"], "zonder duiding in de ontwikkelkaart staat er niets")
        self.assertEqual((document["periode"], document["voorgesteld"]), (self.PERIODE, []))
        self.assertIn("Geen signaal in de periode: Stille ontwikkeling.", document["niet_gezien"])

    def test_de_briefing_schrijft_met_de_stijl_uit_de_kaart_in_plaats_van_de_algemene_schrijfregels(self):
        self.lab.briefing(self.lab.plan(self.PERIODE))
        stijl = opdracht()["dieptes"][BRIEFING]["stijl"]
        prompt = OpenRouterTransport._system_prompt(self.opslag.runs[0]["frozen"])
        self.assertIn(stijl, prompt)
        self.assertNotIn(WRITING_RULES, prompt)

    def test_zonder_keuze_schrijft_het_model_over_het_voorstel_van_de_radar(self):
        self.lab.briefing(self.lab.plan(self.PERIODE))
        opdracht_run = self.opslag.runs[0]["frozen"]["opdracht"]
        self.assertEqual((opdracht_run["keuze"]["door"], opdracht_run["keuze"]["voorgesteld"]), ("radar", ["baseline:zeta"]))
        voorgesteld = self.opslag.runs[0]["result"]["overzicht"]["voorgesteld"][0]
        self.assertEqual((voorgesteld["ref"], voorgesteld["titel"], voorgesteld["aantallen"]["signalen"]), ("R1", "Zeta bouwt fabrieken", 2))
        self.assertEqual([s["titel"] for s in self.opslag.runs[0]["frozen"]["model_input"]["onder_de_radar"][0]["signalen"]],
                         ["Zeta haalt geld op", "Zeta bouwt"])

    def test_maak_briefing_bereidt_eerst_de_gekozen_ontwikkelingen_voor_en_schrijft_dan_in_vier_stappen(self):
        stappen = []
        payload = {**self.PERIODE, "ontwikkelingen": ["baseline:b2"], "voorgesteld": []}
        uit = self.lab.maak(payload, self.lab.plan(payload), lambda done, total: stappen.append((done, total)))
        self.assertEqual(self.lab.followed.voorbereid, [["baseline:b2"]])
        self.assertEqual(stappen, [(1, 4), (2, 4), (3, 4), (4, 4)])
        self.assertEqual((uit["voorbereid"], uit["beleid"], len(self.opslag.runs)), ({"model_calls": 0, "jev": False}, {"model_calls": 0, "gehouden": 0}, 1))

    def test_gaf_jev_nieuwe_antwoorden_dan_bouwt_maak_het_plan_opnieuw(self):
        plannen = []
        echt = self.lab.plan
        self.lab.plan = lambda payload, getoetst=None: plannen.append(payload) or echt(payload, getoetst)
        self.lab.followed.bereid_voor = lambda alleen: {"model_calls": 2, "jev": True}
        self.lab.maak(self.PERIODE, echt(self.PERIODE))
        self.assertEqual(plannen, [self.PERIODE])

    def test_maak_briefing_laat_jev_het_beleid_in_de_periode_toetsen_en_houdt_wat_beleid_is(self):
        regels = [{"signal_card_id": i, "title": titel, "publisher": "q.eu", "url": f"https://q.eu/{i}", "published_at": datum, "region": {"scope": scope},
                   "events": [{"type": "regulatory", "change": "x", "status": "announced"}], "triage": {"outcome": "haakt_aan", "poort": poort([])}}
                  for i, titel, datum, scope in (("eu-1", "EFSA stelt prioriteiten", "2026-10-13", "europa"),
                                                 ("nl-1", "Kabinet verlengt regeling proeverijen", "2026-09-30", "nl"),
                                                 ("x-9", "Opalia verkoopt melk", "2026-10-20", "wereld"))]
        vragen = []

        def jev(frozen):
            vragen.append(frozen["request"]["state"]["signalen"])
            return {"answers": {"beleid_1": {"type": "noul", "noul": 0.95}, "beleid_2": {"type": "noul", "noul": 0.9},
                                "beleid_3": {"type": "noul", "noul": 0.1}}, "usage": {"input_tokens": 500}, "model": "jev-test"}
        lab = BriefingLab(self.opslag, Overzicht(list(VIEWS.values()), [ZETA], los=regels, jev_transport=jev), lambda frozen: model(frozen))
        self.assertEqual(lab.overzicht(**self.PERIODE)["beleid"], {"kandidaten": 3})
        voor = lab.plan(self.PERIODE)
        self.assertEqual((voor.invoer["model_invoer"]["beleid_in_de_periode"], voor.document["beleid"]["getoetst"]), ([], False))
        self.assertIn(opdracht()["dieptes"][BRIEFING]["document"]["niet_gezien"]["beleid"], voor.document["niet_gezien"])
        uit = lab.maak(self.PERIODE, voor)
        self.assertEqual([[s["id"] for s in v] for v in vragen], [["nl-1", "eu-1", "x-9"]])
        run = self.opslag.runs[0]
        self.assertEqual([(b["nr"], b["titel"]) for b in run["frozen"]["model_input"]["beleid_in_de_periode"]],
                         [("B1", "Kabinet verlengt regeling proeverijen"), ("B2", "EFSA stelt prioriteiten")])
        self.assertEqual(run["frozen"]["opdracht"]["beleid"]["kansen"], {"nl-1": 0.95, "eu-1": 0.9, "x-9": 0.1})
        beleid = uit["uitvoer"]["overzicht"]["beleid"]
        self.assertEqual((beleid["getoetst"], beleid["gehouden"], [k["mee"] for k in beleid["kandidaten"]]), (True, 2, [True, True, False]))
        self.assertEqual(uit["beleid"], {"model_calls": 1, "gehouden": 2})

    def test_eerdere_briefings_tonen_ook_de_runs_van_de_vorige_procedure_nieuwste_eerst(self):
        self.opslag.runs.append({"run_id": "vorige", "created_at": "2026-10-20T10:00:00", "status": "succeeded",
                                 "frozen": {"procedure": {"procedure_key": briefing_lab.EERDERE_BRIEFINGS[0]}}})
        self.lab.briefing(self.lab.plan(self.PERIODE))
        self.assertEqual([r["run_id"] for r in self.lab.briefing_kaart()["runs"]], [self.opslag.runs[-1]["run_id"], "vorige"])

    def test_een_foute_keuze_of_een_te_grote_invoer_stopt_voor_er_iets_start(self):
        for fout in ({"ontwikkelingen": ["baseline:stil"]}, {"ontwikkelingen": ["baseline:onbekend"]}, {"ontwikkelingen": []},
                     {"voorgesteld": ["baseline:onbekend"]}, {"van": "1990-01-01", "tot": "1990-01-31"}):
            with self.subTest(fout=fout), self.assertRaises(ValueError):
                self.lab.plan({**self.PERIODE, **fout})
        schatting = self.lab.schatting(self.PERIODE)
        self.assertEqual((schatting["grens"], schatting["model_calls"]), (PROFILE["max_input_tokens"], 0))
        self.assertGreater(schatting["invoer_tokens"], 1000)
        with mock.patch.object(briefing_lab, "resolve_profile", return_value={**PROFILE, "max_input_tokens": 1000}):
            # Het profiel zit in de invoer; de schatting onder dit profiel is wat de melding noemt.
            klein = self.lab.schatting(self.PERIODE)["invoer_tokens"]
            with self.assertRaisesRegex(ValueError, f"circa {briefing_lab._getal(klein)} tokens bij een grens van 1.000"):
                self.lab.plan(self.PERIODE)
        self.assertEqual(self.opslag.runs, [])


def schrijvend_model(frozen):
    """Antwoordt met het eerste signaalnummer en de deelopgave uit het dossier, plus één verzonnen nummer."""
    gebeurtenissen = next(b for b in frozen["model_input"]["blokken"] if b["id"] == "gebeurtenissen")["inhoud"]
    nr = gebeurtenissen[0]["nr"]
    content = {"kop": "Fermentatie schaalt op.", "wat_er_gebeurt": [{"text": "Alpha opent een fabriek.", "refs": [nr, 999]}],
               "partijen": [], "betekenis_voor_opgave": [{"text": "Mogelijk meer alternatief eiwit.", "refs": ["VT-EIWIT"]}],
               "beleid": [], "impact_op_rvo": [], "onzeker": ["Consumptie onbekend."]}
    return {"content": json.dumps(content), "usage": {"input_tokens": 1200, "output_tokens": 300}}


def briefing_model(frozen):
    """Antwoordt met een samenvatting op het eerste signaal van de eerste ontwikkeling, en een zin met een verzonnen nummer."""
    eerste = frozen["model_input"]["ontwikkelingen"][0]
    nr = f"{eerste['ref']}-1"
    content = {"kop": "Fermentatie schaalt op.", "samenvatting": [{"text": "Alpha schaalt op.", "refs": [nr]}, {"text": "Verzonnen.", "refs": ["O9-9"]}],
               "ontwikkelingen": [{"ref": eerste["ref"], "kop": "Alpha bouwt.", "veranderd_elders": [{"text": "Alpha bouwt.", "refs": [nr]}]}],
               "onder_de_radar": [], "samenhang": [], "wat_we_niet_zien": []}
    return {"content": json.dumps(content), "usage": {"input_tokens": 9000, "output_tokens": 600}}


def model(frozen):
    return (briefing_model if frozen["schema_version"] == briefing_lab.PROCEDURE_BRIEFING else schrijvend_model)(frozen)


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class BriefingLabPostgreSQLTest(unittest.TestCase):
    TEXTS = {**placement_tests.PlacementPostgreSQLTest.TEXTS,
             "s6": "Zeta breidt fermentatie van zuiveleiwit uit in Wageningen.",
             "s7": "Eta start fermentatie van eiwit in Eindhoven."}
    setUp = placement_tests.PlacementPostgreSQLTest.setUp
    new_store = placement_tests.PlacementPostgreSQLTest.new_store
    drop = placement_tests.PlacementPostgreSQLTest.drop

    def gevolgd(self):
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model)
        service.propose()
        voorstel = service.overview()["proposals"][0]
        met_poort(self.store)
        service.validate(voorstel["baseline_id"], {})
        return voorstel["baseline_id"]

    def request(self, server, method, path, body=None):
        connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
        connection.request(method, path, body=json.dumps(body) if body is not None else None, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, json.loads(data) if response.getheader("Content-Type", "").startswith("application/json") else data

    def wacht(self, server, job_id):
        for _ in range(100):
            job = self.request(server, "GET", f"/api/research/jobs/{job_id}")[1]
            if job["status"] in {"succeeded", "failed"}:
                return job
            time.sleep(0.05)
        return job

    def test_pagina_dossier_schrijven_en_runs_via_de_server(self):
        baseline_id = self.gevolgd()
        self.enterContext(mock.patch.object(briefing_lab, "resolve_profile", return_value=dict(PROFILE)))
        app = RadarApplication(self.store.config, store=self.store, model_transport=model)
        server = app.create_server()
        Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        status, html = self.request(server, "GET", "/briefing")
        self.assertEqual(status, 200)
        self.assertIn(b'<script src="/briefing.js"></script>', html)
        self.assertEqual(html.count(b'<script src="/public-access.js"></script>'), 1, "de openbare link zet de publieke transport aan")
        self.assertEqual(self.request(server, "GET", "/briefing.js")[0], 200)
        self.assertEqual(self.request(server, "GET", "/briefing-lab")[1], html, "het oude adres toont dezelfde pagina")
        for route in ("/briefing", "/briefing.js"):
            connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
            connection.request("GET", route)
            response = connection.getresponse()
            response.read()
            connection.close()
            self.assertEqual(response.getheader("Cache-Control"), "no-cache", f"{route}: na een uitrol haalt de browser de nieuwe versie")

        status, data = self.request(server, "GET", f"/api/research/briefing-lab/{baseline_id}/dossier")
        self.assertEqual((status, data["model_calls"]), (200, 0))
        self.assertEqual(list(data["dieptes"]), list(per_ontwikkeling(opdracht())))
        self.assertEqual(data["dieptes"]["overzicht"]["instructie"], opdracht()["dieptes"]["overzicht"]["instructie"])
        self.assertEqual(blok(data["dossier"], "gebeurtenissen")["herkomst"], "code")
        self.assertIsNone(data["dossier"]["periode"])

        periode = "van=2000-01-01&tot=2100-01-01"
        status, data = self.request(server, "GET", f"/api/research/briefing-lab/{baseline_id}/dossier?{periode}")
        self.assertEqual((status, data["dossier"]["periode"]), (200, {"van": "2000-01-01", "tot": "2100-01-01"}))
        status, data = self.request(server, "GET", f"/api/research/briefing-lab/overzicht?{periode}")
        self.assertEqual((status, data["model_calls"], data["periode"]), (200, 0, {"van": "2000-01-01", "tot": "2100-01-01"}))
        self.assertEqual([b["baseline_id"] for b in data["bekend"]], [baseline_id])
        self.assertEqual(len(data["keuzelogica"]), len(opdracht()["selectie"]["keuzelogica"]))
        self.assertEqual(self.request(server, "GET", "/api/research/briefing-lab/overzicht?van=gisteren")[0], 400)
        self.assertEqual(self.request(server, "GET", "/api/research/briefing-lab/overzicht?dagen=3")[0], 400)

        status, data = self.request(server, "POST", f"/api/research/briefing-lab/{baseline_id}/schrijf", {"onbekend": 1})
        self.assertEqual(status, 400)
        self.assertEqual(self.request(server, "POST", f"/api/research/briefing-lab/{baseline_id}/schrijf", {"diepte": "diep"})[0], 400)
        self.assertEqual(self.request(server, "POST", f"/api/research/briefing-lab/{baseline_id}/schrijf", {"van": "2026-10-22", "tot": "2026-10-21"})[0], 400)
        status, started = self.request(server, "POST", f"/api/research/briefing-lab/{baseline_id}/schrijf", {"diepte": "verdieping", "instructie": "Schrijf kort.",
                                                                                                    "van": "2000-01-01", "tot": "2100-01-01"})
        self.assertEqual((status, started["status"]), (202, "queued"))
        job = self.wacht(server, started["job_id"])
        self.assertEqual(job["status"], "succeeded", job.get("error"))
        uitvoer = job["result"]["uitvoer"]
        self.assertEqual(uitvoer["secties"][0]["zinnen"][0]["refs"][0]["nr"], 1)
        self.assertEqual(len(uitvoer["secties"][0]["zinnen"][0]["refs"]), 1)

        status, data = self.request(server, "GET", f"/api/research/briefing-lab/{baseline_id}/runs")
        self.assertEqual(status, 200)
        run = data["runs"][0]
        self.assertEqual((run["status"], run["instructie"], run["opdracht"]["herkomst"], run["opdracht"]["diepte"], run["model_id"]),
                         ("succeeded", "Schrijf kort.", "aangepast", "verdieping", PROFILE["model_id"]))
        self.assertEqual(run["result"], uitvoer)
        self.assertEqual(run["opdracht"]["periode"], {"van": "2000-01-01", "tot": "2100-01-01"})
        self.assertIsNotNone(run["cost_eur"])
        self.assertEqual(self.request(server, "GET", "/api/research/briefing-lab/baseline:anders/runs")[1]["runs"], [])

        pad = "/api/research/briefing-lab/briefing"
        status, data = self.request(server, "GET", pad)
        self.assertEqual((status, data["runs"], data["standaard"], data["model_calls"]), (200, [], standaard(opdracht()), 0))
        self.assertEqual((data["pagina"], data["beweging"]), (opdracht()["dieptes"][BRIEFING]["pagina"], opdracht()["selectie"]["beweging"]))
        for fout in ({"lengte": {"kort_beweging": -1}}, {"blokken": ["onbekend"]}, {"instructie": "x" * (briefing_lab.MAX_INSTRUCTIE + 1)},
                     {"diepte": "briefing"}, {"van": "1990-01-01", "tot": "1990-01-31"}, {"van": "2000-01-01", "ontwikkelingen": ["baseline:anders"]},
                     {"van": "2000-01-01", "ontwikkelingen": [baseline_id, baseline_id]}, {"van": "2000-01-01", "voorgesteld": ["baseline:anders"]}):
            self.assertEqual(self.request(server, "POST", pad, fout)[0], 400, fout)
        self.assertEqual(self.request(server, "GET", pad)[1]["runs"], [])
        status, schatting = self.request(server, "POST", f"{pad}/schatting", {"van": "2000-01-01", "tot": "2100-01-01"})
        self.assertEqual((status, schatting["grens"], schatting["model_calls"]), (200, PROFILE["max_input_tokens"], 0))
        self.assertGreater(schatting["invoer_tokens"], 0)
        self.assertEqual(self.request(server, "POST", f"{pad}/schatting", {"ontwikkelingen": "alles"})[0], 400)
        knop = {"van": "2000-01-01", "tot": "2100-01-01", "blokken": ["gebeurtenissen", "impact"], "lengte": {"samenhang": 1}, "signalen": 2,
                "ontwikkelingen": [baseline_id], "voorgesteld": []}
        status, started = self.request(server, "POST", pad, knop)
        self.assertEqual((status, started["status"]), (202, "queued"))
        job = self.wacht(server, started["job_id"])
        self.assertEqual(job["status"], "succeeded", job.get("error"))
        uitvoer = job["result"]["uitvoer"]
        samenvatting = next(d for d in uitvoer["delen"] if d["id"] == "samenvatting")
        self.assertEqual([z["text"] for z in samenvatting["zinnen"]], ["Alpha schaalt op."])
        self.assertNotIn("in_het_kort", [d["id"] for d in uitvoer["delen"]])
        self.assertEqual([o["id"] for o in uitvoer["overzicht"]["ontwikkelingen"]], [baseline_id])
        self.assertEqual(uitvoer["weggelaten"][0]["text"], "Verzonnen.")
        run = self.request(server, "GET", pad)[1]["runs"][0]
        std = standaard(opdracht())
        self.assertEqual((run["status"], run["opdracht"]["diepte"], run["opdracht"]["periode"], run["result"]),
                         ("succeeded", BRIEFING, {"van": "2000-01-01", "tot": "2100-01-01"}, uitvoer))
        self.assertEqual(run["opdracht"]["knoppen"], {"opgave": None, "blokken": ["gebeurtenissen", "impact"], "lengte": {**std["lengte"], "samenhang": 1}, "signalen": 2,
                                                      "bronfragmenten": std["bronfragmenten"]})
        self.assertEqual(run["opdracht"]["afwijkend"], {"blokken_uit": [b for b in std["blokken"] if b not in ("gebeurtenissen", "impact")],
                                                        "lengte": {"samenhang": 1}, "signalen": 2})
        self.assertEqual(run["opdracht"]["keuze"]["ontwikkelingen"], [baseline_id])
        self.assertEqual(run["instructie"], std["instructie"])
        self.assertNotIn(run["run_id"], [r["run_id"] for r in self.request(server, "GET", f"/api/research/briefing-lab/{baseline_id}/runs")[1]["runs"]])

    def test_zonder_taalmodel_wordt_de_run_niet_geschreven(self):
        baseline_id = self.gevolgd()
        self.enterContext(mock.patch.object(briefing_lab, "resolve_profile", return_value=dict(PROFILE)))
        placements = SignalPlacementService(self.store, None)
        lab = BriefingLab(self.store, FollowedDevelopments(self.store, placements, None), None)
        with self.assertRaises(TaalmodelFout):
            lab.schrijf(baseline_id)
        self.assertEqual(lab.runs(baseline_id)["runs"][0]["status"], "invalid")


if __name__ == "__main__":
    unittest.main()
