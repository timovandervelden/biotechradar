"""Batchcontract op uitsluitend expliciet gekozen, lokale tijdelijke PostgreSQL."""

import os
import multiprocessing
import json
import tempfile
import unittest
from decimal import Decimal
from copy import deepcopy
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from threading import Thread
from http.client import HTTPConnection
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app.configuration import RadarConfig
from src.radar_app.article_batches import ArticleBatches
from src.radar_app.server import RadarApplication
from src.radar_app.signal_extraction import ExtractionSettings
from src.radar_app.signaalkaart_contract import extraction_fingerprint, extraction_contract_definition
from src.radar_app.storage import ResearchStore, StorageError
from test_signal_extraction import RecordingTransport, SequenceTransport, model_output, source_record, v2_model_output


class FrozenBatchManifestTest(unittest.TestCase):
    def test_manifest_uses_the_same_model_as_frozen_run_input(self):
        source_id = str(uuid4())
        batch_id = str(uuid4())
        frozen_model = {"model_id": "original-model", "configuration_version": "model-v1"}

        class Store:
            batch = None

            def processing_lock(self):
                return nullcontext()

            def get_article_batch(self, _batch_id):
                return self.batch

            def get_source_version(self, _source_id):
                return {"record": {"content": "Een bronpassage.", "scope_status": "in_scope"}}

            def create_article_batch(self, _batch_id, manifest, items):
                self.batch = {"manifest": manifest, "items": items}

        class Extractor:
            def public_model_profile(self):
                return {"model_id": "later-model", "configuration_version": "model-v2"}

            def freeze(self, _source_id, _source, *, prompt, execution):
                return {"model": execution["model"]}

        store = Store()
        route = ArticleBatches(store, Extractor())
        route._process = lambda _batch_id: store.batch

        result = route.start(
            batch_id, [source_id], frozen_prompt={"version_id": "prompt-v1"},
            frozen_execution={"settings": {"batch_size": 1}, "model": frozen_model},
        )

        self.assertEqual(result["manifest"]["model"], frozen_model)
        self.assertEqual(result["items"][0]["frozen_input"]["model"], frozen_model)


def request(server, method, path, payload=None):
    connection = HTTPConnection(*server.server_address, timeout=20)
    try:
        connection.request(method, path, body=json.dumps(payload) if payload is not None else None,
                           headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read())
    finally:
        connection.close()


def hold_batch_in_another_process(config, settings, batch_id, sources, started, release):
    def transport(_request):
        started.set()
        if not release.wait(30):
            raise TimeoutError("Testproces wachtte op beëindiging")
        return {"content": model_output(), "usage": {"input_tokens": 100, "output_tokens": 200}}
    app = RadarApplication(config, model_transport=transport, extraction_settings=settings)
    app.initialize()
    app.article_batches.start(batch_id, sources)


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class ArticleBatchTest(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql

        self.database_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(self.database_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.database_name = "radar_batch_test_" + uuid4().hex
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self.database_name)))
        self.addCleanup(self.remove_test_database)
        url = urlunsplit(parts._replace(path="/" + self.database_name))
        self.config = RadarConfig(url, None, "127.0.0.1", 0,
                                  Path(__file__).parents[1] / "src/radar_app/schema.sql", Path(tempfile.gettempdir()))
        self.store = ResearchStore(self.config)
        self.store.initialize()
        self.store.save_execution_settings(3, 1)
        self.settings = ExtractionSettings(model_id="controlled-test-model", input_price_eur_per_million="0.1",
                                           output_price_eur_per_million="0.1", max_input_tokens=4000, max_output_tokens=1000)
        records = []
        for number in range(3):
            record = deepcopy(source_record()["record"])
            record.update(record_key=f"test:{number}", source_version=f"version:{number}", scope_status="in_scope")
            records.append(record)
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": records})
        self.sources = [item["version_id"] for item in self.store.get_source_inventory(imported["run_id"])["records"]]

    def remove_test_database(self):
        import psycopg
        from psycopg import sql
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(self.database_name)))

    def test_chunk_attempts_are_durable_and_budgeted_per_piece(self):
        frozen = {"source_version_id": self.sources[0], "chunked_execution": {"version": 1}}
        started = self.store.start_signal_card_run(frozen, "chunk-test-" + uuid4().hex, Decimal("0.000100"))
        self.store.set_signal_card_chunk_index(started["run_id"], started["attempt_id"], 0)
        response = {"segment": 0, "model_output": {"claims": []}}
        self.store.finish_signal_card_chunk_attempt(started["run_id"], started["attempt_id"], status="succeeded",
                                                    raw_response=response, actual_cost_eur=Decimal("0.000050"), cost_status="known")

        second = self.store.start_signal_card_chunk_attempt(started["run_id"], 1, Decimal("0.000100"), 1)
        self.store.finish_signal_card_chunk_attempt(started["run_id"], second["attempt_id"], status="uncertain",
                                                    error="test timeout", cost_status="unknown")

        run = self.store.get_signal_card_run(started["run_id"])
        attempts = self.store.get_signal_card_chunk_attempts(started["run_id"])
        budget = self.store.get_execution_overview()["budget"]
        self.assertEqual(run["status"], "uncertain")
        self.assertEqual([(item["chunk_index"], item["status"]) for item in attempts], [(0, "succeeded"), (1, "uncertain")])
        self.assertEqual(attempts[0]["raw_response"], response)
        self.assertEqual(Decimal(budget["spent_eur"]), Decimal("0.000050"))
        self.assertEqual(Decimal(budget["reserved_eur"]), Decimal("0.000100"))

    def test_oversized_article_resumes_after_restart_and_does_not_block_next_source(self):
        long_record = deepcopy(source_record()["record"])
        long_record.update(record_key="test:long", source_version="version:long", scope_status="in_scope")
        repeated_text = "Alpha ontvangt een financiering van 2 miljoen euro van Fonds A. Alpha kondigt een fabriek aan. De fabriek kan alleen worden gebouwd als de vergunning rondkomt. "
        long_record["content"] = repeated_text * 900
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": [long_record]})
        long_source = self.store.get_source_inventory(imported["run_id"])["records"][0]["version_id"]

        class RestartTransport:
            def __init__(inner_self):
                inner_self.calls = []
                inner_self.long_calls = 0

            def __call__(inner_self, frozen):
                inner_self.calls.append(deepcopy(frozen))
                if frozen["source_version_id"] == long_source:
                    inner_self.long_calls += 1
                    if inner_self.long_calls == 2:
                        raise TimeoutError("simulated stop between source pieces")
                passage_id = frozen["passages"][0]["id"]

                def bind(value):
                    if isinstance(value, dict):
                        return {key: bind(child) for key, child in value.items()}
                    if isinstance(value, list):
                        return [bind(child) for child in value]
                    if value in {"p1", "p2", "p3"}:
                        return passage_id
                    return value

                output = bind(model_output())
                output["coverage"]["read_passage_ids"] = [passage["id"] for passage in frozen["passages"]]
                output["coverage"]["unread_passage_ids"] = []
                return {"content": output, "usage": {"input_tokens": 100, "output_tokens": 100}}

        transport = RestartTransport()
        app = self.application(transport)
        batch_id = str(uuid4())
        initial = app.article_batches.start(batch_id, [long_source, self.sources[0]])
        long_item = next(item for item in initial["items"] if item["source_version_id"] == long_source)
        ordinary_item = next(item for item in initial["items"] if item["source_version_id"] == self.sources[0])
        self.assertEqual(long_item["status"], "error")
        self.assertEqual(ordinary_item["status"], "succeeded")
        chunk_count = len(long_item["frozen_input"]["chunked_execution"]["chunks"])
        self.assertGreater(chunk_count, 2)
        completed_before_restart = [request["passages"][0]["id"] for request in transport.calls
                                   if request["source_version_id"] == long_source]

        restarted = self.application(transport)
        resumed = restarted.article_batches.resume(batch_id)
        final_long = next(item for item in resumed["items"] if item["source_version_id"] == long_source)
        self.assertEqual(final_long["status"], "succeeded")
        self.assertEqual(next(item for item in resumed["items"] if item["source_version_id"] == self.sources[0])["status"], "succeeded")
        self.assertEqual(len(transport.calls), chunk_count + 2)
        self.assertEqual(transport.calls[-(chunk_count - 1)]["passages"][0]["id"], completed_before_restart[-1])
        run = self.store.get_signal_card_run(final_long["run_id"])
        self.assertEqual(run["status"], "succeeded")
        self.assertEqual("".join(passage["text"] for passage in run["card"]["passages"]), repeated_text * 900)
        self.assertTrue(run["card"]["summary"]["value"])
        self.assertTrue(run["card"]["summary"]["evidence_refs"])
        self.assertNotIn("summary_sentences", run["card"])
        attempts = self.store.get_signal_card_chunk_attempts(final_long["run_id"])
        self.assertEqual(sum(attempt["status"] == "succeeded" for attempt in attempts), chunk_count)
        self.assertEqual(sum(attempt["status"] == "uncertain" for attempt in attempts), 1)
        budget = self.store.get_execution_overview()["budget"]
        self.assertGreater(Decimal(budget["spent_eur"]), Decimal("0"))
        self.assertGreater(Decimal(budget["reserved_eur"]), Decimal("0"))
        completed_card_id = run["card"]["signal_card_id"]
        call_count = len(transport.calls)
        again = restarted.article_batches.resume(batch_id)
        self.assertEqual(len(transport.calls), call_count)
        self.assertEqual(self.store.get_signal_card_run(again["items"][0]["run_id"])["card"]["signal_card_id"], completed_card_id)

    def test_existing_deferred_oversized_run_is_upgraded_in_place_on_resume(self):
        source_record_long = deepcopy(source_record()["record"])
        source_record_long.update(record_key="test:old-long", source_version="version:old-long", scope_status="in_scope")
        text = "Alpha kondigt een fabriek aan in Nederland voor 2027. " * 900
        source_record_long["content"] = text
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": [source_record_long]})
        long_source = self.store.get_source_inventory(imported["run_id"])["records"][0]["version_id"]
        app = self.application(lambda _frozen: None)
        frozen = app.signal_extractor.freeze(long_source, self.store.get_source_version(long_source))
        old_frozen = deepcopy(frozen)
        old_frozen.pop("chunked_execution")
        old_frozen.pop("execution_mode", None)
        old_frozen["input_preflight"] = {"status": "blocked_oversize", "max_input_tokens": 4000}
        fingerprint = extraction_fingerprint(old_frozen)
        previous = self.store.start_signal_card_run(old_frozen, fingerprint, Decimal("0.000100"))
        self.store.finish_signal_card_run(previous["run_id"], previous["attempt_id"], status="uncertain",
                                          error="older oversized attempt", cost_status="unknown")

        reason = "De volledige modelinvoer is te groot (37000 conservatieve tokens, maximum 4000)."
        batch_id = str(uuid4())
        self.store.create_article_batch(batch_id, {"source_version_ids": [long_source]},
                                        [{"source_version_id": long_source, "frozen_input": old_frozen,
                                          "status": "deferred", "reason": reason}])
        self.store.update_article_batch_item(batch_id, long_source, "deferred", reason, previous["run_id"])

        class ChunkTransport:
            def __init__(inner_self):
                inner_self.calls = []

            def __call__(inner_self, request):
                inner_self.calls.append(deepcopy(request))
                passage_id = request["passages"][0]["id"]

                def bind(value):
                    if isinstance(value, dict):
                        return {key: bind(child) for key, child in value.items()}
                    if isinstance(value, list):
                        return [bind(child) for child in value]
                    return passage_id if value in {"p1", "p2", "p3"} else value

                output = bind(model_output())
                output["coverage"]["read_passage_ids"] = [passage["id"] for passage in request["passages"]]
                output["coverage"]["unread_passage_ids"] = []
                return {"content": output, "usage": {"input_tokens": 100, "output_tokens": 100}}

        transport = ChunkTransport()
        restarted = self.application(transport)
        result = restarted.article_batches.resume(batch_id)
        item = result["items"][0]
        self.assertEqual(item["status"], "succeeded")
        self.assertEqual(item["run_id"], previous["run_id"])
        self.assertGreater(len(transport.calls), 1)
        run = self.store.get_signal_card_run(previous["run_id"])
        self.assertEqual(run["status"], "succeeded")
        self.assertEqual("".join(passage["text"] for passage in run["card"]["passages"]), text)
        attempts = self.store.get_signal_card_chunk_attempts(previous["run_id"])
        self.assertEqual(len(attempts), len(transport.calls))

    def test_stale_oversize_reason_reuses_exhausted_run_and_continues_batch(self):
        app = self.application(RecordingTransport(model_output()))
        source_id = self.sources[0]
        frozen = app.signal_extractor.freeze(source_id, self.store.get_source_version(source_id))
        frozen["input_preflight"] = {"status": "blocked_oversize", "max_input_tokens": 4000}
        fingerprint = extraction_fingerprint(frozen)
        first = self.store.start_signal_card_run(frozen, fingerprint, Decimal("0.000100"))
        self.store.finish_signal_card_run(first["run_id"], first["attempt_id"], status="uncertain",
                                          error="provider timeout", cost_status="unknown")
        second = self.store.retry_signal_card_run(first["run_id"], Decimal("0.000100"), max_retries=1)
        self.store.finish_signal_card_run(second["run_id"], second["attempt_id"], status="uncertain",
                                          error="provider timeout", cost_status="unknown")

        batch_id = str(uuid4())
        reason = "De volledige modelinvoer past niet binnen de modelgrens."
        self.store.create_article_batch(batch_id, {"source_version_ids": [source_id, self.sources[1]]}, [
            {"source_version_id": source_id, "frozen_input": frozen, "status": "deferred", "reason": reason},
            {"source_version_id": self.sources[1],
             "frozen_input": app.signal_extractor.freeze(self.sources[1], self.store.get_source_version(self.sources[1])),
             "status": "not_processed", "reason": ""},
        ])
        self.store.update_article_batch_item(batch_id, source_id, "deferred", reason, first["run_id"])
        transport = RecordingTransport(model_output())

        result = self.application(transport).article_batches.resume(batch_id)

        first_item, next_item = result["items"]
        self.assertEqual(first_item["status"], "error")
        self.assertEqual(first_item["run_id"], first["run_id"])
        self.assertEqual(next_item["status"], "succeeded")
        self.assertEqual(len(transport.calls), 1)

    def application(self, transport, settings=None):
        return RadarApplication(self.config, model_transport=transport, extraction_settings=settings or self.settings)

    def test_chunk_schema_upgrade_is_safe_on_existing_storage(self):
        import psycopg
        with psycopg.connect(self.config.research_database_url) as connection:
            connection.execute("ALTER TABLE signal_card_attempts DROP COLUMN chunk_index")
        upgraded = ResearchStore(self.config)
        upgraded.initialize()
        ResearchStore(self.config).initialize()
        with psycopg.connect(self.config.research_database_url) as connection:
            exists = connection.execute("SELECT 1 FROM information_schema.columns WHERE table_name = 'signal_card_attempts' AND column_name = 'chunk_index'").fetchone()
        self.assertIsNotNone(exists)

    def serve(self, app):
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def test_manual_batch_freezes_selection_and_reuses_results_across_restarts(self):
        transport = RecordingTransport(model_output())
        server = self.serve(self.application(transport))
        batch_id = str(uuid4())
        status, batch = request(server, "POST", "/api/research/article-batches",
                                {"batch_id": batch_id, "source_version_ids": self.sources[:2]})
        self.assertEqual(status, 201, batch)
        self.assertEqual(batch["counts"]["succeeded"], 2)
        self.assertEqual(batch["remaining_source_version_ids"], [])
        self.assertEqual(batch["manifest"]["source_version_ids"], self.sources[:2])
        self.assertEqual(len(transport.calls), 2)

        restarted = self.serve(self.application(transport))
        _, same = request(restarted, "POST", "/api/research/article-batches",
                          {"batch_id": batch_id, "source_version_ids": self.sources[:2]})
        self.assertEqual(same["batch_id"], batch_id)
        _, next_batch = request(restarted, "POST", "/api/research/article-batches",
                                {"batch_id": str(uuid4()), "source_version_ids": self.sources})
        self.assertEqual(next_batch["counts"]["succeeded"], 3)
        self.assertEqual(len(transport.calls), 3)
        self.assertEqual(next_batch["items"][0]["run_id"], batch["items"][0]["run_id"])

    def test_budget_stop_keeps_unprocessed_ids_and_timeout_reservation(self):
        expensive = replace(self.settings, input_price_eur_per_million="1000", output_price_eur_per_million="1000")
        transport = SequenceTransport([TimeoutError()])
        app = self.application(transport, expensive)
        batch_id = str(uuid4())
        first = app.article_batches.start(batch_id, self.sources)
        self.assertEqual([item["status"] for item in first["items"]], ["error", "deferred", "not_processed"])
        self.assertEqual(first["remaining_source_version_ids"], self.sources)
        self.assertEqual(len(transport.calls), 1)
        resumed = app.article_batches.resume(batch_id)
        self.assertEqual(len(transport.calls), 1)
        self.assertEqual(resumed["status"], "partial")
        self.assertEqual(self.store.get_execution_overview()["budget"]["reserved_eur"], "5.000000")

    def test_retry_keeps_old_versions_and_reservation_after_admin_change(self):
        transport = SequenceTransport([TimeoutError("test timeout"), model_output()])
        app = self.application(transport)
        app.initialize()
        batch_id = str(uuid4())
        first = app.article_batches.start(batch_id, self.sources[:1])
        self.assertEqual(first["counts"]["error"], 1)
        old_input = first["items"][0]["frozen_input"]
        self.store.save_admin_version("prompts_procedures", "Nieuwe instructie alleen voor nieuwe runs.")
        self.store.save_execution_settings(1, 0)
        resumed = app.article_batches.resume(batch_id)
        self.assertEqual(resumed["counts"]["succeeded"], 1)
        self.assertEqual(transport.calls, [old_input, old_input])
        self.assertEqual(transport.calls[0]["configuration"]["max_retries"], 1)
        self.assertEqual(transport.calls[1]["configuration"]["max_retries"], 1)
        budget = self.store.get_execution_overview()["budget"]
        self.assertEqual(budget["reserved_eur"], "0.000500")
        self.assertEqual(budget["spent_eur"], "0.000030")
        self.assertEqual(self.store.get_signal_card_run(resumed["items"][0]["run_id"])["attempt"]["attempt_number"], 2)
        app.article_batches.resume(batch_id)
        self.assertEqual(len(transport.calls), 2)

    def test_durable_response_and_committed_card_recover_without_another_call(self):
        import psycopg
        from psycopg import sql
        # Databasefouten simuleren de twee onderbrekingspunten, buiten de toepassing.
        for table in ("signal_card_versions", "article_batch_items"):
            with self.subTest(interruption=table):
                self.store.save_admin_version("prompts_procedures", "Testinstructie " + table)
                transport = RecordingTransport(model_output())
                app = self.application(transport)
                app.initialize()
                batch_id = str(uuid4())
                with psycopg.connect(self.config.research_database_url) as connection:
                    connection.execute("""CREATE OR REPLACE FUNCTION test_interrupt() RETURNS trigger AS $$
                        BEGIN RAISE EXCEPTION 'testonderbreking'; END; $$ LANGUAGE plpgsql""")
                    connection.execute(sql.SQL("CREATE TRIGGER test_interrupt BEFORE {} ON {} FOR EACH ROW EXECUTE FUNCTION test_interrupt()")
                                       .format(sql.SQL("INSERT" if table == "signal_card_versions" else "UPDATE"), sql.Identifier(table)))
                with self.assertRaises(StorageError):
                    app.article_batches.start(batch_id, self.sources[:1])
                interrupted = self.store.get_article_batch(batch_id)
                self.assertEqual(interrupted["counts"]["not_processed"], 1)
                with psycopg.connect(self.config.research_database_url) as connection:
                    connection.execute(sql.SQL("DROP TRIGGER test_interrupt ON {}").format(sql.Identifier(table)))
                resumed = self.application(transport).article_batches.resume(batch_id)
                self.assertEqual(resumed["counts"]["succeeded"], 1)
                self.assertEqual(len(transport.calls), 1)
                run = self.store.get_signal_card_run(resumed["items"][0]["run_id"])
                self.assertEqual(run["attempt"]["attempt_number"], 1)

    def test_second_process_is_blocked_and_killed_call_keeps_uncertain_costs(self):
        context = multiprocessing.get_context("spawn")
        started, release = context.Event(), context.Event()
        batch_id = str(uuid4())
        worker = context.Process(target=hold_batch_in_another_process,
                                 args=(self.config, self.settings, batch_id, self.sources[:1], started, release))
        worker.start()
        try:
            self.assertTrue(started.wait(15), "Het testproces heeft de modelgrens niet bereikt")
            transport = RecordingTransport(model_output())
            server = self.serve(self.application(transport))
            status, progress = request(server, "GET", f"/api/research/article-batches/{batch_id}")
            self.assertEqual(status, 200)
            self.assertEqual(progress["counts"]["not_processed"], 1)
            for path, payload in (
                ("/api/research/article-batches", {"batch_id": str(uuid4()), "source_version_ids": self.sources[1:2]}),
                (f"/api/research/article-batches/{batch_id}/resume", {}),
                ("/api/research/signal-card-runs", {"source_version_id": self.sources[1]}),
            ):
                with self.subTest(path=path):
                    code, result = request(server, "POST", path, payload)
                    self.assertEqual(code, 409, result)
            self.assertEqual(transport.calls, [])
        finally:
            worker.terminate()
            worker.join(10)
        self.assertFalse(worker.is_alive())
        resumed = self.application(transport).article_batches.resume(batch_id)
        self.assertEqual(resumed["counts"]["succeeded"], 1)
        self.assertEqual(len(transport.calls), 1)
        run = self.store.get_signal_card_run(resumed["items"][0]["run_id"])
        self.assertEqual(run["attempt"]["attempt_number"], 2)
        self.assertEqual([attempt["status"] for attempt in run["attempts"]], ["uncertain", "succeeded"])
        self.assertEqual(self.store.get_execution_overview()["budget"]["reserved_eur"], "0.000500")

    def test_retries_stop_at_frozen_limit(self):
        transport = SequenceTransport([TimeoutError(), TimeoutError()])
        app = self.application(transport)
        batch_id = str(uuid4())
        app.article_batches.start(batch_id, self.sources[:1])
        app.article_batches.resume(batch_id)
        final = app.article_batches.resume(batch_id)
        self.assertEqual(final["counts"]["error"], 1)
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(self.store.get_execution_overview()["budget"]["reserved_eur"], "0.001000")

    def test_source_refused_by_the_provider_gets_a_real_call_in_the_next_batch(self):
        """Gezien op de VPS, 6-9 november 2026: na HTTP 402 gaf iedere volgende ronde de opgeslagen 402 terug zonder aanroep."""
        from src.radar_app.openrouter_transport import OpenRouterTransportError

        def refused():
            return OpenRouterTransportError("OpenRouter gaf HTTP 402.", http_status=402, provider_code="payment_required",
                                            category="provider_http_error")
        transport = SequenceTransport([refused(), refused(), model_output()])
        app = self.application(transport)
        for expected_status, calls in (("error", 1), ("error", 2), ("succeeded", 3)):
            batch = app.article_batches.start(str(uuid4()), self.sources[:1])
            self.assertEqual((batch["items"][0]["status"], len(transport.calls)), (expected_status, calls))

    def test_batch_size_and_retry_setting_do_not_invalidate_successful_content(self):
        transport = RecordingTransport(model_output())
        app = self.application(transport)
        first = app.article_batches.start(str(uuid4()), self.sources[:1])
        self.store.save_execution_settings(2, 0)
        second = app.article_batches.start(str(uuid4()), self.sources[:2])
        self.assertEqual(second["items"][0]["run_id"], first["items"][0]["run_id"])
        self.assertEqual(len(transport.calls), 2)

    def test_missing_text_scope_and_zero_events_remain_distinct(self):
        records = []
        for number, source_id in enumerate(self.sources):
            record = deepcopy(self.store.get_source_version(source_id)["record"])
            record["source_version"] += ":changed"
            if number == 0:
                record.update(content="  ", text_status="missing")
            elif number == 1:
                record["scope_status"] = "unknown"
            records.append(record)
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": records})
        sources = [item["version_id"] for item in self.store.get_source_inventory(imported["run_id"])["records"]]
        output = model_output()
        output["event_mentions"] = []
        transport = RecordingTransport(output)
        batch = self.application(transport).article_batches.start(str(uuid4()), sources)
        self.assertEqual([item["status"] for item in batch["items"]], ["insufficient_text", "deferred", "succeeded"])
        self.assertEqual(batch["remaining_source_version_ids"], sources[:2])
        self.assertEqual(len(transport.calls), 1)
        card = self.store.get_signal_card_run(batch["items"][2]["run_id"])["card"]
        self.assertEqual(card["event_mentions"], [])

    def test_entire_batch_is_frozen_before_first_call_and_browsing_never_calls_model(self):
        batch_id = str(uuid4())
        calls = []
        def transport(frozen):
            calls.append(frozen)
            if len(calls) == 1:
                saved = self.store.get_article_batch(batch_id)
                self.assertEqual(len(saved["items"]), 2)
                self.assertTrue(all(item["frozen_input"] for item in saved["items"]))
                self.store.save_admin_version("prompts_procedures", "Nieuwe taaktekst voor expliciete nieuwe runs.")
                self.store.save_execution_settings(1, 0)
            return {"content": model_output(), "usage": {"input_tokens": 100, "output_tokens": 200}}
        server = self.serve(self.application(transport))
        for _ in range(2):
            self.assertEqual(request(server, "GET", "/api/admin")[0], 200)
        request(server, "POST", "/api/admin/execution/versions", {"batch_size": 3, "max_retries": 1})
        self.assertEqual(calls, [])
        _, first = request(server, "POST", "/api/research/article-batches", {"batch_id": batch_id, "source_version_ids": self.sources[:2]})
        self.assertEqual(first["counts"]["succeeded"], 2)
        self.assertEqual(calls[0]["prompt"], calls[1]["prompt"])
        self.assertEqual(calls[1]["configuration"]["max_retries"], 1)
        request(server, "GET", f"/api/research/article-batches/{batch_id}")
        self.assertEqual(len(calls), 2)
        _, second = request(server, "POST", "/api/research/article-batches", {"batch_id": str(uuid4()), "source_version_ids": self.sources[:1]})
        self.assertEqual(second["counts"]["succeeded"], 1)
        self.assertEqual(len(calls), 3)
        self.assertNotEqual(calls[0]["prompt"], calls[2]["prompt"])
        self.assertEqual(calls[2]["configuration"]["max_retries"], 0)

    def test_postgresql_keeps_old_contract_run_when_new_contract_starts(self):
        # Both contract envelopes must fit; this test checks version freezing,
        # while oversized input has separate boundary tests.
        self.settings = replace(self.settings, max_input_tokens=8000)
        transport = SequenceTransport([TimeoutError("test timeout"), model_output(), v2_model_output()])
        app = self.application(transport)
        old_batch_id = str(uuid4())
        old_batch = app.article_batches.start(old_batch_id, self.sources[:1])
        self.assertEqual(old_batch["counts"]["error"], 1)
        old_run_id = old_batch["items"][0]["run_id"]

        server = self.serve(app)
        contract = extraction_contract_definition("signal-card-v2")
        budget_before = self.store.get_execution_overview()["budget"]
        calls_before = len(transport.calls)
        status, saved = request(
            server,
            "POST",
            "/api/admin/prompts_procedures/versions",
            {"editable_text": contract["task_text"], "contract_version": "signal-card-v2"},
        )
        self.assertEqual(status, 201, saved)
        self.assertEqual(len(transport.calls), calls_before)
        self.assertEqual(self.store.get_execution_overview()["budget"], budget_before)
        resumed = app.article_batches.resume(old_batch_id)
        new_batch = app.article_batches.start(str(uuid4()), self.sources[:1])

        self.assertEqual(resumed["counts"]["succeeded"], 1)
        self.assertEqual(new_batch["counts"]["succeeded"], 1, new_batch)
        old_run = self.store.get_signal_card_run(old_run_id)
        new_run = self.store.get_signal_card_run(new_batch["items"][0]["run_id"])
        current_prompt = self.store.get_current_extraction_prompt()
        old_contract = extraction_contract_definition("signal-card-v1")
        self.assertEqual(current_prompt["schema_version"], "signal-card-v2")
        self.assertEqual(current_prompt["procedure_version"], contract["procedure_version"])
        self.assertEqual(current_prompt["fixed_instructions"], contract["fixed_instructions"])
        self.assertEqual(current_prompt["schema"], contract["schema"])
        self.assertEqual(current_prompt["procedure_version_id"], saved["procedure_version_id"])
        self.assertEqual(old_run["frozen_input"]["schema_version"], "signal-card-v1")
        self.assertEqual(new_run["frozen_input"]["schema_version"], "signal-card-v2")
        self.assertEqual(new_run["frozen_input"]["prompt"]["version_id"], saved["version_id"])
        self.assertNotEqual(old_run["frozen_input"]["prompt"]["version_id"], new_run["frozen_input"]["prompt"]["version_id"])
        self.assertEqual(old_run["frozen_input"]["procedure"]["task_text"], old_contract["task_text"])
        self.assertEqual(new_run["frozen_input"]["procedure"]["task_text"], contract["task_text"])
        self.assertEqual(new_run["frozen_input"]["procedure"]["procedure_version_id"], saved["procedure_version_id"])
        self.assertNotEqual(old_run["frozen_input"]["procedure"]["procedure_version_id"], new_run["frozen_input"]["procedure"]["procedure_version_id"])
        self.assertEqual(transport.calls[0]["schema_version"], "signal-card-v1")
        self.assertEqual(transport.calls[1]["schema_version"], "signal-card-v1")
        self.assertEqual(transport.calls[2]["schema_version"], "signal-card-v2")

    def test_admin_task_text_accepts_ordinary_words_and_refuses_api_keys(self):
        server = self.serve(self.application(RecordingTransport(model_output())))
        text = "Maak een risk-analyse per task-stap."
        status, saved = request(server, "POST", "/api/admin/context_questions/versions", {"editable_text": text})
        self.assertEqual(status, 201, saved)
        _, admin = request(server, "GET", "/api/admin")
        self.assertEqual(next(item for item in admin["sections"] if item["key"] == "context_questions")["editable_text"], text)

        status, refused = request(server, "POST", "/api/admin/context_questions/versions",
                                  {"editable_text": "Sleutel sk-or-v1-0123456789abcdef0123456789abcdef"})
        self.assertEqual(status, 400, refused)
        _, admin = request(server, "GET", "/api/admin")
        self.assertEqual(next(item for item in admin["sections"] if item["key"] == "context_questions")["editable_text"], text)

    def test_backup_restores_sources_progress_answers_and_shared_budget(self):
        import psycopg
        from psycopg import sql
        transport = SequenceTransport([model_output(), TimeoutError()])
        batch_id = str(uuid4())
        chunk_frozen = {"source_version_id": self.sources[2], "model": {}, "chunked_execution": {"version": 1}}
        chunk_run = self.store.start_signal_card_run(chunk_frozen, "backup-chunk-" + uuid4().hex, Decimal("0.000100"))
        self.store.set_signal_card_chunk_index(chunk_run["run_id"], chunk_run["attempt_id"], 2)
        self.store.finish_signal_card_chunk_attempt(chunk_run["run_id"], chunk_run["attempt_id"], status="succeeded",
                                                    raw_response={"_format": "bounded-source-chunk-v1", "chunk_index": 2},
                                                    actual_cost_eur=Decimal("0.000050"), cost_status="known")
        batch = self.application(transport).article_batches.start(batch_id, self.sources[:2])
        budget = self.store.get_execution_overview()["budget"]
        restore_name = "radar_restore_test_" + uuid4().hex
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(restore_name)))
        try:
            parts = urlsplit(self.config.research_database_url)
            restore_config = replace(self.config, research_database_url=urlunsplit(parts._replace(path="/" + restore_name)))
            restored = ResearchStore(restore_config)
            restored.initialize()
            with tempfile.TemporaryDirectory(prefix="radar-batch-backup-") as directory:
                path = Path(directory) / "backup.json"
                self.store.backup(path)
                restored.restore(path)
                restored.restore(path)
            self.assertEqual(restored.get_article_batch(batch_id), batch)
            self.assertEqual(restored.get_source_version(self.sources[0]), self.store.get_source_version(self.sources[0]))
            self.assertEqual(restored.get_execution_overview()["budget"], budget)
            self.assertEqual(restored.get_signal_card_chunk_attempts(chunk_run["run_id"]),
                             self.store.get_signal_card_chunk_attempts(chunk_run["run_id"]))
            fresh_transport = RecordingTransport(model_output())
            app = RadarApplication(restore_config, store=restored, model_transport=fresh_transport, extraction_settings=self.settings)
            resumed = app.article_batches.resume(batch_id)
            self.assertEqual(resumed["counts"]["succeeded"], 2)
            self.assertEqual(len(fresh_transport.calls), 1)
        finally:
            with psycopg.connect(self.database_url, autocommit=True) as connection:
                connection.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(restore_name)))

    def test_invalid_plain_text_response_is_inspectable_and_retryable(self):
        responses = ["Dit is geen JSON-antwoord.", {"content": model_output(), "usage": {"input_tokens": 100, "output_tokens": 200}}]
        calls = []
        def transport(frozen):
            calls.append(frozen)
            return responses.pop(0)
        app = self.application(transport)
        batch_id = str(uuid4())
        batch = app.article_batches.start(batch_id, self.sources[:1])
        self.assertEqual(batch["counts"]["error"], 1)
        run = self.store.get_signal_card_run(batch["items"][0]["run_id"])
        self.assertEqual(run["status"], "invalid")
        self.assertEqual(run["raw_response"], "Dit is geen JSON-antwoord.")
        result = app.article_batches.resume(batch_id)
        self.assertEqual(result["counts"]["succeeded"], 1)
        self.assertEqual(len(calls), 2)

    def test_saved_invalid_response_is_revalidated_without_new_attempt_or_budget_charge(self):
        transport = RecordingTransport(model_output())
        app = self.application(transport)
        source = self.store.get_source_version(self.sources[0])
        frozen = app.signal_extractor.freeze(self.sources[0], source)
        started = self.store.start_signal_card_run(frozen, "ticket05-" + uuid4().hex, Decimal("0.000500"))
        raw_response = {"content": model_output(), "usage": {"input_tokens": 100, "output_tokens": 200}}
        self.store.save_signal_card_response(started["attempt_id"], raw_response)
        self.store.finish_signal_card_run(
            started["run_id"],
            started["attempt_id"],
            status="invalid",
            error="Testantwoord was bij de eerste validatie ongeldig.",
            cost_status="known",
            actual_cost_eur=Decimal("0.000030"),
            raw_response=raw_response,
        )
        before = self.store.get_execution_overview()["budget"]
        self.store.save_execution_settings(3, 0)
        result = app.signal_extractor.retry(started["run_id"])
        after = self.store.get_execution_overview()["budget"]
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(transport.calls, [])
        self.assertEqual(before, after)
        run = self.store.get_signal_card_run(started["run_id"])
        self.assertEqual(run["status"], "succeeded")
        self.assertEqual(len(run["attempts"]), 1)
        self.assertEqual(run["attempts"][0]["status"], "invalid")
        self.assertEqual(run["frozen_input"]["configuration"]["max_retries"], 1)
        self.assertEqual(after["reserved_eur"], before["reserved_eur"])

    def test_durable_null_answer_is_validated_before_any_retry(self):
        import psycopg
        calls = []
        def transport(frozen):
            calls.append(frozen)
            return None
        app = self.application(transport)
        batch_id = str(uuid4())
        with psycopg.connect(self.config.research_database_url) as connection:
            connection.execute("""CREATE FUNCTION test_interrupt() RETURNS trigger AS $$
                BEGIN RAISE EXCEPTION 'testonderbreking'; END; $$ LANGUAGE plpgsql""")
            connection.execute("CREATE TRIGGER test_interrupt BEFORE UPDATE ON signal_card_attempts FOR EACH ROW EXECUTE FUNCTION test_interrupt()")
        with self.assertRaises(StorageError):
            app.article_batches.start(batch_id, self.sources[:1])
        with psycopg.connect(self.config.research_database_url) as connection:
            connection.execute("DROP TRIGGER test_interrupt ON signal_card_attempts")
        resumed = self.application(transport).article_batches.resume(batch_id)
        self.assertEqual(resumed["counts"]["error"], 1)
        self.assertEqual(len(calls), 1)
        run = self.store.get_signal_card_run(resumed["items"][0]["run_id"])
        self.assertTrue(run["response_saved"])
        self.assertEqual(run["status"], "invalid")
        self.assertEqual(run["attempt"]["attempt_number"], 1)
