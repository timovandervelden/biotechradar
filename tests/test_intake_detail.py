"""Doorklikken op Bronnen: ophaalgeschiedenis per feed, bronvenster en artikelvenster."""

from __future__ import annotations

import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app.configuration import RadarConfig
from src.radar_app.public_gateway import GET_ROUTES
from src.radar_app.source_inventory import inventory_from_rows
from src.radar_app.storage import ResearchStore, StorageValidationError

from test_intake_scope import request, v3_details, v3_row


def add_fetch_history(store: ResearchStore) -> None:
    """Twee ophaalrondes: foodnavigator levert eerst 3 nieuw, daarna niets; nature_food faalt de laatste keer."""
    first = store.start_own_intake_run("auto")
    store.finish_own_intake_run(first, "succeeded", [
        {"source_id": "foodnavigator", "status": "succeeded", "fetched": 20, "new": 3, "in_scope": 1},
        {"source_id": "nature_food", "status": "succeeded", "fetched": 10, "new": 1, "in_scope": 0},
    ], {"new": 4}, None)
    second = store.start_own_intake_run("auto")
    store.finish_own_intake_run(second, "partial", [
        {"source_id": "foodnavigator", "status": "succeeded", "fetched": 20, "new": 0, "in_scope": 0},
        {"source_id": "nature_food", "status": "failed", "error": "HTTP 503"},
    ], {"new": 0}, None)


class IntakeRoutesTest(unittest.TestCase):
    def test_public_gateway_allows_reading_details(self):
        allowed = lambda path: any(re.fullmatch(route, path) for route in GET_ROUTES)
        self.assertTrue(allowed("/api/research/intake/feed"))
        self.assertTrue(allowed("/api/research/intake/article"))


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class IntakeDetailPostgreSQLTest(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql
        self.database_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(self.database_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        name = "radar_intake_detail_test_" + uuid4().hex
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        self.addCleanup(self.drop, name)
        self.store = ResearchStore(RadarConfig(urlunsplit(parts._replace(path="/" + name)), None, "127.0.0.1", 0,
                                               Path(__file__).parents[1] / "src/radar_app/schema.sql", Path(tempfile.gettempdir())))
        self.store.initialize()
        rows = [
            v3_row(1, "foodnavigator", "in_scope", "Dutch biotech raises Series A",
                   v3_details("in_scope", "nl_company_food_transition_movement", {"food_anchor": ["food"], "nl_relevance": ["dutch"]}, score=0.86)),
            v3_row(2, "foodnavigator", "out_of_scope", "Vaccine trial",
                   v3_details("out_of_scope", None, {"exclusions": ["vaccine"]}, score=0.05, exclusion="uitsluiting")),
            v3_row(3, "nature_food", "borderline", "Fermentation of spent grain",
                   v3_details("borderline", "tech_plus_anchor", {"core_tech": ["fermentation"]}, score=0.45)),
        ]
        self.store.save_source_inventory(inventory_from_rows(rows))
        add_fetch_history(self.store)

    def drop(self, name):
        import psycopg
        from psycopg import sql
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))

    def test_feed_detail_shows_register_articles_and_fetch_history(self):
        detail = self.store.intake_feed_detail("foodnavigator")
        self.assertEqual(detail["feed"]["id"], "foodnavigator")
        self.assertEqual((detail["counts"]["articles"], detail["counts"]["in_scope"], detail["counts"]["out_of_scope"]), (2, 1, 1))
        self.assertEqual(detail["articles"][0]["published_at"] >= detail["articles"][1]["published_at"], True)
        health = detail["health"]
        self.assertEqual((health["runs"], health["new"], health["last_new"], health["last_ok"]), (2, 3, 0, True))
        self.assertEqual(len(detail["own_history"]), 2)
        self.assertEqual(detail["model_calls"], 0)
        failed = self.store.intake_feed_detail("nature_food")["health"]
        self.assertEqual((failed["last_ok"], failed["last_error"]), (False, "HTTP 503"))
        with self.assertRaises(StorageValidationError):
            self.store.intake_feed_detail("bestaat_niet")

    def test_filtered_rows_match_the_full_query(self):
        """Het bron- en artikelvenster lezen alleen hun eigen rijen; de uitkomst is gelijk aan filteren achteraf."""
        ordered = lambda rows: sorted(rows, key=lambda r: r["record_key"])
        everything = self.store._intake_rows()
        for source_id in ("foodnavigator", "nature_food", "bestaat_niet"):
            self.assertEqual(ordered(self.store._intake_rows(source_id=source_id)), ordered(r for r in everything if r["source_id"] == source_id))
        key = everything[0]["record_key"]
        self.assertEqual(self.store._intake_rows(record_key=key), [everything[0]])

    def test_overview_marks_health_per_feed(self):
        overview = self.store.get_intake_overview()
        self.assertNotIn("feed_health", overview)
        feeds = {f["source_id"]: f for f in overview["feeds"]}
        self.assertEqual(feeds["foodnavigator"]["health"]["runs"], 2)
        self.assertEqual(feeds["hollandbio"]["health"]["runs"], 0)  # aangesloten, maar niet in de ophaalgeschiedenis

    def test_article_detail_shows_text_scope_and_origin(self):
        key = next(a["record_key"] for a in self.store.intake_feed_detail("foodnavigator")["articles"] if a["scope"] == "in_scope")
        article = self.store.intake_article_detail(key)
        self.assertEqual((article["title"], article["source_id"], article["feed_name"]), ("Dutch biotech raises Series A", "foodnavigator", "FoodNavigator"))
        self.assertEqual((article["scope"], article["reason_key"], article["versions"]), ("in_scope", "route:nl_company_food_transition_movement", 1))
        self.assertEqual(article["term_hits"]["nl_relevance"], ["dutch"])
        self.assertTrue(article["text_excerpt"].startswith("Tekst van artikel 1."))
        self.assertIsNone(article["signal_card_id"])
        with self.assertRaises(StorageValidationError):
            self.store.intake_article_detail("bestaat:niet")

    def test_http_routes(self):
        from src.radar_app.server import RadarApplication
        app = RadarApplication(SimpleNamespace(host="127.0.0.1", port=0, public_proxy_secret=None), store=self.store)
        server = app.create_server()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, feed = request(server, "GET", "/api/research/intake/feed?source_id=foodnavigator")
            self.assertEqual((status, feed["counts"]["articles"]), (200, 2))
            key = feed["articles"][0]["record_key"]
            status, article = request(server, "GET", f"/api/research/intake/article?record_key={key}")
            self.assertEqual((status, article["record_key"]), (200, key))
            self.assertEqual(request(server, "GET", "/api/research/intake/feed")[0], 400)
            self.assertEqual(request(server, "GET", "/api/research/intake/feed?source_id=a&source_id=b")[0], 400)
            self.assertEqual(request(server, "GET", "/api/research/intake/article?record_key=bestaat:niet")[0], 400)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)


if __name__ == "__main__":
    unittest.main()
