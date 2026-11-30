import json
import unittest
from unittest.mock import patch

from scripts.sync_source_inventory import _safe_summary, sync_source_inventory
from src.radar_app.storage_backup import _restore_pipeline_tables


class FakeResponse:
    status = 201

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self):
        return json.dumps({
            "status": "stored",
            "sync_run_id": "sync-1",
            "run_id": "run-1",
            "source": {"source_kind": "v5_own_intake", "database_id": "v5-own-intake"},
            "summary": {
                "population_count": 2,
                "last_source_version_id": "version-2",
                "new_versions": 1,
                "unchanged_versions": 1,
                "changed_records": 0,
                "technical_duplicates": 0,
            },
        }).encode()


class SourceSyncTest(unittest.TestCase):
    def test_old_sync_backups_restore_without_a_checkpoint_value(self):
        class Cursor:
            def __init__(self):
                self.statement = None
                self.values = None
            def execute(self, statement, values):
                self.statement = statement
                self.values = values

        cursor = Cursor()
        old_row = ["sync-1", "active_v3", "succeeded", "started", "finished", "inventory-1", 8, 2, 1, None, "created"]
        columns = "sync_run_id source_kind status started_at finished_at inventory_run_id last_source_version_id found_count new_versions changed_records error created_at"
        _restore_pipeline_tables(cursor, {"source_sync_runs": [old_row]}, {"source_sync_runs": (columns, set())})

        self.assertEqual(cursor.values, ["sync-1", "active_v3", "succeeded", "started", "finished", "inventory-1", None, 8, 2, 1, None, "created"])

    @patch("scripts.sync_source_inventory.urlopen", return_value=FakeResponse())
    def test_sync_posts_to_the_explicit_endpoint_and_returns_safe_summary(self, urlopen):
        result = sync_source_inventory("http://127.0.0.1:8130/api/research/source-inventory")

        request = urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:8130/api/research/source-inventory")
        self.assertEqual(request.method, "POST")
        self.assertEqual(_safe_summary(result), {
            "sync_run_id": "sync-1",
            "run_id": "run-1",
            "source_kind": "v5_own_intake",
            "database_id": "v5-own-intake",
            "population_count": 2,
            "last_source_version_id": "version-2",
            "new_versions": 1,
            "unchanged_versions": 1,
            "changed_records": 0,
            "technical_duplicates": 0,
        })


if __name__ == "__main__":
    unittest.main()
