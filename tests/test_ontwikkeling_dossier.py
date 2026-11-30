"""Het dossier van één ontwikkeling: het oordeel en zijn uitleg uit de haakjes, de instrumenten en de passende knelpunten, op de echte kaarten."""
import unittest
from datetime import date, timedelta

from src.radar_app.kaart_context import huidige_kaartenset
from src.radar_app.ontwikkelingen.dossier import dossier
from src.radar_app.ontwikkelingen.kern import kaart

VANDAAG = date(2026, 11, 5)
KAART = kaart()["ontwikkelkaart"]
HAAK = {h["id"]: h for h in KAART["beweging"]["haakjes"]}
# Alle signalen van de radar per maand: een gelijke inname, zodat het aandeel de beweging van de ontwikkeling volgt.
INNAME = {f"2026-{m:02d}": 100 for m in range(1, 11)}


def signaal(card_id, datum, status="akkoord", regio="nl"):
    return {"signal_card_id": card_id, "published_at": datum, "placement_status": status, "regio": regio, "role": "supporting",
            "title": card_id, "publisher": "bron.nl"}


def ontwikkeling(**anders):
    """Een ontwikkeling in de eiwittransitie die doorzet: alles versterkt, de fase schoof een stap op, het tempo stijgt."""
    basis = {
        "baseline_id": "baseline:test", "title": "Opschaling precisiefermentatie", "kind": "ontwikkeling",
        "change_sentence": "Bedrijven schalen precisiefermentatie op.",
        "kern": {"deelopgave": "VT-EIWIT", "pad": "PAD-03", "herkomst": "mens"},
        "fase": {"fase": "institutionaliseren", "kant": "opbouw", "herkomst": "mens"}, "fase_voorstel": None,
        "opgaven": [{"deelopgave": "VT-EIWIT", "plek_eerder": {"fase": "versnellen", "kant": "opbouw",
                                                               "basis": {"stemmen": {"versnellen": 7}, "signalen": 12}}}],
        "innovatie": {"ids": ["TF-07"], "herkomst": "mens"}, "innovatie_voorstel": None,
        "richting_alles": {"versterkt": 9, "remt": 0, "onbekend": 1},
        "period": {"by_month": [{"month": m, "total": n} for m, n in (("2026-06", 2), ("2026-08", 4), ("2026-09", 5), ("2026-10", 3))]},
        "signals": [signaal("s-nieuw", "2026-10-20"), signaal("s-oud", "2026-10-01", regio="europa"), signaal("s-wacht", "2026-10-25", "voorstel")],
        "feiten": {"statussen": [{"status": "realized", "aantal": 6}, {"status": "planned", "aantal": 2}],
                   "soorten": [{"soort": "production", "aantal": 10}], "bronnen": [{"bron": "bron.nl", "aantal": 2}], "partijen": []},
        "counts": {"akkoord": 2, "voorstel": 1}, "knelpunt": None,
    }
    return {**basis, **anders}


def maak(view, inname=INNAME):
    return dossier(view, huidige_kaartenset(), VANDAAG, inname)


def uitkomsten(d):
    return {h["id"]: h["uitkomst"] for h in d["beweging"]["haakjes"]}


def uitleg(d):
    return KAART["beweging"]["regels"][d["beweging"]["regel"]]["uitleg"].format(**d["beweging"]["uitleg"])


class OordeelTest(unittest.TestCase):
    def test_versterkend_met_een_stap_op_de_x_curve_zet_door(self):
        d = maak(ontwikkeling())
        self.assertEqual(d["beweging"]["oordeel"], "zet_door")
        self.assertEqual(uitkomsten(d)["fase_stap"], "ok")
        self.assertEqual(uitkomsten(d)["tempo"], "ok")
        self.assertEqual(d["bewijs"]["signalen"], ["s-nieuw", "s-oud"])

    def test_zet_door_ook_met_een_essentieel_bewijspunt_op_nee(self):
        punten = {b["id"]: 0.9 for b in kaart()["deelopgaven"]["VT-EIWIT"]["bewijspunten"]}
        essentieel = next(b["id"] for b in kaart()["deelopgaven"]["VT-EIWIT"]["bewijspunten"] if b["essentieel"])
        punten[essentieel] = HAAK["bewijspunten"]["nee_onder"] - 0.1
        d = maak(ontwikkeling(briefing_jev={"bijdrage": {"VT-EIWIT": punten}}))
        self.assertEqual(uitkomsten(d)["bewijspunten"], "let_op")
        self.assertEqual(d["beweging"]["oordeel"], "zet_door")

    def test_een_op_drie_remmende_gebeurtenissen_remt_ook_als_de_fase_opschuift(self):
        regel = HAAK["richting"]
        remt = regel["remt_deel"] * 3
        d = maak(ontwikkeling(richting_alles={"versterkt": regel["remt_van"] * 3 - remt, "remt": remt, "onbekend": 0}))
        self.assertEqual(uitkomsten(d)["richting"], "remt")
        self.assertEqual(uitkomsten(d)["fase_stap"], "ok")
        self.assertEqual(d["beweging"]["oordeel"], "remt")

    def test_lang_geen_signaal_met_akkoord_staat_stil_en_telt_de_nieuwere_voorstellen(self):
        laatste = VANDAAG - timedelta(days=HAAK["laatste_signaal"]["stil_na_dagen"] + 1)
        d = maak(ontwikkeling(signals=[signaal("s-oud", laatste.isoformat()), signaal("s-wacht", "2026-10-25", "voorstel"),
                                       signaal("s-ouder-voorstel", "2026-01-01", "voorstel")]))
        laatste_signaal = next(h for h in d["beweging"]["haakjes"] if h["id"] == "laatste_signaal")
        self.assertEqual(laatste_signaal["uitkomst"], "stil")
        self.assertEqual(laatste_signaal["waarde"]["wacht"], 1)
        self.assertEqual(d["beweging"]["oordeel"], "staat_stil")

    def test_een_stap_terug_op_de_x_curve_zet_niet_door(self):
        d = maak(ontwikkeling(opgaven=[{"deelopgave": "VT-EIWIT", "plek_eerder": {"fase": "stabiliseren", "kant": "opbouw"}}],
                              period={"by_month": []}))
        self.assertEqual(uitkomsten(d)["fase_stap"], "remt")
        self.assertEqual(d["beweging"]["oordeel"], "gemengd")

    def test_meer_signalen_bij_een_nog_snellere_groei_van_de_inname_is_een_dalend_tempo(self):
        groei = {**{m: 50 for m in ("2026-05", "2026-06", "2026-07")}, **{m: 1000 for m in ("2026-08", "2026-09", "2026-10")}}
        tempo = next(h for h in maak(ontwikkeling(), groei)["beweging"]["haakjes"] if h["id"] == "tempo")
        self.assertEqual((tempo["waarde"]["nu"], tempo["waarde"]["ervoor"]), (0.4, 1.3))
        self.assertEqual(tempo["uitkomst"], "let_op")

    def test_zonder_signalen_van_de_radar_in_de_maanden_is_het_tempo_onbekend(self):
        self.assertEqual(uitkomsten(maak(ontwikkeling(), {}))["tempo"], "onbekend")

    def test_zonder_gebeurtenis_met_een_richting_is_het_oordeel_onbekend(self):
        d = maak(ontwikkeling(richting_alles={"versterkt": 0, "remt": 0, "onbekend": 3}))
        self.assertEqual(d["beweging"]["oordeel"], "onbekend")

    def test_versterkend_zonder_eerdere_fase_is_versterkt_ook_als_het_tempo_stijgt(self):
        d = maak(ontwikkeling(opgaven=[{"deelopgave": "VT-EIWIT"}]))
        self.assertEqual((uitkomsten(d)["fase_stap"], uitkomsten(d)["tempo"]), ("onbekend", "ok"))
        self.assertEqual(d["beweging"]["oordeel"], "versterkt")
        self.assertTrue(uitleg(d).startswith("9 gebeurtenissen in Nederland versterken, 0 remmen."))

    def test_versterkend_op_dezelfde_fase_noemt_die_fase(self):
        d = maak(ontwikkeling(opgaven=[{"deelopgave": "VT-EIWIT", "plek_eerder": {"fase": "institutionaliseren", "kant": "opbouw"}}]))
        self.assertEqual(d["beweging"]["oordeel"], "versterkt")
        self.assertIn("De fase staat nog op institutionaliseren.", uitleg(d))

    def test_de_uitleg_noemt_de_getallen_van_de_regel_die_besliste(self):
        self.assertEqual(uitleg(maak(ontwikkeling())),
                         "9 gebeurtenissen in Nederland versterken, 0 remmen. De fase schoof op van versnellen naar institutionaliseren.")
        terug = maak(ontwikkeling(opgaven=[{"deelopgave": "VT-EIWIT", "plek_eerder": {"fase": "stabiliseren", "kant": "opbouw"}}]))
        self.assertIn("Maar de fase ging terug van stabiliseren naar institutionaliseren.", uitleg(terug))

    def test_alleen_de_haakjes_uit_de_regels_tellen_mee(self):
        mee = {h["id"] for h in maak(ontwikkeling())["beweging"]["haakjes"] if h["telt_mee"]}
        self.assertEqual(mee, {"richting", "fase_stap", "laatste_signaal"})


class InstrumentenTest(unittest.TestCase):
    def test_zonder_passend_instrument_noemt_het_dossier_de_witte_vlekken_die_passen(self):
        nodig = {"s-nieuw": {"soort": "KS-REGELS", "kans": 0.9}}
        instrumenten = maak(ontwikkeling(briefing_jev={"nodig": nodig}))["rvo"]["instrumenten"]
        self.assertEqual(instrumenten["past"], [])
        # Fase van de instrumenten markt, institutionaliseren, een pad gericht op consumptie, en partijen noemen regels.
        self.assertEqual(instrumenten["gat"], ["WV-02", "WV-03", "WV-05", "WV-08"])
        # Het Groeifonds voor cellulaire agricultuur dekt precisiefermentatie, maar niet de marktfase.
        self.assertEqual(instrumenten["andere_fase"], [{"id": "NGF-CELLULAIRE-AGRICULTUUR", "fasen": ["verkennen", "ontwikkelen", "opschalen"]}])
        self.assertEqual(instrumenten["instrumentfase"], ["markt"])

    def test_met_onbekende_fase_is_niet_te_zeggen_wat_past(self):
        instrumenten = maak(ontwikkeling(fase=None, fase_voorstel=None))["rvo"]["instrumenten"]
        self.assertIsNone(instrumenten["past"])
        self.assertEqual(instrumenten["gat"], [])

    def test_een_genoemd_instrument_staat_er_een_keer_met_zijn_signalen(self):
        feiten = {**ontwikkeling()["feiten"], "instrumenten": [
            {"signal_card_id": "s-nieuw", "keuze": "RVO-WBSO", "tekst": "WBSO-aanvraag"},
            {"signal_card_id": "s-oud", "keuze": "RVO-WBSO", "tekst": "WBSO"},
            {"signal_card_id": "s-oud", "keuze": None, "tekst": "EIC Accelerator"}]}
        genoemd = maak(ontwikkeling(feiten=feiten))["rvo"]["instrumenten"]["genoemd"]
        self.assertEqual(genoemd, [{"id": "RVO-WBSO", "naam": None, "signalen": ["s-nieuw", "s-oud"]},
                                   {"id": None, "naam": "EIC Accelerator", "signalen": ["s-oud"]}])


class KnelpuntenTest(unittest.TestCase):
    NODIG = {"s-nieuw": {"soort": "KS-REGELS", "kans": 0.9}, "s-oud": {"soort": "KS-REGELS", "kans": 0.8},
             "s-wacht": {"soort": "KS-FINANCIERING", "kans": 0.7}, "s-elders": {"soort": "KS-KETEN", "kans": 0.9},
             "s-twijfel": {"soort": "KS-KETEN", "kans": 0.1}}

    def test_wat_partijen_noemen_telt_per_soort_vanaf_de_drempel_alleen_voor_eigen_signalen(self):
        stokt = maak(ontwikkeling(briefing_jev={"nodig": self.NODIG}))["stokt"]
        self.assertEqual(stokt["nodig"], {"KS-REGELS": 2, "KS-FINANCIERING": 1})

    def test_knelpunt_met_het_mechanisme_dat_partijen_noemen_gaat_voor(self):
        knelpunten = maak(ontwikkeling(briefing_jev={"nodig": self.NODIG}))["stokt"]["knelpunten"]
        # Alleen knelpunten die de eiwittransitie of een mechanisme van precisiefermentatie noemen; regels (2) voor geld (1).
        self.assertEqual([k["id"] for k in knelpunten], ["KG2", "KG3", "KG4", "KG5"][:KAART["stokt"]["knelpunten"]["max"]])
        self.assertEqual({k["status"] for k in knelpunten}, {"voorstel"})

    def test_het_gekoppelde_knelpunt_staat_vooraan(self):
        d = maak(ontwikkeling(briefing_jev={"nodig": self.NODIG}, knelpunt={"id": "KG6", "naam": "Ketenaansluiting"}))
        self.assertEqual(d["stokt"]["knelpunten"][0], {"id": "KG6", "status": "gekoppeld"})
        self.assertEqual(d["stokt"]["gekoppeld"], {"id": "KG6", "naam": "Ketenaansluiting"})
        self.assertEqual(d["beweging"]["let_op"][0], {"kaart": "KG6", "veld": "verergert_als", "index": 0})

    def test_het_uitgangspunt_van_een_passend_knelpunt_gaat_voor(self):
        zonder = maak(ontwikkeling())["rvo"]["uitgangspunten"]
        met = maak(ontwikkeling(knelpunt={"id": "KG6", "naam": "Ketenaansluiting"}))["rvo"]["uitgangspunten"]
        self.assertNotEqual(zonder[0], "PR-12")
        # De knelpuntenkaart verbindt KG6 met uitgangspunt PR-12.
        self.assertEqual(met, ["PR-12", *[u for u in zonder if u != "PR-12"]])


class InnovatieTest(unittest.TestCase):
    def test_de_hoofdinnovatie_eerst_met_type_en_dan_wat_zij_ook_raakt(self):
        over = maak(ontwikkeling(innovatie={"ids": ["TF-07", "IN-04"], "herkomst": "mens"}))["over"]
        self.assertEqual([(i["id"], i["type"], i["herkomst"], i["hoofd"]) for i in over["innovatie"]],
                         [("TF-07", "technologisch", "mens", True), ("IN-04", "financieel_en_business", "mens", False)])
        self.assertEqual(over["innovatie"][0]["naam"], "Fermentatie-eiwit: precisiefermentatie")
        self.assertTrue(over["mechanismen"], "de technologie heeft mechanismen uit de lens")
        self.assertNotIn("technologie", over)

    def test_zonder_technologie_geen_mechanismen_en_geen_tegenvragen_uit_de_lens(self):
        over = maak(ontwikkeling(innovatie=None, innovatie_voorstel={"ids": ["IN-04"], "herkomst": "voorstel"}, kern={}))["over"]
        self.assertEqual([(i["id"], i["herkomst"], i["hoofd"]) for i in over["innovatie"]], [("IN-04", "voorstel", True)])
        self.assertEqual((over["mechanismen"], over["tegenvragen"]), ([], []))

    def test_bewust_geen_vaste_innovatie_is_een_lege_lijst(self):
        self.assertEqual(maak(ontwikkeling(innovatie={"ids": [], "herkomst": "mens"}))["over"]["innovatie"], [])


class BeschrijvingTest(unittest.TestCase):
    def test_secties_per_regio_worden_rijen_met_verwijzingen(self):
        beschrijving = {"herkomst": "ai", "secties": [
            {"id": "wat", "zinnen": [{"zin": "Het groeit.", "signaal_ids": ["s-nieuw"]}]},
            {"id": "in_nederland", "zinnen": [{"zin": "Een fabriek in Ede.", "signaal_ids": ["s-nieuw"]}]},
            {"id": "elders", "zinnen": [{"zin": "Een fabriek in Iowa.", "signaal_ids": []}]}]}
        gebeurt = maak(ontwikkeling(beschrijving=beschrijving))["over"]["gebeurt"]
        self.assertEqual(gebeurt["rijen"], {"nl": [{"zin": "Een fabriek in Ede.", "refs": ["s-nieuw"], "herkomst": "ai"}],
                                            "wereld": [{"zin": "Een fabriek in Iowa.", "refs": [], "herkomst": "ai"}]})
        self.assertEqual(gebeurt["terugval"], [])

    def test_tekst_van_een_medewerker_staat_er_als_een_rij(self):
        beschrijving = {"herkomst": "mens", "secties": [{"id": "wat", "zinnen": [{"zin": "Eigen tekst.", "signaal_ids": []}]}]}
        gebeurt = maak(ontwikkeling(beschrijving=beschrijving))["over"]["gebeurt"]
        self.assertEqual(gebeurt["rijen"], {})
        self.assertEqual(gebeurt["terugval"], [{"zin": "Eigen tekst.", "refs": [], "herkomst": "mens"}])


if __name__ == "__main__":
    unittest.main()
