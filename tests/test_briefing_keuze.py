"""Keuze voor het overzicht van de periode: 5 bekende en 5 voorgestelde ontwikkelingen onder de radar, uit code en de kaart."""

from __future__ import annotations

import hashlib
import unittest
from datetime import date

from src.radar_app.briefing_keuze import Periode, dragend, gekozen, kies_overzicht, niet_geplaatst, periode, selectie
from src.radar_app.briefing_lab import bouw_dossier, opdracht
from src.radar_app.kaart_context import huidige_kaartenset
from src.radar_app.kaartenset import KaartensetError

from fakes import poort

PERIODE = Periode(date(2026, 9, 21), date(2026, 10, 21))


def eigen(card_id):
    """Een samenvatting met eigen woorden per signaal, zodat de regel voor hetzelfde nieuws (`ontdubbelen`) ze niet bundelt."""
    code = hashlib.sha512(card_id.encode()).hexdigest()
    return " ".join(code[i:i + 8] for i in range(0, len(code), 8))


def signaal(card_id, bron, datum, status="akkoord", statuses=("realized",)):
    return {"signal_card_id": card_id, "publisher": bron, "published_at": datum, "placement_status": status,
            "statuses": list(statuses), "title": f"Titel {card_id}", "summary": eigen(card_id), "url": f"https://{bron}/{card_id}"}


def ontwikkeling(baseline_id, signalen, **extra):
    return {"baseline_id": baseline_id, "title": baseline_id.title(), "richting": {"label": "versterkt"}, "demo": False, "signals": signalen, **extra}


def voorgesteld(baseline_id, bronnen, datum="2026-10-01"):
    return ontwikkeling(baseline_id, [signaal(f"{baseline_id}-{n}", f"bron{n}.nl", datum, status="voorstel") for n in range(bronnen)])


def gebeurtenis(richting):
    return {"event_mentions": [{"event_type": "production", "direction": richting}]}


class BekendTest(unittest.TestCase):
    def setUp(self):
        self.sel = opdracht()["selectie"]

    def kies(self, followed, **extra):
        return kies_overzicht(followed, [], self.sel, PERIODE, **extra)["bekend"]

    def test_binnen_een_trede_gaat_het_nieuwste_signaal_voor_dan_de_verschillende_bronnen(self):
        veel = ontwikkeling("veel", [signaal(f"v{n}", "een.nl", f"2026-10-0{n + 1}") for n in range(5)])
        breed = ontwikkeling("breed", [signaal("b1", "een.nl", "2026-10-01"), signaal("b2", "twee.nl", "2026-10-02")])
        gelijk = ontwikkeling("gelijk", [signaal("g1", "een.nl", "2026-10-01"), signaal("g2", "twee.nl", "2026-10-02"), signaal("g3", "drie.nl", "2026-10-02")])
        gekozen = self.kies([veel, breed, gelijk])
        self.assertEqual([b["baseline_id"] for b in gekozen], ["veel", "gelijk", "breed"])
        self.assertEqual(gekozen[2]["aantallen"], {"signalen": 2, "bronnen": 2, "niet_geplaatst": 0, "akkoord": 2, "voorstel": 0})
        self.assertEqual(gekozen[2]["waarom"], "2 bronnen en 2 signalen in de periode. Relevant: nieuw.")
        self.assertEqual(gekozen[0]["waarom"], "1 bron en 5 signalen in de periode. Relevant: nieuw.")

    def test_een_voorstel_telt_mee_en_draagt_zijn_label(self):
        alleen_voorstel = ontwikkeling("nieuw", [signaal("n1", "een.nl", "2026-10-01", "voorstel"), signaal("n2", "twee.nl", "2026-10-02", "voorstel"),
                                                 signaal("n3", "drie.nl", "2026-10-03", "bak")])
        gekozen = self.kies([alleen_voorstel])
        self.assertEqual(gekozen[0]["aantallen"], {"signalen": 2, "bronnen": 2, "niet_geplaatst": 0, "akkoord": 0, "voorstel": 2})
        self.assertEqual(gekozen[0]["waarom"], "2 bronnen en 2 signalen in de periode, waarvan 2 als voorstel. Relevant: nieuw.")
        self.assertEqual({d["plaatsing"] for d in gekozen[0]["dragend"]}, {"voorstel"})

    def test_alleen_signalen_in_de_periode_tellen_en_zonder_nieuws_valt_een_ontwikkeling_af(self):
        oud = ontwikkeling("oud", [signaal("o1", "een.nl", "2026-09-20"), signaal("o2", "twee.nl", "2026-10-22")])
        rand = ontwikkeling("rand", [signaal("r1", "een.nl", "2026-09-21"), signaal("r2", "twee.nl", "2026-10-21T08:00:00+00:00"),
                                     signaal("r3", "drie.nl", "2026-08-01")])
        demo = ontwikkeling("demo", [signaal("d1", "een.nl", "2026-10-01")], demo=True)
        gekozen = self.kies([oud, rand, demo])
        self.assertEqual([b["baseline_id"] for b in gekozen], ["rand"])
        self.assertEqual(gekozen[0]["aantallen"]["signalen"], 2)

    def test_hoogstens_het_aantal_uit_de_kaart(self):
        followed = [ontwikkeling(f"o{n}", [signaal(f"s{n}", "een.nl", "2026-10-01")]) for n in range(self.sel["bekend"] + 2)]
        self.assertEqual(len(self.kies(followed)), self.sel["bekend"])

    def test_dragende_signalen_akkoord_dan_gerealiseerd_dan_een_nieuwe_bron_dan_het_nieuwste(self):
        signalen = [signaal("voorstel", "r.nl", "2026-10-21", "voorstel"),
                    signaal("aangekondigd", "p.nl", "2026-10-20", statuses=("announced",)),
                    signaal("p-nieuw", "p.nl", "2026-10-15"), signaal("p-oud", "p.nl", "2026-10-10"),
                    signaal("q", "q.nl", "2026-10-01", statuses=("planned", "realized"))]
        self.assertEqual([d["signal_card_id"] for d in dragend(signalen, self.sel)], ["p-nieuw", "q", "p-oud"])
        self.assertEqual([d["signal_card_id"] for d in dragend(signalen, {**self.sel, "dragend": 5})][3:], ["aangekondigd", "voorstel"])
        self.assertEqual(dragend(signalen, {**self.sel, "dragend": 1})[0],
                         {"signal_card_id": "p-nieuw", "titel": "Titel p-nieuw", "url": "https://p.nl/p-nieuw", "bron": "p.nl",
                          "datum": "2026-10-15", "plaatsing": "akkoord", "gerealiseerd": True, "regio": "onbekend"})

    def test_dragende_signalen_eerst_nederland_dan_europa_de_wereld_is_context(self):
        signalen = [signaal("vs", "a.nl", "2026-10-21"), signaal("eu", "b.nl", "2026-10-10", "voorstel"),
                    signaal("nl", "c.nl", "2026-10-01", "voorstel", statuses=("announced",)), signaal("vs-2", "d.nl", "2026-10-20")]
        cards = {"vs": {"event_mentions": [{"event_location": "Boston, USA"}]}, "vs-2": {"event_mentions": [{"event_location": "Boston, USA"}]},
                 "eu": {"event_mentions": [{"event_location": "Berlin, Germany"}]}, "nl": {"event_mentions": [{"event_location": "Delft"}]}}
        uit = dragend(signalen, self.sel, cards)
        self.assertEqual([(d["signal_card_id"], d["regio"]) for d in uit], [("nl", "nl"), ("eu", "europa"), ("vs", "wereld")])
        self.assertEqual([d["signal_card_id"] for d in dragend(signalen, {**self.sel, "regio": []}, cards)], ["vs", "vs-2", "eu"])

    def test_een_gebeurtenis_in_meer_bronnen_telt_als_een(self):
        mycofeast = [signaal("myco-a", "a.nl", "2026-10-15", "voorstel"), signaal("myco-b", "b.nl", "2026-10-15"),
                     signaal("myco-c", "c.nl", "2026-10-14", "voorstel")]
        dubbel = [{**signaal("dubbel-1", "d.nl", "2026-10-02"), "title": "Alpha opent fabriek in Delft"},
                  {**signaal("dubbel-2", "d.nl", "2026-10-02"), "title": "Alpha opent nieuwe fabriek in Delft"}]
        anders = [signaal("anders", "e.nl", "2026-09-30", statuses=("announced",))]
        paren = [("myco-a", "myco-b", "zelfde_event"), ("myco-b", "myco-c", "zelfde_event")]
        gekozen = self.kies([ontwikkeling("o", mycofeast + dubbel + anders)], paren=paren)[0]
        self.assertEqual(gekozen["aantallen"], {"signalen": 3, "bronnen": 5, "niet_geplaatst": 0, "akkoord": 3, "voorstel": 0})
        self.assertEqual(gekozen["waarom"], "5 bronnen en 3 signalen in de periode. Relevant: nieuw.")
        self.assertEqual([d["signal_card_id"] for d in gekozen["dragend"]], ["myco-b", "dubbel-1", "anders"])
        zonder_koppeling = self.kies([ontwikkeling("o", mycofeast + dubbel + anders)])[0]
        self.assertEqual(zonder_koppeling["aantallen"]["signalen"], 5)
        open_voorstel = self.kies([ontwikkeling("o", mycofeast + dubbel + anders)], paren=[("myco-a", "myco-b", "mogelijk_zelfde_event")])[0]
        self.assertEqual(open_voorstel["aantallen"]["signalen"], 5)

    def test_bronnen_tellen_genormaliseerd_en_zonder_onbekende_bron(self):
        signalen = [signaal("a", "Bron.nl ", "2026-10-01"), signaal("b", "bron.nl", "2026-10-02"), signaal("c", "onbekend", "2026-10-03"),
                    signaal("d", "", "2026-10-04"), signaal("e", "ander.nl", "2026-10-05")]
        self.assertEqual(self.kies([ontwikkeling("o", signalen)])[0]["aantallen"]["bronnen"], 2)

    def test_de_richting_telt_alleen_de_signalen_van_de_periode_ook_voorstellen(self):
        signalen = [signaal("groei", "a.nl", "2026-10-01"), signaal("stop", "b.nl", "2026-10-02", "voorstel"), signaal("oud", "c.nl", "2026-01-01")]
        cards = {"groei": gebeurtenis("growth"), "stop": gebeurtenis("stop"), "oud": gebeurtenis("growth")}
        view = ontwikkeling("o", signalen, richting={"label": "versterkt", "kant": "opbouw"})
        self.assertEqual(self.kies([view], cards=cards)[0]["richting"], "gemengd")

    def test_nederland_telt_de_signalen_uit_de_periode_met_regio_nederland(self):
        view = ontwikkeling("eiwit", [signaal("nl-1", "een.nl", "2026-10-01"), signaal("nl-2", "een.nl", "2026-10-01", "voorstel"),
                                      signaal("de-1", "twee.nl", "2026-10-02"), signaal("nl-oud", "drie.nl", "2026-01-01")])
        nl = {"event_mentions": [{"event_location": "Wageningen"}]}
        cards = {"nl-1": nl, "nl-2": nl, "nl-oud": nl, "de-1": {"event_mentions": [{"event_location": "Berlin"}]}}
        self.assertEqual(self.kies([view], cards=cards)[0]["nederland"], {"nederlands": 2, "totaal": 3})
        self.assertEqual(self.kies([view])[0]["nederland"], {"nederlands": 0, "totaal": 3})

    def test_de_richting_telt_een_signaal_per_gebeurtenis(self):
        signalen = [signaal("stop-1", "a.nl", "2026-10-01"), signaal("stop-2", "b.nl", "2026-10-02"), signaal("groei", "c.nl", "2026-10-03")]
        cards = {"stop-1": gebeurtenis("stop"), "stop-2": gebeurtenis("stop"), "groei": gebeurtenis("growth")}
        view = ontwikkeling("o", signalen, richting={"kant": "opbouw"})
        self.assertEqual(self.kies([view], cards=cards)[0]["richting"], "remt")
        self.assertEqual(self.kies([view], cards=cards, paren=[("stop-1", "stop-2", "zelfde_event")])[0]["richting"], "gemengd")


class OnderDeRadarTest(unittest.TestCase):
    def setUp(self):
        self.sel = opdracht()["selectie"]

    def overzicht(self, views, **sel):
        return kies_overzicht([], views, {**self.sel, **sel}, PERIODE)

    def test_voorgestelde_ontwikkelingen_volgen_dezelfde_volgorde_als_de_bekende(self):
        nieuw = voorgesteld("nieuw", 1, datum="2026-10-05")
        oud = ontwikkeling("oud", [signaal("oud-1", "a.nl", "2026-01-01", status="voorstel"), signaal("oud-2", "b.nl", "2026-10-10", status="voorstel"),
                                   signaal("oud-3", "c.nl", "2026-10-09", status="voorstel")])
        stil = voorgesteld("stil", 2, datum="2026-08-01")
        uit = self.overzicht([stil, oud, nieuw])
        self.assertEqual([(v["baseline_id"], v["beweging"], v["te_kiezen"], v["voorstel_radar"]) for v in uit["voorgesteld"]],
                         [("nieuw", "nieuw", True, True), ("oud", "onbekend", True, True), ("stil", "stil", False, False)])
        self.assertEqual([v["baseline_id"] for v in uit["onder_de_radar"]], ["nieuw", "oud"])
        self.assertEqual(uit["kandidaten"]["onder_de_radar"], 2)
        self.assertEqual(uit["voorgesteld"][1]["aantallen"]["signalen"], 2)

    def test_hoogstens_het_aantal_uit_de_kaart(self):
        uit = self.overzicht([voorgesteld(f"v{n}", 2, datum=f"2026-10-0{n + 1}") for n in range(4)], onder_de_radar=2)
        self.assertEqual([v["baseline_id"] for v in uit["onder_de_radar"]], ["v3", "v2"])
        self.assertEqual(len(uit["voorgesteld"]), 4)


class RelevantTest(unittest.TestCase):
    """Het voorstel kiest eerst wat in de periode nieuw is of remt, ook boven een ontwikkeling met meer bronnen."""

    def setUp(self):
        self.sel = {**opdracht()["selectie"], "bekend": 2}

    def test_een_eerste_nederlandse_partij_of_een_rem_gaat_voor_meer_bronnen_zonder_iets_nieuws(self):
        bekend = [signaal("b-oud", "a.nl", "2026-01-01"), *(signaal(f"b{n}", f"bron{n}.nl", "2026-10-01") for n in range(4))]
        nl = [signaal("nl-oud", "a.nl", "2026-01-01"), signaal("nl", "b.nl", "2026-10-02")]
        rem = [signaal("rem-oud", "a.nl", "2026-01-01"), signaal("rem", "b.nl", "2026-10-03")]
        cards = {"b-oud": gebeurtenis("growth"), **{f"b{n}": gebeurtenis("growth") for n in range(4)},
                 "nl-oud": gebeurtenis("growth"), "nl": {"event_mentions": [{"event_type": "production", "direction": "growth",
                                                                             "organizations": [{"original_name": "Delfts bedrijf", "dutch_involvement": True}]}]},
                 "rem-oud": gebeurtenis("growth"), "rem": gebeurtenis("stop")}
        followed = [ontwikkeling("breed", bekend), ontwikkeling("nl", nl), ontwikkeling("rem", rem)]
        for view in followed:
            view["richting"] = {"kant": "opbouw"}
        uit = kies_overzicht(followed, [], self.sel, PERIODE, cards=cards)
        rijen = {b["baseline_id"]: b for b in uit["ontwikkelingen"]}
        self.assertEqual(rijen["breed"]["relevant"], [])
        self.assertTrue(rijen["breed"]["waarom"].endswith("Niets nieuws en geen rem in de periode."))
        self.assertEqual(rijen["rem"]["relevant"], ["remt"])
        self.assertEqual(rijen["nl"]["relevant"], [self.sel["relevant"]["kenmerken"]["nederland"]])
        self.assertEqual({b["baseline_id"] for b in uit["bekend"]}, {"nl", "rem"})
        self.assertEqual(kies_overzicht(followed, [], {**self.sel, "bekend": 3}, PERIODE, cards=cards)["bekend"][-1]["baseline_id"], "breed",
                         "zonder iets nieuws vult zij aan")

    def test_vier_treden_veranderd_en_nederlands_dan_veranderd_dan_nederlands_dan_de_rest(self):
        nl_kaart = {"event_mentions": [{"event_type": "production", "direction": "growth",
                                        "organizations": [{"original_name": "Delfts bedrijf", "dutch_involvement": True}]}]}
        cards = {"rem": gebeurtenis("stop"), "rem-nl": gebeurtenis("stop"), "rem-nl-2": gebeurtenis("stop"),
                 "nl": nl_kaart, "nl-a": nl_kaart, "nl-b": nl_kaart, "rest": gebeurtenis("growth"), "rest-2": gebeurtenis("growth")}

        def met_oud(baseline_id, *signalen):
            return {**ontwikkeling(baseline_id, [signaal(f"{baseline_id}-oud", "a.nl", "2026-01-01"), *signalen]), "richting": {"kant": "opbouw"}}

        cards.update({"alleen-nl-oud": nl_kaart, **{f"{b}-oud": gebeurtenis("growth") for b in ("rem-en-nl-oud", "rem-en-nl-nieuw", "alleen-rem", "rest")}})
        followed = [
            met_oud("rest", signaal("rest", "x.nl", "2026-10-09"), signaal("rest-2", "y.nl", "2026-10-09")),
            met_oud("alleen-nl", signaal("nl", "b.nl", "2026-10-08")),
            met_oud("alleen-rem", signaal("rem", "b.nl", "2026-10-07")),
            met_oud("rem-en-nl-oud", signaal("rem-nl", "b.nl", "2026-10-09"), signaal("nl-a", "c.nl", "2026-10-02")),
            met_oud("rem-en-nl-nieuw", signaal("rem-nl-2", "b.nl", "2026-10-03"), signaal("nl-b", "c.nl", "2026-10-05")),
        ]
        uit = kies_overzicht(followed, [], {**self.sel, "bekend": 5}, PERIODE, cards=cards)
        self.assertEqual([b["baseline_id"] for b in uit["ontwikkelingen"]],
                         ["rem-en-nl-nieuw", "rem-en-nl-oud", "alleen-rem", "alleen-nl", "rest"])
        self.assertEqual([b["baseline_id"] for b in uit["bekend"]], [b["baseline_id"] for b in uit["ontwikkelingen"]])
        self.assertEqual(uit["ontwikkelingen"][0]["laatste_nederland"], "2026-10-05")

    def test_zonder_de_oudere_kaarten_lijkt_alles_nieuw(self):
        signalen = [signaal("oud", "a.nl", "2026-01-01"), signaal("nu", "b.nl", "2026-10-01")]
        view = {**ontwikkeling("o", signalen), "richting": {"kant": "opbouw"}}
        met = kies_overzicht([view], [], self.sel, PERIODE, cards={"oud": gebeurtenis("growth"), "nu": gebeurtenis("growth")})
        zonder = kies_overzicht([view], [], self.sel, PERIODE, cards={"nu": gebeurtenis("growth")})
        self.assertEqual((met["bekend"][0]["relevant"], zonder["bekend"][0]["relevant"]), ([], [self.sel["relevant"]["kenmerken"]["gebeurtenis"]]))


class Overzicht(unittest.TestCase):
    """Zes bekende ontwikkelingen, een per beweging, en twee voorgestelde."""

    def setUp(self):
        self.sel = opdracht()["selectie"]
        cards = {"groei": gebeurtenis("growth"), "stop": gebeurtenis("stop"), "stop-2": gebeurtenis("stop"), "mix-groei": gebeurtenis("growth"), "mix-stop": gebeurtenis("stop"),
                 "nieuw": gebeurtenis("stop"), "oud-v": gebeurtenis("growth")}
        followed = [
            ontwikkeling("versterkt", [signaal("oud-v", "a.nl", "2026-01-01"), signaal("groei", "a.nl", "2026-10-01"), signaal("groei-2", "b.nl", "2026-10-02")]),
            ontwikkeling("remt", [signaal("oud-r", "a.nl", "2026-01-01"), signaal("stop", "a.nl", "2026-10-01"), signaal("stop-2", "b.nl", "2026-09-30")]),
            ontwikkeling("gemengd", [signaal("oud-g", "a.nl", "2026-01-01"), signaal("mix-groei", "a.nl", "2026-10-01"), signaal("mix-stop", "b.nl", "2026-10-02")]),
            ontwikkeling("nieuw", [signaal("nieuw", "a.nl", "2026-10-03")]),
            ontwikkeling("zonder-gebeurtenis", [signaal("oud-z", "a.nl", "2026-01-01"), signaal("leeg", "a.nl", "2026-10-01")]),
            ontwikkeling("stil", [signaal("oud-s", "a.nl", "2026-09-01")]),
        ]
        for view in followed:
            view["richting"] = {"kant": "opbouw"}
        voorstellen = [voorgesteld("zeta", 2, datum="2026-10-04"), voorgesteld("eta", 3, datum="2026-10-02"), voorgesteld("theta", 1, datum="2026-10-01")]
        self.overzicht = kies_overzicht(followed, voorstellen, {**self.sel, "bekend": 3, "onder_de_radar": 2}, PERIODE, cards=cards)


class LijstenTest(Overzicht):
    """De pagina toont alle bekende en alle voorgestelde ontwikkelingen, met het voorstel van de radar aangevinkt."""

    def test_alle_ontwikkelingen_in_de_volgorde_van_het_voorstel_met_het_voorstel_aangevinkt(self):
        rijen = self.overzicht["ontwikkelingen"]
        self.assertEqual([(b["baseline_id"], b["beweging"]) for b in rijen],
                         [("nieuw", "nieuw"), ("gemengd", "gemengd"), ("remt", "remt"), ("versterkt", "versterkt"),
                          ("zonder-gebeurtenis", "onbekend"), ("stil", "stil")])
        self.assertEqual({b["baseline_id"] for b in rijen if b["voorstel_radar"]}, {"nieuw", "remt", "gemengd"})
        self.assertEqual([b["baseline_id"] for b in self.overzicht["bekend"]], ["nieuw", "gemengd", "remt"], "veranderd, dan het nieuwste signaal")
        self.assertEqual(rijen[0]["richting"], "remt")

    def test_een_stille_ontwikkeling_staat_in_de_lijst_maar_is_niet_te_kiezen(self):
        stil = self.overzicht["ontwikkelingen"][-1]
        self.assertEqual((stil["te_kiezen"], stil["aantallen"]["signalen"], stil["dragend"], stil["laatste"], stil["waarom"]),
                         (False, 0, [], "2026-09-01", "Geen signaal in de periode."))
        self.assertTrue(all(b["te_kiezen"] for b in self.overzicht["ontwikkelingen"][:-1]))
        self.assertEqual(self.overzicht["kandidaten"]["bekend"], 5)

    def test_alle_voorgestelde_ontwikkelingen_ook_buiten_het_voorstel(self):
        lijst = self.overzicht["voorgesteld"]
        self.assertEqual([(v["baseline_id"], v["voorstel_radar"]) for v in lijst], [("zeta", True), ("eta", True), ("theta", False)])
        self.assertEqual(lijst[1]["waarom"], "3 bronnen en 3 signalen in de periode, waarvan 3 als voorstel. Relevant: nieuw.")
        self.assertEqual([v["baseline_id"] for v in self.overzicht["onder_de_radar"]], ["zeta", "eta"])
        self.assertEqual(self.overzicht["grenzen"], self.sel["grenzen"])


class GekozenTest(Overzicht):
    def test_zonder_keuze_geldt_het_voorstel_van_de_radar_in_de_volgorde_van_de_lijst(self):
        keuze = gekozen(self.overzicht, None, None)
        self.assertEqual(([b["baseline_id"] for b in keuze["bekend"]], [v["baseline_id"] for v in keuze["onder_de_radar"]], keuze["door"], keuze["anders"]),
                         (["nieuw", "gemengd", "remt"], ["zeta", "eta"], "radar", {}))

    def test_de_keuze_van_de_specialist_noemt_wat_erbij_en_eruit_ging(self):
        keuze = gekozen(self.overzicht, ("versterkt", "remt"), ("theta",))
        self.assertEqual([b["baseline_id"] for b in keuze["bekend"]], ["remt", "versterkt"])
        self.assertEqual(keuze["door"], "specialist")
        self.assertEqual(keuze["anders"], {
            "ontwikkelingen": {"erbij": [{"id": "versterkt", "naam": "Versterkt"}], "eruit": [{"id": "nieuw", "naam": "Nieuw"}, {"id": "gemengd", "naam": "Gemengd"}]},
            "voorgesteld": {"erbij": [{"id": "theta", "naam": "Theta"}], "eruit": [{"id": "zeta", "naam": "Zeta"}, {"id": "eta", "naam": "Eta"}]}})
        self.assertEqual(gekozen(self.overzicht, ("nieuw", "remt", "gemengd"), ())["anders"].keys(), {"voorgesteld"})

    def test_een_onbekende_stille_of_te_grote_keuze_is_een_fout(self):
        laag, hoog = self.sel["grenzen"]["bekend"]
        for ontwikkelingen, voorstellen in ((("bestaat-niet",), None), (("stil",), None), ((), None), (None, ("bestaat-niet",)), (None, ("nieuw",))):
            with self.subTest(ontwikkelingen=ontwikkelingen, voorgesteld=voorstellen), self.assertRaises(ValueError):
                gekozen(self.overzicht, ontwikkelingen, voorstellen)
        te_veel = {**self.overzicht, "ontwikkelingen": [{**self.overzicht["ontwikkelingen"][0], "baseline_id": f"o{n}"} for n in range(hoog + 1)]}
        with self.assertRaises(ValueError):
            gekozen(te_veel, tuple(f"o{n}" for n in range(hoog + 1)), None)
        self.assertEqual(len(gekozen(te_veel, tuple(f"o{n}" for n in range(hoog)), None)["bekend"]), hoog)
        self.assertEqual(laag, 1)

    def test_een_periode_zonder_bekende_ontwikkeling_met_signalen_is_een_fout(self):
        leeg = kies_overzicht([ontwikkeling("stil", [signaal("s", "a.nl", "2026-01-01")])], [], self.sel, PERIODE)
        with self.assertRaises(ValueError):
            gekozen(leeg, None, None)


class OpgaveTest(unittest.TestCase):
    """Met een opgave doen alleen de ontwikkelingen mee met die opgave als hoofdopgave; de telling per opgave gaat over alle."""

    def setUp(self):
        self.sel = opdracht()["selectie"]
        self.followed = [ontwikkeling("a", [signaal("a1", "a.nl", "2026-10-01")]), ontwikkeling("b", [signaal("b1", "b.nl", "2026-10-02")]),
                         ontwikkeling("c", [signaal("c1", "c.nl", "2026-01-01")]), ontwikkeling("d", [signaal("d1", "d.nl", "2026-10-03")])]
        self.voorstellen = [voorgesteld("v", 1), voorgesteld("w", 1)]
        self.hoofd = {"a": "LV-01", "b": "LV-04", "c": "LV-01", "d": None, "v": "LV-01", "w": "LV-04"}

    def kies(self, opgave):
        return kies_overzicht(self.followed, self.voorstellen, self.sel, PERIODE, hoofd=self.hoofd, opgave=opgave)

    def test_zonder_opgave_doen_alle_ontwikkelingen_mee(self):
        uit = self.kies(None)
        self.assertEqual({b["baseline_id"] for b in uit["ontwikkelingen"]}, {"a", "b", "c", "d"})
        self.assertEqual(uit["per_opgave"], {"LV-01": {"bekend": 1, "onder_de_radar": 1}, "LV-04": {"bekend": 1, "onder_de_radar": 1}},
                         "stil en zonder hoofdopgave tellen niet")

    def test_met_opgave_alleen_haar_ontwikkelingen_en_het_voorstel_daarbinnen(self):
        uit = self.kies("LV-01")
        self.assertEqual(([b["baseline_id"] for b in uit["ontwikkelingen"]], [v["baseline_id"] for v in uit["voorgesteld"]]), (["a", "c"], ["v"]))
        self.assertEqual(([b["baseline_id"] for b in uit["bekend"]], uit["opgave"]), (["a"], "LV-01"))
        self.assertEqual(uit["per_opgave"], self.kies(None)["per_opgave"])
        with self.assertRaises(ValueError):
            gekozen(uit, ("b",), None)

    def test_een_opgave_zonder_bekende_ontwikkeling_met_signalen_is_een_fout(self):
        with self.assertRaisesRegex(ValueError, "opgave"):
            gekozen(self.kies("LV-06"), None, None)


class PeriodeEnKaartTest(unittest.TestCase):
    def test_zonder_keuze_de_laatste_dagen_uit_de_kaart_tot_vandaag(self):
        dagen = opdracht()["selectie"]["periode_dagen"]
        self.assertEqual(periode(None, None, dagen, date(2026, 10, 21)).uit(), {"van": "2026-09-22", "tot": "2026-10-21"})
        self.assertEqual(periode(None, "2026-10-01", 30, date(2026, 10, 21)).uit(), {"van": "2026-09-02", "tot": "2026-10-01"})
        self.assertEqual(periode(None, None, 1, date(2026, 10, 21)).uit(), {"van": "2026-10-21", "tot": "2026-10-21"})
        for van, tot in (("2026-10-22", "2026-10-21"), ("gisteren", None), (3, None)):
            with self.assertRaises(ValueError):
                periode(van, tot, 30, date(2026, 10, 21))

    def test_keuzelogica_noemt_de_periode_en_de_getallen_uit_de_kaart(self):
        sel = opdracht()["selectie"]
        uit = kies_overzicht([], [], sel, PERIODE)
        self.assertEqual(uit["periode"], {"van": "2026-09-21", "tot": "2026-10-21"})
        self.assertEqual(len(uit["keuzelogica"]), len(sel["keuzelogica"]))
        self.assertFalse(any("{" in regel for regel in uit["keuzelogica"]))
        self.assertIn(f"hoogstens {sel['bekend']}", uit["keuzelogica"][0])

    def test_een_kaart_met_een_ongeldige_selectie_is_een_fout(self):
        kaart = opdracht()
        for fout in ({"bekend": 0}, {"onder_de_radar": 0}, {"plaatsing": []},
                     {"grenzen": {"bekend": [1, 6]}}, {"grenzen": {**kaart["selectie"]["grenzen"], "bekend": [6, 9]}},
                     {"beweging": kaart["selectie"]["beweging"][1:]}, {"beweging": [*kaart["selectie"]["beweging"], {"id": "stopt"}]},
                     {"relevant": None}, {"relevant": {"beweging": ["stopt"], "kenmerken": {}}},
                     {"relevant": {"beweging": ["remt"], "kenmerken": {"knelpunt": "een nieuw knelpunt"}}}):
            with self.assertRaises(KaartensetError):
                selectie({**kaart, "selectie": {**kaart["selectie"], **fout}})


def rij(card_id, datum, technologie=("TF-07",), outcome="haakt_aan", bron="een.nl", titel=None):
    return {"signal_card_id": card_id, "title": titel or f"Titel {card_id}", "summary": eigen(card_id), "publisher": bron, "url": f"https://{bron}/{card_id}",
            "published_at": datum, "triage": {"outcome": outcome, "poort": poort(technologie)}}


class NietGeplaatstTest(unittest.TestCase):
    def setUp(self):
        self.sel = opdracht()["selectie"]
        self.pf = ontwikkeling("pf", [signaal("geplaatst", "een.nl", "2026-10-01")], innovatie={"ids": ["TF-07"], "herkomst": "mens"})

    def test_relevante_signalen_over_dezelfde_technologie_zonder_plaatsing_in_de_periode(self):
        rijen = [rij("los", "2026-10-02"), rij("andere-technologie", "2026-10-02", ("TF-08",)), rij("te-oud", "2026-08-01"),
                 rij("niet-relevant", "2026-10-02", outcome="geen_aansluiting_aangetoond"), rij("geplaatst", "2026-10-01")]
        voorstel = ontwikkeling("voorstel", [], innovatie_voorstel={"ids": ["TF-07"], "herkomst": "voorstel"})
        zonder = ontwikkeling("zonder", [])
        uit = niet_geplaatst([self.pf, voorstel, zonder], rijen, self.sel, PERIODE)
        self.assertEqual({b: [s["signal_card_id"] for s in r] for b, r in uit.items()}, {"pf": ["los"], "voorstel": ["los"], "zonder": []})
        self.assertEqual(uit["pf"][0]["url"], "https://een.nl/los")

    def test_het_overzicht_telt_ze_per_gebeurtenis_zonder_de_keuze_te_veranderen(self):
        los = {"pf": [rij("a", "2026-10-02", titel="Zelfde nieuws"), rij("b", "2026-10-02", titel="Zelfde nieuws"), rij("c", "2026-10-05")]}
        met = kies_overzicht([self.pf], [], self.sel, PERIODE, los=los)["bekend"][0]
        zonder = kies_overzicht([self.pf], [], self.sel, PERIODE)["bekend"][0]
        self.assertEqual(met["aantallen"]["niet_geplaatst"], 2)
        self.assertEqual([s["signal_card_id"] for s in met["niet_geplaatst"]][0], "c")
        self.assertIn("Ook 2 signalen over dezelfde technologie, nog niet geplaatst", met["waarom"])
        self.assertEqual({k: v for k, v in met["aantallen"].items() if k != "niet_geplaatst"},
                         {k: v for k, v in zonder["aantallen"].items() if k != "niet_geplaatst"})
        self.assertNotIn("nog niet geplaatst", zonder["waarom"])


class DossierPerPeriodeTest(unittest.TestCase):
    def test_met_periode_de_signalen_uit_de_periode_met_akkoord_of_voorstel_oudste_eerst(self):
        view = {"baseline_id": "baseline:b1", "title": "T", "change_sentence": "Z", "kern": None, "kern_voorstel": None, "fase": None,
                "fase_voorstel": None, "knelpunt": None,
                "richting": {"label": "versterkt", "versterkt": 9, "remt": 0, "onbekend": 0, "totaal": 9, "kant": "opbouw"},
                "signals": [signaal("voorstel", "een.nl", "2026-10-05", "voorstel"), signaal("akkoord", "twee.nl", "2026-09-25"),
                            signaal("te-oud", "drie.nl", "2026-08-01"), signaal("bak", "vier.nl", "2026-10-01", "bak")]}
        kaart = opdracht()
        cards = {"voorstel": {"event_mentions": [{"event_type": "production", "direction": "stop", "organizations": [{"original_name": "Vivici"}]}]},
                 "akkoord": gebeurtenis("growth"), "te-oud": gebeurtenis("growth")}
        dossier = bouw_dossier(view, huidige_kaartenset(), kaart, cards, PERIODE)
        self.assertEqual(dossier["periode"], {"van": "2026-09-21", "tot": "2026-10-21"})
        self.assertEqual({nr: (s["signal_card_id"], s["plaatsing"]) for nr, s in dossier["verwijzingen"]["signalen"].items()},
                         {"1": ("akkoord", "akkoord"), "2": ("voorstel", "voorstel")})
        gebeurtenissen = next(b for b in dossier["blokken"] if b["id"] == "gebeurtenissen")["inhoud"]
        self.assertEqual([(g["nr"], g["plaatsing"]) for g in gebeurtenissen], [(1, "akkoord"), (2, "voorstel")])
        self.assertEqual(dossier["ontwikkeling"]["signalen"], {"beschikbaar": 2, "in_dossier": 2, "voorstel": 1})
        richting = next(b for b in dossier["blokken"] if b["id"] == "richting")["inhoud"]
        self.assertEqual((richting["periode"], richting["versterkt"], richting["remt"], richting["label"]),
                         ({"van": "2026-09-21", "tot": "2026-10-21"}, 1, 1, "gemengd"))
        partijen = next(b for b in dossier["blokken"] if b["id"] == "partijen")["inhoud"]
        self.assertEqual([(p["naam"], p["signalen"]) for p in partijen], [("Vivici", [2])])
        zonder = bouw_dossier(view, huidige_kaartenset(), kaart, {})
        self.assertEqual((zonder["periode"], [s["signal_card_id"] for s in zonder["verwijzingen"]["signalen"].values()]), (None, ["te-oud", "akkoord"]))
        self.assertEqual(next(b for b in zonder["blokken"] if b["id"] == "richting")["inhoud"]["totaal"], 9)

    def test_signalen_zonder_plaatsing_krijgen_een_nummer_met_l_en_tellen_niet_mee_voor_de_richting(self):
        view = {"baseline_id": "baseline:b1", "title": "T", "change_sentence": "Z", "richting": {"kant": "opbouw"},
                "signals": [signaal("akkoord", "twee.nl", "2026-09-25")]}
        kaart = {**opdracht(), "niet_geplaatst_signalen": 2}
        rijen = [rij("nieuwst", "2026-10-09"), rij("midden", "2026-10-05"), rij("oudst", "2026-10-01")]
        los = niet_geplaatst([{**view, "innovatie": {"ids": ["TF-07"]}}], rijen, kaart["selectie"], PERIODE)["baseline:b1"]
        dossier = bouw_dossier(view, huidige_kaartenset(), kaart, {"akkoord": gebeurtenis("growth")}, PERIODE, prefix="O1", los=los)
        blok = next(b for b in dossier["blokken"] if b["id"] == "niet_geplaatst")
        self.assertEqual((blok["herkomst"], [(s["nr"], s["titel"]) for s in blok["inhoud"]]),
                         ("code", [("O1-L1", "Titel midden"), ("O1-L2", "Titel nieuwst")]))
        self.assertEqual(blok["inhoud"][0]["technologie"], ["Fermentatie-eiwit: precisiefermentatie"])
        self.assertEqual({nr: (s["url"], s["plaatsing"]) for nr, s in dossier["verwijzingen"]["signalen"].items() if "L" in nr},
                         {"O1-L1": ("https://een.nl/midden", None), "O1-L2": ("https://een.nl/nieuwst", None)})
        self.assertEqual(next(b for b in dossier["blokken"] if b["id"] == "richting")["inhoud"]["totaal"], 1)
        uit = {**kaart, "blokken": [b for b in kaart["blokken"] if b["id"] != "niet_geplaatst"]}
        zonder = bouw_dossier(view, huidige_kaartenset(), uit, {}, PERIODE, prefix="O1", los=los)
        self.assertFalse([nr for nr in zonder["verwijzingen"]["signalen"] if "L" in nr])


if __name__ == "__main__":
    unittest.main()
