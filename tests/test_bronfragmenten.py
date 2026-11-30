"""Bronfragmenten: letterlijke stukken uit de bron, zonder navigatie."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from src.radar_app import signal_extraction
from src.radar_app.bronfragmenten import is_navigation, select_fragments, split_passage
from tests.test_signal_extraction import source_record, v3_model_output

LIVE = Path(__file__).resolve().parent / "fixtures" / "jev_live_answers.json"
ARTICLE = (
    "[Skip to main content]( [![Image 1: Site]( \"Site\") * * * Your source for news [Follow:]( \"Facebook\")[_X_]( \"X\")\n"
    "Home | News | Protein | Subscribe\n"
    "General Mills, Mars and Kellanova sued major US sugar producers over alleged price fixing between 2017 and 2024. "
    "The plaintiffs say producers shared real-time pricing data through a clearinghouse.\n"
    "Prices of granulated sugar reached record highs during the alleged conspiracy, according to the complaint. "
    "ASR Group denied the allegations.\n"
    "Share this article: [Facebook]( [LinkedIn]( [Email](\n"
    "Copyright 2026 - All rights reserved"
)


def v3_card() -> dict:
    record = source_record()["record"]
    passages = signal_extraction.build_passages(record, "ver-1")
    return signal_extraction._normalise_model_output_v3(v3_model_output(), record, "ver-1", passages)


class FragmentTests(unittest.TestCase):
    def test_real_navigation_passage_is_recognised(self):
        if not LIVE.exists():
            self.skipTest("Geen echt Jev-voorbeeld.")
        live = json.loads(LIVE.read_text(encoding="utf-8"))
        navigation = live["noul"]["verzoek"]["state"]["signaalkaart"]["bronpassages"][0]["tekst"]
        self.assertTrue(is_navigation(navigation))

    def test_content_sentence_is_kept(self):
        self.assertFalse(is_navigation("Alpha ontvangt een financiering van 2 miljoen euro van Fonds A."))
        self.assertTrue(is_navigation("Home | News | Protein | Subscribe"))
        self.assertTrue(is_navigation("Share this article: [Facebook]( [LinkedIn]( [Email]("))

    def test_long_passage_is_split_into_exact_fragments(self):
        fragments = split_passage("p1", ARTICLE)
        self.assertGreater(len(fragments), 2)
        for fragment in fragments:
            self.assertTrue(fragment["id"].startswith("p1."))
            self.assertIn(fragment["tekst"].rstrip("…"), ARTICLE)
        kept = [fragment for fragment in fragments if not fragment["navigatie"]]
        self.assertTrue(any("price fixing" in fragment["tekst"] for fragment in kept))
        self.assertFalse(any("Skip to main content" in fragment["tekst"] for fragment in kept))

    def test_short_passage_keeps_its_id(self):
        self.assertEqual(split_passage("p4", "Alpha bouwt een fabriek.")[0]["id"], "p4")

    def test_selection_prefers_fragments_with_names_and_numbers(self):
        filler = "The weather in the region was mild this autumn, and many visitors came to the local market to buy fruit and bread. " * 2
        text = "\n".join([
            "[Skip to main content]( [![Logo]( \"Site\") [Follow:]( \"Facebook\")",
            filler.strip(),
            ("General Mills and Mars filed a lawsuit in 2024 against sugar producers over alleged price fixing. "
             "The complaint covers the period from 2017 to October 2024 and names several refiners."),
            filler.strip(),
            ("ASR Group denied the allegations in a statement. The company said it would defend itself in court "
             "and that prices followed normal market conditions during the period."),
        ])
        card = {
            "claims": [{"text": "General Mills en Mars dagen suikerproducenten voor de rechter.", "claim_type": "event", "evidence_refs": ["p1"]}],
            "event_mentions": [{"organizations": [{"original_name": "General Mills"}, {"original_name": "ASR Group"}]}],
            "passages": [{"id": "p1", "text": text}],
        }
        fragments, coverage = select_fragments(card, limit=2)
        self.assertEqual(len(fragments), 2)
        self.assertTrue(all("General Mills" in f["tekst"] or "ASR Group" in f["tekst"] for f in fragments))
        self.assertEqual(coverage["navigation_removed"], 1)
        self.assertGreaterEqual(coverage["fragments_left_out"], 1)
        self.assertFalse(any(f["tekst"].startswith("The weather") for f in fragments))


if __name__ == "__main__":
    unittest.main()
