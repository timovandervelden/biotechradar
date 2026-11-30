"""Acceptatietests voor versiegebonden inspectie en menselijke review."""

import json
import tempfile
import os
import unittest
from copy import deepcopy
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit, urlunsplit
from unittest.mock import patch
from uuid import uuid4

from src.radar_app.configuration import RadarConfig
from src.radar_app.server import RadarApplication
from src.radar_app.signal_extraction import ExtractionSettings
from src.radar_app.storage import ResearchStore, StorageError

from test_signal_extraction import model_output, source_record


class SequenceOutputTransport:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def __call__(self, frozen_input):
        self.calls.append(frozen_input)
        output = self.outputs.pop(0)
        return {"content": json.dumps(output, ensure_ascii=False), "usage": {"input_tokens": 100, "output_tokens": 200}}


def request(server, method, path, payload=None):
    connection = HTTPConnection(*server.server_address, timeout=20)
    try:
        connection.request(
            method,
            path,
            body=json.dumps(payload, ensure_ascii=False) if payload is not None else None,
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


@unittest.skipUnless(
    os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
    "Lokale tijdelijke PostgreSQL is niet ingesteld",
)
class ReviewInspectionPostgreSQLTest(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql

        self.database_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(self.database_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.database_name = "radar_review_test_" + uuid4().hex
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self.database_name)))
        self.addCleanup(self.remove_test_database)
        url = urlunsplit(parts._replace(path="/" + self.database_name))
        self.config = RadarConfig(
            url,
            None,
            "127.0.0.1",
            0,
            Path(__file__).parents[1] / "src/radar_app/schema.sql",
            Path(tempfile.gettempdir()),
        )
        self.store = ResearchStore(self.config)
        self.store.initialize()
        record = deepcopy(source_record())
        record.update(record_key="review-test:1", source_version="review-version:1", scope_status="in_scope")
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": [record]})
        source_id = self.store.get_source_inventory(imported["run_id"])["records"][0]["version_id"]
        self.transport = SequenceOutputTransport([model_output()])
        app = RadarApplication(
            self.config,
            store=self.store,
            model_transport=self.transport,
            extraction_settings=ExtractionSettings(
                model_id="controlled-review-test-model",
                input_price_eur_per_million=0.1,
                output_price_eur_per_million=0.1,
                max_input_tokens=4000,
                max_output_tokens=1000,
            ),
        )
        self.app = app
        result = app.signal_extractor.start(source_id)
        self.assertEqual(result["status"], "succeeded")
        self.run_id = result["run_id"]
        self.card_id = result["card"]["signal_card_id"]
        self.event_id = result["card"]["event_mentions"][1]["event_mention_id"]
        self.server = app.create_server()
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        self.server.shutdown()
        self.thread.join(2)
        self.server.server_close()

    def remove_test_database(self):
        import psycopg
        from psycopg import sql

        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(self.database_name)))

    def inspect(self, subject_type, subject_id):
        return request(self.server, "GET", f"/api/research/inspections/{subject_type}/{subject_id}")

    def review(self, **payload):
        return request(self.server, "POST", "/api/research/reviews", payload)

    def test_inspection_keeps_original_passages_errors_empty_output_and_unresolved_identity_visible(self):
        status, result = self.inspect("signal_card", self.card_id)

        self.assertEqual(status, 200)
        self.assertEqual(result["subject_type"], "signal_card")
        self.assertEqual(result["original"]["version_id"], self.card_id)
        self.assertTrue(result["original"]["passages"])
        self.assertIn("errors", result)
        self.assertIn("empty_output", result)
        self.assertTrue(result["unresolved_identities"])
        self.assertEqual(result["current"]["version_id"], self.card_id)

        status, run_result = self.inspect("signal_card_run", self.run_id)
        self.assertEqual(status, 200)
        self.assertIn("errors", run_result)
        self.assertIn("empty_output", run_result)

    def test_correct_card_and_event_without_modelcall_and_with_plan_realisation_correction(self):
        before_calls = len(self.transport.calls)
        status, card_result = self.review(
            subject_type="signal_card",
            subject_id=self.card_id,
            subject_version_id=self.card_id,
            expected_revision=0,
            decision="correct",
        )
        self.assertEqual(status, 201)
        self.assertEqual(len(self.transport.calls), before_calls)
        self.assertEqual(card_result["review"]["decision"], "correct")

        status, event_inspection = self.inspect("event_mention", self.event_id)
        self.assertEqual(status, 200)
        status, corrected = self.review(
            subject_type="event_mention",
            subject_id=self.event_id,
            subject_version_id=self.event_id,
            expected_revision=0,
            decision="correction_needed",
            correction={"field": "statement_status", "value": "realized", "reason": "De passage meldt realisatie."},
        )
        self.assertEqual(status, 201)
        self.assertEqual(corrected["current"]["content"]["statement_status"], "realized")
        self.assertTrue(corrected["reassessment_marks"])
        self.assertEqual(len(self.transport.calls), before_calls)
        self.assertEqual(event_inspection["original"]["content"]["statement_status"], "planned")

    def test_correction_cannot_replace_source_passages_identity_or_execution_version(self):
        inspection = self.inspect("signal_card", self.card_id)[1]
        original = deepcopy(inspection["original"]["content"])

        tampered = deepcopy(original)
        tampered["passages"][0]["text"] = "Gewijzigde passage die nooit als bron mag worden opgeslagen."
        cases = [
            {"content": tampered},
            {"field": "source_version_id", "value": "andere-bronversie"},
            {"field": "source.source_version", "value": "andere-systeemversie"},
            {"field": "passages.0.text", "value": "Nog een gewijzigde bronpassage."},
            {"field": "provenance.source_fact", "value": "menselijke bewering"},
        ]
        for correction in cases:
            status, body = self.review(
                subject_type="signal_card",
                subject_id=self.card_id,
                subject_version_id=self.card_id,
                expected_revision=0,
                decision="correction_needed",
                correction=correction,
            )
            self.assertEqual(status, 400, body)
            self.assertIn("niet wijzigbaar", body["error"])

        after = self.inspect("signal_card", self.card_id)[1]
        self.assertEqual(after["reviews"], [])
        self.assertEqual(after["current"]["version_id"], self.card_id)
        self.assertEqual(after["original"]["content"], original)

    def test_correction_accepts_existing_passage_reference_and_rejects_unknown_reference(self):
        inspection = self.inspect("event_mention", self.event_id)[1]
        original = inspection["original"]["content"]
        card_inspection = self.inspect("signal_card", self.card_id)[1]
        refs = sorted({str(item["id"]) for item in card_inspection["original"]["passages"]})
        replacement_ref = next(ref for ref in refs if ref not in inspection["original"]["passage_refs"])
        status, body = self.review(
            subject_type="event_mention",
            subject_id=self.event_id,
            subject_version_id=self.event_id,
            expected_revision=0,
            decision="correction_needed",
            correction={"field": "statement_status_evidence_refs", "value": [replacement_ref]},
        )
        self.assertEqual(status, 201, body)
        self.assertEqual(body["current"]["content"]["statement_status_evidence_refs"], [replacement_ref])
        expected = deepcopy(original)
        expected["statement_status_evidence_refs"] = [replacement_ref]
        self.assertEqual(body["current"]["content"], expected)

        status, rejected = self.review(
            subject_type="event_mention",
            subject_id=self.event_id,
            subject_version_id=body["current"]["version_id"],
            expected_revision=1,
            decision="correction_needed",
            correction={"field": "statement_status_evidence_refs", "value": ["passage-bestaat-niet"]},
        )
        self.assertEqual(status, 400, rejected)
        reopened = self.inspect("event_mention", self.event_id)[1]
        self.assertEqual(len(reopened["reviews"]), 1)
        self.assertEqual(reopened["current"]["content"]["statement_status_evidence_refs"], [replacement_ref])
        self.assertEqual(reopened["original"]["content"], original)

    def test_duiding_and_summary_read_the_corrected_card(self):
        status, body = self.review(
            subject_type="signal_card",
            subject_id=self.card_id,
            subject_version_id=self.card_id,
            expected_revision=0,
            decision="correction_needed",
            correction={"field": "summary.value", "value": "De specialist heeft deze samenvatting verbeterd."},
        )
        self.assertEqual(status, 201, body)

        card = self.store.cards_by_id([self.card_id])[self.card_id]

        self.assertEqual(card["summary"]["value"], "De specialist heeft deze samenvatting verbeterd.")

    def test_broken_request_line_gets_an_error_status(self):
        import socket

        for line in (b"GET / HTTP/9.9\r\n\r\n", b"GET /" + b"a" * 70000 + b" HTTP/1.1\r\n\r\n"):
            with socket.create_connection(self.server.server_address, timeout=5) as connection:
                connection.sendall(line)
                antwoord = connection.recv(64)
            self.assertRegex(antwoord, rb"^HTTP/1\.[01] (505|414) ", line[:20])

    def test_correction_and_deferral_require_content_or_missing_information(self):
        status, body = self.review(
            subject_type="signal_card",
            subject_id=self.card_id,
            subject_version_id=self.card_id,
            expected_revision=0,
            decision="correction_needed",
        )
        self.assertEqual(status, 400)
        self.assertIn("juiste inhoud", body["error"])

        status, body = self.review(
            subject_type="signal_card",
            subject_id=self.card_id,
            subject_version_id=self.card_id,
            expected_revision=0,
            decision="not_assessable",
        )
        self.assertEqual(status, 400)
        self.assertIn("ontbrekende informatie", body["error"])


    def test_two_open_forms_conflict_and_history_survive_restart(self):
        first = {
            "subject_type": "event_mention",
            "subject_id": self.event_id,
            "subject_version_id": self.event_id,
            "expected_revision": 0,
            "decision": "not_assessable",
            "missing_information": "De bron vermeldt de uitvoeringsdatum niet.",
        }
        status, saved = self.review(**first)
        self.assertEqual(status, 201)
        status, conflict = self.review(**{**first, "decision": "correct", "missing_information": None})
        self.assertEqual(status, 409)
        self.assertIn("versieconflict", conflict["error"])

        restarted = ResearchStore(self.config)
        inspection = restarted.get_review_inspection("event_mention", self.event_id)
        self.assertEqual(inspection["current_revision"], 1)
        self.assertEqual(len(inspection["reviews"]), 1)
        self.assertEqual(inspection["reviews"][0]["review_id"], saved["review"]["review_id"])

    def test_merge_and_split_keep_old_memberships_and_current_route(self):
        events = self.store.list_canonical_events()
        self.assertEqual(len(events), 2)
        merged = self.store.merge_canonical_events(events[1]["canonical_event_id"], events[0]["canonical_event_id"], "Dezelfde gebeurtenis na controle.")
        self.assertEqual(merged["status"], "merged")
        target = self.store.get_canonical_event(events[0]["canonical_event_id"])
        mentions = [item["event_mention_id"] for item in target["mentions"]]
        split = self.store.split_canonical_event(
            events[0]["canonical_event_id"],
            [{"event_mention_ids": [mentions[0]]}, {"event_mention_ids": [mentions[1]]}],
            "De passages tonen twee afzonderlijke gebeurtenissen.",
        )
        self.assertEqual(split["status"], "split")
        historical = self.store.get_canonical_event(events[0]["canonical_event_id"], historical=True)
        self.assertTrue(historical["versions"])
        self.assertTrue(historical["corrections"])
        self.assertTrue(self.store.list_event_reassessment_marks())

    def test_interrupted_review_storage_rolls_back_without_half_confirmed_result(self):
        with patch.object(self.store, "_insert_review_reassessment_marks_cursor", side_effect=RuntimeError("onderbroken opslag")):
            with self.assertRaises(StorageError):
                self.store.save_review(
                    "event_mention",
                    self.event_id,
                    self.event_id,
                    0,
                    "correction_needed",
                    correction={"field": "statement_status", "value": "realized"},
                )
        inspection = self.store.get_review_inspection("event_mention", self.event_id)
        self.assertEqual(inspection["reviews"], [])
        self.assertEqual(inspection["current"]["version_id"], self.event_id)


if __name__ == "__main__":
    unittest.main()
