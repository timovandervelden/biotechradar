"""Echte Jev-antwoorden als testgeval (stappenplan duiding, stap 1).

Het bestand `tests/fixtures/jev_live_answers.json` komt uit `scripts/export_jev_testgevallen.py` op de VPS.
Zolang het ontbreekt, slaan deze tests over.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from src.radar_app.signal_triage import POORT_VRAGEN, TRIAGE_ANSWER_IDS, deelopgave_vragen, jev_cost, lees_antwoorden
from src.radar_app.triage_regel import TRIAGE_CATALOG_IDS
from src.radar_app.source_scope_jev import normalise_response

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "jev_live_answers.json"


@unittest.skipUnless(FIXTURE.exists(), "Nog geen echte Jev-antwoorden vastgelegd (stap 1).")
class JevLiveAnswerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_real_noul_answers_have_the_sdk_shape(self):
        answers = self.data["noul"]["ruw_antwoord"]["answers"]
        for question_id, answer in answers.items():
            with self.subTest(question_id=question_id):
                self.assertEqual(answer.get("type"), "noul")
                self.assertGreaterEqual(answer["noul"], 0.0)
                self.assertLessEqual(answer["noul"], 1.0)

    def test_triage_reads_every_real_noul_answer(self):
        noul = self.data["noul"]
        probabilities = lees_antwoorden(noul["ruw_antwoord"], {**POORT_VRAGEN, **deelopgave_vragen(list(TRIAGE_CATALOG_IDS))})["kansen"]
        asked = [qid for qid, question in noul["verzoek"]["questions"].items() if question.get("type") == "noul"]
        for question_id in asked:
            if question_id in TRIAGE_ANSWER_IDS:
                with self.subTest(question_id=question_id):
                    self.assertIsNotNone(probabilities[question_id])

    def test_scope_reads_the_real_choice_answer(self):
        choice = self.data["choice"]
        result = normalise_response(choice["ruw_antwoord"])
        labels = choice["verzoek"]["questions"]["domein"]["criteria"]
        self.assertIn(result["domain_label"], labels)

    def test_answers_come_from_jev(self):
        for kind in ("noul", "choice"):
            with self.subTest(kind=kind):
                self.assertIn("jev", self.data[kind]["model_id"].lower())

    def test_real_choice_answer_has_label_confidence_and_probabilities(self):
        answer = self.data["choice"]["ruw_antwoord"]["answers"]["domein"]
        self.assertEqual(answer["type"], "choice")
        self.assertAlmostEqual(sum(answer["probabilities"].values()), 1.0, places=2)
        self.assertEqual(answer["choice"], max(answer["probabilities"], key=answer["probabilities"].get))
        self.assertGreaterEqual(answer["confidence"], 0.0)

    def test_cost_follows_from_real_usage(self):
        for kind in ("noul", "choice"):
            with self.subTest(kind=kind):
                raw = self.data[kind]["ruw_antwoord"]
                self.assertIsInstance(raw["usage"]["input_tokens"], int)
                self.assertAlmostEqual(float(jev_cost(raw)), self.data[kind]["kosten_usd"], places=7)


if __name__ == "__main__":
    unittest.main()
