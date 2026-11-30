import unittest

from src.radar_app.storage_backup import DEVELOPMENT_BACKUP_TABLES, _restore_pipeline_tables


class RecordingCursor:
    def __init__(self):
        self.calls = []

    def execute(self, query, values):
        self.calls.append((query, values))


class StorageBackupTest(unittest.TestCase):
    def test_development_cycle_backup_restores_only_selection_as_json(self):
        cycle_id = "3f2dc979-5944-4379-adfb-799d75939c3f"
        discovery_id = "e12e2868-cf8a-4d8d-9c73-697de37c3fa9"
        comparison_id = "98676e17-bfd6-4e86-91a9-e2eaac874e5c"
        maintenance_id = "c15bb086-5c90-4af7-bac9-4cbd92efb746"
        cycle = [
            cycle_id, {"source_version_ids": ["source-v1"]}, discovery_id, comparison_id,
            maintenance_id, "partial", "maintenance failed", "2026-09-23T08:00:00+00:00",
            "2026-09-23T08:05:00+00:00",
        ]
        cursor = RecordingCursor()

        _restore_pipeline_tables(cursor, {"development_cycles": [cycle]}, DEVELOPMENT_BACKUP_TABLES)

        query, values = cursor.calls[0]
        self.assertIn("(%s, %s::jsonb, %s, %s, %s, %s, %s, %s, %s)", query)
        self.assertEqual(values, [
            cycle_id, '{"source_version_ids": ["source-v1"]}', discovery_id, comparison_id,
            maintenance_id, "partial", "maintenance failed", cycle[7], cycle[8],
        ])


if __name__ == "__main__":
    unittest.main()
