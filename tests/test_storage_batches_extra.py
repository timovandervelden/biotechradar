"""Foutpaden en randgevallen van de batch-, proef- en corpusopslag (`storage_batches.py`)."""

import unittest
from uuid import uuid4

from _storage_extra_support import IsolatedStoreCase, source_inventory, source_record, spread_records
from src.radar_app.storage_core import StorageError


class BatchStorageCase(IsolatedStoreCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        try:
            saved = cls.store.save_source_inventory(source_inventory(spread_records("batch", 33)))
            cls.inventory_run_id = saved["run_id"]
            cls.version_ids = [item["version_id"] for item in cls.store.get_source_inventory(saved["run_id"])["records"]]
        except Exception:
            cls.tearDownClass()
            raise

    def item(self, version_id, status="not_processed", reason="Nog niet verwerkt."):
        return {"source_version_id": version_id, "status": status, "reason": reason, "frozen_input": {"titel": "vast"}}

    def new_batch(self, count=2, offset=0, manifest=None):
        batch_id = str(uuid4())
        items = [self.item(version_id) for version_id in self.version_ids[offset:offset + count]]
        self.store.create_article_batch(batch_id, manifest or {"batch_kind": "test"}, items)
        return batch_id


class ArticleBatchTest(BatchStorageCase):
    def test_unknown_batch_is_none(self):
        self.assertIsNone(self.store.get_article_batch(str(uuid4())))

    def test_a_batch_roundtrip_keeps_the_order_and_counts(self):
        batch_id = self.new_batch(3, offset=0)
        batch = self.store.get_article_batch(batch_id)
        self.assertEqual([item["source_version_id"] for item in batch["items"]], self.version_ids[:3])
        self.assertEqual(batch["status"], "running")
        self.assertEqual(batch["counts"]["not_processed"], 3)
        self.assertEqual(batch["remaining_source_version_ids"], self.version_ids[:3])
        self.assertEqual(batch["items"][0]["frozen_input"], {"titel": "vast"})
        self.assertEqual(set(batch["budget"]), {"limit_eur", "spent_eur", "reserved_eur", "unknown_eur"})

    def test_creating_the_same_batch_twice_fails_and_keeps_the_first(self):
        batch_id = self.new_batch(2, offset=3)
        with self.assertRaisesRegex(StorageError, "geen verwerking gestart"):
            self.store.create_article_batch(batch_id, {"batch_kind": "tweede"}, [self.item(self.version_ids[5])])
        batch = self.store.get_article_batch(batch_id)
        self.assertEqual(batch["manifest"], {"batch_kind": "test"})
        self.assertEqual(len(batch["items"]), 2)

    def test_a_failing_item_rolls_back_the_whole_batch(self):
        batch_id = str(uuid4())
        items = [self.item(self.version_ids[6]), self.item(str(uuid4()))]  # tweede bronversie bestaat niet
        with self.assertRaisesRegex(StorageError, "geen verwerking gestart"):
            self.store.create_article_batch(batch_id, {"batch_kind": "test"}, items)
        self.assertIsNone(self.store.get_article_batch(batch_id))
        self.assertEqual(self.count("article_batches", "WHERE batch_id = %s", (batch_id,)), 0)
        self.assertEqual(self.count("article_batch_items", "WHERE batch_id = %s", (batch_id,)), 0)

    def test_an_item_without_required_fields_rolls_back_the_batch(self):
        batch_id = str(uuid4())
        with self.assertRaisesRegex(StorageError, "geen verwerking gestart"):
            self.store.create_article_batch(batch_id, {}, [{"source_version_id": self.version_ids[7]}])
        self.assertEqual(self.count("article_batches", "WHERE batch_id = %s", (batch_id,)), 0)

    def test_an_invalid_batch_id_is_a_storage_error(self):
        with self.assertRaises(StorageError):
            self.store.create_article_batch("geen-uuid", {}, [])
        with self.assertRaisesRegex(StorageError, "batchvoortgang"):
            self.store.get_article_batch("geen-uuid")

    def test_an_empty_batch_is_allowed(self):
        batch_id = str(uuid4())
        self.store.create_article_batch(batch_id, {"batch_kind": "leeg"}, [])
        batch = self.store.get_article_batch(batch_id)
        self.assertEqual((batch["items"], batch["remaining_source_version_ids"]), ([], []))


    def test_update_item_keeps_frozen_input_when_none_is_given(self):
        batch_id = self.new_batch(2, offset=10)
        target = self.version_ids[10]
        self.store.update_article_batch_item(batch_id, target, "error", "Model gaf een fout.")
        item = self.store.get_article_batch(batch_id)["items"][0]
        self.assertEqual((item["status"], item["reason"]), ("error", "Model gaf een fout."))
        self.assertEqual(item["frozen_input"], {"titel": "vast"})
        self.store.update_article_batch_item(batch_id, target, "deferred", "Later.", frozen_input={"titel": "nieuw"})
        item = self.store.get_article_batch(batch_id)["items"][0]
        self.assertEqual(item["frozen_input"], {"titel": "nieuw"})
        counts = self.store.get_article_batch(batch_id)["counts"]
        self.assertEqual((counts["deferred"], counts["not_processed"]), (1, 1))

    def test_update_item_with_invalid_status_changes_nothing(self):
        batch_id = self.new_batch(1, offset=12)
        with self.assertRaisesRegex(StorageError, "batchvoortgang"):
            self.store.update_article_batch_item(batch_id, self.version_ids[12], "onbekende_status", "x")
        self.assertEqual(self.store.get_article_batch(batch_id)["items"][0]["status"], "not_processed")

    def test_update_item_links_an_existing_run(self):
        batch_id = self.new_batch(1, offset=18)
        run_id = self.insert_extraction_run(self.version_ids[18])
        self.store.update_article_batch_item(batch_id, self.version_ids[18], "succeeded", "klaar", run_id=run_id)
        batch = self.store.get_article_batch(batch_id)
        self.assertEqual((batch["items"][0]["status"], batch["items"][0]["run_id"]), ("succeeded", run_id))
        self.assertEqual(batch["remaining_source_version_ids"], [])

    def test_update_item_with_unknown_run_changes_nothing(self):
        batch_id = self.new_batch(1, offset=13)
        with self.assertRaisesRegex(StorageError, "batchvoortgang"):
            self.store.update_article_batch_item(batch_id, self.version_ids[13], "succeeded", "klaar", run_id=str(uuid4()))
        item = self.store.get_article_batch(batch_id)["items"][0]
        self.assertEqual((item["status"], item["run_id"]), ("not_processed", None))

    def test_update_item_of_a_foreign_version_changes_nothing(self):
        batch_id = self.new_batch(1, offset=14)
        self.store.update_article_batch_item(batch_id, self.version_ids[20], "error", "hoort er niet bij")
        self.assertEqual(self.store.get_article_batch(batch_id)["items"][0]["status"], "not_processed")

    def test_batch_status_accepts_only_known_values(self):
        batch_id = self.new_batch(1, offset=15)
        self.store.set_article_batch_status(batch_id, "partial")
        self.assertEqual(self.store.get_article_batch(batch_id)["status"], "partial")
        with self.assertRaisesRegex(StorageError, "batchstatus"):
            self.store.set_article_batch_status(batch_id, "afgebroken")
        self.assertEqual(self.store.get_article_batch(batch_id)["status"], "partial")


    def test_database_failure_gives_clear_dutch_errors(self):
        batch_id = str(uuid4())
        calls = {
            "geen verwerking gestart": lambda: self.store.create_article_batch(batch_id, {}, []),
            "batchvoortgang kon niet worden gelezen": lambda: self.store.get_article_batch(batch_id),
            "opgeslagen batchvoortgang": lambda: self.store.update_article_batch_item(batch_id, batch_id, "error", "x"),
            "batchstatus kon niet": lambda: self.store.set_article_batch_status(batch_id, "partial"),
        }
        with self.broken_connection():
            for message, call in calls.items():
                with self.subTest(message=message), self.assertRaisesRegex(StorageError, message) as caught:
                    call()
                self.assertIsInstance(caught.exception.__cause__, RuntimeError)


class SourceScopeConfigTest(BatchStorageCase):
    def test_scope_configs_follow_the_inventory_and_never_change_the_scope(self):
        config = {"version": "scope-test-1", "status": "available", "routes": ["A"]}
        self.store.save_source_inventory(source_inventory([source_record("scope-1")], scope_config=config))
        self.store.save_source_inventory(source_inventory([source_record("scope-1")]))
        configs = [item for item in self.store.list_source_scope_configs() if item["source_database_id"] == "test-bron"]
        statuses = {item["config_version"]: item["status"] for item in configs}
        self.assertEqual(statuses["scope-test-1"], "available")
        self.assertEqual(statuses["UNKNOWN"], "unknown")
        self.assertTrue(all(item["local_concept_effect"] == "none" for item in configs))


if __name__ == "__main__":
    unittest.main()
