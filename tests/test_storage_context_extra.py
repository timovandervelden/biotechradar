"""Foutpaden en randgevallen van de contextopslag (`storage_context.py`)."""

import unittest
from uuid import uuid4

from _storage_extra_support import IsolatedStoreCase
from src.radar_app.context_management import QUESTION_PLACEHOLDER
from src.radar_app.storage_core import StorageConflictError, StorageError, StorageValidationError

NOT_OBJECTS = (None, [], "tekst", 5)


class ContextQuestionTest(IsolatedStoreCase):
    def library_question(self, context_type, slot):
        questions = self.store.list_context_library()["questions"]
        return next(item for item in questions if item["context_type"] == context_type and item["slot_number"] == slot)

    def test_all_slots_exist_from_the_start(self):
        library = self.store.list_context_library()
        self.assertEqual(len(library["questions"]), 9)
        self.assertTrue(all(item["history"][0]["version_number"] == 1 for item in library["questions"]))

    def test_save_rejects_unknown_types_slots_and_texts(self):
        for context_type, slot in (("onbekend", 1), (None, 1), ("transition", 0), ("transition", 4), ("transition", "1"), ("transition", None)):
            with self.subTest(context_type=context_type, slot=slot), self.assertRaises(StorageValidationError):
                self.store.save_context_question_version(context_type, slot, {"text": "Een vraag?"})
        for text in (5, None, ["a"], {"a": 1}):
            with self.subTest(text=text), self.assertRaisesRegex(StorageValidationError, "Vraagtekst moet tekst zijn"):
                self.store.save_context_question_version("transition", 1, {"text": text})

    def test_active_must_be_a_boolean_and_nothing_is_stored_otherwise(self):
        before = len(self.library_question("transition", 2)["history"])
        for active in ("ja", 1, None, "false"):
            with self.subTest(active=active), self.assertRaisesRegex(StorageValidationError, "active moet waar of onwaar zijn"):
                self.store.save_context_question_version("transition", 2, {"text": "Nieuwe vraag?", "active": active})
        self.assertEqual(len(self.library_question("transition", 2)["history"]), before)

    def test_a_stale_expected_version_is_a_conflict_and_changes_nothing(self):
        first = self.library_question("bottleneck", 1)["current"]["question_version_id"]
        self.store.save_context_question_version("bottleneck", 1, {"text": "Tweede vraag?"})
        with self.assertRaisesRegex(StorageConflictError, "Vraagversieconflict"):
            self.store.save_context_question_version("bottleneck", 1, {"text": "Derde vraag?", "expected_version_id": first})
        self.assertEqual(self.library_question("bottleneck", 1)["current"]["text"], "Tweede vraag?")

    def test_saving_text_increments_the_version_and_keeps_the_old_text(self):
        before = self.library_question("instrument", 1)
        result = self.store.save_context_question_version("instrument", 1, {"text": "  Nieuwe vraag?  ", "changed_by": "productontwerper", "change_reason": "Scherper."})
        self.assertEqual(result["current"]["text"], "Nieuwe vraag?")
        self.assertEqual(result["current"]["version_number"], before["current"]["version_number"] + 1)
        self.assertEqual(result["current"]["previous_version_id"], before["current"]["question_version_id"])
        self.assertEqual(result["history"][0]["text"], before["current"]["text"])
        self.assertEqual((result["current"]["changed_by"], result["change_history"][-1]["reason"]), ("productontwerper", "Scherper."))
        self.assertTrue(result["executable"])
        self.assertEqual((result["status"], result["reassessment_marks"], result["model_calls"]), ("stored", [], 0))

    def test_a_blank_text_becomes_the_placeholder_and_the_question_is_not_executable(self):
        result = self.store.save_context_question_version("instrument", 3, {"text": "   "})
        self.assertEqual(result["current"]["text"], QUESTION_PLACEHOLDER)
        self.assertEqual((result["executable"], result["current"]["executable"]), (False, False))
        self.assertEqual(result["current"]["status"], "not_filled")

    def test_a_missing_text_field_also_resets_to_the_placeholder(self):
        """Huidig gedrag: een aanvraag zonder `text` wist de vraagtekst (alleen `active` wijzigen kan niet)."""
        self.store.save_context_question_version("transition", 3, {"text": "Een echte vraag?"})
        result = self.store.save_context_question_version("transition", 3, {"active": False})
        self.assertEqual(result["current"]["text"], QUESTION_PLACEHOLDER)
        self.assertFalse(result["current"]["is_active"])

    def test_an_inactive_question_is_not_executable(self):
        result = self.store.save_context_question_version("bottleneck", 2, {"text": "Welke partijen?", "active": False})
        self.assertEqual((result["current"]["is_active"], result["executable"]), (False, False))
        back = self.store.save_context_question_version("bottleneck", 2, {"text": "Welke partijen?"})
        self.assertEqual((back["current"]["is_active"], back["executable"]), (False, False))  # active blijft zoals de vorige versie
        reactivated = self.store.save_context_question_version("bottleneck", 2, {"text": "Welke partijen?", "active": True})
        self.assertTrue(reactivated["executable"])

    def test_freeze_and_rollback_validate_their_input(self):
        version = self.library_question("transition", 1)["current"]["question_version_id"]
        for action in (self.store.freeze_context_question_version, self.store.rollback_context_question_version):
            with self.subTest(action=action.__name__):
                for context_type, slot, payload in (("onbekend", 1, {"version_id": version}), ("transition", 1, {}), ("transition", 1, {"version_id": "x"}),
                                                    ("transition", 1, None), ("transition", 1, [])):
                    with self.assertRaisesRegex(StorageValidationError, "geldige contextvraag- en versie-ID"):
                        action(context_type, slot, payload)
                with self.assertRaisesRegex(StorageValidationError, "precies vraagplaats 1, 2 en 3"):
                    action("transition", 9, {"version_id": version})
                with self.assertRaisesRegex(StorageValidationError, "gekozen contextvraagversie bestaat niet"):
                    action("transition", 1, {"version_id": str(uuid4())})

    def test_freeze_and_rollback_refuse_a_version_of_another_question(self):
        other = self.library_question("transition", 2)["current"]["question_version_id"]
        for action in (self.store.freeze_context_question_version, self.store.rollback_context_question_version):
            with self.subTest(action=action.__name__), self.assertRaisesRegex(StorageValidationError, "bestaat niet"):
                action("transition", 1, {"version_id": other})

    def test_freeze_and_rollback_check_the_expected_current_version(self):
        first = self.library_question("bottleneck", 3)["current"]["question_version_id"]
        self.store.save_context_question_version("bottleneck", 3, {"text": "Nieuwe vraag?"})
        for action in (self.store.freeze_context_question_version, self.store.rollback_context_question_version):
            with self.subTest(action=action.__name__), self.assertRaisesRegex(StorageConflictError, "actieve vraagversie is sinds lezen gewijzigd"):
                action("bottleneck", 3, {"version_id": first, "expected_current_version_id": first})
        self.assertEqual(self.library_question("bottleneck", 3)["current"]["text"], "Nieuwe vraag?")

    def test_rollback_restores_an_older_question_version_and_freeze_is_idempotent(self):
        first = self.library_question("instrument", 2)["current"]
        self.store.save_context_question_version("instrument", 2, {"text": "Vervangende vraag?"})
        rolled = self.store.rollback_context_question_version("instrument", 2, {"version_id": first["question_version_id"], "changed_by": "productontwerper"})
        self.assertEqual((rolled["status"], rolled["current"]["text"], len(rolled["history"])), ("rolled_back", first["text"], 2))
        for _ in range(2):
            frozen = self.store.freeze_context_question_version("instrument", 2, {"version_id": first["question_version_id"]})
        self.assertEqual((frozen["status"], frozen["current"]["is_frozen"]), ("frozen", True))
        self.assertEqual([item["action"] for item in frozen["change_history"]], ["edit", "rollback", "freeze", "freeze"])


    def test_database_failure_gives_clear_dutch_errors(self):
        version = str(uuid4())
        calls = (lambda: self.store.save_context_question_version("transition", 1, {"text": "Vraag?"}),
                 lambda: self.store.freeze_context_question_version("transition", 1, {"version_id": version}),
                 lambda: self.store.rollback_context_question_version("transition", 1, {"version_id": version}))
        with self.unreachable_database():
            for call in calls:
                with self.assertRaisesRegex(StorageError, "niet bereikbaar"):
                    call()

    def test_non_object_payloads_are_validation_errors(self):
        before = len(self.library_question("transition", 1)["history"])
        for payload in NOT_OBJECTS:
            with self.subTest(payload=payload), self.assertRaisesRegex(StorageValidationError, "moet een object zijn"):
                self.store.save_context_question_version("transition", 1, payload)
        self.assertEqual(len(self.library_question("transition", 1)["history"]), before)


if __name__ == "__main__":
    unittest.main()
