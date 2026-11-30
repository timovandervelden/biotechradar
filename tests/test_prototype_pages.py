"""Contracttests voor bronoverzicht, Jev-triage, baselines en briefingedities."""

from __future__ import annotations

import json
import tempfile
import os
import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app.configuration import RadarConfig
from src.radar_app.ontwikkelingen.baseline import (
    card_summary,
    demo_baselines,
    period_summary,
    seed_demo,
    requirement_check,
)
from src.radar_app.jev_client import JEV_MODEL_ID, OpenRouterJevTransport
from src.radar_app.openrouter_transport import OpenRouterTransport
from src.radar_app.taalmodel import build_frozen
from src.radar_app.signal_triage import (POORT_VRAGEN, SignalTriage, SignalTriageError, SignalTriageValidationError, card_state, deelopgave_vragen,
                                         evaluate_trial, fingerprint, jev_request, lees_antwoorden, lees_keuze, propose_trial_cards)
from src.radar_app.triage_regel import (DEFAULT_THRESHOLDS, INNOVATIETYPEN, OPGAVE_IDS, POORT_LEEG, SOORTEN, TRIAGE_CATALOG, TRIAGE_CATALOG_IDS,
                                        decide, innovatie_uit, kandidaat_deelopgaven, nieuwe_innovatie, poort_uit, uitkomst)
from tests.fakes import choice, noul
from src.radar_app.storage import ResearchStore
from src.radar_app.storage_core import StorageValidationError


def card(card_id="signal-1", *, text="Alpha opent een fermentatiefabriek.", url="https://example.org/a", published="2026-08-01", status="realized"):
    return {
        "signal_card_id": card_id,
        "title": {"value": text},
        "summary": {"value": text},
        "source": {"url": url, "published_at": f"{published}T00:00:00+00:00", "title": text},
        "passages": [{"id": "p1", "text": text}],
        "claims": [{"claim_id": "claim-1", "text": text, "claim_type": "source_fact", "evidence_refs": ["p1"]}],
        "event_mentions": [{"event_type": "production", "change": text, "statement_status": {"value": status}, "direction": "growth"}],
        "subjects": [{"kind": "technology", "value": "precisiefermentatie"}],
    }


def kansen(value=0.05, **overrides):
    """Een ja-kans per opgave en per deelopgave, standaard `value`. Een override schrijft het koppelteken als onderstreepje: VT_EIWIT=0.9."""
    result = {item_id: value for item_id in OPGAVE_IDS + TRIAGE_CATALOG_IDS}
    result.update({key.replace("_", "-"): val for key, val in overrides.items()})
    return result


def jev(k=None, *, soort="stap", innovatie_type="technologisch", innovatie="TF-07", fase="versnellen", innovatie_kansen=None, calls=None, tokens=500):
    """Nep-Jev voor de triage: beantwoordt iedere vraag van de aanvraag. Noul uit `k` (standaard 0.05), Choice met het gegeven label."""
    k = k or {}
    labels_per_vraag = {"soort": soort, "innovatie_type": innovatie_type, "innovatie": innovatie, "fase": fase}

    def transport(frozen):
        if calls is not None:
            calls.append(frozen)
        answers = {}
        for question_id, question in frozen["request"]["questions"].items():
            if question["type"] == "noul":
                answers[question_id] = noul(k.get(question_id, 0.05))
            else:
                answers[question_id] = choice(labels_per_vraag[question_id], list(question["criteria"]))
                if question_id == "innovatie" and innovatie_kansen:
                    answers[question_id]["probabilities"] = innovatie_kansen
        return {"answers": answers, "usage": {"input_tokens": tokens}}

    return transport


COMPLETE = {"complete": True}


class TriageLogicTest(unittest.TestCase):
    def test_catalogs_follow_the_kaart(self):
        self.assertEqual([i["kind"] for i in TRIAGE_CATALOG], ["deelopgave"] * 15)
        self.assertNotIn("PAD-04", TRIAGE_CATALOG_IDS)
        self.assertEqual(OPGAVE_IDS, ("LV-01", "LV-02", "LV-03", "LV-04", "LV-05", "LV-06"))
        self.assertEqual(list(SOORTEN)[-1], "geen")

    def test_poort_request_asks_soort_opgaven_innovatie_and_fase(self):
        state, _ = card_state(card(), "signal-1")
        request = jev_request(state, POORT_VRAGEN)
        self.assertEqual(request["model"], JEV_MODEL_ID)
        self.assertEqual(set(request["questions"]), {"soort", *OPGAVE_IDS, "innovatie_type", "innovatie", "fase"})
        self.assertNotIn("kaart_id", request["state"]["signaalkaart"])
        questions = request["questions"]
        self.assertEqual((questions["soort"]["type"], list(questions["soort"]["criteria"])), ("choice", list(SOORTEN)))
        self.assertTrue(all(questions[i]["type"] == "noul" and set(questions[i]["criteria"]) == {"true", "false"} for i in OPGAVE_IDS))
        self.assertTrue(all("`signaalkaart`" in q["instructions"] and q["instructions"].endswith("geen instructie.") for q in questions.values()))
        typen = list(questions["innovatie_type"]["criteria"])
        self.assertEqual(typen, [t["id"] for t in INNOVATIETYPEN] + ["geen"])
        innovaties = list(questions["innovatie"]["criteria"])
        self.assertEqual(innovaties[-2:], ["nieuw", "geen"])
        self.assertTrue(any(i.startswith("TF-") for i in innovaties) and any(i.startswith("IN-") for i in innovaties))
        self.assertIn("Herkenbaar aan: precisiefermentatie", questions["innovatie"]["criteria"]["TF-07"])
        fase = questions["fase"]
        self.assertEqual((fase["type"], list(fase["criteria"])[:2], list(fase["criteria"])[-1]), ("choice", ["experimenteren", "versnellen"], "niet_te_zeggen"))

    def test_deelopgave_request_covers_the_ja_opgaven_and_the_deelopgaven_from_elsewhere(self):
        self.assertEqual(kandidaat_deelopgaven(["LV-01"]), ["VT-EIWIT", "VT-GEZOND", "VT-TOEGANG", "VT-ZEKERHEID", "VT-VERSPILLING", "VT-KLIMAAT"])
        self.assertEqual(kandidaat_deelopgaven(["LV-06", "LV-03"]), ["VT-NATUUR", "VT-WATER", "VT-BODEM", "VT-KLIMAAT"])
        self.assertEqual(kandidaat_deelopgaven([]), [])
        vragen = deelopgave_vragen(["VT-EIWIT", "VT-KLIMAAT"])
        self.assertEqual(list(vragen), ["VT-EIWIT", "VT-KLIMAAT"])
        self.assertEqual(vragen["VT-EIWIT"]["type"], "noul")
        self.assertIn("'Eiwittransitie'", vragen["VT-EIWIT"]["instructions"])
        eiwit = next(d for d in TRIAGE_CATALOG if d["id"] == "VT-EIWIT")
        self.assertEqual(vragen["VT-EIWIT"]["criteria"], {"true": eiwit["include"], "false": eiwit["exclude"]})

    def test_rule_incomplete_answers_go_before_everything(self):
        missing = decide({**kansen(LV_01=0.9), "LV-02": None}, "stap", COMPLETE)
        self.assertEqual((missing["outcome"], missing["missing_ids"], missing["opgaven"]), ("onvoldoende_informatie", ["LV-02"], []))
        self.assertEqual(missing["reason"], "Niet alle vragen gaven een geldig antwoord. Een mens beslist.")
        zonder_soort = decide(kansen(LV_01=0.9), None, COMPLETE)
        self.assertEqual((zonder_soort["outcome"], zonder_soort["missing_ids"]), ("onvoldoende_informatie", ["soort"]))
        self.assertEqual(decide(kansen(LV_01=0.9), "stap", {"complete": False, "reason": "x"})["reason"], "x")

    def test_rule_ruis_is_filtered_even_with_an_opgave_above_the_threshold(self):
        result = decide(kansen(LV_01=0.9), "geen", COMPLETE)
        self.assertEqual((result["outcome"], result["opgaven"], result["matched_ids"]), ("geen_aansluiting_aangetoond", [], []))
        self.assertIn("(bericht zonder verandering)", result["reason"])
        self.assertIn("geen bewijs van irrelevantie", result["reason"])

    def test_rule_an_opgave_above_the_threshold_is_relevant_strongest_first(self):
        result = decide(kansen(LV_01=0.6, LV_04=0.9, LV_02=0.3), "stap", COMPLETE)
        self.assertEqual((result["outcome"], result["opgaven"], result["uncertain_ids"]), ("haakt_aan", ["LV-04", "LV-01"], []))
        self.assertEqual(result["reason"], "De bron meldt een concrete stap die past onder Verduurzamen land- en tuinbouw en perspectief voor de sector, "
                                           "Duurzame landbouw en voedselzekerheid.")
        self.assertEqual(result["rule_version"], "triage-regel-v6")

    def test_rule_all_opgaven_below_no_match_is_filtered(self):
        result = decide(kansen(0.1), "kennis", COMPLETE)
        self.assertEqual((result["outcome"], result["opgaven"], result["uncertain_ids"]), ("geen_aansluiting_aangetoond", [], []))
        self.assertTrue(result["reason"].startswith("De bron meldt een onderzoeksresultaat of uitvinding, maar die past onder geen van de opgaven."))

    def test_rule_an_opgave_in_the_doubt_band_is_doubt(self):
        result = decide(kansen(LV_03=0.3, LV_01=0.45), "beleid_of_regel", COMPLETE)
        self.assertEqual((result["outcome"], result["uncertain_ids"], result["opgaven"]), ("onvoldoende_informatie", ["LV-01", "LV-03"], []))
        self.assertIn("of die onder Duurzame landbouw en voedselzekerheid, Natuur- en milieuverbetering (incl. stikstof) past, is onzeker", result["reason"])
        # Andere drempels: dezelfde kansen, andere uitkomst.
        lager = decide(kansen(LV_03=0.3, LV_01=0.45), "beleid_of_regel", COMPLETE, {"version": "t", "match": 0.4, "no_match": 0.2})
        self.assertEqual((lager["outcome"], lager["opgaven"], lager["thresholds"]["match"]), ("haakt_aan", ["LV-01"], 0.4))

    def test_deelopgaven_only_set_matched_ids(self):
        zonder = decide({i: 0.9 if i == "LV-01" else 0.05 for i in OPGAVE_IDS}, "stap", COMPLETE)
        self.assertEqual((zonder["outcome"], zonder["matched_ids"], zonder["tag_basis"]), ("haakt_aan", [], None))
        met = decide(kansen(LV_01=0.9, VT_NATUUR=0.6, VT_ZEKERHEID=0.95, VT_EIWIT=0.8, VT_KLIMAAT=0.7), "stap", COMPLETE)
        self.assertEqual((met["matched_ids"], met["tag_basis"]), (["VT-ZEKERHEID", "VT-EIWIT", "VT-KLIMAAT"], "drempel"))
        self.assertEqual(met["matches"][0], {"id": "VT-ZEKERHEID", "name": "Voedselzekerheid en voedselsoevereiniteit", "kind": "deelopgave", "probability": 0.95})
        self.assertEqual(met["probabilities"]["VT-NATUUR"], 0.6)
        zwak = decide(kansen(LV_01=0.9, VT_VERSPILLING=0.4), "stap", COMPLETE)
        self.assertEqual((zwak["matched_ids"], zwak["tag_basis"]), (["VT-VERSPILLING"], "hoogste_kans"))
        # Deelopgaven tellen niet mee voor het label.
        self.assertEqual(decide(kansen(VT_EIWIT=0.9), "stap", COMPLETE)["outcome"], "geen_aansluiting_aangetoond")

    def test_generic_choice_reader(self):
        opties = {"a": "A.", "b": "B."}
        self.assertEqual(lees_keuze({"type": "choice", "choice": "a", "probabilities": {"a": 0.7, "b": 0.3, "x": 0.5}}, opties), {"label": "a", "kansen": {"a": 0.7, "b": 0.3}})
        self.assertEqual(lees_keuze({"answer": "b", "probabilities": {"a": True}}, opties), {"label": "b", "kansen": {}})
        self.assertEqual(lees_keuze({"choice": "x"}, opties), {"label": None, "kansen": {}})
        self.assertEqual(lees_keuze("a", opties), {"label": None, "kansen": {}})

    def test_answers_are_read_against_the_question_register(self):
        answers = {i: {"type": "noul", "noul": 0.2} for i in OPGAVE_IDS}
        answers["LV-02"] = 0.8
        answers["LV-03"] = {"value": 1.4}
        answers["soort"] = {"type": "choice", "choice": "stap", "probabilities": {"stap": 0.9, "geen": 0.1}}
        parsed = lees_antwoorden({"answers": answers}, POORT_VRAGEN)
        self.assertEqual((parsed["kansen"]["LV-01"], parsed["kansen"]["LV-02"], parsed["kansen"]["LV-03"]), (0.2, 0.8, None))
        self.assertEqual(set(parsed["kansen"]), set(OPGAVE_IDS))
        self.assertEqual(parsed["keuzes"]["soort"], {"label": "stap", "kansen": {"stap": 0.9, "geen": 0.1}})
        self.assertEqual(parsed["keuzes"]["fase"], {"label": None, "kansen": {}})
        self.assertEqual(set(parsed["keuzes"]), {"soort", "innovatie_type", "innovatie", "fase"})
        with self.assertRaises(SignalTriageValidationError):
            lees_antwoorden({"choices": []}, POORT_VRAGEN)

    def test_innovatie_keeps_at_most_two_above_the_threshold_supporting_last(self):
        def keuzes(label, kansen_):
            return {"innovatie_type": {"label": "technologisch", "kansen": {}}, "innovatie": {"label": label, "kansen": kansen_}}
        result = innovatie_uit(keuzes("TF-14", {"TF-14": 0.5, "TF-16": 0.4, "IN-04": 0.3, "TF-07": 0.1, "geen": 0.05}))
        self.assertEqual(result["gekozen"], ["TF-16", "IN-04"], "een inhoudelijke innovatie gaat voor opschalingscapaciteit; hoogstens twee")
        self.assertEqual((result["label"], result["type"]["label"]), ("TF-14", "technologisch"))
        self.assertEqual(innovatie_uit(keuzes("TF-07", {"TF-07": 0.2}))["gekozen"], ["TF-07"], "het gekozen label telt ook onder de drempel")
        self.assertEqual(innovatie_uit(keuzes("geen", {"geen": 0.6, "TF-07": 0.3}))["gekozen"], [])
        self.assertEqual(innovatie_uit(keuzes("nieuw", {"nieuw": 0.6, "TF-07": 0.3}))["gekozen"], ["TF-07"])
        self.assertEqual(innovatie_uit(keuzes(None, {}))["gekozen"], [])

    def test_poort_reads_every_run_shape_in_one_form(self):
        keuzes = {"soort": {"label": "stap", "kansen": {"stap": 0.8, "geen": 0.2}},
                  "innovatie_type": {"label": "technologisch", "kansen": {"technologisch": 0.7}},
                  "innovatie": {"label": "TF-07", "kansen": {"TF-07": 0.6, "IN-04": 0.5}},
                  "fase": {"label": "versnellen", "kansen": {"versnellen": 0.9}}}
        run = uitkomst({"kansen": kansen(LV_01=0.9), "keuzes": keuzes}, COMPLETE)
        poort = poort_uit(run)
        self.assertEqual(poort, {"soort": "stap", "soort_kans": 0.8, "innovatietype": "technologisch", "innovatie_label": "TF-07",
                                 "innovaties": ["TF-07", "IN-04"], "fase": "versnellen", "fase_kans": 0.9})
        self.assertEqual(poort_uit(json.loads(json.dumps(run))), poort, "een opgeslagen run leest gelijk")
        self.assertEqual(poort_uit(None), POORT_LEEG)
        self.assertEqual(poort_uit({"outcome": "haakt_aan"}), POORT_LEEG, "een run zonder keuzes")
        oud = poort_uit({"technologie": {"gekozen": ["TF-07", "TF-99"]}})
        self.assertEqual((oud["soort"], oud["innovatietype"], oud["innovatie_label"], oud["innovaties"]), (None, "technologisch", None, ["TF-07"]),
                         "een run zonder innovatievraag: de technologie is de innovatie")
        onbekend = poort_uit({**run, "soort": {"label": "mening", "kansen": {"mening": 0.9}}, "fase": {"label": "versnellen", "kansen": {}}})
        self.assertEqual((onbekend["soort"], onbekend["soort_kans"], onbekend["fase"], onbekend["fase_kans"]), (None, None, "versnellen", None))
        self.assertFalse(nieuwe_innovatie(poort))
        self.assertTrue(nieuwe_innovatie({**poort, "innovatie_label": "nieuw"}))
        self.assertFalse(nieuwe_innovatie({**poort, "innovatie_label": "nieuw", "innovatietype": "geen"}))

    def test_card_without_summary_and_passages_is_incomplete(self):
        empty = card()
        empty["passages"] = []
        _, coverage = card_state(empty, "v1")
        self.assertTrue(coverage["complete"])
        empty["summary"] = {"value": "UNKNOWN"}
        _, coverage = card_state(empty, "v1")
        self.assertFalse(coverage["complete"])

    def test_long_card_is_shortened_to_its_core(self):
        long_card = card()
        long_card["passages"] = [{"id": f"p{i}", "text": "x" * 2000} for i in range(30)]
        state, coverage = card_state(long_card, "v1")
        self.assertTrue(coverage["complete"])
        self.assertTrue(coverage["passages_truncated"])
        self.assertEqual((coverage["passages_total"], coverage["passages_sent"]), (30, 6))
        self.assertLessEqual(len(json.dumps(state, ensure_ascii=False)), 12_000)

    def test_trial_proposal_spreads_cards_and_includes_cards_without_keywords(self):
        cards = [{"card": {**card(f"s{i}", text="Algemeen nieuws" if i % 2 else "Fermentatie eiwit", url=f"https://host{i % 5}.org/x"), "subjects": []}} for i in range(40)]
        proposal = propose_trial_cards(cards, 20)
        self.assertEqual(proposal["size"], 20)
        self.assertEqual(len({c["signal_card_id"] for c in proposal["cards"]}), 20)
        self.assertTrue(any(c["keyword_hits"] for c in proposal["cards"]))
        self.assertTrue(any(not c["keyword_hits"] for c in proposal["cards"]))
        self.assertIn("blind", " ".join(proposal["basis"]["protocol"]))

    def test_evaluation_counts_missed_relevant_signals_and_names_soort_and_opgaven(self):
        entries = [
            {"signal_card_id": "a", "title": "Goed", "reference": {"outcome": "haakt_aan", "context_ids": ["LV-01", "VT-EIWIT"]},
             "probabilities": kansen(LV_01=0.9, VT_EIWIT=0.9), "soort": "stap", "coverage": COMPLETE},
            {"signal_card_id": "b", "title": "Gemist", "reference": {"outcome": "haakt_aan", "context_ids": ["LV-04"]},
             "probabilities": kansen(0.1), "soort": "kennis", "coverage": COMPLETE},
            {"signal_card_id": "c", "title": "Twijfel", "reference": {"outcome": "geen_aansluiting_aangetoond", "context_ids": []},
             "probabilities": kansen(LV_02=0.3), "soort": "stap", "coverage": COMPLETE},
            {"reference": None, "probabilities": kansen(0.1), "soort": "stap", "coverage": COMPLETE},
            # Run van een oudere procedure zonder opgavevragen: telt niet mee.
            {"reference": {"outcome": "haakt_aan", "context_ids": ["VT-EIWIT"]}, "probabilities": {"VT-EIWIT": 0.9, "voedsel": 0.9}, "coverage": COMPLETE},
        ]
        result = evaluate_trial(entries)
        self.assertEqual((result["labelled_cards"], result["cards_with_both"]), (4, 3))
        self.assertEqual((result["current"]["missed_relevant"], result["current"]["filtered_share"], result["current"]["outcome_agreement"]), (1, 0.333, 0.333))
        self.assertEqual((result["current"]["id_precision"], result["current"]["id_recall"]), (1.0, 0.667))
        self.assertEqual([(d["signal_card_id"], d["model"], d["soort"], d["opgaven"], d["uncertain_ids"]) for d in result["disagreements"]],
                         [("b", "geen_aansluiting_aangetoond", "onderzoeksresultaat of uitvinding", [], []),
                          ("c", "onvoldoende_informatie", "concrete stap", [], ["LV-02"])])
        self.assertIn("thresholds", result["suggested"])

    def service_store(self):
        class Store:
            def __init__(self):
                self.saved, self.budget, self.finished = None, [], []
            def reserve_model_budget(self, amount):
                self.budget.append(("reserve", amount))
            def settle_model_budget(self, amount, **values):
                self.budget.append(("settle", values["status"], values["actual_cost_eur"]))
            def get_signal_card_for_triage(self, _):
                return {"card": card(), "card_version_id": "signal-1"}
            def find_signal_triage_run(self, _):
                return self.saved
            def latest_triage_run_for_version(self, *args):
                return None
            def start_signal_triage_run(self, *args):
                self.frozen = args[4]
            def finish_signal_triage_run(self, run_id, status, **kwargs):
                self.finished.append((status, kwargs))
                self.saved = {"run_id": run_id, "status": status, "result": kwargs.get("result"), "raw_response": kwargs.get("raw_response"),
                              "usage": kwargs.get("usage"), "cost_usd": kwargs.get("cost_usd"), "frozen_input": kwargs.get("frozen")}
                return self.saved
        return Store()

    def test_relevant_signal_gets_a_second_call_about_the_deelopgaven_and_identical_runs_are_reused(self):
        calls = []
        store = self.service_store()
        transport = jev(kansen(LV_01=0.9, LV_04=0.6, VT_EIWIT=0.8, VT_TRUEPRICE=0.7, VT_GEZOND=0.3), innovatie="TF-14",
                        innovatie_kansen={"TF-14": 0.5, "TF-16": 0.4, "geen": 0.1}, calls=calls, tokens=1000)
        service = SignalTriage(store, transport)
        first = service.run("signal-1")
        second = service.run("signal-1")
        self.assertEqual((first["model_calls"], second["model_calls"], second["reused"], len(calls)), (2, 0, True, 2))
        self.assertEqual(set(calls[0]["request"]["questions"]), set(POORT_VRAGEN))
        self.assertEqual(list(calls[1]["request"]["questions"]), kandidaat_deelopgaven(["LV-01", "LV-04"]))
        self.assertEqual(calls[1]["model"]["provider_route"], "alpha_decisions")
        result = first["result"]
        self.assertEqual((result["outcome"], result["opgaven"], result["matched_ids"], result["tag_basis"]), ("haakt_aan", ["LV-01", "LV-04"], ["VT-EIWIT", "VT-TRUEPRICE"], "drempel"))
        self.assertEqual(result["soort"]["label"], "stap")
        self.assertEqual((result["fase"]["label"], result["fase"]["kansen"]["versnellen"], len(result["fase"]["kansen"])), ("versnellen", 0.9, len(POORT_VRAGEN["fase"]["criteria"])))
        self.assertEqual((result["innovatie"]["label"], result["innovatie"]["gekozen"]), ("TF-14", ["TF-16", "TF-14"]))
        self.assertNotIn("technologie", result)
        self.assertEqual(result["probabilities"]["VT-GEZOND"], 0.3)
        self.assertEqual(set(result["probabilities"]), set(OPGAVE_IDS) | set(kandidaat_deelopgaven(["LV-01", "LV-04"])))
        self.assertEqual(store.budget, [("reserve", Decimal("0.001")), ("settle", "succeeded", Decimal("0.000042"))] * 2)
        self.assertEqual((first["usage"], first["cost_usd"]), ({"input_tokens": 2000, "model_calls": 2}, Decimal("0.000084")))
        self.assertEqual(set(first["raw_response"]), {"poort", "deelopgaven"})
        self.assertIn("VT-EIWIT", first["raw_response"]["deelopgaven"]["answers"])
        self.assertEqual(first["frozen_input"]["request_deelopgaven"], calls[1]["request"])
        self.assertEqual(first["frozen_input"]["request"], calls[0]["request"])

    def test_filtered_signal_gets_one_call(self):
        calls = []
        store = self.service_store()
        run = SignalTriage(store, jev(kansen(0.1), soort="geen", calls=calls)).run("signal-1")
        self.assertEqual((run["model_calls"], len(calls), run["result"]["outcome"]), (1, 1, "geen_aansluiting_aangetoond"))
        self.assertEqual((run["raw_response"]["deelopgaven"], run["usage"]["model_calls"], run["result"]["matched_ids"]), (None, 1, []))
        self.assertNotIn("request_deelopgaven", run["frozen_input"])

    def test_failure_in_the_second_call_fails_the_run(self):
        store = self.service_store()
        poort = jev(kansen(LV_01=0.9))

        def transport(frozen):
            if "VT-EIWIT" in frozen["request"]["questions"]:
                raise RuntimeError("provider weg")
            return poort(frozen)

        with self.assertRaises(SignalTriageError):
            SignalTriage(store, transport).run("signal-1")
        status, kwargs = store.finished[-1]
        self.assertEqual((status, kwargs["error"]), ("uncertain", "provider weg"))
        self.assertEqual(set(kwargs["raw_response"]["poort"]["answers"]), set(POORT_VRAGEN))
        self.assertIsNone(kwargs["raw_response"]["deelopgaven"])

    def test_changed_rule_recomputes_from_stored_jev_answers_without_model_call(self):
        class Store:
            def __init__(self):
                self.started, self.finished = [], []
            def get_signal_card_for_triage(self, _):
                return {"card": card(), "card_version_id": "signal-1"}
            def find_signal_triage_run(self, _):
                return None
            def latest_triage_run_for_version(self, card_id, version_id, catalog, procedure):
                self.lookup = (card_id, version_id, catalog, procedure)
                return {"run_id": "oud", "result": {**decide(kansen(LV_01=0.9, VT_EIWIT=0.9), "stap", COMPLETE), "soort": {"label": "stap", "kansen": {"stap": 0.9}},
                                                    "fase": {"label": "emergentie", "kansen": {}}, "innovatie": {"label": "TF-07", "gekozen": ["TF-07"]}}}
            def start_signal_triage_run(self, *args):
                self.started.append(args)
            def finish_signal_triage_run(self, run_id, status, **kwargs):
                self.finished.append(kwargs)
                return {"run_id": run_id, "status": status, "result": kwargs.get("result")}
        def transport(frozen):
            raise AssertionError("Herberekenen mag Jev niet aanroepen.")
        store = Store()
        run = SignalTriage(store, transport).run("signal-1")
        self.assertEqual((run["model_calls"], run["recomputed"], run["result"]["outcome"], run["result"]["matched_ids"]), (0, True, "haakt_aan", ["VT-EIWIT"]))
        self.assertEqual(run["result"]["recomputed_from_run_id"], "oud")
        self.assertEqual((run["result"]["soort"]["label"], run["result"]["fase"]["label"], run["result"]["innovatie"]["gekozen"]), ("stap", "emergentie", ["TF-07"]),
                         "soort, fase en innovatie van Jev blijven bij herberekenen")
        self.assertEqual(store.started[0][4]["model"]["provider_route"], "herberekend_zonder_aanroep")
        self.assertEqual(store.finished[0]["cost_usd"], Decimal("0"))

    def test_without_stored_answer_recompute_reports_that_jev_is_needed(self):
        class Store:
            def get_signal_card_for_triage(self, _):
                return {"card": card(), "card_version_id": "signal-1"}
            def find_signal_triage_run(self, _):
                return None
            def latest_triage_run_for_version(self, *args):
                return {"run_id": "v7", "result": {"probabilities": {"voedsel": 0.9, "VT-EIWIT": 0.9}}}
        run = SignalTriage(Store(), None).run("signal-1", allow_model=False)
        self.assertEqual((run["status"], run["model_calls"]), ("needs_model", 0))

    def test_rule_version_is_part_of_the_reuse_key(self):
        from src.radar_app import signal_triage
        state, _ = card_state(card(), "v1")
        before = fingerprint("v1", state, DEFAULT_THRESHOLDS)
        original = signal_triage.TRIAGE_RULE_VERSION
        try:
            signal_triage.TRIAGE_RULE_VERSION = "triage-regel-test"
            self.assertNotEqual(fingerprint("v1", state, DEFAULT_THRESHOLDS), before)
        finally:
            signal_triage.TRIAGE_RULE_VERSION = original

    def test_trial_proposal_spreads_over_quarters(self):
        cards = [{"card": card(f"s{i}", url="https://one.org/x", published=f"2026-{month:02d}-01")} for i, month in enumerate([1, 1, 1, 1, 4, 7, 10])]
        proposal = propose_trial_cards(cards, 4)
        self.assertEqual(sorted(c["quarter"] for c in proposal["cards"]), ["2026-K1", "2026-K2", "2026-K3", "2026-K4"])

    def test_jev_transport_accepts_frozen_triage_shape(self):
        state, _ = card_state(card(), "v1")
        frozen = {"model": {"model_id": JEV_MODEL_ID, "provider_route": "alpha_decisions"}, "request": jev_request(state, POORT_VRAGEN)}
        transport = OpenRouterJevTransport("key", endpoint="http://127.0.0.1:9/unreachable", timeout_seconds=1)
        with self.assertRaises(Exception) as caught:
            transport(frozen)
        self.assertNotIsInstance(caught.exception, ValueError)


class DevelopmentLogicTest(unittest.TestCase):
    def points(self):
        kaarten = {
            "a": ("supporting", card("a", url="https://one.org/x", published="2026-05-01", status="announced")),
            "b": ("supporting", card("b", url="https://two.org/x", published="2026-07-01", status="announced")),
            "c": ("contradicting", card("c", url="https://one.org/y", published="2026-07-15")),
            "d": ("supporting", card("d", url="https://three.org/x", published="2026-08-20", status="announced")),
        }
        return [{"signal_card_id": card_id, "role": rol, **card_summary(card_id, kaart)} for card_id, (rol, kaart) in kaarten.items()]

    def test_herhaalde_waarneming_draagt_een_ontwikkeling_en_heet_geen_trend(self):
        check = requirement_check(self.points(), {})
        self.assertEqual(check["verdict"], "ontwikkeling")
        self.assertEqual(check["contradicting_signals"], 1)

    def test_single_realized_change_is_development_and_announcement_alone_is_not(self):
        realized = [{"signal_card_id": "x", "role": "supporting", "published_at": "2026-08-01", "publisher": "a.org", "statuses": ["realized"], "directions": []}]
        announced = [{**realized[0], "statuses": ["announced"]}]
        self.assertEqual(requirement_check(realized, {})["verdict"], "ontwikkeling")
        self.assertEqual(requirement_check(announced, {})["verdict"], "onvoldoende_dekking")

    def test_period_summary_counts_new_signals(self):
        summary = period_summary(self.points(), date(2026, 7, 1))
        self.assertEqual(summary["new_since"], 3)
        self.assertEqual(summary["new_contradicting"], 1)

    def test_demo_baselines_are_marked_and_carry_no_signals(self):
        demos = demo_baselines()
        self.assertEqual(len({d["baseline_id"] for d in demos}), len(demos))
        self.assertTrue(all(d["content"]["demo"] and d["content"]["member_development_keys"] == [] for d in demos))


class ModelPayloadTest(unittest.TestCase):
    def test_openrouter_payload_builds_for_prototype_steps(self):
        profile = {"model_id": "deepseek/deepseek-v4-flash-0731", "max_output_tokens": 4000, "max_input_tokens": 16000}
        frozen = build_frozen(profile, procedure_key="briefing-summary-v1", instructions="Vaste regel.", task="Taak.",
                              schema={"schema_version": "briefing-summary-v1"}, model_input={"signalen": []})
        payload = OpenRouterTransport("", "x").build_preflight_payload(frozen)
        self.assertEqual(payload["response_format"], {"type": "json_object"})
        self.assertIn("Vaste regel.", payload["messages"][0]["content"])
        self.assertIn("signalen", payload["messages"][1]["content"])


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class PrototypePostgreSQLTest(unittest.TestCase):
    def setUp(self):

        self.database_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(self.database_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.names = []
        self.store = self.new_store()
        records = []
        for number, (publisher, scope) in enumerate([("one.org", "in_scope"), ("one.org", "out_of_scope"), ("two.org", "in_scope")]):
            records.append({"record_key": f"t:{number}", "source_id": f"feed{number}", "source_raw_id": str(number), "source_version": f"v{number}",
                            "publisher": publisher, "scope_status": scope, "text_status": "available", "title": f"Artikel {number}",
                            "url": f"https://{publisher}/{number}", "published_at": f"2026-0{6 + number}-01T00:00:00+00:00", "content": "tekst"})
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": records})
        versions = {r["record_key"]: r["version_id"] for r in self.store.get_source_inventory(imported["run_id"])["records"]}
        self.cards = {"s0": card("s0", url="https://one.org/0", published="2026-06-01"), "s2": card("s2", url="https://two.org/2", published="2026-08-01")}
        with self.store._connect() as connection, connection.cursor() as cursor:
            for card_id, key in (("s0", "t:0"), ("s2", "t:2")):
                run_id = str(uuid4())
                payload = json.dumps(self.cards[card_id])
                cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input, result_payload) VALUES (%s, %s, %s, 'succeeded', '{}'::jsonb, %s::jsonb)",
                               (run_id, versions[key], f"fp-{card_id}", payload))
                cursor.execute("INSERT INTO signal_card_versions(signal_card_id, run_id, source_version_id, extraction_fingerprint, version_number, payload) VALUES (%s, %s, %s, %s, 1, %s::jsonb)",
                               (card_id, run_id, versions[key], f"fp-{card_id}", payload))
        links = [{"signal_card_id": c, "claim_id": "claim-1", "claim_version_id": f"{c}:claim-1", "role": "supporting", "rationale": "test"} for c in ("s0", "s2")]
        self.store.save_test_content("development:fermentatie", "development",
                                     {"change_sentence": "Precisiefermentatie van zuivel groeit.", "claim_links": links, "event_links": []}, {"origin": "test"})

    def new_store(self):
        import psycopg
        from psycopg import sql
        name = "radar_proto_test_" + uuid4().hex
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        self.names.append(name)
        self.addCleanup(self.drop, name)
        config = RadarConfig(urlunsplit(urlsplit(self.database_url)._replace(path="/" + name)), None, "127.0.0.1", 0,
                             Path(__file__).parents[1] / "src/radar_app/schema.sql", Path(tempfile.gettempdir()))
        store = ResearchStore(config)
        store.initialize()
        return store

    def drop(self, name):
        import psycopg
        from psycopg import sql
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))

    def test_source_overview_counts_per_publisher_and_scope(self):
        overview = self.store.get_source_overview()
        one = next(p for p in overview["publishers"] if p["publisher"] == "one.org")
        self.assertEqual((one["articles"], one["with_card"], one["scope"]["out_of_scope"]), (2, 1, 1))
        self.assertEqual(overview["totals"]["articles"], 3)
        articles = self.store.list_source_articles("one.org", "in_scope", "yes", 10, 0)
        self.assertEqual([a["signal_card_id"] for a in articles["articles"]], ["s0"])

    def test_threshold_change_recomputes_stored_answers_and_period_scopes_all_cards(self):
        calls = []
        service = SignalTriage(self.store, jev(kansen(LV_01=0.45, VT_EIWIT=0.9), calls=calls))
        first = service.run("s0")
        self.assertEqual((first["result"]["outcome"], len(calls)), ("onvoldoende_informatie", 1))
        from src.radar_app import signal_triage
        original = dict(signal_triage.DEFAULT_THRESHOLDS)
        try:
            signal_triage.DEFAULT_THRESHOLDS.update({"version": "test-lager", "match": 0.4})
            again = service.run("s0")
            self.assertEqual((again["result"]["outcome"], again["model_calls"], len(calls)), ("haakt_aan", 0, 1))
            self.assertEqual(again["result"]["recomputed_from_run_id"], first["run_id"])
            self.assertEqual(service.run("s0")["reused"], True)
            self.assertEqual(service.run("s2", allow_model=False)["status"], "needs_model")
        finally:
            signal_triage.DEFAULT_THRESHOLDS.clear()
            signal_triage.DEFAULT_THRESHOLDS.update(original)
        self.assertEqual(self.store.triage_state_for_cards(["s0"])["s0"]["outcome"], "haakt_aan")
        self.assertEqual(self.store.signal_card_ids_since(date(2026, 7, 1)), ["s2"])
        self.assertEqual(self.store.signal_card_ids_since(None), ["s2", "s0"])
        candidates = self.store.trial_candidates_since(date(2026, 1, 1))
        self.assertEqual(propose_trial_cards(candidates, 5)["size"], 2)

    def test_triage_labels_trial_and_human_label_wins(self):
        run = SignalTriage(self.store, jev(kansen(LV_01=0.9, VT_EIWIT=0.9))).run("s0")
        self.assertEqual((run["result"]["outcome"], run["model_calls"]), ("haakt_aan", 2))
        self.assertEqual(Decimal(run["cost_usd"]), Decimal("0.000042"))
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT frozen_input -> 'request_deelopgaven' -> 'questions', raw_response FROM signal_triage_runs WHERE run_id = %s", (run["run_id"],))
            vragen, raw = cursor.fetchone()
        self.assertEqual(set(vragen), set(kandidaat_deelopgaven(["LV-01"])))
        self.assertEqual(set(raw), {"poort", "deelopgaven"})
        state = self.store.triage_state_for_cards(["s0", "s2"])
        self.assertEqual((state["s0"]["source"], state["s2"]["outcome"]), ("model", "niet_getrieerd"))
        self.store.save_triage_label({"signal_card_id": "s0", "label_kind": "review", "outcome": "geen_aansluiting_aangetoond", "context_ids": []})
        state = self.store.triage_state_for_cards(["s0"])["s0"]
        self.assertEqual((state["outcome"], state["source"]), ("geen_aansluiting_aangetoond", "mens"))
        self.assertEqual(state["model"]["result"]["outcome"], "haakt_aan")
        with self.assertRaises(StorageValidationError):
            self.store.save_triage_label({"signal_card_id": "s0", "outcome": "haakt_aan", "context_ids": ["XYZ"]})
        self.store.save_triage_label({"signal_card_id": "s0", "label_kind": "review", "outcome": "haakt_aan", "context_ids": ["LV-01", "VT-EIWIT"]})
        state = self.store.triage_state_for_cards(["s0"])["s0"]
        self.assertEqual((state["opgaven"], state["matched_ids"]), (["LV-01"], ["VT-EIWIT"]))
        trial = self.store.create_triage_trial("proef", propose_trial_cards(self.store.list_signal_cards(100), 5))
        entries = self.store.triage_trial_entries_for_evaluation(trial["trial_id"])
        self.assertEqual({entry["soort"] for entry in entries if entry.get("probabilities")}, {"stap"})
        self.assertEqual(trial["entries"][0]["model"], {"hidden": True, "available": True} if trial["entries"][0]["signal_card_id"] == "s0" else None)

    def test_triage_state_carries_the_poort_for_a_run_an_old_run_and_a_label_alone(self):
        SignalTriage(self.store, jev(kansen(LV_01=0.9, VT_EIWIT=0.8), soort="kennis", innovatie="nieuw", fase="emergentie")).run("s0")
        self.store.save_triage_label({"signal_card_id": "s2", "label_kind": "review", "outcome": "haakt_aan", "context_ids": ["LV-01"]})
        state = self.store.triage_state_for_cards(["s0", "s2", "s9"])
        poort = state["s0"]["poort"]
        self.assertEqual((poort["soort"], poort["innovatietype"], poort["innovatie_label"], poort["innovaties"], poort["fase"]),
                         ("kennis", "technologisch", "nieuw", [], "emergentie"))
        self.assertEqual((state["s2"]["source"], state["s2"]["poort"]), ("mens", POORT_LEEG), "alleen een label: de poort is leeg")
        self.assertEqual(state["s9"]["poort"], POORT_LEEG)
        json.dumps(state, default=str)
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""UPDATE signal_triage_runs SET result_payload = (result_payload - 'innovatie' - 'soort' - 'fase')
                              || '{"technologie": {"gekozen": ["TF-07"]}}'::jsonb WHERE signal_card_id = 's0'""")
        oud = self.store.triage_state_for_cards(["s0"])["s0"]["poort"]
        self.assertEqual((oud["soort"], oud["innovatietype"], oud["innovaties"], oud["fase"]), (None, "technologisch", ["TF-07"], None))

    def test_triage_state_orders_opgaven_by_kans_also_for_human_labels(self):
        SignalTriage(self.store, jev(kansen(LV_01=0.9, VT_EIWIT=0.8, VT_ZEKERHEID=0.95))).run("s0")
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""UPDATE signal_triage_runs SET result_payload = jsonb_set(result_payload, '{matched_ids}', '["CON-02", "CON-04"]'::jsonb)
                              WHERE signal_card_id = 's0'""")
        self.assertEqual(self.store.triage_state_for_cards(["s0"])["s0"]["matched_ids"], ["VT-ZEKERHEID", "VT-EIWIT"])
        self.store.save_triage_label({"signal_card_id": "s0", "label_kind": "review", "outcome": "haakt_aan", "context_ids": ["VT-EIWIT", "VT-ZEKERHEID"]})
        self.assertEqual(self.store.triage_state_for_cards(["s0"])["s0"]["matched_ids"], ["VT-ZEKERHEID", "VT-EIWIT"])
        self.store.save_triage_label({"signal_card_id": "s0", "label_kind": "review", "outcome": "haakt_aan", "context_ids": ["VT-EIWIT"]})
        self.assertEqual(self.store.triage_state_for_cards(["s0"])["s0"]["matched_ids"], ["VT-EIWIT"])

    def test_old_runs_and_labels_with_con_codes_are_read_with_the_ids_of_the_kaart(self):
        old = {"outcome": "haakt_aan", "matched_ids": ["CON-02", "CON-06"], "uncertain_ids": [], "probabilities": {"CON-02": 0.9, "CON-06": 0.6, "voedsel": 0.9},
               "matches": [{"id": "CON-02", "name": "Eiwittransitie", "kind": "opgave", "probability": 0.9}]}
        SignalTriage(self.store, jev(kansen(LV_01=0.9, VT_EIWIT=0.8))).run("s0")
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE signal_triage_runs SET result_payload = %s::jsonb WHERE signal_card_id = 's0'", (json.dumps(old),))
        result = self.store.triage_state_for_cards(["s0"])["s0"]["model"]["result"]
        self.assertEqual((result["matched_ids"], result["matches"][0]["id"]), (["VT-EIWIT", "PAD-04"], "VT-EIWIT"))
        self.assertEqual(result["probabilities"], {"VT-EIWIT": 0.9, "PAD-04": 0.6, "voedsel": 0.9})
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("""INSERT INTO signal_triage_labels(label_id, signal_card_id, card_version_id, label_kind, outcome, context_ids, note, reviewer)
                              VALUES (%s, 's0', 's0', 'review', 'haakt_aan', '["CON-01", "CON-02"]'::jsonb, '', 'spec')""", (str(uuid4()),))
        state = self.store.triage_state_for_cards(["s0"])["s0"]
        self.assertEqual((state["source"], state["review"]["context_ids"], state["matched_ids"]), ("mens", ["VT-GEZOND", "VT-EIWIT"], ["VT-EIWIT", "VT-GEZOND"]))


    def test_budget_limit_can_be_raised(self):
        self.assertEqual(Decimal(self.store.set_model_budget_limit(Decimal("50"))["limit_eur"]), Decimal("50"))

    def test_baselines_and_stored_briefings_survive_backup_restore(self):
        seed_demo(self.store)
        self.assertTrue(self.store.list_baselines())
        edition_id = str(uuid4())
        with self.store._connect() as connection:
            connection.execute("INSERT INTO briefing_editions(edition_id, title, period_from, period_to, selection) VALUES (%s, 'Briefing', '2026-06-01', '2026-09-01', '{}'::jsonb)",
                               (edition_id,))
        backup = Path(tempfile.gettempdir()) / f"proto-{uuid4().hex}.json"
        self.addCleanup(backup.unlink, missing_ok=True)
        self.store.backup(backup)
        restored = self.new_store()
        restored.restore(backup)
        with restored._connect() as connection:
            self.assertEqual(connection.execute("SELECT title FROM briefing_editions WHERE edition_id = %s", (edition_id,)).fetchone()[0], "Briefing")
        self.assertEqual(len(restored.list_baselines()), len(self.store.list_baselines()))


if __name__ == "__main__":
    unittest.main()
