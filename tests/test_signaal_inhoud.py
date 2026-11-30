"""Inhoud van een signaal: alinea's zonder websiteruis, bewijs per waarde, keuzelijsten uit de kaarten en de inhoud op de kaart."""

from __future__ import annotations

import json
import os
import threading
import unittest
from unittest import mock

from src.radar_app import signaal_inhoud
from src.radar_app.inhoud_op_kaart import bewijsalineas, bewijsteksten, met_feitenblad, met_inhoud
from src.radar_app.kaart_context import huidige_kaartenset
from src.radar_app.taalmodel import TaalmodelFout
from src.radar_app.signaal_inhoud import SignaalInhoud, alineas, is_ruis, keuzelijsten, normaliseer
from src.radar_app.signal_triage import card_state
from src.radar_app.storage import StorageBudgetError

import test_plaatsing as placement_tests
from fakes import PROFILE

ARTIKEL = (
    "### Van DNA naar voedsel. Nederland is klein maar produceert veel voedsel. Stikstof en droogte zetten druk op het systeem. "
    "### Waarom het telt Veredelaars werken half blind. Een zaadpartij toetsen kost nu een heel seizoen. Met de techniek weten zij het direct. "
    "### Volgende stap Het team werkt aan een spin-out. Biotech Booster steunt het team."
)
MENU = "[Skip to content]( \"Skip to content\") * [Newsletter]( * [Advertise]( * [Over ons]( * [Contact]("
LINKS = "Topics: [meal replacement]( \"meal replacement\") Organisations: [Natural Products Canada]( \"Natural Products Canada\") [Novagevity]( \"Novagevity\")"
COOKIES = "Without a subpoena, voluntary compliance on the part of your Internet Service Provider, information stored for this purpose cannot be used."


def kaart(card_id, tekst, samenvatting="Korte samenvatting."):
    return {"signal_card_id": card_id, "title": {"value": f"Titel {card_id}"}, "summary": {"value": samenvatting, "evidence_refs": ["p1"]},
            "summary_sentences": [{"text": samenvatting, "evidence_refs": ["p1"]}],
            "source": {"publisher": "biotechbooster.nl", "url": f"https://x.nl/{card_id}", "published_at": "2026-10-16"},
            "passages": [{"id": "p1", "text": tekst}]}


def nepmodel(frozen):
    """Antwoordt met bewijs uit de eerste en laatste alinea, plus waarden die de code moet weggooien."""
    ids = [a["id"] for a in frozen["model_input"]["alineas"]]
    eerste, laatste = ids[0], ids[-1]
    content = {
        "samenvatting": [{"zin": "Het artikel gaat over voedsel uit Nederland.", "bewijs": [eerste]},
                         {"zin": "Het team werkt aan een spin-out.", "bewijs": [laatste]},
                         {"zin": "Zin zonder bekende alinea.", "bewijs": ["a99"]}],
        "innovatie": {"tekst": "Een techniek om DNA te lezen.", "bewijs": [eerste]},
        "probleem_en_waarde": {"tekst": "Een zaadpartij toetsen kost nu een seizoen.", "bewijs": [laatste]},
        "partij_soort": [{"tekst": "Het team", "keuze": "onbekend", "bewijs": [laatste]},
                         {"tekst": "Verzonnen soort", "keuze": "bestaat_niet", "bewijs": [laatste]}],
        "innovatiefase": {"keuze": "ontwikkeling", "bewijs": [laatste]},
        "zoekt_of_nodig": [],
        "samenwerking": [],
        "volgende_stap": {"tekst": "Een spin-out.", "bewijs": []},
        "genoemde_instrumenten": [{"tekst": "Biotech Booster", "keuze": "Biotech Booster (NGF)", "bewijs": [laatste]}],
    }
    return {"content": json.dumps(content), "usage": {"prompt_tokens": 900, "completion_tokens": 200}}


class Opslag:
    def __init__(self, cards):
        self.cards, self.runs = cards, []

    def get_signal_card_for_triage(self, card_id):
        return {"card": self.cards[card_id], "card_version_id": card_id} if card_id in self.cards else None

    def signal_inhoud_for_cards(self, card_ids):
        laatste = {}
        for run in self.runs:
            if run["status"] == "succeeded" and run["result"]["signal_card_id"] in card_ids:
                laatste[run["result"]["signal_card_id"]] = run["result"]
        return laatste

    def get_current_model_profile(self, step):
        return {**PROFILE, "model_id": "extractiemodel"} if step == "extraction" else None

    def start_ai_run(self, table, run_id, frozen):
        self.runs.append({"table": table, "run_id": run_id, "frozen": frozen, "status": "running"})

    def finish_ai_run(self, table, run_id, status, **velden):
        next(r for r in self.runs if r["run_id"] == run_id).update(status=str(status), result=velden.get("result"))

    def reserve_model_budget(self, amount):
        pass

    def settle_model_budget(self, *args, **kwargs):
        pass


class AlineasTest(unittest.TestCase):
    def test_knipt_op_lege_regel_kop_en_zinsgrens_en_ieder_stuk_is_letterlijk(self):
        tekst = "Eerste alinea.\n\nTweede alinea. ### Kop Derde deel. " + "Lange zin met woorden. " * 60
        stukken, weggelaten = alineas(tekst, max_tekens=300)
        self.assertEqual(([s["id"] for s in stukken], weggelaten), ([f"a{n}" for n in range(1, len(stukken) + 1)], 0))
        self.assertEqual([s["tekst"] for s in stukken[:2]], ["Eerste alinea.", "Tweede alinea."])
        self.assertTrue(stukken[2]["tekst"].startswith("### Kop"))
        self.assertTrue(all(len(s["tekst"]) <= 300 and s["tekst"] in tekst for s in stukken))

    def test_menu_linklijst_en_cookietekst_gaan_niet_mee(self):
        stukken, weggelaten = alineas("\n\n".join([MENU, ARTIKEL, LINKS, COOKIES]))
        self.assertEqual(([s["tekst"][:12] for s in stukken], weggelaten), (["### Van DNA ", "### Waarom h", "### Volgende"], 3))

    def test_een_link_in_lopende_tekst_is_geen_ruis(self):
        self.assertFalse(is_ruis("We spraken met het project [**Haplotagging**]( over hun techniek en hun weg door het programma van Biotech Booster."))
        self.assertTrue(is_ruis(MENU))


class KeuzelijstenTest(unittest.TestCase):
    def test_keuzelijsten_komen_uit_de_kaarten(self):
        lijsten, index = keuzelijsten(), huidige_kaartenset().instrumentindex
        self.assertEqual(list(lijsten["innovatiefasen"]), list(index["innovatiefase_naar_instrument"]))
        self.assertIn("KS-FINANCIERING", lijsten["knelpuntsoorten"])
        self.assertIn("spin_off", lijsten["partijsoorten"])
        self.assertTrue({"RVO-WBSO", "Biotech Booster (NGF)", signaal_inhoud.ANDERS} <= set(lijsten["instrumenten"]))


class NormaliseerTest(unittest.TestCase):
    def test_houdt_alleen_waarden_met_bekend_bewijs_en_bekende_keuze(self):
        stukken, _ = alineas(ARTIKEL)
        uit = normaliseer(json.loads(nepmodel({"model_input": {"alineas": stukken}})["content"]), {"a1", "a2", "a3"}, keuzelijsten())
        self.assertEqual(len(uit["samenvatting"]), 2)
        self.assertEqual([p["keuze"] for p in uit["partij_soort"]], ["onbekend"])
        self.assertEqual(uit["innovatiefase"], {"keuze": "ontwikkeling", "bewijs": ["a3"]})
        self.assertIsNone(uit["volgende_stap"])
        self.assertEqual(uit["niet_genoemd"], ["zoekt_of_nodig", "samenwerking", "volgende_stap"])

    def test_te_weinig_samenvattingszinnen_met_bewijs_is_ongeldig(self):
        with self.assertRaises(TaalmodelFout):
            normaliseer({"samenvatting": [{"zin": "Eén zin.", "bewijs": ["a1"]}]}, {"a1"}, keuzelijsten())


UITKOMST = {"signal_card_id": "s1", "kaartversie": signaal_inhoud.KAART["versie"],
            "alineas": [{"id": "a1", "tekst": "Eerste alinea."}, {"id": "a2", "tekst": "Tweede alinea."}, {"id": "a3", "tekst": "Derde alinea."}],
            "inhoud": {"samenvatting": [{"zin": "Zin een.", "bewijs": ["a1"]}, {"zin": "Zin twee.", "bewijs": ["a3"]}],
                       "innovatie": {"tekst": "Een techniek.", "bewijs": ["a3"]}, "partij_soort": [], "niet_genoemd": ["partij_soort"]}}


class InhoudOpKaartTest(unittest.TestCase):
    def test_samenvatting_van_de_inhoud_vervangt_die_van_de_extractie(self):
        uit = met_inhoud(kaart("s1", "tekst"), UITKOMST)
        self.assertEqual(uit["summary"], {"value": "Zin een. Zin twee.", "evidence_refs": ["a1", "a3"], "derived_from": "inhoud"})
        self.assertEqual(uit["summary_sentences"][1], {"text": "Zin twee.", "evidence_refs": ["a3"]})
        self.assertEqual(met_feitenblad(uit)["feitenblad"]["regels"][0]["items"][0]["tekst"], "Een techniek.")
        self.assertEqual(bewijsteksten(uit), {"p1": "tekst", "a1": "Eerste alinea.", "a2": "Tweede alinea.", "a3": "Derde alinea."})
        self.assertEqual([a["id"] for a in bewijsalineas(uit)], ["a1", "a3"])

    def test_een_gecorrigeerde_kaart_houdt_haar_samenvatting(self):
        uit = met_inhoud(kaart("s1", "tekst", "Door een mens gecorrigeerd."), UITKOMST, gecorrigeerd=True)
        self.assertEqual(uit["summary"]["value"], "Door een mens gecorrigeerd.")
        self.assertEqual(uit["inhoud"]["innovatie"]["tekst"], "Een techniek.")

    def test_zonder_inhoud_blijft_de_kaart_zoals_zij_is(self):
        origineel = kaart("s1", "tekst")
        self.assertIs(met_inhoud(origineel, None), origineel)
        self.assertEqual(bewijsalineas(origineel), [])
        self.assertNotIn("feitenblad", origineel)
        self.assertIn("feitenblad", met_feitenblad(origineel))

    def test_triage_leest_inhoud_en_de_alineas_met_bewijs(self):
        state, dekking = card_state(met_inhoud(kaart("s1", "x" * 5000), UITKOMST), "s1")
        self.assertEqual(state["samenvatting"], "Zin een. Zin twee.")
        self.assertEqual(state["inhoud"], {"innovatie": "Een techniek."})
        self.assertEqual([p["id"] for p in state["bronpassages"]], ["a1", "a3"])
        self.assertEqual(dekking["passage_ids_sent"], ["a1", "a3"])

    def test_triage_zonder_inhoud_leest_de_eerste_passages(self):
        state, _ = card_state(kaart("s1", "x" * 5000), "s1")
        self.assertNotIn("inhoud", state)
        self.assertEqual([(p["id"], len(p["tekst"])) for p in state["bronpassages"]], [("p1", 700)])


class SignaalInhoudTest(unittest.TestCase):
    def test_vult_de_inhoud_en_slaat_haar_op_bij_de_kaart(self):
        opslag = Opslag({"s1": kaart("s1", "\n\n".join([MENU, ARTIKEL, COOKIES]))})
        stap = SignaalInhoud(opslag, nepmodel, lambda: PROFILE, require_managed=False)
        self.assertEqual(stap.zonder_inhoud(["s1"]), ["s1"])
        uitkomst = stap.vul(["s1", "onbekend"])
        self.assertEqual((uitkomst["gelukt"], [f["signal_card_id"] for f in uitkomst["fouten"]]), (["s1"], ["onbekend"]))
        run = opslag.runs[0]
        self.assertEqual((run["table"], run["frozen"]["procedure"]["procedure_key"], run["frozen"]["model"]["model_id"]),
                         ("signal_inhoud_runs", signaal_inhoud.PROCEDURE, "extractiemodel"))
        self.assertEqual(len(run["frozen"]["model_input"]["alineas"]), 3)
        self.assertEqual((run["result"]["weggelaten"], run["result"]["card_version_id"]), (2, "s1"))
        self.assertEqual(len(run["result"]["inhoud"]["samenvatting"]), 2)
        self.assertEqual(stap.zonder_inhoud(["s1"]), [])

    def test_verwerkt_kaarten_tegelijk_en_meldt_de_voortgang(self):
        n = signaal_inhoud.GELIJKTIJDIG
        opslag = Opslag({f"s{i}": kaart(f"s{i}", ARTIKEL) for i in range(2 * n)})
        samen = threading.Barrier(n, timeout=5)  # lukt alleen als n aanroepen tegelijk lopen

        def model(frozen):
            samen.wait()
            return nepmodel(frozen)
        voortgang = []
        uitkomst = SignaalInhoud(opslag, model, lambda: PROFILE, require_managed=False).vul(list(opslag.cards), lambda *a: voortgang.append(a))
        self.assertEqual((sorted(uitkomst["gelukt"]), uitkomst["fouten"]), (sorted(opslag.cards), []))
        self.assertEqual((voortgang[0], voortgang[-1]), ((0, 2 * n, 0), (2 * n, 2 * n, 0)))

    def test_stopt_na_een_reeks_fouten_achter_elkaar(self):
        opslag = Opslag({f"s{i}": kaart(f"s{i}", ARTIKEL) for i in range(40)})

        def model(frozen):
            raise RuntimeError("429 te veel verzoeken")
        uitkomst = SignaalInhoud(opslag, model, lambda: PROFILE, require_managed=False).vul(list(opslag.cards))
        self.assertIn("429 te veel verzoeken", uitkomst["gestopt"])
        self.assertLess(uitkomst["model_calls"], signaal_inhoud.FOUTEN_OP_RIJ + signaal_inhoud.GELIJKTIJDIG)
        self.assertEqual(uitkomst["overgeslagen"], 40 - uitkomst["model_calls"])

    def test_budgetfout_stopt_de_stap(self):
        class ZonderBudget(Opslag):
            def reserve_model_budget(self, amount):
                raise StorageBudgetError("Het budget is op.")
        opslag = ZonderBudget({f"s{i}": kaart(f"s{i}", ARTIKEL) for i in range(20)})
        with self.assertRaises(StorageBudgetError):
            SignaalInhoud(opslag, nepmodel, lambda: PROFILE, require_managed=False).vul(list(opslag.cards))
        self.assertLessEqual(len(opslag.runs), signaal_inhoud.GELIJKTIJDIG)

    def test_zonder_model_start_niets(self):
        with self.assertRaises(TaalmodelFout):
            SignaalInhoud(Opslag({}), None, lambda: PROFILE, require_managed=False).vul(["s1"])


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class SignaalInhoudPostgreSQLTest(unittest.TestCase):
    TEXTS = placement_tests.PlacementPostgreSQLTest.TEXTS
    setUp = placement_tests.PlacementPostgreSQLTest.setUp
    new_store = placement_tests.PlacementPostgreSQLTest.new_store
    drop = placement_tests.PlacementPostgreSQLTest.drop

    def test_iedere_lezer_ziet_de_inhoud_op_de_kaart(self):
        with mock.patch.object(signaal_inhoud, "resolve_profile", return_value=dict(PROFILE)):
            uitkomst = SignaalInhoud(self.store, nepmodel, lambda: PROFILE, require_managed=False).vul(["s1"])
        self.assertEqual(uitkomst["gelukt"], ["s1"])
        verwacht = "Het artikel gaat over voedsel uit Nederland. Het team werkt aan een spin-out."

        kaart_triage = self.store.get_signal_card_for_triage("s1")["card"]
        self.assertEqual((kaart_triage["summary"]["value"], kaart_triage["summary"]["derived_from"]), (verwacht, "inhoud"))
        self.assertEqual(kaart_triage["inhoud"]["innovatie"]["tekst"], "Een techniek om DNA te lezen.")
        self.assertEqual({r["signal_card_id"]: r["summary"] for r in self.store.all_signal_feed_rows()}["s1"], verwacht)
        self.assertEqual(self.store.placement_card_passages(["s1"])["s1"][0]["id"], "a1")
        self.assertEqual(self.store.cards_by_id(["s1"])["s1"]["summary"]["value"], verwacht)
        run_id = next(c["run_id"] for c in self.store.list_signal_cards(10) if c["card"]["signal_card_id"] == "s1")
        self.assertEqual(self.store.get_signal_card_run(run_id)["current_input"]["summary"]["value"], verwacht)
        self.assertEqual(set(self.store.signal_inhoud_for_cards(["s1", "s2"])), {"s1"})


if __name__ == "__main__":
    unittest.main()
