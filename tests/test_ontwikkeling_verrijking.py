"""Stap 2 van Ontwikkelingen als kaart en dossier: fasevoorstel (code), beschrijving (AI), score per bak en opgaven (Jev).

Het eerste deel draait zonder database op de pure functies. Het tweede deel draait de echte service tegen een
tijdelijke PostgreSQL en toetst dat AI-uitkomsten versies zijn die de mens kan bevestigen of aanpassen.
"""

from __future__ import annotations

import os
import unittest
from datetime import date
from uuid import uuid4

from src.radar_app.ontwikkelingen import bakscore, beleid_jev, beschrijving, briefing_jev, fase_voorstel as fv, feiten as feitenmodule, opgaven_jev
from src.radar_app.kaart_context import huidige_kaartenset
from src.radar_app.ontwikkelingen.kern import kaart, kern_of, oordeel_opgave, opgave, opgaven_of
from src.radar_app.ontwikkelingen.richting import deelopgave_overzicht
from src.radar_app.ontwikkelingen.ontwikkeling import FollowedDevelopments
from src.radar_app.ontwikkelingen.plaatsing import SignalPlacementService
from src.radar_app.taalmodel import TaalmodelFout
from src.radar_app.signal_triage import TRIAGE_PROCEDURE_VERSION
from src.radar_app.triage_regel import TRIAGE_CATALOG_VERSION

import test_plaatsing as placement_tests
from fakes import Budget, FakeJev, choice, met_poort, noul
from test_ontwikkeling import fake_baseline_model


def signaal(card_id: str, publisher: str, datum: str | None, status: str = "akkoord") -> dict:
    return {"signal_card_id": card_id, "publisher": publisher, "published_at": datum, "placement_status": status}


def triage(fase: str | None, kans: float = 0.8, deelopgaven: tuple[str, ...] = ("VT-EIWIT",)) -> dict:
    return {"matched_ids": list(deelopgaven), "poort": {"fase": fase, "fase_kans": kans if fase else None}}


class FaseVoorstelTest(unittest.TestCase):
    def test_meerderheid_van_de_signalen_bepaalt_kant_pad_en_fase(self):
        punten = [signaal(f"s{i}", f"bron{i % 2}.nl", f"2026-09-0{i}") for i in range(1, 6)]
        stemmen = {"s1": triage("versnellen"), "s2": triage("versnellen"), "s3": triage("emergentie"), "s4": triage("versnellen"),
                   "s5": triage("destabiliseren")}
        plek = fv.plek_voorstel("VT-EIWIT", punten, stemmen, onderdeel="consumptie")
        self.assertEqual((plek["kant"], plek["pad"], plek["fase"], plek["herkomst"]), ("opbouw", "PAD-03", "versnellen", "voorstel"))
        self.assertIsNone(fv.plek_voorstel("VT-EIWIT", punten, stemmen)["pad"], "zonder onderdeel geen pad")
        self.assertEqual(plek["basis"], {"stemmen": {"versnellen": 3, "emergentie": 1, "destabiliseren": 1}, "signalen": 5, "akkoord": 5,
                                         "bronnen": 2, "zonder_fase": 0})
        # Eén signaal met een late fase tilt de ontwikkeling niet op.
        stemmen["s3"] = triage("institutionaliseren")
        self.assertEqual(fv.plek_voorstel("VT-EIWIT", punten, stemmen)["fase"], "versnellen")

    def test_afbouw_krijgt_het_afbouwpad_van_het_onderdeel(self):
        punten = [signaal(f"s{i}", f"bron{i}.nl", f"2026-09-0{i}") for i in range(1, 4)]
        stemmen = {c: triage("destabiliseren", deelopgaven=("VT-VERDIEN-LT",)) for c in ("s1", "s2", "s3")}
        plek = fv.plek_voorstel("VT-VERDIEN-LT", punten, stemmen, onderdeel="keten")
        self.assertEqual((plek["kant"], plek["pad"], plek["fase"]), ("afbouw", "PAD-06", "destabiliseren"))
        self.assertEqual(fv.plek_voorstel("VT-VERDIEN-LT", punten, stemmen, onderdeel="productie")["pad"], "PAD-02")

    def test_te_weinig_bewijs_of_gelijke_stand_geeft_geen_fase(self):
        punten = [signaal(f"s{i}", "bron.nl", f"2026-09-0{i}") for i in range(1, 5)]
        stemmen = {c: triage("versnellen") for c in ("s1", "s2", "s3", "s4")}
        self.assertIsNone(fv.plek_voorstel("VT-EIWIT", punten, stemmen)["fase"], "één bron is te weinig")
        punten = [signaal(f"s{i}", f"bron{i}.nl", f"2026-09-0{i}") for i in range(1, 5)]
        stemmen.update(s1=triage(None), s2=triage("versnellen", kans=0.3), s3=triage("niet_te_zeggen"))
        plek = fv.plek_voorstel("VT-EIWIT", punten, stemmen)
        self.assertEqual((plek["fase"], plek["basis"]["signalen"], plek["basis"]["zonder_fase"]), (None, 1, 3))
        gelijk = {"s1": triage("versnellen"), "s2": triage("versnellen"), "s3": triage("afbreken"), "s4": triage("afbreken")}
        self.assertIsNone(fv.plek_voorstel("VT-EIWIT", punten, gelijk)["kant"])
        anders = {c: triage("versnellen", deelopgaven=("VT-GEZOND",)) for c in ("s1", "s2", "s3", "s4")}
        self.assertEqual(fv.plek_voorstel("VT-EIWIT", punten, anders)["basis"]["signalen"], 0, "alleen signalen die de deelopgave raken")

    def test_alleen_de_nieuwste_stemmen_tellen(self):
        oud = [signaal(f"o{i}", f"bron{i}.nl", f"2025-01-{i:02d}") for i in range(1, 13)]
        nieuw = [signaal(f"n{i}", f"bron{i}.nl", f"2026-09-{i:02d}") for i in range(1, 13)]
        stemmen = {**{p["signal_card_id"]: triage("experimenteren") for p in oud}, **{p["signal_card_id"]: triage("emergentie") for p in nieuw}}
        plek = fv.plek_voorstel("VT-EIWIT", oud + nieuw, stemmen)
        self.assertEqual((plek["fase"], plek["basis"]["signalen"]), ("emergentie", fv.RECENT))

    def test_tot_een_datum_toont_waar_de_ontwikkeling_toen_stond(self):
        oud = [signaal(f"o{i}", f"bron{i}.nl", f"2026-05-{i:02d}") for i in range(1, 4)]
        nieuw = [signaal(f"n{i}", f"bron{i}.nl", f"2026-09-{i:02d}") for i in range(1, 4)]
        zonder_datum = [signaal("x", "bron.nl", None)]
        stemmen = {**{p["signal_card_id"]: triage("experimenteren") for p in oud}, **{p["signal_card_id"]: triage("versnellen") for p in nieuw + zonder_datum}}
        punten = oud + nieuw + zonder_datum
        self.assertEqual(fv.plek_voorstel("VT-EIWIT", punten, stemmen)["fase"], "versnellen")
        toen = fv.plek_voorstel("VT-EIWIT", punten, stemmen, date(2026, 6, 30))
        self.assertEqual((toen["fase"], toen["basis"]["signalen"]), ("experimenteren", 3))


class BeschrijvingTest(unittest.TestCase):
    def test_de_invoer_zet_nederland_eerst_dan_europa_en_geeft_de_regio_mee(self):
        signalen = [{"signal_card_id": f"s{n}", "placement_status": "akkoord", "published_at": f"2026-09-0{n}", "regio": regio}
                    for n, regio in ((1, "nl"), (2, "wereld"), (3, "europa"), (4, None), (5, "nl"))]
        invoer = beschrijving.model_input_voor({"signals": signalen}, {})
        self.assertEqual([(s["id"], s["regio"]) for s in invoer["signalen"]],
                         [("s5", "nl"), ("s1", "nl"), ("s3", "europa"), ("s2", "wereld"), ("s4", "onbekend")])
        self.assertEqual([sleutel for sleutel, _kop in beschrijving.SECTIES][:4], ["wat", "in_nederland", "in_europa", "elders"])
        self.assertLessEqual(beschrijving.MAX_PER_SECTIE["elders"], 2, "de wereld is context: hoogstens twee zinnen")

    def test_alleen_zinnen_met_bekende_bron_blijven_en_twee_is_het_minimum(self):
        uit = beschrijving.normalise_beschrijving({"wat": [{"zin": "A.", "signaal_ids": ["s1"]}, {"zin": "B.", "signaal_ids": ["x"]}],
                                                   "in_nederland": [{"zin": "C.", "signaal_ids": ["s2", "s1", "s1"]}], "hoe_ver": [], "cijfers": [{"zin": "D.", "signaal_ids": []}],
                                                   "tegenbewijs": [{"zin": "T.", "signaal_ids": ["s2"]}], "onbekend": ["Volumes.", 3]}, {"s1", "s2"})
        self.assertEqual([z["zin"] for z in uit["zinnen"]], ["A.", "C."])
        self.assertEqual([(sec["id"], len(sec["zinnen"])) for sec in uit["secties"]], [("wat", 1), ("in_nederland", 1)])
        self.assertEqual(uit["zinnen"][1]["signaal_ids"], ["s1", "s2"])
        self.assertEqual((len(uit["tegenbewijs"]), uit["onbekend"]), (1, ["Volumes."]))
        # Het oude platte antwoord blijft leesbaar.
        oud = beschrijving.normalise_beschrijving({"beschrijving": [{"zin": "A.", "signaal_ids": ["s1"]}, {"zin": "C.", "signaal_ids": ["s2"]}]}, {"s1", "s2"})
        self.assertEqual((len(oud["zinnen"]), oud["secties"][0]["id"]), (2, "wat"))
        with self.assertRaises(TaalmodelFout):
            beschrijving.normalise_beschrijving({"wat": [{"zin": "A.", "signaal_ids": ["s1"]}]}, {"s1"})
        with self.assertRaises(TaalmodelFout):
            beschrijving.normalise_beschrijving("tekst", {"s1"})

    def test_menselijke_beschrijving_uit_tekst_of_zinnen(self):
        mens = beschrijving.menselijke_beschrijving("Eerste zin.\n\nTweede zin.", {"s1"})
        self.assertEqual(([z["zin"] for z in mens["zinnen"]], mens["herkomst"]), (["Eerste zin.", "Tweede zin."], "mens"))
        mens = beschrijving.menselijke_beschrijving({"zinnen": [{"zin": "Zin.", "signaal_ids": ["s1", "weg"]}]}, {"s1"})
        self.assertEqual(mens["zinnen"][0]["signaal_ids"], ["s1"])
        self.assertIsNone(beschrijving.menselijke_beschrijving(None, set()))
        with self.assertRaises(ValueError):
            beschrijving.menselijke_beschrijving("   ", set())
        with self.assertRaises(ValueError):
            beschrijving.menselijke_beschrijving(3, set())


def ontwikkeling(per_deelopgave, opgaven=(), afgewezen=(), signalen=4, jev=None):
    """Een ontwikkeling zoals het overzicht haar geeft, met alleen wat de opgaventoets leest."""
    return {"baseline_id": "b1", "title": "Fermentatie-eiwit", "change_sentence": "Meer fabrieken.", "demo": False,
            "signals": [{"signal_card_id": f"s{n}", "placement_status": "akkoord", "title": f"S{n}", "passage": "p"} for n in range(signalen)],
            "per_deelopgave": per_deelopgave, "opgaven": list(opgaven), "opgaven_afgewezen": list(afgewezen), "opgaven_jev": jev}


class RaaktJev:
    """Nep-Jev die per deelopgave een vaste kans en richting geeft."""

    def __init__(self, kansen, richtingen):
        self.kansen, self.richtingen, self.requests = kansen, richtingen, []

    def __call__(self, frozen):
        request = frozen["request"]
        self.requests.append(request)
        answers = {}
        for question_id, question in request["questions"].items():
            soort, deel = question_id.split("_", 1)
            answers[question_id] = noul(self.kansen[deel]) if soort == "raakt" else choice(self.richtingen.get(deel, "onbekend"), list(question["criteria"]))
        return {"model": "typesafe/jev-1.13", "usage": {"input_tokens": 1000, "output_tokens": 0}, "answers": answers}


class OpgavenTest(unittest.TestCase):
    def test_kandidaten_komen_uit_de_triagelabels_met_een_minimum_en_zonder_menselijk_besluit(self):
        per = {"VT-EIWIT": 5, "VT-ZEKERHEID": 2, "VT-GEZOND": 1, "VT-VERSPILLING": 3}
        self.assertEqual(opgaven_jev.kandidaten(per, set()), ["VT-EIWIT", "VT-VERSPILLING", "VT-ZEKERHEID"])
        self.assertEqual(opgaven_jev.kandidaten(per, {"VT-EIWIT", "VT-ZEKERHEID"}), ["VT-VERSPILLING"])

    def test_vragen_per_kandidaat_met_betekenis_en_criteria_uit_de_kaart(self):
        k = kaart()
        vragen = opgaven_jev.opgaven_questions(["VT-EIWIT", "VT-ZEKERHEID"], k)
        self.assertEqual(set(vragen), {"raakt_VT-EIWIT", "richting_VT-EIWIT", "raakt_VT-ZEKERHEID", "richting_VT-ZEKERHEID"})
        eiwit = k["deelopgaven"]["VT-EIWIT"]
        self.assertEqual(vragen["raakt_VT-EIWIT"]["type"], "noul")
        self.assertIn(eiwit["betekenis"], vragen["raakt_VT-EIWIT"]["instructions"])
        self.assertIn(eiwit["opgave_betekenis"], vragen["raakt_VT-EIWIT"]["instructions"])
        self.assertIn(eiwit["transitie_betekenis"], vragen["raakt_VT-EIWIT"]["instructions"])
        self.assertTrue(eiwit["opgave_betekenis"].startswith("Voedselzekerheid borgen"))
        self.assertIn(eiwit["ja_als"], vragen["raakt_VT-EIWIT"]["criteria"]["true"])
        self.assertIn(eiwit["nee_als"], vragen["raakt_VT-EIWIT"]["criteria"]["false"])
        self.assertEqual(set(vragen["richting_VT-EIWIT"]["criteria"]), {"versterkt", "remt", "gemengd", "onbekend"})

    def test_jev_antwoorden_worden_opgaven_met_kans_en_richting_boven_de_drempel(self):
        jev = RaaktJev({"VT-EIWIT": 0.82, "VT-ZEKERHEID": 0.6, "VT-VERSPILLING": 0.3}, {"VT-EIWIT": "versterkt", "VT-ZEKERHEID": "remt"})
        uit = opgaven_jev.bepaal_opgaven(jev, Budget(), ontwikkeling({"VT-EIWIT": 4, "VT-ZEKERHEID": 2, "VT-VERSPILLING": 3}))
        self.assertEqual(len(jev.requests), 1, "één Jev-aanroep per ontwikkeling")
        self.assertEqual([(o["deelopgave"], o["kans"], o["richting"], o["herkomst"]) for o in uit["voorstel"]],
                         [("VT-EIWIT", 0.82, "versterkt", "ai"), ("VT-ZEKERHEID", 0.6, "remt", "ai")])
        self.assertEqual(uit["voorstel"][0]["naam"], "Eiwittransitie")
        self.assertFalse(uit["opgaven_jev"]["kandidaten"]["VT-VERSPILLING"]["geraakt"])
        self.assertEqual((uit["opgaven_jev"]["drempel"], uit["opgaven_jev"]["signalen"], uit["opgaven_jev"]["model"]), (0.5, 4, "typesafe/jev-1.13"))
        self.assertIsNone(opgaven_jev.bepaal_opgaven(jev, Budget(), ontwikkeling({"VT-EIWIT": 1})), "zonder kandidaat geen aanroep")
        self.assertEqual(len(jev.requests), 1)
        with self.assertRaises(ValueError):
            opgaven_jev.bepaal_opgaven(None, Budget(), ontwikkeling({"VT-EIWIT": 4}))

    def test_menselijk_besluit_blijft_staan_bij_een_latere_jev_toets(self):
        mens = opgave("VT-ZEKERHEID", "remt", "mens")
        d = ontwikkeling({"VT-EIWIT": 4, "VT-ZEKERHEID": 3, "VT-VERSPILLING": 2}, opgaven=[mens], afgewezen=["VT-VERSPILLING"])
        jev = RaaktJev({"VT-EIWIT": 0.9}, {"VT-EIWIT": "versterkt"})
        uit = opgaven_jev.bepaal_opgaven(jev, Budget(), d)
        self.assertEqual(set(jev.requests[0]["questions"]), {"raakt_VT-EIWIT", "richting_VT-EIWIT"}, "Jev vraagt niet naar besliste deelopgaven")
        self.assertEqual([(o["deelopgave"], o["richting"], o["herkomst"]) for o in opgaven_jev.met_voorstel(d, uit)["opgaven"]],
                         [("VT-ZEKERHEID", "remt", "mens"), ("VT-EIWIT", "versterkt", "ai")], "de mens staat voor Jev; hoofdopgave blijft van de mens")
        intussen = {**d, "opgaven": [mens, opgave("VT-EIWIT", "remt", "mens")]}
        self.assertEqual([(o["deelopgave"], o["richting"], o["herkomst"]) for o in opgaven_jev.met_voorstel(intussen, uit)["opgaven"]],
                         [("VT-ZEKERHEID", "remt", "mens"), ("VT-EIWIT", "remt", "mens")], "wat de mens intussen besliste, gaat voor het voorstel")

    def test_een_opgeslagen_plek_telt_alleen_als_een_mens_haar_bevestigde(self):
        berekend = {"deelopgave": "VT-EIWIT", "kant": "opbouw", "fase": "versnellen", "herkomst": "voorstel"}
        bevestigd = {**berekend, "herkomst": "mens"}
        versie = lambda plek: {"content": {"opgaven": [{**opgave("VT-EIWIT", "versterkt", "mens"), "plek": plek, "plek_eerder": berekend}]}}  # noqa: E731
        self.assertEqual(opgaven_of(versie(berekend)), [opgave("VT-EIWIT", "versterkt", "mens")])
        self.assertEqual(opgaven_of(versie(bevestigd)), [{**opgave("VT-EIWIT", "versterkt", "mens"), "plek": bevestigd}])

    def test_de_mens_bevestigt_haalt_weg_en_voegt_toe_en_de_kern_volgt_de_eerste_opgave(self):
        k = {"content": {"opgaven": [opgave("VT-EIWIT", "versterkt", "ai", 0.8, 4), opgave("VT-ZEKERHEID", "remt", "ai", 0.6, 2)],
                         "kern": {"deelopgave": "VT-GEZOND", "pad": "PAD-03", "onderwerp": "fermentatie", "herkomst": "mens"}}}
        self.assertEqual((kern_of(k)["deelopgave"], kern_of(k)["herkomst"], kern_of(k)["onderdeel"]), ("VT-EIWIT", "ai", "consumptie"))
        k["content"].update(oordeel_opgave(k, {"deelopgave": "VT-ZEKERHEID", "geraakt": True, "richting": "gemengd"}))
        self.assertEqual([(o["deelopgave"], o["richting"], o["herkomst"], o["kans"]) for o in opgaven_of(k)],
                         [("VT-ZEKERHEID", "gemengd", "mens", 0.6), ("VT-EIWIT", "versterkt", "ai", 0.8)])
        self.assertEqual((kern_of(k)["deelopgave"], kern_of(k)["herkomst"]), ("VT-ZEKERHEID", "mens"))
        k["content"].update(oordeel_opgave(k, {"deelopgave": "VT-EIWIT", "geraakt": False}))
        k["content"].update(oordeel_opgave(k, {"deelopgave": "VT-GEZOND", "geraakt": True}))
        self.assertEqual([(o["deelopgave"], o["richting"]) for o in opgaven_of(k)], [("VT-ZEKERHEID", "gemengd"), ("VT-GEZOND", "onbekend")])
        self.assertEqual(k["content"]["opgaven_afgewezen"], ["VT-EIWIT"])
        k["content"].update(oordeel_opgave(k, {"deelopgave": "VT-GEZOND", "geraakt": True}, hoofd=True))
        self.assertEqual(kern_of(k)["deelopgave"], "VT-GEZOND")
        for fout in ({"deelopgave": "VT-ONBEKEND"}, {"deelopgave": "VT-EIWIT", "richting": "omhoog"}, {"deelopgave": "VT-EIWIT", "geraakt": "ja"}, "VT-EIWIT"):
            with self.assertRaises(ValueError):
                oordeel_opgave(k, fout)

    def test_een_kern_zonder_opgaven_geldt_als_enige_opgave(self):
        self.assertEqual([(o["deelopgave"], o["herkomst"]) for o in opgaven_of({"content": {"kern": {"deelopgave": "VT-EIWIT", "herkomst": "mens"}}})],
                         [("VT-EIWIT", "mens")])
        self.assertEqual(opgaven_of({"content": {}}), [])
        self.assertIsNone(kern_of({"content": {"opgaven": [], "kern": {"deelopgave": "VT-EIWIT", "herkomst": "mens"}}}))

    def test_opnieuw_toetsen_als_de_signalen_met_de_groeifactor_toenamen(self):
        per = {"VT-EIWIT": 3}
        self.assertTrue(opgaven_jev.toets_nodig(ontwikkeling(per)), "nog nooit getoetst")
        self.assertFalse(opgaven_jev.toets_nodig(ontwikkeling(per, signalen=5, jev={"signalen": 4})))
        self.assertTrue(opgaven_jev.toets_nodig(ontwikkeling(per, signalen=6, jev={"signalen": 4})))
        self.assertFalse(opgaven_jev.toets_nodig(ontwikkeling({"VT-EIWIT": 1})), "zonder kandidaat niets te toetsen")
        self.assertFalse(opgaven_jev.toets_nodig({**ontwikkeling(per), "demo": True}))

    def test_het_bord_toont_een_ontwikkeling_onder_iedere_opgave(self):
        deelopgaven = [{"id": d, "naam": d, "bak": "sociaal"} for d in ("VT-EIWIT", "VT-ZEKERHEID", "VT-GEZOND")]
        d1 = {**ontwikkeling({}, opgaven=[opgave("VT-EIWIT", "versterkt", "ai", 0.8), opgave("VT-ZEKERHEID", "remt", "mens")]), "counts": {"akkoord": 3}}
        d2 = {**ontwikkeling({}), "baseline_id": "b2", "kern_voorstel": {"deelopgave": "VT-GEZOND"}, "counts": {"akkoord": 1}}
        d3 = {**ontwikkeling({}), "baseline_id": "b3", "counts": {"akkoord": 1}}
        rijen = {r["id"]: r for r in deelopgave_overzicht([d1, d2, d3], deelopgaven)}
        self.assertEqual(rijen["VT-EIWIT"]["ontwikkeling_ids"], ["b1"])
        self.assertEqual(rijen["VT-ZEKERHEID"]["ontwikkeling_ids"], ["b1"])
        self.assertEqual(rijen["VT-GEZOND"]["ontwikkeling_ids"], ["b2"])
        self.assertEqual(rijen["zonder_kern"]["ontwikkeling_ids"], ["b3"])
        self.assertEqual(rijen["VT-ZEKERHEID"]["signalen"], 3)


class FeitenTest(unittest.TestCase):
    def test_feiten_tellen_partijen_technologie_status_en_periode_uit_de_kaarten(self):
        points = [{"signal_card_id": "a", "placement_status": "akkoord", "published_at": "2026-09-03", "title": "A", "publisher": "a.nl"},
                  {"signal_card_id": "b", "placement_status": "akkoord", "published_at": "2026-08-01", "title": "B", "publisher": "b.nl"},
                  {"signal_card_id": "c", "placement_status": "voorstel", "published_at": "2026-09-10", "title": "C", "publisher": "c.nl"}]
        cards = {"a": {"event_mentions": [{"event_type": "production", "change": "fabriek open", "direction": "growth", "statement_status": "realized",
                                           "organizations": [{"name": "Vivici", "dutch_involvement": {"value": "vestiging in Nederland", "availability": "present", "evidence_refs": ["p1"]}}], "technologies": [{"term": "precisiefermentatie", "trl": "TRL 7"}]}]},
                 "b": {"event_mentions": [{"event_type": "financing", "change": "ronde van 14 miljoen", "direction": "growth", "statement_status": "announced",
                                           "organizations": [{"name": "vivici", "dutch_involvement": None}, {"name": "EIC", "dutch_involvement": None}], "technologies": [{"term": "Precisiefermentatie", "trl": "TRL 6"}]}]},
                 "c": {"event_mentions": [{"event_type": "regulatory", "change": "mag niet meetellen", "organizations": [{"name": "EFSA"}]}]}}
        f = feitenmodule.feiten(points, cards)
        self.assertEqual(f["signalen"], 2)
        self.assertEqual([g["signal_card_id"] for g in f["gebeurtenissen"]], ["a", "b"])
        self.assertEqual((f["gebeurtenissen"][0]["soort_label"], f["gebeurtenissen"][0]["status_label"]), ("productie", "gerealiseerd"))
        self.assertEqual([(p["naam"], p["aantal"], p["nederlands"]) for p in f["partijen"]], [("Vivici", 2, True), ("EIC", 1, False)])
        self.assertEqual((f["technologieen"][0]["term"], f["technologieen"][0]["trl_max"], f["trl_max"]), ("precisiefermentatie", 7, 7))
        self.assertEqual({s["label"]: s["aantal"] for s in f["statussen"]}, {"gerealiseerd": 1, "aangekondigd": 1})
        self.assertEqual((f["periode"], f["nederland"], [b["bron"] for b in f["bronnen"]]), ({"eerste": "2026-08-01", "laatste": "2026-09-03"}, 2, ["a.nl", "b.nl"]))
        compact = feitenmodule.feiten_voor_model(f)
        self.assertEqual(compact["partijen"][0], "Vivici (2)")
        self.assertEqual(feitenmodule.feiten([], {})["signalen"], 0)

    def test_feiten_lezen_partijen_en_technologie_zoals_de_signaalkaart_ze_opslaat(self):
        points = [{"signal_card_id": "a", "placement_status": "akkoord", "published_at": "2026-09-03", "title": "A", "publisher": "a.nl"}]
        cards = {"a": {"event_mentions": [{"event_type": "production", "change": "fabriek open",
                                           "organizations": [{"original_name": "Vivici", "dutch_involvement": {"value": "vestiging in Nederland", "availability": "present", "evidence_refs": ["p1"]}}],
                                           "technologies": [{"original_term": "precisiefermentatie", "term": {"value": None, "availability": "unknown"},
                                                             "trl": {"value": "TRL 7", "availability": "present"}}]}]}}
        f = feitenmodule.feiten(points, cards)
        self.assertEqual([(p["naam"], p["nederlands"]) for p in f["partijen"]], [("Vivici", True)])
        self.assertEqual(f["gebeurtenissen"][0]["organisaties"], ["Vivici"])
        self.assertEqual([(t["term"], t["trl_max"]) for t in f["technologieen"]], [("precisiefermentatie", 7)])

    def test_nederland_telt_signalen_met_regio_nederland_en_partijen_alleen_met_expliciete_betrokkenheid(self):
        points = [{"signal_card_id": s, "placement_status": "akkoord", "published_at": "2026-09-03"} for s in ("plaats", "zonder_bewijs", "buitenland")]
        cards = {"plaats": {"event_mentions": [{"event_location": "Wageningen", "organizations": [{"name": "Fermify"}]}]},
                 "zonder_bewijs": {"event_mentions": [{"organizations": [{"name": "Onzeker BV", "dutch_involvement": "mogelijk Nederlands"}]}]},
                 "buitenland": {"event_mentions": [{"event_location": "Leuna, Duitsland", "organizations": [{"name": "MicroHarvest"}]}]}}
        f = feitenmodule.feiten(points, cards)
        self.assertEqual(f["nederland"], 1)
        self.assertEqual({p["naam"]: p["nederlands"] for p in f["partijen"]}, {"Fermify": False, "Onzeker BV": False, "MicroHarvest": False})


class BakscoreTest(unittest.TestCase):
    def test_vragen_volgen_de_bakken_en_de_uitgangspunten_van_de_kaart(self):
        k = kaart()
        vragen = bakscore.bak_questions(k)
        self.assertEqual(set(vragen), {f"bak_{b}" for b in k["bakken"]})
        for vraag in vragen.values():
            self.assertEqual((vraag["type"], set(vraag["criteria"])), ("choice", {"plus2", "plus1", "nul", "min1"}))
        eerste = next(u for u in k["uitgangspunten"] if u["bak"] == "ecologisch")
        self.assertIn(eerste["naam"], vragen["bak_ecologisch"]["instructions"])

    def test_decide_leest_score_en_kans_en_een_onleesbaar_antwoord_wordt_nul(self):
        k = kaart()
        answers = {"bak_ecologisch": choice("plus2", ["plus2", "plus1", "nul", "min1"]), "bak_sociaal": {"type": "choice", "choice": "onzin"}}
        scores = bakscore.decide(answers, k)
        self.assertEqual((scores["ecologisch"]["score"], scores["ecologisch"]["label"]), (2, "plus2"))
        self.assertGreater(scores["ecologisch"]["kans"], 0.5)
        self.assertEqual((scores["sociaal"]["score"], scores["sociaal"]["kans"]), (0, None))
        self.assertEqual(scores["economisch"]["score"], 0)

    def test_menselijke_bakscore_toetst_de_schaal(self):
        mens = bakscore.menselijke_bakscore({"ecologisch": 2, "sociaal": "1", "economisch": -1})
        self.assertEqual({b: s["score"] for b, s in mens["scores"].items()}, {"ecologisch": 2, "sociaal": 1, "economisch": -1})
        self.assertEqual(mens["herkomst"], "mens")
        self.assertIsNone(bakscore.menselijke_bakscore(None))
        for fout in ({"ecologisch": 3, "sociaal": 0, "economisch": 0}, {"ecologisch": 1}, "2"):
            with self.assertRaises(ValueError):
                bakscore.menselijke_bakscore(fout)

    def test_zonder_jev_of_zonder_akkoord_geen_score(self):
        with self.assertRaises(ValueError):
            bakscore.bepaal_bakscore(None, None, {"signals": [{"placement_status": "akkoord"}]})
        with self.assertRaises(ValueError):
            bakscore.bepaal_bakscore(FakeJev(), None, {"signals": [{"placement_status": "voorstel"}]})


class BeleidTest(unittest.TestCase):
    def test_ieder_kernpunt_is_een_keuze_met_de_letterlijke_passage_en_de_opties_uit_de_kaart(self):
        ankers = huidige_kaartenset().beleidsankers
        punten = beleid_jev.kernpunten(ankers)
        self.assertEqual(len(punten), sum(len(a["kernpunten"]) for a in ankers["ankers"]))
        self.assertEqual(len({p["ref"] for p in punten}), len(punten))
        vragen = beleid_jev.beleid_questions(punten)
        eerste = ankers["ankers"][0]["kernpunten"][0]
        vraag = vragen[f"beleid_{ankers['ankers'][0]['id']}-1"]
        self.assertEqual(vraag["type"], "choice")
        self.assertIn(eerste["passage"], vraag["instructions"])
        self.assertIn(eerste["kop"], vraag["instructions"])
        self.assertEqual(set(vraag["criteria"]), {"in_lijn", "spanning", "raakt_niet"})

    def test_in_lijn_en_spanning_tellen_pas_vanaf_de_drempel_en_onleesbaar_heeft_geen_oordeel(self):
        opties = ["in_lijn", "spanning", "raakt_niet"]
        antwoorden = {"beleid_a-1": choice("spanning", opties),
                      "beleid_a-2": {"choice": "in_lijn", "probabilities": {"in_lijn": 0.45, "spanning": 0.3, "raakt_niet": 0.25}},
                      "beleid_a-3": choice("raakt_niet", opties)}
        uit = beleid_jev.lees_beleid(antwoorden, ["a-1", "a-2", "a-3", "a-4"], opties)
        self.assertEqual({ref: u["oordeel"] for ref, u in uit.items()}, {"a-1": "spanning", "a-2": "raakt_niet", "a-3": "raakt_niet", "a-4": None})
        self.assertEqual(uit["a-2"]["kansen"]["in_lijn"], 0.45)

    def test_opnieuw_toetsen_bij_nieuwe_ankers_een_nieuwe_kaart_of_veel_meer_signalen(self):
        tegen = {"beleidsversie": "1.1", "kaartversie": "4.1"}
        d = ontwikkeling({}, signalen=4)
        self.assertTrue(beleid_jev.toets_nodig(d, tegen))
        d["beleid_jev"] = {**tegen, "signalen": 4}
        self.assertFalse(beleid_jev.toets_nodig(d, tegen))
        self.assertTrue(beleid_jev.toets_nodig(d, {**tegen, "beleidsversie": "1.2"}))
        self.assertTrue(beleid_jev.toets_nodig(d, {**tegen, "kaartversie": "4.2"}))
        self.assertTrue(beleid_jev.toets_nodig({**ontwikkeling({}, signalen=6), "beleid_jev": d["beleid_jev"]}, tegen))
        self.assertFalse(beleid_jev.toets_nodig(ontwikkeling({}, signalen=0), tegen))
        self.assertFalse(beleid_jev.toets_nodig({**ontwikkeling({}), "demo": True}, tegen))

    def test_jev_ziet_de_nieuwste_geplaatste_signalen(self):
        d = ontwikkeling({}, signalen=0)
        d["signals"] = [{"signal_card_id": f"s{n:02d}", "placement_status": "akkoord", "published_at": f"2026-{1 + n // 28:02d}-{1 + n % 28:02d}"}
                        for n in range(beleid_jev.MAX_SIGNALEN + 5)] + [{"signal_card_id": "weg", "placement_status": "afgewezen", "published_at": "2027-01-01"}]
        ids = [s["id"] for s in beleid_jev.beleid_state(d)["signalen"]]
        self.assertEqual(len(ids), beleid_jev.MAX_SIGNALEN)
        self.assertEqual(ids[0], f"s{beleid_jev.MAX_SIGNALEN + 4:02d}")
        self.assertNotIn("weg", ids)

    def test_een_jev_aanroep_per_ontwikkeling_met_een_oordeel_per_kernpunt(self):
        jev = FakeJev()
        uit = beleid_jev.bepaal_beleid(jev, Budget(), ontwikkeling({}))["beleid_jev"]
        ankers = huidige_kaartenset().beleidsankers
        self.assertEqual(len(jev.requests), 1)
        self.assertEqual(len(uit["kernpunten"]), sum(len(a["kernpunten"]) for a in ankers["ankers"]))
        self.assertEqual(sorted(r for r, k in uit["kernpunten"].items() if k["oordeel"] == "in_lijn"), sorted(f"{a['id']}-1" for a in ankers["ankers"]))
        self.assertEqual((uit["drempel"], uit["signalen"], uit["beleidsversie"], uit["kaartversie"]), (0.5, 4, ankers["kernpunten_versie"], kaart()["kaartversie"]))
        with self.assertRaises(ValueError):
            beleid_jev.bepaal_beleid(None, Budget(), ontwikkeling({}))


class BriefingJevTest(unittest.TestCase):
    NL = {"title": "Fabriek", "summary": {"value": "Een fabriek in Wageningen."}, "event_mentions": [{"event_location": "Wageningen, Nederland"}]}
    VS = {"title": "Fabriek", "summary": {"value": "Een fabriek in Boston."}, "event_mentions": [{"event_location": "Boston, VS"}]}

    def view(self, deelopgaven=("VT-EIWIT", "VT-GEZOND"), signalen=3):
        return ontwikkeling({}, opgaven=[{"deelopgave": d} for d in deelopgaven], signalen=signalen)

    def test_vragen_per_bewijspunt_per_signaal_en_alleen_met_nederlandse_partij_per_regeling(self):
        ks = huidige_kaartenset()
        view = self.view()
        state = beleid_jev.beleid_state(view)
        zonder, plek = briefing_jev.briefing_questions(view, state, met_regelingen=False)
        met, _ = briefing_jev.briefing_questions(view, state, met_regelingen=True)
        bewijspunten = {d["id"]: d["bewijspunten"] for d in briefing_jev.deelopgaven(ks)}
        aantal_bijdrage = len(bewijspunten["VT-EIWIT"]) + len(bewijspunten["VT-GEZOND"])
        doelen = [d["id"] for d in briefing_jev.kandidaat_doelen(view)]
        self.assertEqual(doelen, ["D-VOETAFDRUK", "D-EIWIT", "D-GEZONDE-KEUZE", "D-GREEN-DEAL-EC"], "doelen van de deelopgaven en van hun transitie")
        self.assertEqual(len(zonder), aantal_bijdrage + 2 * 3 + 1 + len(doelen), "per signaal wat nodig is en wat nieuw is; de kant; per doel")
        self.assertEqual(zonder["kant"]["criteria"], {k: kaart()["paden_criteria"][k] for k in ("opbouw", "afbouw", "optimalisatie")})
        self.assertEqual(plek["doel_D-EIWIT"], ("doel", "D-EIWIT"))
        self.assertIn("(2030)", zonder["doel_D-EIWIT"]["instructions"])
        self.assertIn("(zonder jaartal)", zonder["doel_D-GEZONDE-KEUZE"]["instructions"])
        self.assertEqual(list(zonder["doel_D-EIWIT"]["criteria"]), ["dichterbij", "verder_weg", "niets"])
        self.assertEqual(len(met) - len(zonder), len(ks.instrumentenkaart["instrumenten"]))
        eerste = bewijspunten["VT-EIWIT"][0]
        qid = next(q for q, sleutel in plek.items() if sleutel == ("bijdrage", "VT-EIWIT", eerste["id"]))
        self.assertTrue(qid.isascii() and "." not in qid)
        self.assertEqual((zonder[qid]["type"], zonder[qid]["criteria"]), ("noul", {"true": eerste["ja_als"], "false": eerste["nee_als"]}))
        self.assertIn(eerste["vraag"], zonder[qid]["instructions"])
        nodig = zonder["nodig_s0"]
        self.assertEqual(set(nodig["criteria"]), set(kaart()["knelpuntsoorten"]) | {briefing_jev.NIETS})
        self.assertIn("'S0'", nodig["instructions"])
        self.assertTrue(all(vraag["type"] == "noul" for qid, vraag in met.items() if qid.startswith(("regeling_", "nieuw_"))))
        self.assertEqual(zonder["nieuw_s0"]["criteria"], {"true": kaart()["toets"]["briefing"]["nieuw"]["ja_als"],
                                                          "false": kaart()["toets"]["briefing"]["nieuw"]["nee_als"]})

    def test_regelingvragen_alleen_voor_instrumenten_bij_de_technologie_en_de_fase(self):
        view = {**self.view(), "innovatie": {"ids": ["TF-07"], "herkomst": "mens"}, "fase": {"fase": "versnellen", "herkomst": "mens"}}
        vragen, plek = briefing_jev.briefing_questions(view, beleid_jev.beleid_state(view), met_regelingen=True)
        gevraagd = sorted(sleutel[1] for qid, sleutel in plek.items() if sleutel[0] == "regeling")
        self.assertEqual(gevraagd, ["NGF-CELLULAIRE-AGRICULTUUR", "RVO-INNOVATIEKREDIET"])
        _, afgevallen = briefing_jev.voorfilter(view, huidige_kaartenset())
        reden = huidige_kaartenset().instrumentindex["voorfilter_reden"]
        self.assertEqual((afgevallen["RVO-DEI-CIRC-BIO"], afgevallen["RVO-WBSO"]), (reden["technologie"], reden["fase"]))

    def test_antwoorden_gaan_terug_naar_hun_plek_en_onleesbaar_is_none(self):
        plek = {"bijdrage_A_B1": ("bijdrage", "A", "B1"), "bijdrage_A_B2": ("bijdrage", "A", "B2"),
                "nodig_s1": ("nodig", "s1"), "nodig_s2": ("nodig", "s2"), "nieuw_s1": ("nieuw", "s1"), "regeling_I1": ("regeling", "I1"),
                "kant": ("kant",), "doel_D1": ("doel", "D1"), "doel_D2": ("doel", "D2")}
        opties = ["KS-FINANCIERING", "niets_genoemd"]
        uit = briefing_jev.lees_antwoorden({"bijdrage_A_B1": noul(0.8), "nodig_s1": choice("KS-FINANCIERING", opties),
                                            "nieuw_s1": noul(0.7), "regeling_I1": noul(0.3), "kant": choice("afbouw", ["opbouw", "afbouw", "optimalisatie"]),
                                            "doel_D1": choice("verder_weg", ["dichterbij", "verder_weg", "niets"]), "doel_D2": choice("elders", ["elders"])},
                                           plek, opties)
        self.assertEqual(uit["bijdrage"], {"A": {"B1": 0.8, "B2": None}})
        self.assertEqual(uit["nodig"]["s1"]["soort"], "KS-FINANCIERING")
        self.assertEqual(uit["nodig"]["s2"], {"soort": None, "kans": None})
        self.assertEqual((uit["regelingen"], uit["nieuw"]), ({"I1": 0.3}, {"s1": 0.7}))
        self.assertEqual(uit["kant"]["label"], "afbouw")
        self.assertEqual((uit["doelen"]["D1"]["label"], uit["doelen"]["D2"]), ("verder_weg", {"label": None, "kans": None}), "een optie buiten de kaart is onleesbaar")
        zonder = briefing_jev.lees_antwoorden({}, {"bijdrage_A_B1": ("bijdrage", "A", "B1")}, opties)
        self.assertEqual((zonder["kant"], zonder["doelen"]), (None, {}), "niet gevraagd is geen antwoord")

    def test_opnieuw_vragen_bij_nieuwe_kaarten_andere_deelopgaven_of_veel_meer_signalen(self):
        view = self.view(signalen=4)
        self.assertTrue(briefing_jev.toets_nodig(view))
        view["briefing_jev"] = {**briefing_jev.versie(view), "signalen": 4}
        self.assertFalse(briefing_jev.toets_nodig(view))
        self.assertTrue(briefing_jev.toets_nodig({**view, "briefing_jev": {**view["briefing_jev"], "kaartversie": "oud"}}))
        zonder_nieuw = {k: w for k, w in view["briefing_jev"].items() if k != "vragen"}
        self.assertTrue(briefing_jev.toets_nodig({**view, "briefing_jev": zonder_nieuw}), "een soort vraag erbij: opnieuw vragen")
        self.assertTrue(briefing_jev.toets_nodig({**self.view(("VT-EIWIT",), signalen=4), "briefing_jev": view["briefing_jev"]}))
        self.assertTrue(briefing_jev.toets_nodig({**self.view(signalen=6), "briefing_jev": view["briefing_jev"]}))
        self.assertFalse(briefing_jev.toets_nodig(self.view(deelopgaven=())), "zonder opgave of kern geen vragen")
        self.assertFalse(briefing_jev.toets_nodig(self.view(signalen=0)))
        self.assertFalse(briefing_jev.toets_nodig({**self.view(), "demo": True}))
        kern = {**self.view(deelopgaven=()), "kern": {"deelopgave": "VT-EIWIT"}}
        self.assertEqual(briefing_jev.geraakte_deelopgaven(kern), ["VT-EIWIT"])

    def test_een_jev_aanroep_met_samenvattingen_en_regelingen_alleen_bij_een_nederlandse_partij(self):
        view = self.view(("VT-EIWIT",), signalen=2)
        view["signals"][1]["title"] = "Financiering ontbreekt"
        jev = FakeJev()
        uit = briefing_jev.bepaal_briefing(jev, Budget(), view, {"s0": self.NL, "s1": self.VS})["briefing_jev"]
        self.assertEqual(len(jev.requests), 1)
        self.assertEqual(jev.requests[0]["state"]["signalen"][0]["samenvatting"], "Een fabriek in Wageningen.")
        self.assertEqual(uit["bijdrage"]["VT-EIWIT"]["CON-02.B1"], 0.8)
        self.assertEqual({s: n["soort"] for s, n in uit["nodig"].items()}, {"s0": briefing_jev.NIETS, "s1": "KS-FINANCIERING"})
        self.assertEqual((uit["kant"]["label"], sorted(uit["doelen"])), ("opbouw", ["D-EIWIT", "D-GREEN-DEAL-EC", "D-VOETAFDRUK"]))
        self.assertEqual(uit["vragen"], briefing_jev.VRAGEN)
        self.assertEqual(len(uit["regelingen"]), len(huidige_kaartenset().instrumentenkaart["instrumenten"]))
        self.assertEqual((uit["nederlands"], uit["signalen"], uit["gevraagd"], uit["deelopgaven"]), (True, 2, 2, ["VT-EIWIT"]))
        buitenland = briefing_jev.bepaal_briefing(FakeJev(), Budget(), view, {"s0": self.VS, "s1": self.VS})["briefing_jev"]
        self.assertEqual((buitenland["nederlands"], buitenland["regelingen"]), (False, {}))
        with self.assertRaises(ValueError):
            briefing_jev.bepaal_briefing(None, Budget(), view, {})


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class VerrijkingPostgreSQLTest(unittest.TestCase):
    TEXTS = {**placement_tests.PlacementPostgreSQLTest.TEXTS,
             "s6": "Zeta breidt fermentatie van zuiveleiwit uit in Wageningen.",
             "s7": "Eta start fermentatie van eiwit in Eindhoven."}
    setUp = placement_tests.PlacementPostgreSQLTest.setUp
    new_store = placement_tests.PlacementPostgreSQLTest.new_store
    drop = placement_tests.PlacementPostgreSQLTest.drop

    def gevolgd(self, service):
        service.propose()
        voorstel = service.overview()["proposals"][0]
        met_poort(self.store)
        service.validate(voorstel["baseline_id"], {})
        return service.overview()["followed"][0]

    def test_beschrijving_is_een_ai_versie_die_de_mens_kan_aanpassen(self):
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model)
        d = self.gevolgd(service)
        self.assertIsNone(d["beschrijving"])
        uit = service.beschrijf(d["baseline_id"])
        self.assertEqual((uit["status"], uit["model_calls"]), ("stored", 1))
        d2 = service.overview()["followed"][0]
        akkoord = {p["signal_card_id"] for p in d2["signals"] if p["placement_status"] == "akkoord"}
        self.assertEqual((d2["beschrijving"]["herkomst"], d2["version_number"]), ("ai", d["version_number"] + 1))
        self.assertEqual(len(d2["beschrijving"]["zinnen"]), 3)
        self.assertEqual([sec["id"] for sec in d2["beschrijving"]["secties"]], ["wat", "in_nederland"])
        self.assertIn("feiten", d2)
        self.assertEqual(d2["feiten"]["signalen"], d2["counts"]["akkoord"])
        for zin in d2["beschrijving"]["zinnen"]:
            self.assertTrue(set(zin["signaal_ids"]) <= akkoord)
        self.assertEqual(len(d2["beschrijving"]["tegenbewijs"]), 1)
        self.assertEqual(d2["beschrijving"]["onbekend"], ["Volumes en tijdpad zijn onbekend."])
        self.assertTrue(any("Beschrijving geschreven door AI" in (e.get("detail") or "") for e in d2["history"]))
        # De run staat vastgelegd in de runtabel.
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT status FROM baseline_synthesis_runs WHERE run_id = %s", (d2["beschrijving"]["run_id"],))
            self.assertEqual(cursor.fetchone()[0], "succeeded")
        # De mens past de tekst aan: een nieuwe versie met herkomst mens; de AI-versie blijft in de geschiedenis.
        service.edit(d2["baseline_id"], {"beschrijving": "Eigen eerste zin.\nEigen tweede zin."})
        d3 = service.overview()["followed"][0]
        self.assertEqual((d3["beschrijving"]["herkomst"], d3["version_number"]), ("mens", d2["version_number"] + 1))
        self.assertEqual([z["zin"] for z in d3["beschrijving"]["zinnen"]], ["Eigen eerste zin.", "Eigen tweede zin."])
        versies = [v for v in self.store.baseline_versions() if v["baseline_id"] == d["baseline_id"]]
        self.assertEqual(len(versies), d3["version_number"])
        # Zonder taalmodel geen beschrijving.
        with self.assertRaises(TaalmodelFout):
            FollowedDevelopments(self.store, SignalPlacementService(self.store, None), None).beschrijf(d["baseline_id"])

    def test_duiding_is_een_ai_versie_uit_de_blokken_van_de_ontwikkelkaart(self):
        from src.radar_app.briefing_lab import duiding_invoer
        from src.radar_app.ontwikkelingen.duiding_tekst import duiding_nodig
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model,
                                       duiding_invoer=duiding_invoer)
        d = self.gevolgd(service)
        self.assertFalse(duiding_nodig(d), "zonder beschrijving nog geen duiding")
        service.beschrijf(d["baseline_id"])
        d2 = service.overview()["followed"][0]
        self.assertTrue(duiding_nodig(d2))
        uit = service.duid(d["baseline_id"])
        self.assertEqual((uit["status"], uit["model_calls"]), ("stored", 1))
        d3 = service.overview()["followed"][0]
        duiding = d3["duiding"]
        akkoord = {p["signal_card_id"] for p in d3["signals"] if p["placement_status"] == "akkoord"}
        self.assertEqual((duiding["herkomst"], d3["version_number"]), ("ai", d2["version_number"] + 1))
        self.assertEqual([(o["id"], len(o["zinnen"])) for o in duiding["onderdelen"]], [("plek", 0), ("doelen", 1), ("bewijs", 0), ("stokt", 0), ("beleid", 0), ("samenhang", 0), ("rvo", 1)],
                         "zeven onderdelen uit de kaart; de zin zonder verwijzing valt weg")
        zin = duiding["onderdelen"][1]["zinnen"][0]
        self.assertEqual(zin["kaart"], ["VT-EIWIT"])
        self.assertTrue(zin["signaal_ids"] and set(zin["signaal_ids"]) <= akkoord, zin)
        self.assertEqual(duiding["voeding"]["beschrijving"], d3["beschrijving"]["geschreven_op"])
        self.assertFalse(duiding_nodig(d3), "de duiding is bij")
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT status FROM baseline_synthesis_runs WHERE run_id = %s", (duiding["run_id"],))
            self.assertEqual(cursor.fetchone()[0], "succeeded")

    def test_bakscore_is_een_jev_hypothese_die_de_mens_bevestigt(self):
        jev = FakeJev()
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model, jev_transport=jev)
        d = self.gevolgd(service)
        self.assertIsNone(d["bakscore"])
        self.assertTrue(service.overview()["jev_configured"])
        eerder = len(jev.requests)
        uit = service.bakscore_bepalen(d["baseline_id"])
        self.assertEqual(uit["status"], "stored")
        self.assertEqual(len(jev.requests), eerder + 1)
        self.assertEqual(set(jev.requests[-1]["questions"]), {"bak_ecologisch", "bak_sociaal", "bak_economisch"})
        self.assertTrue(jev.requests[-1]["state"]["signalen"])
        d2 = service.overview()["followed"][0]
        scores = d2["bakscore"]["scores"]
        self.assertEqual((d2["bakscore"]["herkomst"], d2["version_number"]), ("ai", d["version_number"] + 1))
        self.assertEqual({b: s["score"] for b, s in scores.items()}, {"ecologisch": 2, "sociaal": 0, "economisch": 1})
        self.assertIsNotNone(scores["ecologisch"]["kans"])
        # De mens bevestigt met een aanpassing: herkomst mens, nieuwe versie.
        service.edit(d["baseline_id"], {"bakscore": {"ecologisch": 2, "sociaal": 1, "economisch": 1}})
        d3 = service.overview()["followed"][0]
        self.assertEqual((d3["bakscore"]["herkomst"], d3["bakscore"]["scores"]["sociaal"]["score"], d3["version_number"]), ("mens", 1, d2["version_number"] + 1))
        with self.assertRaises(ValueError):
            service.edit(d["baseline_id"], {"bakscore": {"ecologisch": 5, "sociaal": 0, "economisch": 0}})
        # Zonder Jev geen score, wel een duidelijke fout.
        with self.assertRaises(ValueError):
            FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model).bakscore_bepalen(d["baseline_id"])

    def test_jev_toetst_de_opgaven_bij_valideren_en_de_mens_beslist(self):
        # Twee signalen hebben in de triage ook voedselzekerheid en verspilling: dat zijn met eiwit drie kandidaten.
        for card_id in ("s1", "s2"):
            self.store.save_triage_label({"signal_card_id": card_id, "label_kind": "review", "outcome": "haakt_aan",
                                          "context_ids": ["VT-EIWIT", "VT-ZEKERHEID", "VT-VERSPILLING"]})
        jev = FakeJev()
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model, jev_transport=jev)
        d = self.gevolgd(service)
        self.assertEqual(set(service.overview()["jev_vragen"]), {"opgaven", "bakscore", "plaatsing"})
        self.assertEqual(set(jev.requests[-1]["questions"]), {f"{s}_{deel}" for s in ("raakt", "richting") for deel in ("VT-EIWIT", "VT-ZEKERHEID", "VT-VERSPILLING")})
        self.assertEqual([(o["deelopgave"], o["richting"], o["herkomst"]) for o in d["opgaven"]], [("VT-EIWIT", "versterkt", "ai")])
        self.assertEqual((d["kern"]["deelopgave"], d["kern"]["herkomst"], d["kern"]["deelopgave_naam"]), ("VT-EIWIT", "ai", "Eiwittransitie"))
        self.assertEqual(next(s for s in d["stappen"] if s["stap"] == "kern")["status"], "check")
        self.assertEqual(service.overview()["counts"]["opgaven_onbevestigd"], 1)
        service.edit(d["baseline_id"], {"opgave": {"deelopgave": "VT-ZEKERHEID", "geraakt": True, "richting": "remt"}})
        rijen = {r["id"]: r["ontwikkeling_ids"] for r in service.overview()["deelopgaven"]}
        self.assertIn(d["baseline_id"], rijen["VT-EIWIT"])
        self.assertIn(d["baseline_id"], rijen["VT-ZEKERHEID"])
        service.edit(d["baseline_id"], {"opgave": {"deelopgave": "VT-EIWIT", "geraakt": False}})
        uit = service.bepaal_opgaven(d["baseline_id"])
        self.assertEqual((uit["model_calls"], len(uit["getoetst"])), (1, 1))
        self.assertEqual(set(jev.requests[-1]["questions"]), {"raakt_VT-VERSPILLING", "richting_VT-VERSPILLING"}, "Jev vraagt niet naar wat de mens besliste")
        d2 = service.overview()["followed"][0]
        self.assertEqual([(o["deelopgave"], o["richting"], o["herkomst"]) for o in d2["opgaven"]], [("VT-ZEKERHEID", "remt", "mens")])
        self.assertEqual((d2["opgaven_afgewezen"], d2["kern"]["deelopgave"], d2["kern"]["herkomst"]), (["VT-EIWIT"], "VT-ZEKERHEID", "mens"))
        rijen = {r["id"]: r["ontwikkeling_ids"] for r in service.overview()["deelopgaven"]}
        self.assertNotIn(d["baseline_id"], rijen["VT-EIWIT"])
        self.assertTrue(any("Opgave Eiwittransitie weggehaald" in (e.get("detail") or "") for e in d2["history"]))
        self.assertEqual(service.bepaal_opgaven()["getoetst"], [], "alles is beslist of getoetst")
        with self.assertRaises(ValueError):
            FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model).bepaal_opgaven()

    def _met_drie_kandidaten(self):
        for card_id in ("s1", "s2"):
            self.store.save_triage_label({"signal_card_id": card_id, "label_kind": "review", "outcome": "haakt_aan",
                                          "context_ids": ["VT-EIWIT", "VT-ZEKERHEID", "VT-VERSPILLING"]})
        jev = FakeJev()
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model, jev_transport=jev)
        return service, jev, self.gevolgd(service)

    def _opgeslagen_opgaven(self, baseline_id):
        return next(b for b in self.store.list_baselines() if b["baseline_id"] == baseline_id)["content"]["opgaven"]

    def test_wat_de_mens_tijdens_de_jev_toets_over_een_opgave_beslist_blijft_staan(self):
        service, jev, d = self._met_drie_kandidaten()

        def beslis_tijdens_de_aanroep(frozen):
            service.edit(d["baseline_id"], {"opgave": {"deelopgave": "VT-ZEKERHEID", "geraakt": True, "richting": "remt"}})
            service.edit(d["baseline_id"], {"opgave": {"deelopgave": "VT-EIWIT", "geraakt": False}})
            return jev(frozen)

        service.jev_transport = beslis_tijdens_de_aanroep
        service.bepaal_opgaven(d["baseline_id"])
        na = service.overview()["followed"][0]
        self.assertEqual([(o["deelopgave"], o["richting"], o["herkomst"]) for o in na["opgaven"]], [("VT-ZEKERHEID", "remt", "mens")],
                         "de bevestigde opgave blijft; de weggehaalde opgave komt niet terug als voorstel van Jev")
        self.assertEqual(na["opgaven_afgewezen"], ["VT-EIWIT"])

    def test_de_jev_toets_slaat_bij_een_opgave_van_de_mens_geen_berekende_plek_op(self):
        service, _, d = self._met_drie_kandidaten()
        service.edit(d["baseline_id"], {"opgave": {"deelopgave": "VT-ZEKERHEID", "geraakt": True, "richting": "remt"}})
        voor = self._opgeslagen_opgaven(d["baseline_id"])
        service.bepaal_opgaven(d["baseline_id"])
        mens = lambda opgaven: [o for o in opgaven if o["herkomst"] == "mens"]  # noqa: E731
        self.assertEqual(mens(self._opgeslagen_opgaven(d["baseline_id"])), mens(voor), "de plek uit de weergave hoort niet in de opslag")

    def test_jev_toetst_het_beleid_als_nieuwe_versie_en_daarna_niet_opnieuw(self):
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model, jev_transport=FakeJev())
        d = self.gevolgd(service)
        self.assertIsNone(d["beleid_jev"])
        self.assertEqual(service.overview()["counts"]["beleid_te_toetsen"], 1)
        uit = service.bepaal_beleid()
        self.assertEqual((uit["model_calls"], [g["baseline_id"] for g in uit["getoetst"]]), (1, [d["baseline_id"]]))
        d2 = service.overview()["followed"][0]
        self.assertEqual(d2["version_number"], d["version_number"] + 1)
        self.assertEqual(sum(1 for k in d2["beleid_jev"]["kernpunten"].values() if k["oordeel"] == "in_lijn"), 4)
        self.assertEqual(d2["kern"], d["kern"], "de toets laat de rest van de ontwikkeling staan")
        self.assertEqual(service.overview()["counts"]["beleid_te_toetsen"], 0)
        self.assertEqual(service.bepaal_beleid()["model_calls"], 0)
        with self.assertRaises(ValueError):
            FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model).bepaal_beleid()

    def test_wie_tijdens_de_beleidstoets_stopt_met_volgen_krijgt_de_ontwikkeling_niet_terug(self):
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model, jev_transport=FakeJev())
        d = self.gevolgd(service)
        jev = FakeJev()

        def stop_tijdens_de_aanroep(frozen):
            service.retire(d["baseline_id"], {"reason": "Niet meer volgen."})
            return jev(frozen)

        service.jev_transport = stop_tijdens_de_aanroep
        self.assertEqual(service.bepaal_beleid()["getoetst"], [])
        self.assertEqual(next(b["status"] for b in self.store.list_baselines() if b["baseline_id"] == d["baseline_id"]), "retired")

    def test_jev_beantwoordt_de_vragen_voor_de_briefing_als_nieuwe_versie_en_daarna_niet_opnieuw(self):
        jev = FakeJev()
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model, jev_transport=jev)
        d = self.gevolgd(service)
        self.assertIsNone(d["briefing_jev"])
        self.assertEqual(service.overview()["counts"]["briefing_te_vragen"], 1)
        uit = service.bereid_briefing()
        self.assertEqual((uit["model_calls"], [g["baseline_id"] for g in uit["getoetst"]]), (1, [d["baseline_id"]]))
        self.assertTrue(any("samenvatting" in s for s in jev.requests[-1]["state"]["signalen"]))
        d2 = service.overview()["followed"][0]
        self.assertEqual(d2["version_number"], d["version_number"] + 1)
        self.assertEqual(set(d2["briefing_jev"]["nodig"]), {p["signal_card_id"] for p in d2["signals"] if p["placement_status"] in {"akkoord", "voorstel"}})
        self.assertEqual(d2["kern"], d["kern"], "de vragen laten de rest van de ontwikkeling staan")
        self.assertEqual(service.overview()["counts"]["briefing_te_vragen"], 0)
        self.assertEqual(service.bereid_briefing()["model_calls"], 0)
        with self.assertRaises(ValueError):
            FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model).bereid_briefing()

    def test_voorbereiden_voor_een_briefing_vraagt_jev_alleen_voor_de_gekozen_ontwikkelingen_en_alleen_wat_ontbreekt(self):
        jev = FakeJev()
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model, jev_transport=jev)
        d = self.gevolgd(service)
        self.assertEqual(service.bereid_voor(["baseline:een-andere"]), {"model_calls": 0, "jev": True, "opgaven": 0, "beleid": 0, "briefing": 0})
        uit = service.bereid_voor([d["baseline_id"]])
        self.assertEqual((uit["beleid"], uit["briefing"]), (1, 1))
        self.assertEqual(uit["model_calls"], uit["opgaven"] + 2)
        self.assertEqual(service.bereid_voor([d["baseline_id"]])["model_calls"], 0, "daarna is er niets meer te vragen")
        zonder = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model)
        self.assertEqual(zonder.bereid_voor([d["baseline_id"]]), {"model_calls": 0, "jev": False})

    def test_een_bevestigde_kern_maakt_haar_deelopgave_de_hoofdopgave(self):
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model, jev_transport=FakeJev())
        d = self.gevolgd(service)
        service.edit(d["baseline_id"], {"kern": {"deelopgave": "VT-GEZOND", "pad": None, "onderwerp": "fermentatie-eiwit"}})
        d2 = service.overview()["followed"][0]
        self.assertEqual([(o["deelopgave"], o["herkomst"]) for o in d2["opgaven"]], [("VT-GEZOND", "mens"), ("VT-EIWIT", "ai")])
        self.assertEqual((d2["kern"]["deelopgave"], d2["kern"]["herkomst"], d2["kern"]["onderwerp"]), ("VT-GEZOND", "mens", "fermentatie-eiwit"))

    def trieer(self, card_id: str, fase: str, deelopgaven: tuple[str, ...] = ("VT-EIWIT",)) -> None:
        versie = self.store.get_signal_card_for_triage(card_id)["card_version_id"]
        run_id = str(uuid4())
        self.store.start_signal_triage_run(run_id, card_id, versie, run_id, {"catalog_version": TRIAGE_CATALOG_VERSION,
                                           "procedure_version": TRIAGE_PROCEDURE_VERSION, "model": {"model_id": "jev"}}, None)
        self.store.finish_signal_triage_run(run_id, "succeeded", result={"outcome": "haakt_aan", "matched_ids": list(deelopgaven), "probabilities": {},
                                                                         "fase": {"label": fase, "kansen": {fase: 0.9}}})

    def test_plek_per_opgave_komt_uit_de_fasen_per_signaal_en_de_mens_bevestigt(self):
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model)
        d = self.gevolgd(service)
        self.assertIsNone(d["fase"])
        self.assertIsNone(d["fase_voorstel"], "zonder fase per signaal geen voorstel")
        geplaatst = [p["signal_card_id"] for p in d["signals"]]
        for card_id in geplaatst:
            self.trieer(card_id, "versnellen", ("VT-EIWIT", "VT-ZEKERHEID"))
        d = service.overview()["followed"][0]
        # Het pad is opbouw van productie: de gebeurtenissen van de geplaatste signalen zijn productie, al is de deelopgave consumptie.
        self.assertEqual((d["fase_voorstel"]["fase"], d["fase_voorstel"]["kant"], d["fase_voorstel"]["pad"], d["fase_voorstel"]["herkomst"]),
                         ("versnellen", "opbouw", "PAD-01", "voorstel"))
        self.assertEqual((d["kern_voorstel"]["onderdeel"], d["kern_voorstel"]["basis"]["onderdeel_herkomst"]), ("productie", "gebeurtenis"))
        self.assertEqual(d["fase_voorstel"]["basis"]["signalen"], len(geplaatst))
        # De mens bevestigt een tweede opgave met een eigen plek: afbouw. De hoofdopgave houdt het voorstel.
        service.edit(d["baseline_id"], {"opgave": {"deelopgave": "VT-ZEKERHEID", "geraakt": True, "richting": "remt", "fase": "destabiliseren"}})
        d = service.overview()["followed"][0]
        plekken = {o["deelopgave"]: o["plek"] for o in d["opgaven"]}
        self.assertEqual((plekken["VT-ZEKERHEID"]["fase"], plekken["VT-ZEKERHEID"]["pad"], plekken["VT-ZEKERHEID"]["herkomst"]),
                         ("destabiliseren", "PAD-02", "mens"))
        self.assertEqual((d["kern"]["deelopgave"], d["kern"]["pad"]), ("VT-ZEKERHEID", "PAD-02"), "de kern krijgt het pad van de plek van de hoofdopgave")
        # Een nieuwe richting laat de bevestigde plek staan.
        service.edit(d["baseline_id"], {"opgave": {"deelopgave": "VT-ZEKERHEID", "geraakt": True, "richting": "gemengd"}})
        d = service.overview()["followed"][0]
        self.assertEqual(next(o for o in d["opgaven"] if o["deelopgave"] == "VT-ZEKERHEID")["plek"]["fase"], "destabiliseren")
        # De bevestigde plek van de hoofdopgave is de fase van de ontwikkeling. Het voorstel van drie maanden geleden blijft zichtbaar.
        hoofd = d["opgaven"][0]["deelopgave"]
        service.edit(d["baseline_id"], {"opgave": {"deelopgave": hoofd, "geraakt": True, "fase": "emergentie"}})
        d2 = service.overview()["followed"][0]
        self.assertEqual((d2["fase"]["fase"], d2["fase"]["herkomst"]), ("emergentie", "mens"))
        self.assertIsNone(d2["fase_voorstel"])
        self.assertTrue(all(o["plek_eerder"]["herkomst"] == "voorstel" for o in d2["opgaven"]))


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class StandPostgreSQLTest(unittest.TestCase):
    """Alleen de Nederlandse stand bepaalt de plek; de fermentatiesignalen spelen hier allemaal buiten Nederland."""
    TEXTS = {**VerrijkingPostgreSQLTest.TEXTS,
             "s1": "Alpha opent een fermentatiefabriek in Lyon voor zuiveleiwit.",
             "s2": "Beta bouwt een tweede fermentatiefabriek in Berlijn.",
             "s6": "Zeta breidt fermentatie van zuiveleiwit uit in Kopenhagen.",
             "s7": "Eta start fermentatie van eiwit in Boston."}
    setUp = VerrijkingPostgreSQLTest.setUp
    new_store = VerrijkingPostgreSQLTest.new_store
    drop = VerrijkingPostgreSQLTest.drop
    gevolgd = VerrijkingPostgreSQLTest.gevolgd
    trieer = VerrijkingPostgreSQLTest.trieer

    def test_alleen_buitenlandse_stemmen_geven_geen_nederlandse_fase_wel_een_internationale(self):
        service = FollowedDevelopments(self.store, SignalPlacementService(self.store, fake_baseline_model), fake_baseline_model)
        d = self.gevolgd(service)
        for card_id in [p["signal_card_id"] for p in d["signals"]]:
            self.trieer(card_id, "versnellen")
        d = service.overview()["followed"][0]
        self.assertEqual({p["stand"] for p in d["signals"]}, {"internationaal"})
        self.assertEqual(d["standen"], {"nederland": 0, "internationaal": len(d["signals"])})
        self.assertIsNone(d["fase"])
        self.assertIsNone(d["fase_voorstel"], "zonder Nederlandse signalen geen Nederlandse fase")
        self.assertEqual((d["fase_internationaal"]["fase"], d["fase_internationaal"]["kant"]), ("versnellen", "opbouw"))
        self.assertEqual(d["richting_alles"]["totaal"], 0, "de richting telt alleen Nederlandse signalen")
        fase_stap = next(h for h in d["dossier"]["beweging"]["haakjes"] if h["id"] == "fase_stap")
        self.assertEqual((fase_stap["waarde"]["naar"], fase_stap["waarde"]["internationaal"]["fase"]), (None, "versnellen"))


if __name__ == "__main__":
    unittest.main()
