"""Pagina Beleid: rol en stand per kernpunt, het oordeel per dossier, de indeling door Jev en mens, de markt en wat nieuw is."""
import unittest
from datetime import date
from unittest.mock import patch

from src.radar_app import beleid
from src.radar_app.kaartenset import load_kaartenset

VANDAAG = date(2026, 11, 12)
KS = load_kaartenset()
PAGINA = KS.beleidsankers["beleidspagina"]
PUNTEN = {p["ref"]: p for p in beleid.kernpunten(KS.beleidsankers, VANDAAG)}
REF = {p["kop"]: ref for ref, p in PUNTEN.items()}
WENNINK_NOVEL_FOOD = REF["Novel food-toelating duurt te lang voor eiwitbedrijven"]
PROEVERIJ = REF["Kabinet wil proeverijmodel voor novel foods in heel Europa"]
PROEFTUINEN = REF["Biotech Act I: proeftuinen in het levensmiddelenrecht, maar niet voor novel food"]
MYCELIUM = REF["Mycelium-eiwit uit fermentatie toegelaten als novel food"]
NGT = REF["NGT-planten van categorie 1 vallen niet onder het GGO-recht"]
AMBITIE = REF["Groene biotech moet voedsel duurzamer en zekerder maken"]


def versie(ref, nummer, knelpunt, herkomst="jev", *, keuze_uit="knelpunt", kop=None, schuurt=False, rol=None, kansen=None):
    return {"kernpunt": ref, "kop": kop or PUNTEN[ref]["kop"], "version_number": nummer, "keuze_uit": keuze_uit, "knelpunt": knelpunt,
            "rol": rol, "lijn": None, "schuurt": schuurt, "herkomst": herkomst, "kansen": kansen or {}, "created_at": None}


def ontwikkeling(baseline_id, oordeel, *knelpunten, demo=False):
    return {"baseline_id": baseline_id, "title": f"Ontwikkeling {baseline_id}", "demo": demo,
            "dossier": {"stokt": {"knelpunten": [{"id": k, "status": s} for k, s in knelpunten]}, "beweging": {"oordeel": oordeel}}}


def rij(card_id, titel, published="2026-11-02", category="beleid"):
    return {"signal_card_id": card_id, "title": titel, "summary": None, "published_at": published, "arrived_at": None,
            "publisher": "Tweede Kamer", "url": f"https://bron.nl/{card_id}", "category": category}


# Het voorbeeld KG2 uit het plan: probleem uit Wennink, plan uit de agenda, een regel als voorstel en een regel van kracht.
KG2 = [versie(WENNINK_NOVEL_FOOD, 1, "KG2"), versie(PROEVERIJ, 1, "KG2"), versie(PROEFTUINEN, 1, "KG2"), versie(MYCELIUM, 1, "KG2")]


class KernpuntTest(unittest.TestCase):
    def test_rol_uit_het_anker_een_afwijking_op_het_kernpunt_en_regel_bij_een_regel(self):
        self.assertEqual(PUNTEN[WENNINK_NOVEL_FOOD]["rol_kaart"], "probleem")
        self.assertEqual(PUNTEN[AMBITIE]["rol_kaart"], "richting", "een ambitie zonder probleem")
        self.assertEqual(PUNTEN[REF["Bedrijven vinden EFSA-toets voor novel foods te zwaar"]]["rol_kaart"], "probleem")
        self.assertEqual(PUNTEN[PROEVERIJ]["rol_kaart"], "plan")
        self.assertEqual({p["rol_kaart"] for p in PUNTEN.values() if p["regel"]}, {"regel"})

    def test_aangenomen_is_van_kracht_vanaf_de_datum_van_toepassing(self):
        regel = lambda vanaf: {"stand": "aangenomen", "geldt_vanaf": vanaf}
        self.assertEqual(beleid.regelstand(regel("2028-07-17"), VANDAAG), "aangenomen")
        self.assertEqual(beleid.regelstand(regel("2026-11-12"), VANDAAG), "van_kracht")
        self.assertEqual(beleid.regelstand(regel(None), VANDAAG), "van_kracht", "zonder datum geldt de regel direct")
        self.assertEqual(beleid.regelstand({"stand": "voorstel", "geldt_vanaf": None}, VANDAAG), "voorstel")
        self.assertEqual((PUNTEN[NGT]["regel"]["stand"], PUNTEN[MYCELIUM]["regel"]["stand"]), ("aangenomen", "van_kracht"))


class GeldendTest(unittest.TestCase):
    KOP = {ref: p["kop"] for ref, p in PUNTEN.items()}

    def test_mens_gaat_voor_nieuwere_jev_en_een_oude_kop_telt_niet(self):
        versies = [versie(NGT, 1, "KG1"), versie(NGT, 2, "KO1", "mens"), versie(NGT, 3, "KG2")]
        self.assertEqual(beleid.geldend(versies, self.KOP)[NGT]["knelpunt"], "KO1")
        oud = [versie(NGT, 1, "KG1"), versie(NGT, 2, "KO1", "mens", kop="Een andere kop")]
        self.assertEqual(beleid.geldend(oud, self.KOP)[NGT]["knelpunt"], "KG1")

    def test_een_versie_die_een_lijn_koos_telt_niet(self):
        versies = [versie(NGT, 1, None, "mens", keuze_uit="lijn"), versie(NGT, 2, None, keuze_uit="lijn")]
        self.assertNotIn(NGT, beleid.geldend(versies, self.KOP))
        self.assertEqual(beleid.geldend([*versies, versie(NGT, 3, "KG1")], self.KOP)[NGT]["knelpunt"], "KG1")


class OordeelTest(unittest.TestCase):
    def oordeel(self, schuurt=False, regel=(), markt=(), rol=()):
        return beleid.oordeel({"schuurt": {True} if schuurt else set(), "regel": set(regel), "markt": set(markt), "rol": set(rol)},
                              PAGINA["oordeel_regels"])

    def test_eerste_regel_uit_de_kaart_die_past_wint(self):
        self.assertEqual(self.oordeel(True, ["van_kracht"], ["zet_door"]), "schuurt", "schuurt gaat voor alles")
        self.assertEqual(self.oordeel(regel=["voorstel", "van_kracht"], markt=["zet_door"]), "markt_wacht")
        self.assertEqual(self.oordeel(regel=["voorstel", "van_kracht"], markt=["remt"]), "regel_geldt")
        self.assertEqual(self.oordeel(regel=["aangenomen"], markt=["staat_stil"]), "regel_onderweg")
        self.assertEqual(self.oordeel(regel=["aangekondigd"], rol=["regel"]), "plan_zonder_regel")
        self.assertEqual(self.oordeel(rol=["probleem", "plan"]), "plan_zonder_regel")
        self.assertEqual(self.oordeel(rol=["probleem"]), "gesignaleerd")


class DossierTest(unittest.TestCase):
    def test_het_voorbeeld_kg2_markt_wacht_op_regel(self):
        markt = [ontwikkeling("b1", "zet_door", ("KG2", "voorstel")), ontwikkeling("b2", "remt", ("KG2", "gekoppeld"), ("KO1", "voorstel")),
                 ontwikkeling("demo", "zet_door", ("KG2", "gekoppeld"), demo=True)]
        uit = beleid.overzicht(KS, [*KG2, versie(AMBITIE, 1, "KG2", "mens")], markt, [], {}, VANDAAG)
        kg2 = next(d for d in uit["dossiers"] if d["id"] == "KG2")
        self.assertEqual({stap: [p["ref"] for p in punten] for stap, punten in kg2["stappen"].items()},
                         {"probleem": [WENNINK_NOVEL_FOOD], "plan": [PROEVERIJ], "regel": [PROEFTUINEN, MYCELIUM]})
        self.assertEqual([(m["ontwikkeling"], m["koppeling"]) for m in kg2["markt"]], [("b2", "gekoppeld"), ("b1", "voorstel")],
                         "gekoppeld eerst; een demo telt niet")
        self.assertEqual(kg2["oordeel"], "markt_wacht")
        opgaven = {o for ref in (WENNINK_NOVEL_FOOD, PROEVERIJ, PROEFTUINEN, MYCELIUM) for o in PUNTEN[ref]["opgaven"]}
        self.assertEqual(kg2["opgaven"], [o for o in KS.opgaven() if o in opgaven], "de opgaven van de kernpunten, in kaartvolgorde")
        self.assertEqual(len(kg2["let_op"]), 4)
        self.assertEqual([d["id"] for d in uit["dossiers"]], ["KG2"], "een knelpunt zonder kernpunt is geen dossier, ook met markt")
        self.assertEqual([p["ref"] for p in uit["richting"]], [AMBITIE, REF["Food2040 maakt land- en tuinbouw efficiënter met AI"]],
                         "richting staat bij de opgave, ook met een knelpunt")
        self.assertEqual(len(uit["zonder_knelpunt"]), len(PUNTEN) - 4 - 2)
        self.assertEqual((uit["te_delen"], uit["model_calls"]), (len(PUNTEN) - 4 - 2, 0))

    def test_mens_zet_schuurt_en_kiest_een_andere_rol(self):
        indeling = [*KG2, versie(PROEVERIJ, 2, "KG2", "mens", rol="probleem"), versie(NGT, 1, "KG1"), versie(NGT, 2, "KG1", "mens", schuurt=True)]
        uit = {d["id"]: d for d in beleid.overzicht(KS, indeling, [], [], {}, VANDAAG)["dossiers"]}
        self.assertEqual([p["ref"] for p in uit["KG2"]["stappen"]["probleem"]], [WENNINK_NOVEL_FOOD, PROEVERIJ])
        self.assertEqual((uit["KG2"]["oordeel"], uit["KG1"]["oordeel"]), ("regel_geldt", "schuurt"))
        self.assertEqual([d for d in uit], ["KG1", "KG2"], "volgorde van de oordelen in de kaart")

    def test_samenvatting_voor_de_ontwikkelkaart(self):
        d = beleid.dossiers(KS, beleid.ingedeeld(KS, KG2, VANDAAG), [])[0]
        self.assertEqual(beleid.samenvatting(d), {"id": "KG2", "oordeel": "regel_geldt", "probleem": 1, "plan": 1,
                                                  "regels": [{"ref": PROEFTUINEN, "kop": PUNTEN[PROEFTUINEN]["kop"], "stand": "voorstel"},
                                                             {"ref": MYCELIUM, "kop": PUNTEN[MYCELIUM]["kop"], "stand": "van_kracht"}]})


class NieuwTest(unittest.TestCase):
    def nieuw(self, vandaag, rows=(), states=None, indeling=KG2):
        punten = beleid.ingedeeld(KS, indeling, vandaag)
        return beleid.nieuw(KS, punten, beleid.dossiers(KS, punten, []), list(rows), states or {}, vandaag)

    def test_standen_en_geplande_stappen_uit_de_kaart(self):
        uit = self.nieuw(date(2026, 7, 20))
        stand = [(n["datum"], n["soort"], n["tekst"]) for n in uit if n["soort"] != "gepland"]
        self.assertEqual(stand, [("2026-06-26", "aangenomen", PUNTEN[NGT]["kop"]), ("2026-06-26", "aangenomen", PUNTEN[REF["NGT-regels werken pas met uitvoeringshandelingen, uiterlijk juli 2028"]]["kop"]),
                                 ("2026-07-03", "aangenomen", PUNTEN[MYCELIUM]["kop"])], "binnen 30 dagen; een stand na vandaag nog niet")
        mycelium = next(n for n in uit if n["tekst"] == PUNTEN[MYCELIUM]["kop"])
        self.assertEqual((mycelium["dossiers"], mycelium["label"]), (["KG2"], "Aangenomen"))
        gepland = [(n["datum"], n["detail"]) for n in uit if n["soort"] == "gepland"]
        self.assertEqual(gepland, [("2026-11-23", "Plenaire stemming EP, eerste lezing (indicatief)"),
                                   ("2026-12-14", "Plenaire stemming EP, eerste lezing (indicatief)")])

    def test_een_regel_die_van_kracht_wordt(self):
        uit = self.nieuw(date(2029, 9, 1))
        self.assertEqual([(n["datum"], n["label"]) for n in uit], [("2029-08-19", "Van kracht")])

    def test_beleidssignalen_met_soort_uit_de_titel_en_dossier_uit_code(self):
        rows = [rij("brief", "Kamerbrief over 2025/0406(COD) en proeftuinen"),
                rij("vragen", "Schriftelijke vragen over de wachttijd bij EFSA", published="2026-11-05"),
                rij("los", "Verslag van een commissiedebat", published="2026-11-06"),
                rij("oud", "Kamerbrief van vroeger", published="2026-09-01"), rij("vak", "Kamervragen in vakmedia", category="vakmedia")]
        states = {"vragen": {"matched_ids": ["VT-EIWIT"], "poort": {"innovaties": []}}, "los": {"matched_ids": [], "poort": {"innovaties": ["TF-01"]}}}
        uit = [n for n in self.nieuw(VANDAAG, rows, states) if n["signal_card_id"]]
        self.assertEqual([(n["signal_card_id"], n["soort"], n["dossiers"]) for n in uit],
                         [("brief", "kamerbrief", ["KG2"]), ("vragen", "kamervragen", ["KG2"]), ("los", None, [])])
        self.assertEqual(uit[2]["label"], PAGINA["beleidssignaal"]["anders"])


class IndelingTest(unittest.TestCase):
    def test_knelpunt_alleen_vanaf_de_drempel_en_geen_is_geen_knelpunt(self):
        answers = {"knelpunt_a-1": {"choice": "KG2", "probabilities": {"KG2": 0.8, "KG3": 0.2}},
                   "knelpunt_a-2": {"choice": "KG2", "probabilities": {"KG2": 0.5, "KG3": 0.5}},
                   "knelpunt_a-3": {"choice": "geen", "probabilities": {"geen": 0.9}},
                   "knelpunt_a-4": {"choice": "onzin"}}
        uit = beleid.lees_indeling(answers, ["a-1", "a-2", "a-3", "a-4", "a-5"], ["KG2", "KG3"], "geen", 0.6)
        self.assertEqual(uit["a-1"], {"knelpunt": "KG2", "kansen": {"KG2": 0.8, "KG3": 0.2}})
        self.assertIsNone(uit["a-2"]["knelpunt"], "onder de drempel: geen knelpunt")
        self.assertIsNone(uit["a-3"]["knelpunt"])
        self.assertNotIn("a-4", uit, "onleesbaar: niet opslaan, de volgende ronde vraagt opnieuw")
        self.assertNotIn("a-5", uit)


class FakeStore:
    def __init__(self, versies=()):
        self.versies = list(versies)

    def beleid_indelingen(self):
        return list(self.versies)

    def save_beleid_indeling(self, kernpunt, kop, knelpunt, herkomst, *, schuurt=False, rol=None, kansen=None, verslag=None, changed_by="medewerker"):
        nummer = 1 + max((v["version_number"] for v in self.versies if v["kernpunt"] == kernpunt), default=0)
        self.versies.append({**versie(kernpunt, nummer, knelpunt, herkomst, kop=kop, schuurt=schuurt, rol=rol, kansen=kansen), "verslag": verslag})
        return self.versies[-1]


class DeelInTest(unittest.TestCase):
    def setUp(self):
        self.calls = []

        def vraag(transport, budget, state, questions):
            self.calls.append((state, questions))
            refs = [p["ref"] for p in state["kernpunten"]]
            return {f"knelpunt_{ref}": {"choice": "KG2", "probabilities": {"KG2": 0.9}} for ref in refs[1:]}, {"model": "jev-test", "kosten_usd": "0.01"}
        patcher = patch.object(beleid, "vraag_jev", vraag)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_zonder_jev_een_duidelijke_fout(self):
        with self.assertRaisesRegex(ValueError, "Jev is niet ingesteld"):
            beleid.deel_in(None, None, FakeStore())

    def test_een_aanroep_voor_alle_kernpunten_ook_na_een_indeling_in_lijnen(self):
        lijnen = [versie(ref, 1, None, "mens", keuze_uit="lijn") for ref in PUNTEN]
        store = FakeStore([*lijnen, versie(NGT, 2, "KG1", "mens")])
        uit = beleid.deel_in(lambda request: None, store, store, VANDAAG)
        state, vragen = self.calls[0]
        gevraagd = [p["ref"] for p in state["kernpunten"]]
        self.assertEqual(len(gevraagd), len(PUNTEN) - 3, "niet het kernpunt van de mens en niet de twee met rol richting")
        self.assertNotIn(AMBITIE, gevraagd)
        self.assertEqual({k["id"] for k in state["knelpunten"]}, set(KS.knelpunten()))
        self.assertIn("geen", vragen[f"knelpunt_{gevraagd[0]}"]["criteria"])
        self.assertIn(PUNTEN[gevraagd[0]]["kop"], vragen[f"knelpunt_{gevraagd[0]}"]["instructions"])
        self.assertEqual((uit["gevraagd"], uit["ingedeeld"], uit["onleesbaar"], uit["model_calls"]), (len(PUNTEN) - 3, len(PUNTEN) - 4, 1, 1))
        jev = [v for v in store.versies if v["herkomst"] == "jev"]
        self.assertEqual((jev[0]["verslag"]["model"], jev[0]["verslag"]["knelpuntenversie"]), ("jev-test", KS.knelpuntenkaart["kaartversie"]))
        nog = beleid.deel_in(lambda request: None, store, store, VANDAAG)
        self.assertEqual((nog["gevraagd"], len(self.calls[1][0]["kernpunten"])), (1, 1), "opnieuw: alleen het onleesbare kernpunt")


if __name__ == "__main__":
    unittest.main()
