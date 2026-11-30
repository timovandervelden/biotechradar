"""Contracttests voor inname: scopeuitleg, bronregister en Jev-schaduwscope."""

from __future__ import annotations

import json
import tempfile
import os
import re
import threading
import unittest
from decimal import Decimal
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app import own_intake, source_register
from src.radar_app.configuration import RadarConfig
from src.radar_app.public_gateway import GET_ROUTES, POST_ROUTES
from src.radar_app.source_inventory import _normalise_row, inventory_from_rows, scope_observation
from src.radar_app.source_scope_jev import SourceScopeJev, SourceScopeValidationError, article_state, decision_request, normalise_response
from src.radar_app.source_scope_regel import DEFAULT_THRESHOLDS, DOMAIN_LABEL_IDS, combined_scope, decide, evaluate
from src.radar_app.storage import ResearchStore, StorageValidationError


def v3_details(status: str, route: str | None, terms: dict[str, list[str]], *, score: float = 0.9, exclusion: str | None = None) -> str:
    """Vorm van V3 scores.scope_details (resultaat van scope_engine.evaluate_document)."""
    return json.dumps({
        "score": score, "scope_score": score, "status": status, "scope_status": status, "reason": f"{status} via {route}",
        "scope_routes_hit": [route] if route else [], "category_term_hits": terms, "winning_route": route,
        "exclusion_override": exclusion == "uitsluiting", "hard_exclusion_override": exclusion == "harde_uitsluiting",
        "source_exclusion_override": exclusion == "bronuitsluiting", "domain": "biotech_food", "content_quality": "rich",
        "method": "declarative_rule",
    })


def v3_row(number: int, source_id: str, status: str, title: str, details: str | None) -> dict:
    return {
        "id": number, "source_id": source_id, "url": f"https://example.test/{number}", "title": title,
        "content": f"Tekst van artikel {number}. " * 20, "clean_content": None, "published_at": f"2026-09-{10 + number:02d}T08:00:00+00:00",
        "fetched_at": f"2026-09-{10 + number:02d}T09:00:00+00:00", "item_id": number, "source_family": source_id.split("_")[0],
        "item_status": "scored", "scope_status": status, "scope_reason": f"{status} via regel", "scope_details": details,
        "scope_routes_hit": json.dumps([]), "scope_domain": "biotech_food",
    }


def jev_answer(label: str, probability: float, red: float = 0.05, nl: float = 0.8) -> dict:
    probabilities = {key: (probability if key == label else round((1 - probability) / 4, 4)) for key in DOMAIN_LABEL_IDS}
    return {"answers": {
        "domein": {"type": "choice", "choice": label, "probabilities": probabilities, "confidence": 0.7},
        "rood_aandeel": {"type": "noul", "probability": red},
        "nl_relevantie": {"type": "noul", "probability": nl},
    }, "usage": {"input_tokens": 800, "output_tokens": 0}, "model": "typesafe/jev-1.13"}


class ScopeObservationTest(unittest.TestCase):
    def test_v3_details_become_inspectable_terms_route_and_score(self):
        row = v3_row(1, "foodnavigator", "in_scope", "Dutch biotech raises Series A",
                     v3_details("in_scope", "nl_company_food_transition_movement",
                                {"food_anchor": ["food"], "market_signal": ["raises"], "nl_relevance": ["dutch"], "exclusions": ["gene therapy"], "policy": []}, score=0.86))
        observation = scope_observation(row)
        self.assertEqual(observation["raw_status"], "in_scope")
        self.assertEqual(observation["winning_route"], "nl_company_food_transition_movement")
        self.assertEqual(observation["score"], 0.86)
        self.assertEqual(observation["term_hits"]["exclusions"], ["gene therapy"])
        self.assertNotIn("policy", observation["term_hits"])
        self.assertIsNone(observation["exclusion"])

    def test_needs_enrichment_and_exclusion_kind_are_kept(self):
        row = v3_row(2, "x", "needs_enrichment", "NGT", v3_details("needs_enrichment", "tech_only_needs_enrichment", {"core_tech": ["NGT"]}, score=0.4))
        self.assertEqual(scope_observation(row)["raw_status"], "needs_enrichment")
        self.assertEqual(_normalise_row(row)["scope_status"], "unknown")  # actieve bronversie blijft ongewijzigd
        excluded = v3_row(3, "x", "out_of_scope", "Vaccin", v3_details("out_of_scope", None, {"hard_exclusions": ["human clinical"]}, score=0.0, exclusion="harde_uitsluiting"))
        self.assertEqual(scope_observation(excluded)["exclusion"], "harde_uitsluiting")

    def test_missing_details_stay_visible_as_unavailable(self):
        observation = scope_observation(v3_row(4, "x", "borderline", "Kop", None))
        self.assertFalse(observation["details_available"])
        self.assertEqual(observation["method"], "UNKNOWN")

    def test_richer_scope_explanation_does_not_create_a_new_source_version(self):
        plain = v3_row(5, "x", "in_scope", "Kop", None)
        rich = dict(plain, scope_details=v3_details("in_scope", "subsector_standalone", {"self_sufficient": ["kweekvlees"]}))
        rich["scope_reason"] = plain["scope_reason"]
        self.assertEqual(_normalise_row(plain)["source_version"], _normalise_row(rich)["source_version"])
        self.assertNotEqual(_normalise_row(plain)["scope_observation"], _normalise_row(rich)["scope_observation"])


class SourceRegisterTest(unittest.TestCase):
    def test_register_maps_feeds_and_lists_planned_policy_sources(self):
        self.assertEqual(source_register.category("foodnavigator"), "vakmedia")
        self.assertEqual(source_register.category("nature_food"), "wetenschap")
        self.assertEqual(source_register.category("bestaat_niet"), "onbekend")
        feeds = source_register.load_register()["feeds"]
        planned = [f for f in feeds if f["category"] == "beleid" and f["status"] == "gepland"]
        self.assertTrue(planned)
        self.assertTrue(all(f["enabled"] is False for f in planned))
        # De inname haalt beleid op uit de Tweede Kamer en beleidsfeeds (EFSA, EP, DG RTD, PBL).
        fetched = [f for f in own_intake.own_feeds() if f["category"] == "beleid"]
        self.assertEqual(sorted({f["type"] for f in fetched}), ["rss", "tweedekamer"])
        self.assertIn("beleid", source_register.category_labels())


class ScopeDecisionTest(unittest.TestCase):
    def test_request_has_one_choice_and_two_noul_questions(self):
        state, coverage = article_state({"title": "Kop", "content": "x" * 3000, "publisher": "p"}, {"name": "Feed"})
        self.assertEqual(len(state["tekst_begin"]), 1500)
        self.assertFalse(coverage["complete"])
        request = decision_request(state)
        self.assertEqual(request["questions"]["domein"]["type"], "choice")
        self.assertEqual(set(request["questions"]["domein"]["criteria"]), set(DOMAIN_LABEL_IDS))
        self.assertEqual({request["questions"][k]["type"] for k in ("rood_aandeel", "nl_relevantie")}, {"noul"})
        with self.assertRaises(SourceScopeValidationError):
            article_state({"title": "", "content": ""})

    def test_code_decides_scope_with_thresholds(self):
        self.assertEqual(decide(normalise_response(jev_answer("groen_wit_voedsel_biobased", 0.9)))["scope_status"], "in_scope")
        self.assertEqual(decide(normalise_response(jev_answer("rood_medisch", 0.85)))["scope_status"], "out_of_scope")
        self.assertEqual(decide(normalise_response(jev_answer("geen_biotech", 0.6)))["scope_status"], "borderline")
        mixed = decide(normalise_response(jev_answer("groen_wit_voedsel_biobased", 0.9, red=0.7)))
        self.assertEqual(mixed["scope_status"], "borderline")
        self.assertIn("medische", mixed["reason"])
        self.assertEqual(decide(normalise_response(jev_answer("onvoldoende_informatie", 0.9)))["scope_status"], "borderline")
        self.assertEqual(mixed["thresholds"]["version"], DEFAULT_THRESHOLDS["version"])

    def test_invalid_answers_are_rejected(self):
        with self.assertRaises(SourceScopeValidationError):
            normalise_response({"answers": {"domein": {"choice": "iets_anders", "probabilities": {}}}})
        with self.assertRaises(SourceScopeValidationError):
            normalise_response({"geen": "antwoord"})
        partial = normalise_response({"answers": {"domein": {"choice": "rood_medisch"}}})
        self.assertEqual(decide(partial)["scope_status"], "borderline")

    def test_route_b_keeps_v3_but_removes_red_and_decides_doubt(self):
        red = decide(normalise_response(jev_answer("rood_medisch", 0.9)))
        green = decide(normalise_response(jev_answer("groen_wit_voedsel_biobased", 0.9)))
        mixed = decide(normalise_response(jev_answer("groen_wit_voedsel_biobased", 0.9, red=0.8)))
        self.assertEqual(combined_scope("in_scope", red), "out_of_scope")
        self.assertEqual(combined_scope("in_scope", mixed), "borderline")
        self.assertEqual(combined_scope("in_scope", green), "in_scope")
        self.assertEqual(combined_scope("borderline", green), "in_scope")
        self.assertEqual(combined_scope("needs_enrichment", red), "out_of_scope")
        self.assertEqual(combined_scope("out_of_scope", green), "out_of_scope")
        self.assertEqual(combined_scope("borderline", None), "borderline")

    def test_evaluation_counts_red_admitted_and_green_missed(self):
        red = decide(normalise_response(jev_answer("rood_medisch", 0.9)))
        green = decide(normalise_response(jev_answer("groen_wit_voedsel_biobased", 0.9)))
        result = evaluate([
            {"label": "rood_medisch", "v3_status": "in_scope", "jev": red},
            {"label": "groen_wit_voedsel_biobased", "v3_status": "out_of_scope", "jev": green},
            {"label": "groen_wit_voedsel_biobased", "v3_status": "in_scope", "jev": None},
        ])
        self.assertEqual(result["labelled_articles"], 3)
        self.assertEqual((result["methods"]["v3_regel"]["red_admitted"], result["methods"]["v3_regel"]["green_missed"]), (1, 1))
        self.assertEqual((result["methods"]["jev"]["red_admitted"], result["methods"]["jev"]["green_missed"]), (0, 0))
        self.assertEqual(result["methods"]["route_b"]["articles"], 2)
        self.assertEqual(result["methods"]["route_b"]["green_missed"], 1)  # route B laat V3-buiten staan

    def test_service_reuses_identical_input_and_reserves_budget(self):
        class Store:
            def __init__(self):
                self.runs, self.budget = {}, []

            def get_intake_record(self, key):
                return {"version_id": "11111111-1111-1111-1111-111111111111", "payload": {"title": "Kop", "content": "tekst", "source_id": "foodnavigator"}}

            def find_source_scope_jev_run(self, fingerprint):
                return self.runs.get(fingerprint)

            def reserve_model_budget(self, amount):
                self.budget.append(("reserve", amount))

            def settle_model_budget(self, amount, **values):
                self.budget.append(("finish", values["status"], values["actual_cost_eur"]))

            def start_source_scope_jev_run(self, run_id, key, version, fingerprint, frozen):
                self.pending = (run_id, fingerprint, frozen)

            def finish_source_scope_jev_run(self, run_id, status, **values):
                saved = {"run_id": run_id, "status": status, "result": values.get("result"), "cost_usd": str(values.get("cost_usd"))}
                if status == "succeeded":
                    self.runs[self.pending[1]] = saved
                return saved

        calls = []
        store = Store()
        service = SourceScopeJev(store, lambda frozen: calls.append(frozen) or jev_answer("groen_wit_voedsel_biobased", 0.9), source_register.feed)
        first = service.run("r1")
        self.assertEqual((first["model_calls"], first["result"]["scope_status"]), (1, "in_scope"))
        self.assertEqual(calls[0]["request"]["state"]["artikel"]["bron"], "FoodNavigator")
        self.assertEqual(store.budget[0][0], "reserve")
        self.assertEqual(store.budget[1], ("finish", "succeeded", Decimal("0.0000336")))
        second = service.run("r1")
        self.assertEqual((second["model_calls"], second["reused"], len(calls)), (0, True, 1))

    def test_public_gateway_reads_intake_but_never_starts_jev(self):
        allowed = lambda routes, path: any(re.fullmatch(route, path) for route in routes)
        self.assertTrue(allowed(GET_ROUTES, "/api/research/intake-overview"))
        self.assertTrue(allowed(GET_ROUTES, "/api/research/intake-articles"))
        self.assertTrue(allowed(GET_ROUTES, "/api/research/intake/scope-procedure"))
        self.assertFalse(allowed(POST_ROUTES, "/api/research/intake/jev-batch"))
        self.assertFalse(allowed(POST_ROUTES, "/api/research/intake/jev"))
        self.assertFalse(allowed(POST_ROUTES, "/api/research/intake/labels"))


def request(server, method, path, payload=None):
    connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    connection.request(method, path, body=body, headers={"Content-Type": "application/json"} if body else {})
    response = connection.getresponse()
    data = json.loads(response.read().decode("utf-8") or "{}")
    connection.close()
    return response.status, data


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class IntakePostgreSQLTest(unittest.TestCase):
    def setUp(self):
        self.database_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(self.database_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.store = self.new_store()
        rows = [
            v3_row(1, "foodnavigator", "in_scope", "Dutch biotech raises Series A after FDA clears gene therapy",
                   v3_details("in_scope", "nl_company_food_transition_movement", {"food_anchor": ["food"], "market_signal": ["raises"], "nl_relevance": ["dutch"], "exclusions": ["gene therapy"]}, score=0.86)),
            v3_row(2, "nature_food", "borderline", "Solid state fermentation of spent grain",
                   v3_details("borderline", "tech_plus_anchor", {"core_tech": ["fermentation"], "food_anchor": ["protein"]}, score=0.45)),
            v3_row(3, "biopharma_trend", "out_of_scope", "Clinical trial for vaccine",
                   v3_details("out_of_scope", None, {"exclusions": ["vaccine", "clinical trial"]}, score=0.05, exclusion="uitsluiting")),
            v3_row(4, "hollandbio", "needs_enrichment", "NGT-regels versoepeld",
                   v3_details("needs_enrichment", "tech_only_needs_enrichment", {"core_tech": ["NGT"]}, score=0.4)),
        ]
        self.rows = rows
        inventory = inventory_from_rows(rows)
        self.first = self.store.save_source_inventory(inventory)

    def new_store(self):
        import psycopg
        from psycopg import sql
        name = "radar_intake_test_" + uuid4().hex
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        self.addCleanup(self.drop, name)
        config = RadarConfig(urlunsplit(urlsplit(self.database_url)._replace(path="/" + name)), None, "127.0.0.1", 0,
                             Path(__file__).parents[1] / "src/radar_app/schema.sql", Path(tempfile.gettempdir()))
        store = ResearchStore(config)
        store.initialize()
        return store

    def drop(self, name):
        import psycopg
        from psycopg import sql
        with psycopg.connect(self.database_url, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))

    def test_overview_shows_mix_funnel_reasons_and_missing_policy(self):
        overview = self.store.get_intake_overview()
        self.assertEqual(overview["totals"]["articles"], 4)
        self.assertEqual(overview["model_calls"], 0)
        categories = {c["category"]: c for c in overview["categories"]}
        self.assertEqual(categories["vakmedia"]["in_scope"], 2 - 1)  # foodnavigator in; biopharma_trend buiten
        self.assertEqual(categories["vakmedia"]["out_of_scope"], 1)
        self.assertEqual(categories["beleid"]["feeds_active"], 9)  # Tweede Kamer en 8 beleidsfeeds; EP Think Tank gepauzeerd
        self.assertGreater(categories["beleid"]["feeds_planned"], 0)
        funnel = {step["status"]: step for step in overview["funnel"]}
        self.assertEqual(funnel["needs_enrichment"]["count"], 1)
        self.assertEqual(funnel["in_scope"]["reasons"][0]["reason"], "route:nl_company_food_transition_movement")
        self.assertEqual(funnel["out_of_scope"]["reasons"][0]["reason"], "uitsluiting:uitsluiting")
        self.assertEqual({t["term"] for t in overview["top_exclusion_terms"]}, {"vaccine", "clinical trial"})

    def test_overview_counts_full_text_per_feed(self):
        rows = [{**row, "content": "Korte aanloop."} for row in self.rows]
        self.store.save_source_inventory(inventory_from_rows(rows))
        self.assertEqual(self.store.get_intake_overview()["totals"]["full_text"], 0)  # alleen een korte aanloop
        rows[0]["clean_content"] = "Volledige artikeltekst van de webpagina. " * 20
        rows[1].update(content="Volledige tekst in de feed. " * 40, content_fetch_status="rss_sufficient")
        rows[3].update(content="Samenvatting na een mislukte tekstpoging. " * 10, content_fetch_status="too_thin")
        self.store.save_source_inventory(inventory_from_rows(rows))
        overview = self.store.get_intake_overview()
        feeds = {f["source_id"]: f for f in overview["feeds"]}
        self.assertEqual((feeds["foodnavigator"]["full_text"], feeds["foodnavigator"]["in_scope_full_text"]), (1, 1))
        self.assertEqual((feeds["nature_food"]["full_text"], feeds["nature_food"]["in_scope_full_text"]), (1, 0))
        self.assertEqual(feeds["hollandbio"]["full_text"], 1)
        self.assertEqual(feeds["biopharma_trend"]["full_text"], 0)
        self.assertEqual(overview["totals"]["full_text"], 3)

    def test_resync_with_same_details_adds_no_versions_or_observations(self):
        again = self.store.save_source_inventory(inventory_from_rows(self.rows))
        self.assertEqual(again["summary"]["new_versions"], 0)
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM source_scope_observations")
            self.assertEqual(cursor.fetchone()[0], 4)

    def test_filters_jev_run_label_evaluation_and_backup_restore(self):
        listing = self.store.list_intake_articles({"scope": "out_of_scope"})
        self.assertEqual([a["source_id"] for a in listing["articles"]], ["biopharma_trend"])
        self.assertEqual(self.store.list_intake_articles({"reason": "route:tech_plus_anchor"})["total"], 1)
        self.assertEqual(self.store.list_intake_articles({"category": "wetenschap"})["articles"][0]["category"], "wetenschap")
        self.assertEqual(self.store.list_intake_articles({"q": "vaccine"})["total"], 1)
        with self.assertRaises(StorageValidationError):
            self.store.list_intake_articles({"scope": "fout"})
        key = next(a["record_key"] for a in self.store.list_intake_articles({"scope": "in_scope"})["articles"])
        service = SourceScopeJev(self.store, lambda frozen: jev_answer("rood_medisch", 0.88), source_register.feed)
        run = service.run(key)
        self.assertEqual((run["result"]["scope_status"], run["model_calls"]), ("out_of_scope", 1))
        self.assertEqual(service.run(key)["model_calls"], 0)
        item = self.store.list_intake_articles({"disagree": "1"})["articles"][0]
        self.assertEqual((item["record_key"], item["combined_scope"]), (key, "out_of_scope"))
        self.assertEqual(self.store.list_intake_articles({"jev": "none"})["total"], 3)
        self.store.save_source_scope_label({"record_key": key, "domain_label": "rood_medisch", "jev_run_id": run["run_id"]})
        with self.assertRaises(StorageValidationError):
            self.store.save_source_scope_label({"record_key": key, "domain_label": "paars"})
        overview = self.store.get_intake_overview()
        self.assertEqual(overview["jev"]["matrix_v3_by_jev"]["in_scope"]["out_of_scope"], 1)
        self.assertEqual(overview["evaluation"]["methods"]["v3_regel"]["red_admitted"], 1)
        self.assertEqual(overview["evaluation"]["methods"]["route_b"]["red_admitted"], 0)
        self.assertEqual(Decimal(overview["jev"]["cost_usd"]), Decimal("0.0000336"))
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT reserved_eur, spent_eur FROM extraction_budget_register WHERE budget_key = 'first-model-trial'")
            reserved, spent = cursor.fetchone()
        self.assertEqual((Decimal(reserved), Decimal(spent)), (Decimal("0"), Decimal("0.000034")))
        selection = self.store.intake_selection("proefset", 9)
        self.assertLessEqual(len(selection), 9)
        self.assertNotIn(key, selection)  # gelabelde artikelen gaan niet opnieuw in een proefset
        backup = Path(tempfile.gettempdir()) / f"intake-{uuid4().hex}.json"
        self.addCleanup(backup.unlink, missing_ok=True)
        self.store.backup(backup)
        restored = self.new_store()
        restored.restore(backup)
        again = restored.get_intake_overview()
        self.assertEqual((again["jev"]["succeeded"], again["evaluation"]["labelled_articles"]), (1, 1))
        self.assertEqual(again["funnel"], overview["funnel"])

    def test_http_routes_read_without_model_and_batch_uses_jev(self):
        from src.radar_app.server import RadarApplication
        calls = []
        app = RadarApplication(SimpleNamespace(host="127.0.0.1", port=0, public_proxy_secret=None), store=self.store,
                               jev_transport=lambda frozen: calls.append(1) or jev_answer("groen_wit_voedsel_biobased", 0.9))
        server = app.create_server()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, overview = request(server, "GET", "/api/research/intake-overview")
            self.assertEqual((status, overview["model_calls"]), (200, 0))
            status, listing = request(server, "GET", "/api/research/intake-articles?scope=borderline&limit=10")
            self.assertEqual((status, listing["total"]), (200, 1))
            self.assertEqual(request(server, "GET", "/api/research/intake-articles?scope=fout")[0], 400)
            status, procedure = request(server, "GET", "/api/research/intake/scope-procedure")
            self.assertEqual((status, procedure["mode"], procedure["configured"]), (200, "schaduw", True))
            self.assertEqual(calls, [])
            status, started = request(server, "POST", "/api/research/intake/jev-batch", {"selection": "borderline", "limit": 5})
            self.assertEqual(status, 202, started)
            for _ in range(100):
                job = app.job_state(started["job_id"])
                if job["status"] in {"succeeded", "failed"}:
                    break
                threading.Event().wait(0.05)
            self.assertEqual(job["status"], "succeeded", job)
            self.assertEqual((len(job["result"]["scored"]), job["result"]["model_calls"]), (2, 2))  # twijfel + verrijking
            run_id = request(server, "GET", "/api/research/intake-articles?jev=in_scope")[1]["articles"][0]["jev"]["run_id"]
            status, run = request(server, "GET", f"/api/research/intake/jev-runs/{run_id}")
            self.assertEqual((status, run["frozen_input"]["procedure_version"]), (200, "source-scope-jev-v1"))
            self.assertEqual(request(server, "POST", "/api/research/intake/jev-batch", {"limit": 9999})[0], 400)
            key = listing["articles"][0]["record_key"]
            status, label = request(server, "POST", "/api/research/intake/labels", {"record_key": key, "domain_label": "groen_wit_voedsel_biobased"})
            self.assertEqual((status, label["status"]), (201, "stored"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)


if __name__ == "__main__":
    unittest.main()
