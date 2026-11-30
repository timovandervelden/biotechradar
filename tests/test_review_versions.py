import unittest
from copy import deepcopy

from src.radar_app.review_versions import passage_refs, resolve_review_state

ORIGINAL = {"summary": "Origineel", "evidence_refs": ["p1", "p2"]}


def correction(version_id, number, refs):
    return {"version_id": version_id, "version_number": number, "content": {"summary": f"Correctie {number}", "evidence_refs": refs}}


class PassageRefsTest(unittest.TestCase):
    def test_collects_refs_in_reading_order_without_duplicates(self):
        value = {"a": {"evidence_refs": ["p2", "p1"]}, "b": [{"role_evidence_refs": ["p1", "p3"]}], "passage_refs": ["p4"]}
        self.assertEqual(passage_refs(value), ["p2", "p1", "p3", "p4"])

    def test_accepts_a_single_text_and_ignores_other_types(self):
        self.assertEqual(passage_refs({"passage_ids": "p1", "context_refs": ["p2", 3, None, {"x": 1}]}), ["p1", "p2"])

    def test_does_not_look_inside_a_ref_field(self):
        self.assertEqual(passage_refs({"evidence_refs": [{"nested": {"evidence_refs": ["verborgen"]}}]}), [])

    def test_empty_and_plain_values_give_no_refs(self):
        for value in (None, "tekst", 5, [], {}, [[], {}], {"x": None}):
            with self.subTest(value=value):
                self.assertEqual(passage_refs(value), [])


class ResolveReviewStateTest(unittest.TestCase):
    def resolve(self, reviews, corrections=()):
        return resolve_review_state("v1", ORIGINAL, list(reviews), list(corrections))

    def test_without_reviews_the_original_is_an_unconfirmed_concept(self):
        state = self.resolve([])
        self.assertEqual(state["current"]["version_id"], "v1")
        self.assertEqual(state["current"]["source"], "original_ai")
        self.assertFalse(state["current"]["is_corrected"])
        self.assertIsNone(state["confirmed"])
        self.assertIsNone(state["confirmed_evidence"])
        self.assertFalse(state["newer_concept_available"])
        self.assertEqual(state["current_evidence"], {"version_id": "v1", "source": "original_ai", "passage_refs": ["p1", "p2"]})

    def test_a_correct_review_of_the_original_confirms_it(self):
        state = self.resolve([{"decision": "correct", "reviewed_version_id": "v1", "review_id": "r1"}])
        self.assertEqual(state["confirmed"]["version_id"], "v1")
        self.assertEqual(state["confirmed"]["review_id"], "r1")
        self.assertFalse(state["newer_concept_available"])
        self.assertEqual(state["confirmed_evidence"]["passage_refs"], ["p1", "p2"])

    def test_a_correction_becomes_current_and_confirmable(self):
        fix = correction("c1", 2, ["p9"])
        state = self.resolve([{"decision": "correction_needed", "corrected_version_id": "c1", "review_id": "r1"}], [fix])
        self.assertEqual(state["current"]["version_id"], "c1")
        self.assertEqual(state["current"]["source"], "human_correction")
        self.assertTrue(state["current"]["is_corrected"])
        self.assertEqual(state["confirmed"]["version_id"], "c1")
        self.assertEqual(state["current_evidence"]["passage_refs"], ["p9"])

    def test_a_correction_without_stored_version_changes_nothing(self):
        state = self.resolve([{"decision": "correction_needed", "corrected_version_id": "ontbreekt", "review_id": "r1"}], [correction("c1", 2, [])])
        self.assertEqual(state["current"]["version_id"], "v1")
        self.assertIsNone(state["confirmed"])

    def test_a_new_version_after_confirmation_stays_a_concept_next_to_the_confirmed_one(self):
        reviews = [
            {"decision": "correct", "reviewed_version_id": "v1", "review_id": "r1"},
            {"decision": "correction_needed", "corrected_version_id": "c1", "review_id": "r2"},
        ]
        state = self.resolve(reviews, [correction("c1", 2, ["p9"])])
        # De laatste review is een correctie; de gekozen inhoud is dan bevestigd.
        self.assertEqual(state["confirmed"]["version_id"], "c1")
        self.assertFalse(state["newer_concept_available"])

    def test_a_correct_review_of_another_version_confirms_the_current_one(self):
        reviews = [
            {"decision": "correction_needed", "corrected_version_id": "c1", "review_id": "r1"},
            {"decision": "correct", "reviewed_version_id": "c1", "review_id": "r2"},
        ]
        state = self.resolve(reviews, [correction("c1", 2, ["p9"])])
        self.assertEqual(state["current"]["version_id"], "c1")
        self.assertEqual(state["confirmed"]["review_id"], "r2")

    def test_returning_to_the_original_after_a_correction_makes_the_original_current_again(self):
        reviews = [
            {"decision": "correction_needed", "corrected_version_id": "c1", "review_id": "r1"},
            {"decision": "correct", "reviewed_version_id": "v1", "review_id": "r2"},
        ]
        state = self.resolve(reviews, [correction("c1", 2, ["p9"])])
        self.assertEqual(state["current"]["version_id"], "v1")
        self.assertEqual(state["confirmed"]["version_id"], "v1")

    def test_unknown_decisions_are_ignored(self):
        state = self.resolve([{"decision": "later", "reviewed_version_id": "v1"}, {"decision": None}, {}])
        self.assertIsNone(state["confirmed"])
        self.assertEqual(state["current"]["version_id"], "v1")

    def test_ids_are_compared_as_text(self):
        state = resolve_review_state(1, ORIGINAL, [{"decision": "correct", "reviewed_version_id": "1", "review_id": "r"}], [])
        self.assertEqual(state["confirmed"]["version_id"], "1")

    def test_inputs_are_not_changed_and_the_result_is_a_copy(self):
        reviews = [{"decision": "correction_needed", "corrected_version_id": "c1", "review_id": "r1"}]
        corrections = [correction("c1", 2, ["p9"])]
        original, before = deepcopy(ORIGINAL), (deepcopy(reviews), deepcopy(corrections))
        state = resolve_review_state("v1", original, reviews, corrections)
        state["current"]["content"]["summary"] = "gewijzigd"
        state["confirmed"]["content"]["evidence_refs"].append("px")
        self.assertEqual((reviews, corrections), before)
        self.assertEqual(original, ORIGINAL)
        self.assertEqual(corrections[0]["content"]["summary"], "Correctie 2")
        self.assertEqual(corrections[0]["content"]["evidence_refs"], ["p9"])


if __name__ == "__main__":
    unittest.main()
