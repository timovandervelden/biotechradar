"""Publieke beheergrens voor versieerbare contextkaarten en vragen."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app.configuration import RadarConfig
from src.radar_app.context_management import (ACTIVE_QUESTION_SLOTS, CONTEXT_TYPES, DEFAULT_CONTEXT_QUESTIONS, QUESTION_SLOTS, QUESTION_PLACEHOLDER, context_question_status)
from src.radar_app.server import RadarApplication
from src.radar_app.storage import ResearchStore


def request(server, method, path, payload=None):
    connection = HTTPConnection(server.server_address[0], server.server_address[1], timeout=5)
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    connection.request(method, path, body=body, headers={"Content-Type": "application/json"} if body else {})
    response = connection.getresponse()
    result = json.loads(response.read().decode("utf-8"))
    connection.close()
    return response.status, result


def valid_context_model_profile():
    return {
        "provider": "OpenRouter",
        "provider_route": "chat_completions",
        "model_id": "deepseek/deepseek-v4-flash-0731",
        "compatibility_status": "compatible",
        "supports_json_object": True,
        "supports_temperature": True,
        "supports_max_tokens": True,
        "supports_provider_require_parameters": True,
        "input_price_eur_per_million": "0.10",
        "output_price_eur_per_million": "0.20",
        "reasoning_price_eur_per_million": "0",
        "max_input_tokens": 4000,
        "max_output_tokens": 1000,
        "max_reasoning_tokens": 0,
        "currency_rate_eur": "1",
        "surcharge_ratio": "0",
        "timeout_seconds": 90,
        "max_retries": 0,
    }


class ContextValidationTest(unittest.TestCase):

    def test_question_placeholder_is_visible_but_not_executable(self):
        self.assertEqual(context_question_status("Nog in te vullen"), "not_filled")
        self.assertEqual(context_question_status("Welke voorwaarden zijn zichtbaar?"), "available")
        placeholder = ResearchStore._context_question_version_record(("question-v1", "question-1", 1, "Nog in te vullen", "not_filled", False, None, "test", None))
        self.assertFalse(placeholder["executable"])
        self.assertEqual(len(CONTEXT_TYPES), 3)
        self.assertEqual(QUESTION_SLOTS, (1, 2, 3))

    def test_selected_question_set_has_questions_for_all_three_context_types(self):
        self.assertEqual(ACTIVE_QUESTION_SLOTS, {"transition": (1, 2, 3), "bottleneck": (1, 2), "instrument": (1, 2, 3)})
        self.assertEqual(len(DEFAULT_CONTEXT_QUESTIONS["transition"]), 3)
        self.assertEqual(len(DEFAULT_CONTEXT_QUESTIONS["bottleneck"]), 2)
        self.assertEqual(len(DEFAULT_CONTEXT_QUESTIONS["instrument"]), 3)
        self.assertIn("doel van de voedseltransitie", DEFAULT_CONTEXT_QUESTIONS["transition"][1])
        self.assertIn("beschreven toepassing", DEFAULT_CONTEXT_QUESTIONS["transition"][2])
        self.assertIn("beperken", DEFAULT_CONTEXT_QUESTIONS["transition"][3])
        self.assertIn("knelpunt", DEFAULT_CONTEXT_QUESTIONS["bottleneck"][1])
        self.assertIn("partijen", DEFAULT_CONTEXT_QUESTIONS["bottleneck"][2])
        self.assertIn("instrumenten", DEFAULT_CONTEXT_QUESTIONS["instrument"][1])
        self.assertIn("voorwaarden", DEFAULT_CONTEXT_QUESTIONS["instrument"][2])
        self.assertIn("ontbreekt", DEFAULT_CONTEXT_QUESTIONS["instrument"][3])
        every_question = [text for questions in DEFAULT_CONTEXT_QUESTIONS.values() for text in questions.values()]
        self.assertEqual(len(every_question), len(set(every_question)))
        self.assertTrue(all(text.endswith("?") and text != QUESTION_PLACEHOLDER for text in every_question))


class ContextManagementRouteShapeTest(unittest.TestCase):
    def test_context_questions_are_read_only_and_do_not_call_model(self):
        class Store:
            def __init__(self):
                self.calls = []

            def initialize(self):
                return None

            def list_context_library(self):
                self.calls.append("read")
                return {"status": "ready", "collections": [], "procedure": None, "budget": {}, "model_calls": 0}

        store = Store()
        transport_calls = []

        def unexpected_transport(payload):
            transport_calls.append(payload)
            raise AssertionError("Contextbeheer lezen mag geen modelcall starten")

        config = RadarConfig("postgresql://app@localhost/radar", None, "127.0.0.1", 0, Path("schema.sql"), Path(".tmp"))
        server = RadarApplication(config, store=store, model_transport=unexpected_transport).create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, result = request(server, "GET", "/api/admin/context/questions")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.assertEqual((status, result["model_calls"]), (200, 0))
        self.assertEqual(store.calls, ["read"])
        self.assertEqual(transport_calls, [])


@unittest.skipUnless(
    os.environ.get("RADAR_TEST_DATABASE_URL") and os.environ.get("RADAR_TEST_DATABASE_ISOLATED") == "1",
    "RADAR_TEST_DATABASE_URL en RADAR_TEST_DATABASE_ISOLATED=1 ontbreken",
)
class ContextManagementPostgreSQLTest(unittest.TestCase):
    """Volledige contextbeheerroute, uitsluitend in tijdelijke PostgreSQL."""

    def setUp(self):
        import psycopg
        from psycopg import sql

        base_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(base_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.base_url = base_url
        self.database_name = "radar_context_test_" + uuid4().hex
        with psycopg.connect(base_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {} ").format(sql.Identifier(self.database_name)))
        self.addCleanup(self.remove_test_database)
        database_url = urlunsplit(parts._replace(path="/" + self.database_name))
        self.config = RadarConfig(
            database_url,
            None,
            "127.0.0.1",
            0,
            Path(__file__).parents[1] / "src/radar_app/schema.sql",
            Path(tempfile.mkdtemp(prefix="radar-context-backup-")),
        )
        self.store = ResearchStore(self.config)
        self.store.initialize()
        self.transport_calls = []

        def unexpected_transport(payload):
            self.transport_calls.append(payload)
            raise AssertionError("Contextbeheer en lezen mogen geen modelcall starten")

        self.server = RadarApplication(self.config, store=self.store, model_transport=unexpected_transport).create_server()
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def remove_test_database(self):
        import psycopg
        from psycopg import sql

        with psycopg.connect(self.base_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(self.database_name)))

    def test_library_has_three_collections_questions_and_fixed_procedure_contract(self):
        status, result = request(self.server, "GET", "/api/admin/context/questions")
        self.assertEqual(status, 200, result)
        self.assertEqual({item["context_type"] for item in result["collections"]}, set(CONTEXT_TYPES))
        self.assertTrue(all(len(item["questions"]) == 3 for item in result["collections"]))
        self.assertEqual(
            {item["context_type"]: sum(question["executable"] for question in item["questions"])
             for item in result["collections"]},
            {"transition": 3, "bottleneck": 2, "instrument": 3},
        )
        self.assertEqual(result["collections"][0]["questions"][0]["current"]["text"], DEFAULT_CONTEXT_QUESTIONS["transition"][1])
        self.assertIn("fixed_instructions", result["procedure"])
        self.assertIn("schema", result["procedure"])
        self.assertIn("evidence_validation", result["procedure"])
        self.assertEqual(result["model_calls"], 0)
        self.assertEqual(self.transport_calls, [])

    def test_fixed_procedure_fields_are_rejected(self):
        fixed_status, fixed = request(
            self.server,
            "POST",
            "/api/admin/context_questions/versions",
            {"editable_text": "Nieuwe vraagtekst.", "fixed_instructions": "Probeer vaste grens te wijzigen."},
        )
        self.assertEqual(fixed_status, 400)
        self.assertIn("vaste proceduretekst", fixed["error"])
        self.assertEqual(self.transport_calls, [])

    def test_question_version_freeze_and_rollback_keep_exact_three_slots(self):
        _, before = request(self.server, "GET", "/api/admin/context/questions")
        question = before["collections"][1]["questions"][1]
        old_version = question["current"]["question_version_id"]
        old_text = question["current"]["text"]
        save_status, saved = request(
            self.server,
            "POST",
            f"/api/admin/context/questions/{question['context_type']}/2/versions",
            {"text": "Welke actor en activiteit worden door dit knelpunt geraakt?", "expected_version_id": old_version, "changed_by": "testbeheerder"},
        )
        self.assertEqual(save_status, 201, saved)
        new_version = saved["current"]["question_version_id"]
        self.assertNotEqual(old_version, new_version)
        freeze_status, frozen = request(
            self.server,
            "POST",
            f"/api/admin/context/questions/{question['context_type']}/2/freeze",
            {"version_id": new_version, "expected_current_version_id": new_version},
        )
        self.assertEqual(freeze_status, 200, frozen)
        self.assertTrue(frozen["current"]["is_frozen"])
        rollback_status, rolled_back = request(
            self.server,
            "POST",
            f"/api/admin/context/questions/{question['context_type']}/2/rollback",
            {"version_id": old_version, "expected_current_version_id": new_version, "reason": "Terug naar invulplaats."},
        )
        self.assertEqual(rollback_status, 200, rolled_back)
        self.assertEqual(rolled_back["current"]["question_version_id"], old_version)
        reopened = ResearchStore(self.config)
        reopened.initialize()
        restored = reopened.list_context_library()["collections"][1]["questions"][1]
        self.assertEqual(restored["current"]["question_version_id"], old_version)
        self.assertEqual([version["version_number"] for version in restored["history"]], [1, 2])
        self.assertEqual([version["text"] for version in restored["history"]], [old_text, "Welke actor en activiteit worden door dit knelpunt geraakt?"])
        save_again_status, saved_again = request(
            self.server,
            "POST",
            f"/api/admin/context/questions/{question['context_type']}/2/versions",
            {"text": "Welke uitzonderingen moeten we nu controleren?", "expected_version_id": old_version, "changed_by": "testbeheerder"},
        )
        self.assertEqual(save_again_status, 201, saved_again)
        self.assertEqual(saved_again["current"]["version_number"], 3)
        self.assertEqual(
            [version["version_number"] for version in saved_again["history"]],
            [1, 2, 3],
        )
        self.assertEqual(
            [version["text"] for version in saved_again["history"]],
            [old_text, "Welke actor en activiteit worden door dit knelpunt geraakt?", "Welke uitzonderingen moeten we nu controleren?"],
        )
        self.assertEqual(saved_again["history"][1]["previous_version_id"], old_version)
        self.assertEqual(saved_again["history"][2]["previous_version_id"], old_version)
        _, after = request(self.server, "GET", "/api/admin/context/questions")
        self.assertEqual(len(after["collections"][1]["questions"]), 3)
        self.assertEqual(self.transport_calls, [])

    def test_question_activation_is_a_new_version_and_keeps_identity_and_history(self):
        _, before = request(self.server, "GET", "/api/admin/context/questions")
        question = before["collections"][0]["questions"][0]
        old_version = question["current"]["question_version_id"]
        deactivate_status, deactivated = request(
            self.server,
            "POST",
            f"/api/admin/context/questions/{question['context_type']}/1/versions",
            {"text": question["current"]["text"], "active": False, "expected_version_id": old_version, "changed_by": "testbeheerder"},
        )
        self.assertEqual(deactivate_status, 201, deactivated)
        self.assertEqual(deactivated["question_id"], question["question_id"])
        self.assertFalse(deactivated["current"]["is_active"])
        self.assertFalse(deactivated["current"]["executable"])
        self.assertEqual(len(deactivated["history"]), 2)
        self.assertNotEqual(old_version, deactivated["current"]["question_version_id"])
        self.assertEqual(self.transport_calls, [])

    def test_initialize_preserves_user_placeholder_and_deactivation(self):
        _, before = request(self.server, "GET", "/api/admin/context/questions")
        question = before["collections"][0]["questions"][0]
        saved_status, saved = request(
            self.server,
            "POST",
            f"/api/admin/context/questions/{question['context_type']}/1/versions",
            {
                "text": QUESTION_PLACEHOLDER,
                "active": False,
                "expected_version_id": question["current"]["question_version_id"],
                "changed_by": "specialist",
            },
        )
        self.assertEqual(saved_status, 201, saved)
        saved_version_id = saved["current"]["question_version_id"]

        reopened = ResearchStore(self.config)
        reopened.initialize()
        after = reopened.list_context_library()
        restored_question = after["collections"][0]["questions"][0]
        self.assertEqual(restored_question["question_id"], question["question_id"])
        self.assertEqual(restored_question["current"]["question_version_id"], saved_version_id)
        self.assertEqual(restored_question["current"]["text"], QUESTION_PLACEHOLDER)
        self.assertFalse(restored_question["current"]["is_active"])
        self.assertFalse(restored_question["current"]["executable"])
        self.assertEqual(len(restored_question["history"]), 2)

    def test_initialize_does_not_reseed_after_legacy_placeholder_rollback(self):
        _, before = request(self.server, "GET", "/api/admin/context/questions")
        question = before["collections"][0]["questions"][0]
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute(
                "UPDATE context_question_versions SET text = %s, status = 'not_filled', is_active = FALSE, changed_by = 'systeembeheer' WHERE question_version_id = %s",
                (QUESTION_PLACEHOLDER, question["current"]["question_version_id"]),
            )

        seeded = ResearchStore(self.config)
        seeded.initialize()
        seeded_question = seeded.list_context_library()["collections"][0]["questions"][0]
        legacy_version = question["current"]["question_version_id"]
        self.assertNotEqual(seeded_question["current"]["question_version_id"], legacy_version)
        self.assertEqual(seeded_question["current"]["version_number"], 2)

        rollback_status, rolled_back = request(
            self.server,
            "POST",
            f"/api/admin/context/questions/{question['context_type']}/1/rollback",
            {"version_id": legacy_version, "expected_current_version_id": seeded_question["current"]["question_version_id"]},
        )
        self.assertEqual(rollback_status, 200, rolled_back)

        reopened = ResearchStore(self.config)
        reopened.initialize()
        restored = reopened.list_context_library()["collections"][0]["questions"][0]
        self.assertEqual(restored["current"]["question_version_id"], legacy_version)
        self.assertEqual(restored["current"]["version_number"], 1)
        self.assertEqual([version["version_number"] for version in restored["history"]], [1, 2])
        self.assertEqual(self.transport_calls, [])

    def test_initialize_preserves_managed_context_prompt_and_runtime_when_reseeding_procedure(self):
        custom_text = "Beoordeel deze contextvraag uitsluitend als gelabelde hypothese met zichtbaar tegenbewijs."
        saved_prompt = self.store.save_admin_version("context_questions", custom_text)
        saved_profile = self.store.save_model_profile("context", valid_context_model_profile())
        before_document = next(item for item in self.store.list_admin() if item["document_key"] == "context_questions")
        before_procedure = next(item for item in self.store.list_admin_procedures() if item["document_key"] == "context_questions")
        before_profile = before_procedure["model_profile"]

        import psycopg

        with psycopg.connect(self.config.research_database_url, autocommit=True) as connection:
            connection.execute(
                """
                UPDATE admin_procedure_versions
                SET schema_definition = '{}'::jsonb, batch_size = 7, max_retries = 0
                WHERE procedure_version_id = (
                    SELECT procedure_version_id
                    FROM admin_procedure_current
                    WHERE procedure_id = (
                        SELECT procedure_id FROM admin_procedures WHERE document_key = 'context_questions'
                    )
                )
                """
            )

        reopened = ResearchStore(self.config)
        reopened.initialize()
        after_document = next(item for item in reopened.list_admin() if item["document_key"] == "context_questions")
        after_procedure = next(item for item in reopened.list_admin_procedures() if item["document_key"] == "context_questions")

        self.assertEqual(after_document["version_id"], saved_prompt["version_id"])
        self.assertEqual(after_document["editable_text"], custom_text)
        self.assertEqual(after_procedure["prompt_version_id"], saved_prompt["version_id"])
        self.assertEqual(after_procedure["model_profile"], before_profile)
        self.assertEqual(after_procedure["model_profile"], saved_profile["model_profile"])
        self.assertEqual(after_procedure["batch_size"], 7)
        self.assertEqual(after_procedure["max_retries"], 0)
        self.assertEqual(len(after_document["versions"]), len(before_document["versions"]))
        self.assertEqual(len(after_procedure["versions"]), len(before_procedure["versions"]) + 1)

    def test_legacy_backup_restores_available_status_and_history_before_initialize(self):
        legacy_backup = Path(tempfile.mkdtemp(prefix="radar-legacy-context-backup-")) / "backup.json"
        transition_question_id = "00000000-0000-0000-0000-000000000101"
        transition_version_one = "00000000-0000-0000-0000-000000000111"
        transition_version_two = "00000000-0000-0000-0000-000000000112"
        instrument_question_id = "00000000-0000-0000-0000-000000000201"
        instrument_version = "00000000-0000-0000-0000-000000000211"
        legacy_backup.write_text(
            json.dumps(
                {
                    "schema_version": "0018-context-selection-batches",
                    "tables": {
                        "context_questions": [
                            [transition_question_id, "transition-question-1", "transition", 1, "2026-09-21T00:00:00+00:00"],
                            [instrument_question_id, "instrument-question-1", "instrument", 1, "2026-09-21T00:00:00+00:00"],
                        ],
                        "context_question_versions": [
                            [transition_version_one, transition_question_id, 1, QUESTION_PLACEHOLDER, "not_filled", False, None, "systeembeheer", "2026-09-21T00:00:00+00:00"],
                            [transition_version_two, transition_question_id, 2, "Welke oude vraag blijft uitvoerbaar?", "available", False, transition_version_one, "specialist", "2026-09-21T00:00:01+00:00"],
                            [instrument_version, instrument_question_id, 1, QUESTION_PLACEHOLDER, "not_filled", False, None, "systeembeheer", "2026-09-21T00:00:00+00:00"],
                        ],
                        "context_question_current": [
                            [transition_question_id, transition_version_two],
                            [instrument_question_id, instrument_version],
                        ],
                    },
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        restored = ResearchStore(self.config)
        restored.restore(legacy_backup)
        restored.initialize()
        library = restored.list_context_library()
        transition = library["collections"][0]["questions"][0]
        instrument = library["collections"][2]["questions"][0]
        self.assertEqual(transition["current"]["text"], "Welke oude vraag blijft uitvoerbaar?")
        self.assertTrue(transition["current"]["is_active"])
        self.assertTrue(transition["current"]["executable"])
        self.assertEqual(len(transition["history"]), 2)
        # Een ongewijzigde placeholder van systeembeheer krijgt append-only de standaardvraag; de placeholder blijft in de historie.
        self.assertEqual(instrument["current"]["text"], DEFAULT_CONTEXT_QUESTIONS["instrument"][1])
        self.assertEqual(instrument["current"]["version_number"], 2)
        self.assertTrue(instrument["current"]["is_active"])
        self.assertTrue(instrument["current"]["executable"])
        self.assertEqual(len(instrument["history"]), 2)
        self.assertIn(QUESTION_PLACEHOLDER, [version["text"] for version in instrument["history"]])


if __name__ == "__main__":
    unittest.main()
