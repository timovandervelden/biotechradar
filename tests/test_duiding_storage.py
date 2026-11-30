"""Opgeslagen runs van de duiding in PostgreSQL: gemeten tijd en tokens voor de modelprofielen, en de back-up."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from dataclasses import replace
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app.configuration import RadarConfig
from src.radar_app.server import RadarApplication
from src.radar_app.storage import ResearchStore


def request(server, method, path, payload=None):
    connection = HTTPConnection(server.server_address[0], server.server_address[1], timeout=5)
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    connection.request(method, path, body=body, headers={"Content-Type": "application/json"} if body else {})
    response = connection.getresponse()
    data = json.loads(response.read().decode("utf-8") or "{}")
    connection.close()
    return response.status, data


@unittest.skipUnless(
    os.environ.get("RADAR_TEST_DATABASE_URL") and os.environ.get("RADAR_TEST_DATABASE_ISOLATED") == "1",
    "RADAR_TEST_DATABASE_URL en RADAR_TEST_DATABASE_ISOLATED=1 ontbreken",
)
class DuidingStoragePostgreSQLTest(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql

        base_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(base_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.base_url = base_url
        self.database_name = "radar_duiding_test_" + uuid4().hex
        with psycopg.connect(base_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self.database_name)))
        self.addCleanup(self.remove_test_database)
        config = RadarConfig(urlunsplit(parts._replace(path="/" + self.database_name)), None, "127.0.0.1", 0,
                             Path(__file__).parents[1] / "src/radar_app/schema.sql", Path(tempfile.mkdtemp(prefix="radar-duiding-backup-")))
        self.store = ResearchStore(config)
        self.store.initialize()
        self.config = config

    def remove_test_database(self, name=None):
        import psycopg
        from psycopg import sql

        with psycopg.connect(self.base_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name or self.database_name)))

    def empty_store(self):
        """Een tweede, lege database om een back-up in terug te zetten."""
        import psycopg
        from psycopg import sql

        name = "radar_duiding_restore_" + uuid4().hex
        with psycopg.connect(self.base_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        self.addCleanup(self.remove_test_database, name)
        parts = urlsplit(self.base_url)
        store = ResearchStore(replace(self.config, research_database_url=urlunsplit(parts._replace(path="/" + name))))
        store.initialize()
        return store

    def backup_snapshot(self, folder):
        path = Path(folder) / "backup.json"
        self.store.backup(path)
        return path, json.loads(path.read_text(encoding="utf-8"))

    def stored_run(self, *, variant="A", status="succeeded", seconds=0, usage=None, model=None, fingerprint=None):
        """Eén opgeslagen run van de duiding. Geen code schrijft deze tabel nog; de rij staat voor wat er al in de database staat."""
        run_id = str(uuid4())
        frozen = {"variant": variant, **({"model": model} if model else {})}
        with self.store._connect() as connection:
            connection.execute(
                """INSERT INTO development_duiding_runs(run_id, subject_type, subject_key, lens, status, frozen_input, usage, variant, reuse_fingerprint, updated_at)
                   VALUES (%s, 'signal', 'signal-1', 'transitie', %s, %s::jsonb, %s::jsonb, %s, %s, CURRENT_TIMESTAMP + make_interval(secs => %s))""",
                (run_id, status, json.dumps(frozen), json.dumps(usage or {}), variant, fingerprint, seconds))
        return run_id

    def rows(self, store, query):
        with store._connect() as connection:
            return connection.execute(query).fetchall()

    def test_model_timings_group_single_call_runs_by_model_and_provider(self):
        for variant, seconds in (("A", 10), ("A", 20), ("B", 99)):
            self.stored_run(variant=variant, seconds=seconds, model={"model_id": "m/x", "provider_slug": "p"})
        self.assertEqual(self.store.duiding_model_timings(), [{"model_id": "m/x", "provider_slug": "p", "runs": 2, "mediaan_seconden": 15.0}])

    def test_token_usage_is_the_median_over_succeeded_runs(self):
        self.assertEqual(self.store.duiding_token_usage(), {"runs": 0, "mediaan_invoer": None, "mediaan_uitvoer": None})
        for invoer, uitvoer in ((1000, 100), (3000, 300), (2000, 200)):
            self.stored_run(usage={"input_tokens": invoer, "output_tokens": uitvoer})
        self.assertEqual(self.store.duiding_token_usage(), {"runs": 3, "mediaan_invoer": 2000, "mediaan_uitvoer": 200})

    def test_backup_and_restore_keep_runs_reviews_and_switch(self):
        run_id = self.stored_run(variant="C", fingerprint="fp-9")
        with self.store._connect() as connection:
            connection.execute("INSERT INTO duiding_link_reviews(review_id, run_id, question_id, ref, judgement, reviewer) VALUES (%s, %s, 't1', 'CON-02', 'fout', 'een specialist')",
                               (str(uuid4()), run_id))
            connection.execute("INSERT INTO duiding_settings(setting_id, variant, reason) VALUES (%s, 'B', 'Proef')", (str(uuid4()),))
        with tempfile.TemporaryDirectory() as folder:
            path, _snapshot = self.backup_snapshot(folder)
            target = self.empty_store()
            target.restore(path)
        self.assertEqual(self.rows(target, "SELECT run_id::text, variant, reuse_fingerprint FROM development_duiding_runs"), [(run_id, "C", "fp-9")])
        self.assertEqual(self.rows(target, "SELECT judgement, reviewer FROM duiding_link_reviews"), [("fout", "een specialist")])
        self.assertEqual(self.rows(target, "SELECT variant FROM duiding_settings"), [("B",)])

    def test_old_backup_without_variant_restores_as_a(self):
        self.stored_run(variant="B")
        with tempfile.TemporaryDirectory() as folder:
            path, snapshot = self.backup_snapshot(folder)
            # Zo zag een back-up van schema 0033 eruit: geen variant, geen hergebruik, geen reviews en geen schakelaar.
            snapshot["schema_version"] = "0033-development-codebook"
            snapshot["tables"]["development_duiding_runs"] = [row[:13] for row in snapshot["tables"]["development_duiding_runs"]]
            for table in ("duiding_link_reviews", "duiding_settings"):
                del snapshot["tables"][table]
            path.write_text(json.dumps(snapshot), encoding="utf-8")
            target = self.empty_store()
            target.restore(path)
        self.assertEqual(self.rows(target, "SELECT variant FROM development_duiding_runs"), [("A",)])

    def test_model_presets_route_reads_without_a_model_call(self):
        server = RadarApplication(self.config, store=self.store).create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, body = request(server, "GET", "/api/admin/model-presets")
            self.assertEqual((status, body["step"], body["model_calls"]), (200, "context", 0))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

if __name__ == "__main__":
    unittest.main()
