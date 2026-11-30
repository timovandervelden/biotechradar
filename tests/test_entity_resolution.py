import json
import tempfile
import os
import unittest
from copy import deepcopy
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app.configuration import RadarConfig
from src.radar_app.server import RadarApplication
from src.radar_app.signal_extraction import ExtractionSettings
from src.radar_app.storage import ResearchStore

from test_signal_extraction import model_output, request, source_record


def renamed_output(value, old="Alpha", new="Alpha Bio"):
    if isinstance(value, str):
        return value.replace(old, new)
    if isinstance(value, list):
        return [renamed_output(item, old, new) for item in value]
    if isinstance(value, dict):
        return {key: renamed_output(item, old, new) for key, item in value.items()}
    return value


class SequenceOutputTransport:
    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []

    def __call__(self, frozen_input):
        self.calls.append(frozen_input)
        output = self.outputs.pop(0)
        return {"content": json.dumps(output, ensure_ascii=False), "usage": {"input_tokens": 100, "output_tokens": 200}}


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class EntityResolutionPostgreSQLTest(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql

        self.database_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(self.database_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.database_name = "radar_entity_test_" + uuid4().hex
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self.database_name)))
        self.addCleanup(self.remove_test_database)
        url = urlunsplit(parts._replace(path="/" + self.database_name))
        self.config = RadarConfig(url, None, "127.0.0.1", 0,
                                  Path(__file__).parents[1] / "src/radar_app/schema.sql", Path(tempfile.gettempdir()))
        self.store = ResearchStore(self.config)
        self.store.initialize()
        records = []
        for number in range(2):
            record = deepcopy(source_record())
            record.update(record_key=f"entity-test:{number}", source_version=f"entity-version:{number}", scope_status="in_scope")
            records.append(record)
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": records})
        self.sources = [item["version_id"] for item in self.store.get_source_inventory(imported["run_id"])["records"]]

    def remove_test_database(self):
        import psycopg
        from psycopg import sql
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(self.database_name)))

    def make_app(self, transport):
        return RadarApplication(
            self.config,
            store=self.store,
            model_transport=transport,
            extraction_settings=ExtractionSettings(
                model_id="controlled-entity-test-model",
                input_price_eur_per_million=0.1,
                output_price_eur_per_million=0.1,
                max_input_tokens=4000,
                max_output_tokens=1000,
            ),
        )

    def test_aliases_homonyms_granularity_and_event_binding_remain_visible(self):
        first_output = model_output()
        first_output["event_mentions"][0]["technologies"] = [{"term": "fermentatie", "evidence_refs": ["p1"], "trl": "UNKNOWN"}]
        second_output = renamed_output(model_output())
        transport = SequenceOutputTransport([first_output, second_output])
        app = self.make_app(transport)
        first = app.signal_extractor.start(self.sources[0])
        second = app.signal_extractor.start(self.sources[1])
        self.assertEqual(first["status"], "succeeded")
        self.assertEqual(second["status"], "succeeded")

        organizations = self.store.list_entity_mentions(object_type="organization")
        event_one = next(item for item in organizations if item["event_mention_id"] == first["card"]["event_mentions"][0]["event_mention_id"] and item["original_text"] == "Alpha")
        event_two = next(item for item in organizations if item["event_mention_id"] == first["card"]["event_mentions"][1]["event_mention_id"] and item["original_text"] == "Alpha")
        alias_mention = next(item for item in organizations if item["original_text"] == "Alpha Bio" and item["event_mention_id"])

        alpha = self.store.create_entity_identity("organization", "Alpha", "UNKNOWN", {"source": "review"})
        alpha_homonym = self.store.create_entity_identity("organization", "Alpha", "UNKNOWN", {"source": "review", "scope": "ander bedrijf"})
        self.store.version_entity_identity(alpha["identity_id"], "Alpha Holding", "Voorkeursnaam na menselijke correctie.", {"source": "review-v2"})
        alias_evidence = alias_mention["evidence_refs"]
        self.store.add_entity_alias(alpha["identity_id"], "Alpha Bio", "De passage gebruikt beide namen voor dezelfde organisatie.", alias_evidence, {"source": "entity-test"}, alias_mention["mention_id"])
        self.store.confirm_entity_link(event_one["mention_id"], alpha["identity_id"], "Passagegebonden bevestiging van de ontvanger.", ["p1"])
        self.store.confirm_entity_link(event_two["mention_id"], alpha_homonym["identity_id"], "Afzonderlijk event en afzonderlijke organisatie.", ["p2"])
        candidate = self.store.propose_entity_link(alias_mention["mention_id"], alpha["identity_id"], "Alias past bij de onderbouwde schrijfwijze.", evidence_refs=alias_evidence)
        self.assertEqual(candidate["status"], "candidate")

        current_alpha = self.store.get_entity_identity(alpha["identity_id"])
        self.assertTrue(any(item["original_text"] == "Alpha" for item in current_alpha["mentions"]))
        self.assertTrue(all(item["identity_link"]["identity_version_id"] for item in current_alpha["mentions"]))
        self.assertTrue(any(item["identity_link"]["status"] == "candidate" for item in self.store.list_entity_mentions(identity_id=alpha["identity_id"])))
        self.assertNotEqual(alpha["identity_id"], alpha_homonym["identity_id"])

        technologies = self.store.list_entity_mentions(object_type="technology")
        broad = next(item for item in technologies if item["original_text"] == "fermentatie" and item["event_mention_id"])
        specific = next(item for item in technologies if item["original_text"] == "precisiefermentatie" and item["event_mention_id"])
        broad_identity = self.store.create_entity_identity("technology", "Fermentatie", "Brede technologiecategorie uit brongebruik.", {"source": "entity-test"})
        specific_identity = self.store.create_entity_identity("technology", "Precisiefermentatie", "Specifieke technologie zoals in de passage.", {"source": "entity-test"})
        self.store.confirm_entity_link(broad["mention_id"], broad_identity["identity_id"], "Brede term blijft een eigen object.", ["p1"])
        self.store.confirm_entity_link(specific["mention_id"], specific_identity["identity_id"], "Specifieke term blijft een eigen object.", ["p2"])
        self.assertEqual(self.store.get_entity_identity(broad_identity["identity_id"])["mentions"][0]["original_text"], "fermentatie")
        self.assertEqual(self.store.get_entity_identity(specific_identity["identity_id"])["mentions"][0]["original_text"], "precisiefermentatie")

        event_one_mentions = self.store.list_entity_mentions(event_mention_id=first["card"]["event_mentions"][0]["event_mention_id"], historical=True)
        self.assertTrue(event_one_mentions)
        self.assertFalse(any(item["event_mention_id"] == first["card"]["event_mentions"][1]["event_mention_id"] for item in event_one_mentions))

    def test_confirm_detach_merge_split_and_historical_route_do_not_call_model(self):
        transport = SequenceOutputTransport([model_output()])
        app = self.make_app(transport)
        result = app.signal_extractor.start(self.sources[0])
        event_mentions = self.store.list_entity_mentions(object_type="organization", event_mention_id=result["card"]["event_mentions"][0]["event_mention_id"])
        mention = next(item for item in event_mentions if item["original_text"] == "Alpha")
        source = self.store.create_entity_identity("organization", "Alpha", "UNKNOWN", {"source": "review"})
        target = self.store.create_entity_identity("organization", "Alpha groep", "UNKNOWN", {"source": "review"})
        split_target = self.store.create_entity_identity("organization", "Alpha afgesplitst", "UNKNOWN", {"source": "review"})

        self.store.confirm_entity_link(mention["mention_id"], source["identity_id"], "Eerste beoordeling.", ["p1"])
        self.store.detach_entity_link(mention["mention_id"], "De eerste koppeling was te breed.")
        self.assertFalse(self.store.list_entity_mentions(identity_id=source["identity_id"]))
        historical = self.store.list_entity_mentions(identity_id=source["identity_id"], historical=True)
        self.assertTrue(any(item["identity_link"]["status"] == "confirmed" for item in historical))
        self.assertTrue(self.store.list_identity_reassessment_marks(mention["mention_id"]))

        self.store.confirm_entity_link(mention["mention_id"], source["identity_id"], "Herstelde koppeling vóór samenvoeging.", ["p1"])
        merged = self.store.merge_entity_identities(source["identity_id"], target["identity_id"], "De reviewer bevestigt dezelfde identiteit.")
        self.assertEqual(merged["status"], "merged")
        self.assertTrue(self.store.list_entity_mentions(identity_id=target["identity_id"]))
        split = self.store.split_entity_identity(target["identity_id"], [{"mention_id": mention["mention_id"], "new_identity_id": split_target["identity_id"]}], "Het event hoort bij de afgesplitste organisatie.")
        self.assertEqual(split["status"], "split")
        self.assertTrue(self.store.list_entity_mentions(identity_id=split_target["identity_id"]))

        before = len(transport.calls)
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            self.assertEqual(request(server, "GET", f"/api/research/identities/{split_target['identity_id']}?historical=1")[0], 200)
            self.assertEqual(request(server, "GET", "/api/research/entity-mentions?object_type=organization")[0], 200)
            self.assertEqual(request(server, "GET", f"/api/research/identity-reassessment-marks?mention_id={mention['mention_id']}")[0], 200)
        finally:
            server.shutdown()
            thread.join(2)
            server.server_close()
        self.assertEqual(len(transport.calls), before)


if __name__ == "__main__":
    unittest.main()
