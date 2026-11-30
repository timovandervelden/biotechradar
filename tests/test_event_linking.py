"""Acceptatietests voor conservatieve koppeling van eventvermeldingen."""

import json
import tempfile
import os
import unittest
from copy import deepcopy
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app.configuration import RadarConfig
from src.radar_app.event_linking import compare_event_mentions
from src.radar_app.server import RadarApplication
from src.radar_app.signal_extraction import ExtractionSettings
from src.radar_app.storage import ResearchStore

from test_signal_extraction import model_output, source_record


class EventLinkingRulesTest(unittest.TestCase):
    def financing(self, *, amount="2 miljoen euro", status="realized", place="UNKNOWN"):
        event = deepcopy(model_output()["event_mentions"][0])
        event["attributes"]["amount"] = {"value": amount, "evidence_refs": ["p1"]}
        event["statement_status"] = {"value": status, "evidence_refs": ["p1"]}
        event["place"] = {"value": place, "evidence_refs": ["p1"]}
        return event

    def test_same_financing_with_amount_conflict_merges_and_keeps_difference(self):
        result = compare_event_mentions(self.financing(), self.financing(amount="2,2 miljoen euro"))

        self.assertEqual(result["decision"], "auto_merge")
        self.assertEqual(result["matched_dimensions"]["event_type"], True)
        self.assertTrue(any(item["field"] == "attributes.amount" for item in result["differences"]))

    def test_different_project_and_status_stay_separate_with_reviewable_differences(self):
        result = compare_event_mentions(
            self.financing(place="Nederland"),
            self.financing(place="Duitsland", status="withdrawn"),
        )

        self.assertEqual(result["decision"], "separate")
        fields = {item["field"] for item in result["differences"]}
        self.assertIn("place", fields)
        self.assertIn("statement_status", fields)

    def test_known_place_difference_alone_blocks_auto_merge(self):
        result = compare_event_mentions(self.financing(place="Nederland"), self.financing(place="Duitsland"))

        self.assertEqual(result["decision"], "separate")
        self.assertEqual(next(item for item in result["differences"] if item["field"] == "place")["kind"], "hard")

    def test_known_time_difference_alone_blocks_auto_merge(self):
        left = self.financing()
        right = self.financing()
        left["event_time"] = "2026-01"
        right["event_time"] = "2027-01"

        result = compare_event_mentions(left, right)

        self.assertEqual(result["decision"], "separate")
        self.assertEqual(next(item for item in result["differences"] if item["field"] == "event_time")["kind"], "hard")

    def test_publication_time_is_not_event_identity(self):
        left = self.financing()
        right = self.financing()
        left["publication_time"] = {"value": "2026-09-18", "evidence_refs": ["p1"]}
        right["publication_time"] = {"value": "2026-09-19", "evidence_refs": ["p1"]}

        result = compare_event_mentions(left, right)

        self.assertEqual(result["decision"], "auto_merge")
        self.assertNotIn("publication_time", {item["field"] for item in result["differences"]})

    def test_additional_amount_evidence_is_visible_in_match_basis(self):
        result = compare_event_mentions(self.financing(), self.financing())

        self.assertIn("amount", result["additional_evidence"])
        self.assertTrue(result["matched_dimensions"]["additional_evidence"])

    def test_announcement_withdrawal_and_realization_are_distinct_statuses(self):
        announced = self.financing(status="announced")
        results = [
            compare_event_mentions(announced, self.financing(status=status))
            for status in ("withdrawn", "realized")
        ]

        self.assertTrue(all(result["decision"] == "separate" for result in results))
        self.assertTrue(all(any(item["field"] == "statement_status" for item in result["differences"]) for result in results))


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
class EventLinkingPostgreSQLTest(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql

        self.database_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(self.database_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.database_name = "radar_event_test_" + uuid4().hex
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
        records = []
        for number in range(3):
            record = deepcopy(source_record())
            record.update(record_key=f"event-test:{number}", source_version=f"event-version:{number}", scope_status="in_scope")
            record["publisher"] = "Publisher A" if number < 2 else "Publisher B"
            records.append(record)
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": records})
        self.sources = [item["version_id"] for item in self.store.get_source_inventory(imported["run_id"])["records"]]
        self.settings = ExtractionSettings(
            model_id="controlled-event-test-model",
            input_price_eur_per_million=0.1,
            output_price_eur_per_million=0.1,
            max_input_tokens=4000,
            max_output_tokens=1000,
        )

    def remove_test_database(self):
        import psycopg
        from psycopg import sql

        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(self.database_name)))

    def test_same_financing_three_sources_is_one_event_and_filters_do_not_call_model(self):
        outputs = []
        for _ in range(3):
            output = deepcopy(model_output())
            output["event_mentions"] = [output["event_mentions"][0]]
            outputs.append(output)
        outputs[1]["event_mentions"][0]["attributes"]["amount"] = {"value": "2,2 miljoen euro", "evidence_refs": ["p1"]}
        transport = SequenceOutputTransport(outputs)
        app = RadarApplication(self.config, store=self.store, model_transport=transport, extraction_settings=self.settings)
        for source_id in self.sources:
            self.assertEqual(app.signal_extractor.start(source_id)["status"], "succeeded")

        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, result = request(server, "GET", "/api/research/canonical-events?event_type=financing")
            self.assertEqual(status, 200)
            self.assertEqual(result["counts"]["canonical_events"], 1)
            event = result["events"][0]
            self.assertEqual(len(event["mentions"]), 3)
            self.assertTrue(any(item["field"] == "attributes.amount" for item in event["conflicts"]))
            self.assertEqual(event["source_dependency"]["status"], "possible_dependent")
            before = len(transport.calls)
            status, _ = request(server, "GET", "/api/research/event-link-proposals")
            self.assertEqual(status, 200)
            status, rerun = request(server, "POST", "/api/research/event-linking", {})
            self.assertEqual(status, 200)
            self.assertEqual(rerun["model_calls"], 0)
            self.assertEqual(len(transport.calls), before)
        finally:
            server.shutdown()
            thread.join(2)
            server.server_close()

    def test_different_project_status_and_correction_keep_history(self):
        first = deepcopy(model_output())
        first["event_mentions"] = [first["event_mentions"][0]]
        second = deepcopy(first)
        second["event_mentions"][0]["place"] = {"value": "Duitsland", "evidence_refs": ["p1"]}
        second["event_mentions"][0]["statement_status"] = {"value": "withdrawn", "evidence_refs": ["p1"]}
        transport = SequenceOutputTransport([first, second])
        app = RadarApplication(self.config, store=self.store, model_transport=transport, extraction_settings=self.settings)
        app.signal_extractor.start(self.sources[0])
        app.signal_extractor.start(self.sources[1])
        events = self.store.list_canonical_events()
        self.assertEqual(len(events), 2)
        proposals = self.store.list_event_link_proposals()
        self.assertEqual(len(proposals), 1)
        self.assertIn("place", {item["field"] for item in proposals[0]["differences"]})
        self.store.save_test_content(
            "development:event-test",
            "development",
            {"event_links": [{"canonical_event_id": events[1]["canonical_event_id"]}]},
            {"source": "event-linking-test"},
        )

        merged = self.store.merge_canonical_events(events[1]["canonical_event_id"], events[0]["canonical_event_id"], "Reviewer bevestigt één gebeurtenis.")
        self.assertEqual(merged["status"], "merged")
        historical = self.store.list_canonical_events(historical=True)
        self.assertTrue(any(item["canonical_event_id"] == events[1]["canonical_event_id"] for item in historical))
        self.assertTrue(self.store.list_event_reassessment_marks())
        self.assertTrue(any(item["target_type"] == "development" and item["target_id"] == "development:event-test" for item in self.store.list_event_reassessment_marks()))
        self.assertEqual(len(transport.calls), 2)

    def _event_ids(self):
        with self.store._connect() as connection:
            return [row[0] for row in connection.execute("SELECT event_mention_id FROM event_mentions ORDER BY created_at, event_mention_id")]

    def test_een_gecorrigeerde_gebeurtenis_wordt_vergeleken_zoals_zij_na_review_geldt(self):
        financiering = deepcopy(model_output())
        financiering["event_mentions"] = [financiering["event_mentions"][0]]
        app = RadarApplication(self.config, store=self.store, model_transport=SequenceOutputTransport([financiering, deepcopy(financiering)]),
                               extraction_settings=self.settings)
        app.signal_extractor.start(self.sources[0])
        eerste = self._event_ids()[0]
        self.store.save_review("event_mention", eerste, eerste, 0, "correction_needed",
                               {"field": "statement_status", "value": "withdrawn", "reason": "De financiering is ingetrokken."})

        app.signal_extractor.start(self.sources[2])

        self.assertEqual(len(self.store.list_canonical_events()), 2, "een ingetrokken en een gerealiseerde financiering zijn twee gebeurtenissen")
        self.assertIn("statement_status", {item["field"] for item in self.store.list_event_link_proposals()[0]["differences"]})

    def test_de_lezer_van_alle_gekoppelde_gebeurtenissen_volgt_de_lezer_van_een_gebeurtenis(self):
        app = RadarApplication(self.config, store=self.store, model_transport=SequenceOutputTransport([model_output() for _ in self.sources]),
                               extraction_settings=self.settings)
        kaarten = [app.signal_extractor.start(source_id)["card"]["signal_card_id"] for source_id in self.sources]
        gebeurtenissen = self._event_ids()
        self.store.save_review("signal_card", kaarten[0], kaarten[0], 0, "correction_needed",
                               {"field": "summary.value", "value": "De specialist heeft deze samenvatting verbeterd."})
        self.store.save_review("event_mention", gebeurtenissen[-1], gebeurtenissen[-1], 0, "correction_needed",
                               {"field": "statement_status", "value": "realized", "reason": "De passage meldt realisatie."})

        with self.store._connect() as connection, connection.cursor() as cursor:
            samen = self.store._included_events_cursor(cursor)
            los = [self.store._event_mention_detail_cursor(cursor, item["event_mention_id"]) for item in samen]

        self.assertEqual(sorted(item["event_mention_id"] for item in samen), sorted(gebeurtenissen))
        self.assertEqual([(item["event_mention_id"], item["source_version_id"], item["event"]) for item in samen],
                         [(item["event_mention_id"], item["source_version_id"], item["event"]) for item in los])
        self.assertEqual({item["event_mention_id"]: item["event"]["statement_status"] for item in samen}[gebeurtenissen[-1]], "realized")

    def test_een_kaart_opslaan_kost_even_veel_opdrachten_bij_een_volle_opslag(self):
        """Iedere kaart heeft een eigen organisatie, dus een eigen gebeurtenis. Het aantal SQL-opdrachten per opslag groeit niet mee."""
        import psycopg

        aantal = 8
        records = []
        for nummer in range(aantal):
            record = json.loads(json.dumps(source_record()).replace("Alpha", f"Alpha{nummer}"))
            record.update(record_key=f"groei-test:{nummer}", source_version=f"groei-versie:{nummer}", scope_status="in_scope")
            records.append(record)
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": records})
        bronnen = {int(item["record_key"].split(":")[1]): item["version_id"] for item in self.store.get_source_inventory(imported["run_id"])["records"]}
        uitvoer = [json.loads(json.dumps(model_output()).replace("Alpha", f"Alpha{nummer}")) for nummer in range(aantal)]
        app = RadarApplication(self.config, store=self.store, model_transport=SequenceOutputTransport(uitvoer), extraction_settings=self.settings)
        opdrachten = []
        echte_execute = psycopg.Cursor.execute

        def tel(cursor, *args, **kwargs):
            opdrachten[-1] += 1
            return echte_execute(cursor, *args, **kwargs)

        self.addCleanup(setattr, psycopg.Cursor, "execute", echte_execute)
        for nummer in range(aantal):
            opdrachten.append(0)
            psycopg.Cursor.execute = tel
            status = app.signal_extractor.start(bronnen[nummer])["status"]
            psycopg.Cursor.execute = echte_execute
            self.assertEqual(status, "succeeded")

        self.assertEqual(len(self.store.list_canonical_events()), 2 * aantal)
        self.assertEqual(opdrachten[1:], [opdrachten[1]] * (aantal - 1))


if __name__ == "__main__":
    unittest.main()
