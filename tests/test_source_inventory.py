import json
import unittest
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread

from src.radar_app.configuration import RadarConfig
from src.radar_app.server import RadarApplication
from src.radar_app.source_inventory import inventory_from_rows


def row(number: int, title: str, content: str, clean_content: str, scope_status: str | None, *, url: str | None = None, **extra) -> dict:
    return {
        "id": number, "source_id": f"publisher-{chr(96 + number)}", "url": url or f"https://{chr(96 + number)}.example/{number}",
        "title": title, "content": content, "clean_content": clean_content,
        "published_at": f"2026-09-0{number}T00:00:00Z", "fetched_at": f"2026-09-0{number + 1}T00:00:00Z",
        "item_id": number, "source_family": f"publisher-{chr(96 + number)}", "item_status": "scored",
        "scope_status": scope_status, "scope_reason": "route" if scope_status else None, "scope_details": "{}" if scope_status else None,
        "scope_routes_hit": "[]" if scope_status else None, "scope_domain": "biotech" if scope_status else None, **extra,
    }


def sample_rows() -> list[dict]:
    return [
        row(1, "In scope", "RSS", "Volledige tekst", "in_scope"),
        row(2, "Twijfel", "", "", "borderline"),
        row(3, "Onbekend", "RSS-fragment", "", None),
        row(4, "Buiten", "Tekst", "Tekst", "out_of_scope"),
        row(5, "Geen scope", "Tekst", "Tekst", None),
        row(6, "Zelfde tekst", "Exacte tekst", "Exacte tekst", "in_scope", url="https://e.example/same"),
        row(7, "Zelfde tekst", "Exacte tekst", "Exacte tekst", "in_scope", url="https://f.example/same"),
    ]


def own_article(key: str, title: str, scope_status: str) -> dict:
    return {"article_key": f"v5_green_queen:{key}", "source_id": "v5_green_queen", "external_id": key, "url": f"https://a.example/{key}", "title": title,
            "content": "Tekst.", "clean_content": "Volledige tekst.", "published_at": "2026-09-01T00:00:00+00:00",
            "scope": {"scope_status": scope_status, "reason": "route"}, "extraction": {"status": "extracted"},
            "first_fetched_at": "2026-09-02T00:00:00+00:00", "last_fetched_at": "2026-09-02T00:00:00+00:00"}


class SourceInventoryTest(unittest.TestCase):
    def test_full_inventory_keeps_scope_text_and_technical_duplicates_separate(self):
        payload = inventory_from_rows(sample_rows())
        self.assertEqual(payload["population_count"], 7)
        self.assertEqual(payload["scope_counts"], {"in_scope": 3, "out_of_scope": 1, "borderline": 1, "unknown": 2})
        self.assertEqual(payload["text_counts"], {"available": 5, "limited": 1, "missing": 1})
        self.assertEqual(payload["records"][1]["text_status"], "missing")
        self.assertEqual(payload["records"][2]["text_status"], "limited")
        self.assertEqual(payload["records"][1]["scope_status"], "borderline")
        self.assertEqual(payload["records"][4]["scope_status"], "unknown")
        self.assertEqual(payload["records"][0]["source_version"].split(":", 1)[0], "sha256")
        self.assertEqual(payload["records"][5]["content_hash"], payload["records"][6]["content_hash"])
        self.assertTrue(payload["source"]["read_only"])

    def test_inventory_retains_existing_selection_metadata(self):
        rows = sample_rows()
        rows[0].update(category="fermentation", selection_bucket="fermentation|2026-01")
        payload = inventory_from_rows(rows)
        self.assertEqual(payload["records"][0]["category"], "fermentation")
        self.assertEqual(payload["records"][0]["selection_bucket"], "fermentation|2026-01")
        self.assertEqual(payload["records"][0]["source_family"], "publisher-a")

        rows[0].update(category="precision fermentation", selection_bucket="precision_fermentation|2026-02", source_family="precision-fermentation")
        changed = inventory_from_rows(rows)
        self.assertNotEqual(payload["records"][0]["source_version"], changed["records"][0]["source_version"])
        self.assertEqual(payload["records"][0]["content_hash"], changed["records"][0]["content_hash"])

    def test_changed_older_record_gets_new_source_version(self):
        rows = sample_rows()
        first = inventory_from_rows(rows)
        rows[0]["clean_content"] = "Gewijzigde oudere tekst"
        second = inventory_from_rows(rows)
        self.assertNotEqual(first["records"][0]["source_version"], second["records"][0]["source_version"])

    def test_public_import_does_not_need_ai_or_legacy_dossiers(self):
        class Store:
            def __init__(self):
                self.run = None
                self.manifest_request = None
                self.sync_runs = []
            def list_own_intake_articles(self):
                return [own_article("1", "Binnen scope", "in_scope"), own_article("2", "Buiten scope", "out_of_scope")]
            def stock_dedupe_keys(self):
                return []
            def initialize(self):
                return None
            def start_source_sync_run(self, source_kind):
                self.sync_runs.append({"sync_run_id": "sync-1", "source_kind": source_kind, "status": "running"})
                return "sync-1"
            def finish_source_sync_run(self, sync_run_id, *, status, inventory_result=None, error=None):
                result_summary = (inventory_result or {}).get("summary") or {}
                self.sync_runs[-1].update({"status": status, "error": error, "inventory_run_id": (inventory_result or {}).get("run_id"), "last_source_version_id": result_summary.get("last_source_version_id")})
                return self.sync_runs[-1]
            def save_source_inventory(self, value):
                self.run = {"run_id": "run-1", "records": [{"version_id": "v-1", "record_key": value["records"][0]["record_key"], "version_number": 1, "record": value["records"][0]}], "summary": {"population_count": value["population_count"]}, "source": value["source"], "population_count": value["population_count"], "observed_at": value["observed_at"]}
                return {"run_id": "run-1", "summary": {**self.run["summary"], "last_source_version_id": "v-1"}, "source": value["source"]}
            def get_source_inventory(self, run_id):
                return self.run if run_id == "run-1" else None

        config = RadarConfig("postgresql://app@localhost:5432/research", None, "127.0.0.1", 0, Path("schema.sql"), Path(".tmp"))
        store = Store()
        app = RadarApplication(config, store=store)
        server = app.create_server()
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        def request(method, endpoint, value=None):
            connection = HTTPConnection(server.server_address[0], server.server_address[1], timeout=5)
            body = json.dumps(value).encode("utf-8") if value is not None else None
            connection.request(method, endpoint, body=body, headers={"Content-Type": "application/json"} if body else {})
            response = connection.getresponse()
            parsed = json.loads(response.read().decode("utf-8"))
            connection.close()
            return response.status, parsed
        try:
            import_status, imported = request("POST", "/api/research/source-inventory", {})
        finally:
            server.shutdown(); server.server_close(); thread.join(timeout=2)
        self.assertEqual(import_status, 201)
        self.assertEqual(imported["sync_run_id"], "sync-1")
        self.assertEqual((store.sync_runs[0]["status"], store.sync_runs[0]["last_source_version_id"]), ("succeeded", "v-1"))
        self.assertEqual(imported["summary"]["population_count"], 2)
        self.assertEqual(store.sync_runs[0]["source_kind"], "v5_own_intake")

    def test_failed_import_keeps_original_error_and_closes_sync_journal(self):
        class Store:
            def __init__(self):
                self.runs = []
            def list_own_intake_articles(self):
                return []
            def start_source_sync_run(self, source_kind):
                self.runs.append({"sync_run_id": "sync-1", "source_kind": source_kind, "status": "running"})
                return "sync-1"
            def finish_source_sync_run(self, sync_run_id, *, status, inventory_result=None, error=None):
                self.runs[-1].update({"status": status, "error": error})
                return self.runs[-1]
            def save_source_inventory(self, value):
                raise RuntimeError("Opslagfout voor controle")

        config = RadarConfig("postgresql://app@localhost:5432/research", None, "127.0.0.1", 0, Path("schema.sql"), Path(".tmp"))
        store = Store()
        app = RadarApplication(config, store=store)
        with self.assertRaisesRegex(RuntimeError, "Opslagfout"):
            app.import_source_inventory()
        self.assertEqual(store.runs[0]["status"], "failed")
        self.assertIn("Opslagfout", store.runs[0]["error"])


if __name__ == "__main__":
    unittest.main()
