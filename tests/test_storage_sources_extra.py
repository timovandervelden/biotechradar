"""Foutpaden en randgevallen van de bronopslag (`storage_sources.py`)."""

import unittest
from uuid import uuid4

from _storage_extra_support import IsolatedStoreCase, source_inventory, source_record
from src.radar_app.storage_core import StorageConflictError, StorageError, StorageValidationError
from src.radar_app.storage_sources import SourceStoreMixin


class JsonContainsTest(unittest.TestCase):
    def test_finds_text_in_nested_objects_and_lists(self):
        contains = SourceStoreMixin._contains_json_value
        self.assertTrue(contains({"a": [{"b": ["x", "doel"]}]}, "doel"))
        self.assertTrue(contains(["doel"], "doel"))
        self.assertTrue(contains("doel", "doel"))

    def test_compares_whole_values_and_ignores_keys(self):
        contains = SourceStoreMixin._contains_json_value
        self.assertFalse(contains({"doel": "iets"}, "doel"))
        self.assertFalse(contains({"a": "een doel hier"}, "doel"))
        self.assertFalse(contains({}, "doel"))
        self.assertFalse(contains([], "doel"))
        self.assertFalse(contains(None, "doel"))

    def test_numbers_match_their_text_form(self):
        self.assertTrue(SourceStoreMixin._contains_json_value({"a": 5}, "5"))


class SaveInventoryValidationTest(IsolatedStoreCase):
    def test_rejects_inventories_without_records_or_source(self):
        good_source = {"database_id": "x", "read_only": True}
        for inventory in (None, [], "tekst", {}, {"records": []}, {"source": good_source},
                          {"records": "geen-lijst", "source": good_source}, {"records": [], "source": "geen-object"}):
            with self.subTest(inventory=inventory), self.assertRaisesRegex(StorageValidationError, "mist records of bronidentiteit"):
                self.store.save_source_inventory(inventory)

    def test_source_must_be_explicitly_read_only(self):
        for source in ({}, {"read_only": False}, {"read_only": None}, {"database_id": "x"}):
            with self.subTest(source=source), self.assertRaisesRegex(StorageValidationError, "alleen-lezen"):
                self.store.save_source_inventory({"records": [], "source": source})

    def test_records_need_a_stable_key(self):
        for bad in ({}, {"record_key": ""}, {"record_key": "   "}, {"record_key": None}, "tekst", 5, None):
            with self.subTest(bad=bad), self.assertRaisesRegex(StorageValidationError, "stabiele record_key"):
                self.store.save_source_inventory(source_inventory([bad]))

    def test_a_wrapper_without_usable_record_key_is_rejected(self):
        with self.assertRaisesRegex(StorageValidationError, "stabiele record_key"):
            self.store.save_source_inventory(source_inventory([{"record": {"titel": "zonder sleutel"}}]))

    def test_an_invalid_record_rolls_back_the_whole_import(self):
        runs_before = self.count("source_inventory_runs")
        with self.assertRaisesRegex(StorageValidationError, "stabiele record_key"):
            self.store.save_source_inventory(source_inventory([source_record("rollback-goed"), {"record_key": ""}]))
        self.assertEqual(self.count("source_inventory_runs"), runs_before)
        self.assertEqual(self.count("source_records", "WHERE record_key = %s", ("rollback-goed",)), 0)

    def test_a_database_error_during_the_import_rolls_back_and_is_a_storage_error(self):
        runs_before = self.count("source_inventory_runs")
        records = [source_record("db-fout-1"), source_record("db-fout-2")]
        records[1]["scope_observation"] = {"raw_status": "x", "bad": float("nan")}  # NaN is geen geldige JSON voor PostgreSQL
        with self.assertRaises(StorageError):
            self.store.save_source_inventory(source_inventory(records))
        self.assertEqual(self.count("source_inventory_runs"), runs_before)
        self.assertEqual(self.count("source_records", "WHERE record_key LIKE %s", ("db-fout-%",)), 0)

    def test_database_failure_gives_a_clear_dutch_error(self):
        with self.broken_connection(), self.assertRaisesRegex(StorageError, "niet atomair worden opgeslagen"):
            self.store.save_source_inventory(source_inventory([source_record("kapot-1")]))


class SaveInventoryBehaviourTest(IsolatedStoreCase):
    def versions(self, run_id):
        return {item["record_key"]: item for item in self.store.get_source_inventory(run_id)["records"]}

    def test_first_import_creates_version_one_and_a_scope_config(self):
        saved = self.store.save_source_inventory(source_inventory(
            [source_record("nieuw-1"), source_record("nieuw-2")], scope_config={"version": "v7", "status": "available"}))
        summary = saved["summary"]
        self.assertEqual((summary["population_count"], summary["new_versions"], summary["unchanged_versions"]), (2, 2, 0))
        self.assertEqual(summary["changed_records"], 0)
        self.assertEqual({item["version_number"] for item in self.versions(saved["run_id"]).values()}, {1})
        self.assertIn(summary["last_source_version_id"], [item["version_id"] for item in self.versions(saved["run_id"]).values()])

    def test_an_empty_record_list_is_a_valid_empty_inventory(self):
        saved = self.store.save_source_inventory(source_inventory([]))
        inventory = self.store.get_source_inventory(saved["run_id"])
        self.assertEqual((inventory["records"], inventory["population_count"]), ([], 0))
        self.assertIsNone(saved["summary"]["last_source_version_id"])

    def test_importing_the_same_data_twice_adds_no_versions(self):
        records = [source_record("herhaal-1"), source_record("herhaal-2")]
        first = self.store.save_source_inventory(source_inventory(records))
        second = self.store.save_source_inventory(source_inventory(records))
        self.assertEqual((second["summary"]["new_versions"], second["summary"]["unchanged_versions"]), (0, 2))
        self.assertEqual(second["summary"]["duplicate_reasons"]["same_publication_reimport"], 2)
        self.assertNotEqual(first["run_id"], second["run_id"])
        self.assertEqual({k: v["version_id"] for k, v in self.versions(first["run_id"]).items()},
                         {k: v["version_id"] for k, v in self.versions(second["run_id"]).items()})
        self.assertEqual(self.count("source_record_versions", "WHERE record_id IN (SELECT record_id FROM source_records WHERE record_key LIKE 'herhaal-%%')"), 2)

    def test_a_changed_source_version_gets_a_new_version_and_keeps_the_old_one(self):
        old = self.store.save_source_inventory(source_inventory([source_record("wijzig-1", source_version="sha256:een")]))
        new = self.store.save_source_inventory(source_inventory([source_record("wijzig-1", source_version="sha256:twee", title="Nieuwe titel")]))
        self.assertEqual((new["summary"]["new_versions"], new["summary"]["changed_records"]), (1, 1))
        old_item, new_item = self.versions(old["run_id"])["wijzig-1"], self.versions(new["run_id"])["wijzig-1"]
        self.assertEqual((old_item["version_number"], new_item["version_number"]), (1, 2))
        self.assertEqual(self.store.get_source_version(old_item["version_id"])["record"]["title"], "Titel wijzig-1")
        current = self.execute("SELECT current_version_id FROM source_records WHERE record_key = 'wijzig-1'")[0][0]
        self.assertEqual(str(current), new_item["version_id"])

    def test_wrapped_records_are_flattened_and_wrapper_fields_win(self):
        wrapped = {"record": source_record("wrap-1", scope="in_scope"), "scope_status": "borderline",
                   "version_id": "mag-niet-mee", "version_number": 9, "created_at": "2020-01-01"}
        saved = self.store.save_source_inventory(source_inventory([wrapped]))
        item = self.versions(saved["run_id"])["wrap-1"]
        self.assertEqual(item["record"]["scope_status"], "borderline")
        self.assertEqual(item["version_number"], 1)
        for key in ("version_id", "version_number", "created_at", "record"):
            self.assertNotIn(key, item["record"])

    def test_same_text_in_different_sources_is_marked_as_technical_duplicate(self):
        records = [source_record("dubbel-a", content_hash="sha256:gelijk", publisher="uitgever-a"),
                   source_record("dubbel-b", content_hash="sha256:gelijk", publisher="uitgever-b")]
        saved = self.store.save_source_inventory(source_inventory(records))
        self.assertEqual(saved["summary"]["duplicate_reasons"]["same_text_different_source"], 1)
        self.assertEqual(saved["summary"]["technical_duplicates"], 1)
        items = self.versions(saved["run_id"])
        kinds_a = [d["kind"] for d in items["dubbel-a"]["technical_duplicates"]]
        kinds_b = [d["kind"] for d in items["dubbel-b"]["technical_duplicates"]]
        self.assertEqual((kinds_a, kinds_b), (["same_text_different_source"], ["same_text_different_source"]))
        self.assertEqual({items["dubbel-a"]["technical_duplicates"][0]["other_version_id"]}, {items["dubbel-b"]["version_id"]})
        # Een tweede keer importeren maakt geen extra koppelingen.
        again = self.store.save_source_inventory(source_inventory(records))
        for item in self.versions(again["run_id"]).values():
            self.assertEqual(len(item["technical_duplicates"]), 1)

    def test_one_record_with_the_same_hash_twice_is_no_duplicate_of_itself(self):
        saved = self.store.save_source_inventory(source_inventory([source_record("alleen-1", content_hash="sha256:solo")]))
        self.assertEqual(saved["summary"]["technical_duplicates"], 0)
        self.assertNotIn("technical_duplicates", self.versions(saved["run_id"])["alleen-1"])

    def test_unknown_or_empty_hash_is_never_a_duplicate(self):
        records = [source_record("leeg-a", content_hash=""), source_record("leeg-b", content_hash=""),
                   source_record("onbekend-a", url="https://x.example/a"), source_record("onbekend-b", url="https://x.example/b")]
        for record in records[:2]:
            record["content_hash"] = ""  # wordt als UNKNOWN opgeslagen
        saved = self.store.save_source_inventory(source_inventory(records))
        self.assertEqual(saved["summary"]["duplicate_reasons"]["same_text_different_source"], 0)

    def test_same_url_with_new_text_links_both_versions(self):
        url = "https://uitgever-a.example/zelfde-url"
        old = self.store.save_source_inventory(source_inventory([source_record("url-1", source_version="sha256:u1", content_hash="sha256:t1", url=url)]))
        new = self.store.save_source_inventory(source_inventory([source_record("url-1", source_version="sha256:u2", content_hash="sha256:t2", url=url)]))
        self.assertEqual(new["summary"]["duplicate_reasons"]["same_url_different_text"], 1)
        self.assertEqual(new["summary"]["technical_duplicates"], 1)
        item = self.versions(new["run_id"])["url-1"]
        self.assertEqual(item["technical_duplicates"][0]["kind"], "same_url_different_text")
        self.assertEqual(item["technical_duplicates"][0]["other_version_id"], self.versions(old["run_id"])["url-1"]["version_id"])

    def test_changed_text_on_another_url_is_no_url_duplicate(self):
        self.store.save_source_inventory(source_inventory([source_record("url-2", source_version="sha256:a", content_hash="sha256:a", url="https://x.example/een")]))
        new = self.store.save_source_inventory(source_inventory([source_record("url-2", source_version="sha256:b", content_hash="sha256:b", url="https://x.example/twee")]))
        self.assertEqual(new["summary"]["duplicate_reasons"]["same_url_different_text"], 0)

    def test_two_records_with_one_url_and_different_text_are_linked_in_one_run(self):
        url = "https://uitgever-a.example/gedeeld"
        saved = self.store.save_source_inventory(source_inventory([
            source_record("gedeeld-a", url=url, content_hash="sha256:ga"), source_record("gedeeld-b", url=url, content_hash="sha256:gb")]))
        self.assertEqual(saved["summary"]["duplicate_reasons"]["same_url_different_text"], 1)
        items = self.versions(saved["run_id"])
        self.assertEqual(items["gedeeld-a"]["technical_duplicates"][0]["kind"], "same_url_different_text")

    def test_going_back_to_an_older_source_version_does_not_change_the_current_version(self):
        """Huidig gedrag: een terugkeer naar een eerdere bronversie hergebruikt die versie maar houdt de nieuwste als actueel."""
        first = self.store.save_source_inventory(source_inventory([source_record("terug-1", source_version="sha256:a")]))
        second = self.store.save_source_inventory(source_inventory([source_record("terug-1", source_version="sha256:b")]))
        third = self.store.save_source_inventory(source_inventory([source_record("terug-1", source_version="sha256:a")]))
        first_id = self.versions(first["run_id"])["terug-1"]["version_id"]
        second_id = self.versions(second["run_id"])["terug-1"]["version_id"]
        self.assertEqual(self.versions(third["run_id"])["terug-1"]["version_id"], first_id)
        self.assertEqual(third["summary"]["new_versions"], 0)
        current = self.execute("SELECT current_version_id FROM source_records WHERE record_key = 'terug-1'")[0][0]
        self.assertEqual(str(current), second_id)

    def test_scope_observations_are_kept_once_per_content(self):
        observation = {"raw_status": "in_scope", "routes": ["A"]}
        for _ in range(2):
            self.store.save_source_inventory(source_inventory([source_record("obs-1", scope_observation=observation)]))
        self.assertEqual(self.count("source_scope_observations", "WHERE record_key = 'obs-1'"), 1)
        self.store.save_source_inventory(source_inventory([source_record("obs-1", scope_observation={"raw_status": "borderline"})]))
        self.assertEqual(self.count("source_scope_observations", "WHERE record_key = 'obs-1'"), 2)

    def test_missing_optional_fields_are_stored_as_unknown(self):
        saved = self.store.save_source_inventory({"source": {"read_only": True}, "records": [{"record_key": "kaal-1"}]})
        row = self.execute("""SELECT r.source_id, r.source_raw_id, v.source_version, v.content_hash
                              FROM source_records r JOIN source_record_versions v ON v.record_id = r.record_id
                              WHERE r.record_key = 'kaal-1'""")[0]
        self.assertEqual(tuple(row), ("UNKNOWN",) * 4)
        self.assertEqual(self.store.get_source_inventory(saved["run_id"])["source"], {"read_only": True})


class SourceReadTest(IsolatedStoreCase):
    def test_unknown_ids_give_none(self):
        self.assertIsNone(self.store.get_source_inventory(str(uuid4())))
        self.assertIsNone(self.store.get_source_version(str(uuid4())))


    def test_invalid_ids_are_a_clear_storage_error(self):
        with self.assertRaisesRegex(StorageError, "broninventaris kon niet worden gelezen"):
            self.store.get_source_inventory("geen-uuid")
        with self.assertRaisesRegex(StorageError, "historische bronversie kon niet worden gelezen"):
            self.store.get_source_version("geen-uuid")

    def test_database_failure_gives_clear_dutch_errors(self):
        calls = {
            "laatste broninventaris": lambda: self.store.get_latest_source_inventory(),
            "broninventaris kon niet worden gelezen": lambda: self.store.get_source_inventory(str(uuid4())),
            "historische bronversie": lambda: self.store.get_source_version(str(uuid4())),
            "bron-sync kon niet worden geregistreerd": lambda: self.store.start_source_sync_run("v3"),
            "bron-sync kon niet worden gelezen": lambda: self.store.get_source_sync_run(str(uuid4())),
            "bron-sync kon niet worden afgesloten": lambda: self.store.finish_source_sync_run(str(uuid4()), status="failed"),
        }
        with self.broken_connection():
            for message, call in calls.items():
                with self.subTest(message=message), self.assertRaisesRegex(StorageError, message):
                    call()


class EmptyDatabaseTest(IsolatedStoreCase):
    def test_nothing_is_there_yet(self):
        self.assertIsNone(self.store.get_latest_source_inventory())
        self.assertIsNone(self.store.get_source_stock())
        self.assertIsNone(self.store.get_source_stock(str(uuid4())))


class LatestInventoryTest(IsolatedStoreCase):
    def test_latest_inventory_is_the_last_saved_one(self):
        self.store.save_source_inventory(source_inventory([source_record("laatste-1")]))
        last = self.store.save_source_inventory(source_inventory([source_record("laatste-2")]))
        self.assertEqual(self.store.get_latest_source_inventory()["run_id"], last["run_id"])


class SourceSyncRunTest(IsolatedStoreCase):
    def test_blank_source_kind_becomes_unknown(self):
        for value in (None, "", "   "):
            with self.subTest(value=value):
                run = self.store.get_source_sync_run(self.store.start_source_sync_run(value))
                self.assertEqual((run["source_kind"], run["status"], run["finished_at"]), ("UNKNOWN", "running", None))
        self.assertEqual(self.store.get_source_sync_run(self.store.start_source_sync_run("  v3  "))["source_kind"], "v3")

    def test_get_validates_the_id(self):
        for value in ("geen-uuid", "", None, 4):
            with self.subTest(value=value), self.assertRaisesRegex(StorageValidationError, "geldige bron-sync-ID"):
                self.store.get_source_sync_run(value)
        self.assertIsNone(self.store.get_source_sync_run(str(uuid4())))

    def test_finish_accepts_only_succeeded_or_failed(self):
        sync_id = self.store.start_source_sync_run("v3")
        for status in ("running", "klaar", "", None):
            with self.subTest(status=status), self.assertRaisesRegex(StorageValidationError, "geslaagd of mislukt"):
                self.store.finish_source_sync_run(sync_id, status=status)
        self.assertEqual(self.store.get_source_sync_run(sync_id)["status"], "running")

    def test_finish_validates_the_id_and_the_existence(self):
        with self.assertRaisesRegex(StorageValidationError, "geldige bron-sync-ID"):
            self.store.finish_source_sync_run("geen-uuid", status="failed")
        with self.assertRaisesRegex(StorageValidationError, "Onbekende bron-sync"):
            self.store.finish_source_sync_run(str(uuid4()), status="failed")

    def test_finish_stores_the_inventory_summary(self):
        saved = self.store.save_source_inventory(source_inventory([source_record("sync-1")]))
        sync_id = self.store.start_source_sync_run("v3")
        run = self.store.finish_source_sync_run(sync_id, status="succeeded", inventory_result=saved)
        self.assertEqual((run["status"], run["inventory_run_id"], run["found_count"], run["new_versions"], run["changed_records"]),
                         ("succeeded", saved["run_id"], 1, 1, 0))
        self.assertEqual(run["last_source_version_id"], saved["summary"]["last_source_version_id"])
        self.assertIsNotNone(run["finished_at"])

    def test_finish_copes_with_odd_inventory_results(self):
        for result in (None, [], "tekst", {}, {"summary": "geen-object"}, {"summary": None, "run_id": None}):
            with self.subTest(result=result):
                run = self.store.finish_source_sync_run(self.store.start_source_sync_run("v3"), status="failed", inventory_result=result)
                self.assertEqual((run["inventory_run_id"], run["found_count"], run["new_versions"]), (None, None, None))

    def test_error_text_is_cut_at_2000_characters(self):
        run = self.store.finish_source_sync_run(self.store.start_source_sync_run("v3"), status="failed", error="x" * 2500)
        self.assertEqual(len(run["error"]), 2000)
        run = self.store.finish_source_sync_run(self.store.start_source_sync_run("v3"), status="failed", error="")
        self.assertIsNone(run["error"])

    def test_finish_with_an_unknown_inventory_run_leaves_the_sync_running(self):
        sync_id = self.store.start_source_sync_run("v3")
        with self.assertRaisesRegex(StorageError, "bron-sync kon niet worden afgesloten"):
            self.store.finish_source_sync_run(sync_id, status="succeeded", inventory_result={"run_id": str(uuid4()), "summary": {}})
        run = self.store.get_source_sync_run(sync_id)
        self.assertEqual((run["status"], run["finished_at"], run["inventory_run_id"]), ("running", None, None))

    def test_finish_with_impossible_counts_leaves_the_sync_running(self):
        sync_id = self.store.start_source_sync_run("v3")
        with self.assertRaisesRegex(StorageError, "bron-sync kon niet worden afgesloten"):
            self.store.finish_source_sync_run(sync_id, status="succeeded", inventory_result={"summary": {"population_count": -1}})
        self.assertEqual(self.store.get_source_sync_run(sync_id)["status"], "running")


class SourceStockTest(IsolatedStoreCase):
    def scenario(self):
        """Eigen records per test, zodat tests elkaar niet beïnvloeden."""
        tag = uuid4().hex[:8]
        key = lambda name: f"{tag}-{name}"
        first = self.store.save_source_inventory(source_inventory([
            source_record(key("verwerkt")), source_record(key("oud")), source_record(key("wijzigt"))]))
        first_versions = {item["record_key"]: item["version_id"] for item in self.store.get_source_inventory(first["run_id"])["records"]}
        second = self.store.save_source_inventory(source_inventory([
            source_record(key("oud"), source_version="sha256:oud-2"), source_record(key("verwerkt")),
            source_record(key("wijzigt"), source_version="sha256:wijzigt-2"),
            source_record(key("nieuw")), source_record(key("buiten"), scope="out_of_scope"),
            source_record(key("zonder-tekst"), text="missing"), source_record(key("twijfel"), scope="borderline"),
            source_record(key("onbekend"), scope="unknown")]))
        versions = {item["record_key"]: item["version_id"] for item in self.store.get_source_inventory(second["run_id"])["records"]}
        short = lambda mapping: {name.split("-", 1)[1]: value for name, value in mapping.items()}
        return type("Scenario", (), {
            "first_run": first["run_id"], "second_run": second["run_id"],
            "first": short(first_versions), "current": short(versions), "key": staticmethod(key),
        })

    def stock(self, run_id):
        return {item["record_key"].split("-", 1)[1]: item for item in self.store.get_source_stock(run_id)["items"]}

    def test_stock_validates_the_inventory_id(self):
        for value in ("geen-uuid", 7, ["a"]):
            with self.subTest(value=value), self.assertRaisesRegex(StorageValidationError, "geldige inventaris-ID"):
                self.store.get_source_stock(value)

    def test_stock_of_an_unknown_inventory_is_none(self):
        self.assertIsNone(self.store.get_source_stock(str(uuid4())))

    def test_stock_of_an_empty_inventory_is_ready_and_empty(self):
        empty = self.store.save_source_inventory(source_inventory([]))
        stock = self.store.get_source_stock(empty["run_id"])
        self.assertEqual((stock["items"], stock["pending_source_version_ids"], stock["counts"], stock["population_count"]), ([], [], {}, 0))
        self.assertEqual((stock["status"], stock["model_calls"]), ("ready", 0))

    def test_every_status_follows_the_documented_order(self):
        case = self.scenario()
        self.insert_extraction_run(case.current["verwerkt"])
        self.insert_extraction_run(case.first["wijzigt"])
        stock = self.stock(case.second_run)
        self.assertEqual({name: item["status"] for name, item in stock.items()}, {
            "verwerkt": "processed", "oud": "new_source", "wijzigt": "new_version", "nieuw": "new_source",
            "buiten": "deferred_scope", "zonder-tekst": "insufficient_text", "twijfel": "deferred_scope", "onbekend": "deferred_scope",
        })
        self.assertTrue(stock["wijzigt"]["previous_processed"])
        self.assertFalse(stock["oud"]["previous_processed"])
        self.assertTrue(all(item["current"] for item in stock.values()))

    def test_counts_and_pending_agree_with_the_items(self):
        case = self.scenario()
        self.insert_extraction_run(case.current["verwerkt"])
        result = self.store.get_source_stock(case.second_run)
        self.assertEqual(sum(result["counts"].values()), len(result["items"]))
        self.assertEqual(result["counts"]["processed"], 1)
        pending = {item["source_version_id"] for item in result["items"] if item["status"] != "processed"}
        self.assertEqual(set(result["pending_source_version_ids"]), pending)
        self.assertNotIn(case.current["verwerkt"], result["pending_source_version_ids"])
        self.assertEqual(result["coverage"]["inventory_record_count"], len(result["items"]))
        self.assertEqual(result["model_calls"], 0)

    def test_a_failed_run_does_not_count_as_processed(self):
        case = self.scenario()
        self.insert_extraction_run(case.current["nieuw"], status="invalid")
        self.insert_extraction_run(case.current["onbekend"], status="uncertain")
        self.insert_extraction_run(case.current["twijfel"], status="blocked")
        stock = self.stock(case.second_run)
        self.assertEqual(stock["nieuw"]["status"], "new_source")
        self.assertEqual(stock["twijfel"]["status"], "deferred_scope")

    def test_a_replaced_version_in_an_older_inventory_is_a_version_conflict(self):
        case = self.scenario()
        old = self.stock(case.first_run)
        self.assertEqual((old["oud"]["status"], old["oud"]["current"]), ("version_conflict", False))
        self.assertEqual(old["verwerkt"]["status"], "new_source")  # deze versie is nog actueel

    def test_version_conflict_wins_over_a_processed_status(self):
        case = self.scenario()
        self.insert_extraction_run(case.first["oud"])
        self.assertEqual(self.stock(case.first_run)["oud"]["status"], "version_conflict")

    def test_without_an_id_the_latest_inventory_is_used(self):
        case = self.scenario()
        self.assertEqual(self.store.get_source_stock()["inventory_run_id"], case.second_run)


    def test_a_conflict_is_also_a_validation_error(self):
        self.assertTrue(issubclass(StorageConflictError, StorageValidationError))


class ReassessmentSeedCase(IsolatedStoreCase):
    """Vult een eigen database met werk dat op de eerste versie van `markeer-1` steunt."""

    @classmethod
    def seed(cls):
        first = cls.store.save_source_inventory(source_inventory([
            source_record("markeer-1", source_version="sha256:een"), source_record("markeer-2")]))
        cls.versions = {item["record_key"]: item["version_id"] for item in cls.store.get_source_inventory(first["run_id"])["records"]}
        old, other = cls.versions["markeer-1"], cls.versions["markeer-2"]
        run_id = cls.insert_extraction_run(old)
        cls.execute("INSERT INTO signal_card_versions(signal_card_id, run_id, source_version_id, extraction_fingerprint, version_number, payload) "
                    "VALUES ('kaart-1', %s, %s, 'fp-kaart-1', 1, '{}'::jsonb)", (run_id, old))
        cls.execute("INSERT INTO event_mentions(event_mention_id, signal_card_id, source_version_id, payload) VALUES ('mention-1', 'kaart-1', %s, '{}'::jsonb)", (old,))
        cls.execute("INSERT INTO signal_card_versions(signal_card_id, run_id, source_version_id, extraction_fingerprint, version_number, payload) "
                    "VALUES ('kaart-2', %s, %s, 'fp-kaart-2', 1, '{}'::jsonb)", (cls.insert_extraction_run(other), other))


class ReassessmentMarkTest(ReassessmentSeedCase):
    """Een gewijzigde bronversie markeert alleen werk dat aantoonbaar op de oude versie steunt."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        try:
            cls.seed()
            cls.changed = cls.store.save_source_inventory(source_inventory([source_record("markeer-1", source_version="sha256:twee")]))
            cls.new_id = {item["record_key"]: item["version_id"] for item in cls.store.get_source_inventory(cls.changed["run_id"])["records"]}["markeer-1"]
        except Exception:
            cls.tearDownClass()
            raise

    def test_only_work_that_rests_on_the_old_version_is_marked(self):
        marks = self.execute("SELECT target_type, target_id, status, previous_source_version_id, source_version_id, reason FROM source_reassessment_marks")
        found = {(target_type, target_id) for target_type, target_id, *_ in marks}
        self.assertEqual(found, {
            ("signal_card", "kaart-1"), ("event_mention", "mention-1"),
        })
        self.assertEqual(self.changed["summary"]["reassessment_marks"], len(found))
        self.assertEqual({status for _, _, status, *_ in marks}, {"pending"})
        self.assertEqual({(str(previous), str(current)) for *_, previous, current, _ in marks}, {(self.versions["markeer-1"], self.new_id)})
        self.assertTrue(all("markeer-1" in reason for *_, reason in marks))

    def test_a_repeated_import_adds_no_marks(self):
        before = self.count("source_reassessment_marks")
        again = self.store.save_source_inventory(source_inventory([source_record("markeer-1", source_version="sha256:twee")]))
        self.assertEqual(again["summary"]["reassessment_marks"], 0)
        self.assertEqual(self.count("source_reassessment_marks"), before)


class ReassessmentReviewedMarkTest(ReassessmentSeedCase):
    def test_a_reviewed_mark_is_kept_and_not_pending_anymore(self):
        self.seed()
        self.store.save_source_inventory(source_inventory([source_record("markeer-1", source_version="sha256:twee")]))
        self.execute("UPDATE source_reassessment_marks SET status = 'reviewed' WHERE target_id = 'kaart-1'")
        self.store.save_source_inventory(source_inventory([source_record("markeer-1", source_version="sha256:drie")]))
        self.assertEqual(self.execute("SELECT status FROM source_reassessment_marks WHERE target_id = 'kaart-1'"), [("reviewed",)])


if __name__ == "__main__":
    unittest.main()
