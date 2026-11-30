"""Contracttests voor de dagelijkse verwerking: bron → signaalkaart → triage."""

from __future__ import annotations

import json
import tempfile
from decimal import Decimal
import os
import threading
import unittest
from datetime import date
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app.configuration import RadarConfig
from src.radar_app.daily_intake import DailyIntake, DailyIntakeBusy, auto_enabled, daily_limit, failure_kind
from src.radar_app.signal_triage import TRIAGE_PROCEDURE_VERSION
from src.radar_app.triage_regel import TRIAGE_CATALOG_IDS
from src.radar_app.storage import ResearchStore, StorageBudgetError

from test_prototype_pages import card


def refused_reason(http_status: int) -> str:
    """Foutmelding zoals signal_extraction die opslaat als de provider vóór verwerking weigert."""
    code = {402: "payment_required", 429: "rate_limited"}[http_status]
    return (f"Modeltransport onderbroken; providerdiagnose: category=provider_http_error; provider_code={code}; "
            f"http_status={http_status}; verzending en providerkosten zijn onzeker.")


class LimitSettingsTest(unittest.TestCase):
    def test_daily_limit_and_auto_come_from_environment(self):
        self.assertEqual(daily_limit({}), 100)
        self.assertEqual(daily_limit({"RADAR_DAILY_INTAKE_MAX_ARTICLES": "25"}), 25)
        self.assertEqual(daily_limit({"RADAR_DAILY_INTAKE_MAX_ARTICLES": "veel"}), 100)
        self.assertTrue(auto_enabled({}))
        self.assertFalse(auto_enabled({"RADAR_DAILY_INTAKE_AUTO": "0"}))


class FakeBatches:
    """Maakt per bronversie een geslaagde kaartrun, zoals de echte extractiebatch."""

    def __init__(self, store):
        self.store = store
        self.calls = []

    def start(self, batch_id, source_version_ids, manifest_extra=None):
        self.calls.append((list(source_version_ids), manifest_extra))
        items = []
        with self.store._connect() as connection, connection.cursor() as cursor:
            for version_id in source_version_ids:
                run_id, card_id = str(uuid4()), f"card-{version_id[:8]}"
                cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input, result_payload) VALUES (%s, %s, %s, 'succeeded', '{}'::jsonb, %s::jsonb)",
                               (run_id, version_id, f"fp-{run_id}", json.dumps(card(card_id))))
                items.append({"source_version_id": version_id, "status": "succeeded", "run_id": run_id, "reason": "ok"})
        return {"status": "completed", "items": items}


class FakeTriage:
    transport = object()

    def __init__(self, fail_after: int | None = None):
        self.calls = []
        self.fail_after = fail_after

    def run(self, card_id, **_):
        if self.fail_after is not None and len(self.calls) >= self.fail_after:
            raise StorageBudgetError("Het gezamenlijke budget is op.")
        self.calls.append(card_id)
        return {"result": {"outcome": "haakt_aan"}, "reused": False}


def request(server, method, path, payload=None):
    connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    body = json.dumps(payload).encode() if payload is not None else None
    connection.request(method, path, body=body, headers={"Content-Type": "application/json"} if body else {})
    response = connection.getresponse()
    data = json.loads(response.read().decode() or "{}")
    connection.close()
    return response.status, data


def wait_job(app, job_id):
    for _ in range(200):
        job = app.job_state(job_id)
        if job and job["status"] in {"succeeded", "failed"}:
            return job
        threading.Event().wait(0.05)
    raise AssertionError("job liep niet af")


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and os.getenv("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "Lokale tijdelijke PostgreSQL is niet ingesteld")
class DailyIntakePostgreSQLTest(unittest.TestCase):
    def setUp(self):
        self.database_url = os.environ["RADAR_TEST_DATABASE_URL"]
        parts = urlsplit(self.database_url)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.store = self.new_store()
        specs = [("a", "in_scope", "available", "2026-09-24"), ("b", "in_scope", "available", "2026-09-25"),
                 ("c", "in_scope", "limited", "2026-09-23"), ("d", "out_of_scope", "available", "2026-09-25"),
                 ("e", "in_scope", "missing", "2026-09-25"), ("f", "in_scope", "limited", "2026-09-25")]
        # c: de feed bevatte de volledige tekst (rss_sufficient). f: alleen een RSS-samenvatting, dus geen signaalkaart.
        self.records = [{"record_key": f"d:{key}", "source_id": "foodnavigator", "source_raw_id": key, "source_version": f"v{key}",
                         "scope_status": scope, "text_status": text, "title": f"Artikel {key}", "url": f"https://example.org/{key}",
                         "published_at": "2026-09-01T00:00:00+00:00", "content": None if text == "missing" else "tekst",
                         **({"content_fetch_status": "rss_sufficient"} if key == "c" else {})}
                        for key, scope, text, _ in specs]
        imported = self.store.save_source_inventory({"source": {"read_only": True}, "records": self.records})
        self.versions = {r["record_key"]: r["version_id"] for r in self.store.get_source_inventory(imported["run_id"])["records"]}
        with self.store._connect() as connection, connection.cursor() as cursor:
            for key, _, _, arrived in specs:
                cursor.execute("UPDATE source_record_versions SET created_at = %s WHERE version_id = %s", (f"{arrived}T06:05:00+00:00", self.versions[f"d:{key}"]))

    def new_store(self):
        import psycopg
        from psycopg import sql
        name = "radar_daily_test_" + uuid4().hex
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

    def intake(self, limit=100, day=date(2026, 9, 25), triage=None):
        self.batches = FakeBatches(self.store)
        self.triage = triage or FakeTriage()
        return DailyIntake(self.store, self.batches, self.triage, limit=limit, today=lambda: day)

    def test_selects_new_in_scope_sources_with_text_newest_first(self):
        run = self.intake().run("auto")
        expected = [self.versions["d:b"], self.versions["d:a"], self.versions["d:c"]]
        self.assertEqual((run["status"], run["trigger"], run["selected"]), ("succeeded", "auto", expected))
        # f heeft alleen een RSS-samenvatting en e geen tekst: geen signaalkaart, wel geteld.
        self.assertEqual(run["limits"]["skipped_before"]["no_full_text"], 2)
        stock = {item["record_key"]: item for item in self.store.get_source_stock()["items"]}
        self.assertEqual((stock["d:f"]["status"], stock["d:f"]["full_text"]), ("insufficient_text", False))
        self.assertEqual((stock["d:c"]["status"], stock["d:c"]["full_text"]), ("processed", True))
        self.assertEqual([c["source_version_id"] for c in run["carded"]], expected)
        self.assertTrue(all(c["signal_card_id"].startswith("card-") for c in run["carded"]))
        self.assertEqual(sorted(self.triage.calls), sorted(c["signal_card_id"] for c in run["carded"]))
        self.assertEqual(self.batches.calls[0][1]["batch_kind"], "daily_intake")
        feed = self.store.signal_feed({})
        self.assertEqual(feed["signalen"], 3)
        again = self.intake().run("manual")
        self.assertEqual((again["status"], again["selected"]), ("nothing_new", []))

    def test_history_shows_per_day_whether_the_radar_ran_and_what_it_produced(self):
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE source_records SET created_at = '2026-09-25T06:05:00+00:00'")
        day = date(2026, 9, 25)
        run = self.intake().run("auto")
        cards = {c["source_version_id"]: c["signal_card_id"] for c in run["carded"]}
        self.store.save_triage_label({"signal_card_id": cards[self.versions["d:b"]], "label_kind": "review", "outcome": "haakt_aan",
                                      "context_ids": [sorted(TRIAGE_CATALOG_IDS)[0]]})
        # Een herkansing later op de dag: f mislukt twee keer (telt één keer), a kreeg eerder al een kaart, e kwam niet aan de beurt.
        retry = str(uuid4())
        self.store.start_daily_intake_run(retry, "manual", day, None, {}, [])
        self.store.finish_daily_intake_run(retry, "partial", failed=[
            {"source_version_id": self.versions["d:f"], "step": "kaart", "reason": "Modeluitvoer mist: claims, coverage"},
            {"source_version_id": self.versions["d:f"], "step": "kaart", "reason": "Fout bij provider http_status=429"},
            {"source_version_id": self.versions["d:a"], "step": "kaart", "reason": "Het model stopte bij de uitvoerlimiet."},
            {"source_version_id": self.versions["d:e"], "step": "kaart", "reason": "Niet bereikt in deze ronde: de provider is overbelast."},
        ])
        history = self.intake(day=day).status()["history"]
        self.assertEqual(len(history), 14)
        today, yesterday = history[0], history[1]
        self.assertEqual((today["day"], today["runs"], today["auto_runs"], today["last_status"]), ("2026-09-25", 2, 1, "partial"))
        self.assertEqual((today["articles"], today["articles_in_scope"]), (6, 5))
        self.assertEqual((today["signals"], today["relevant"], today["failed"], today["failure_kinds"]), (3, 1, 1, {"overbelast": 1}))
        self.assertEqual((yesterday["day"], yesterday["runs"], yesterday["signals"]), ("2026-09-24", 0, 0))

    def test_daily_limit_spans_runs_and_resets_next_day(self):
        first = self.intake(limit=2).run("auto")
        self.assertEqual(len(first["selected"]), 2)
        second = self.intake(limit=2).run("manual")
        self.assertEqual((second["status"], second["selected"]), ("limit_reached", []))
        self.assertIn("1 bronnen wachten", second["note"])
        status = self.intake(limit=2).status()
        self.assertEqual((status["used_today"], status["remaining_today"], status["pending"]), (2, 0, 1))
        tomorrow = self.intake(limit=2, day=date(2026, 9, 26)).run("auto")
        self.assertEqual(tomorrow["selected"], [self.versions["d:c"]])

    def test_publication_date_leads_and_old_articles_wait(self):
        with self.store._connect() as connection, connection.cursor() as cursor:
            for key, published in (("a", "2026-09-20"), ("b", "2026-06-10"), ("c", "2026-09-22")):
                cursor.execute("UPDATE source_record_versions SET payload = jsonb_set(payload, '{published_at}', to_jsonb(%s::text)) WHERE version_id = %s",
                               (f"{published}T08:00:00+00:00", self.versions[f"d:{key}"]))
        intake = self.intake()
        status = intake.status()
        self.assertEqual((status["pending"], status["skipped"]["too_old"], status["max_age_days"]), (2, 1, 30))
        run = intake.run("auto")
        self.assertEqual(run["selected"], [self.versions["d:c"], self.versions["d:a"]])
        self.assertEqual(run["limits"]["skipped_before"], {"too_old": 1, "no_publication_date": 0, "no_full_text": 2, "repair_exhausted": 0})
        self.assertEqual(self.intake().run("auto")["status"], "nothing_new")
        self.assertEqual(self.intake(day=date(2026, 9, 25)).status()["skipped"]["too_old"], 1)

    def test_outdated_triage_is_redone_but_current_and_human_stay(self):
        cards = [c["signal_card_id"] for c in self.intake().run("auto")["carded"]]

        def stored_run(card_id, version):
            run_id = str(uuid4())
            record = self.store.get_signal_card_for_triage(card_id)
            frozen = {"catalog_version": "x", "procedure_version": version, "model": {"model_id": "typesafe/jev-1.13"}}
            self.store.start_signal_triage_run(run_id, card_id, record["card_version_id"], f"fp-{run_id}", frozen, None)
            self.store.finish_signal_triage_run(run_id, "succeeded", result={"outcome": "onvoldoende_informatie", "matched_ids": []})

        stored_run(cards[0], "signal-triage-jev-v1")
        stored_run(cards[1], TRIAGE_PROCEDURE_VERSION)
        stored_run(cards[2], "signal-triage-jev-v1")
        self.store.save_triage_label({"signal_card_id": cards[2], "label_kind": "review", "outcome": "geen_aansluiting_aangetoond", "context_ids": []})

        class CurrentTriage(FakeTriage):
            procedure_version = TRIAGE_PROCEDURE_VERSION

        # De kaarten zijn op 1 augustus gepubliceerd; kies een dag binnen de termijn van 30 dagen.
        self.intake(day=date(2026, 8, 20), triage=CurrentTriage()).run("manual")
        self.assertEqual(self.triage.calls, [cards[0]])

    def test_texts_of_followed_developments_are_updated_after_the_intake(self):
        calls = []
        intake = DailyIntake(self.store, FakeBatches(self.store), FakeTriage(), limit=100, today=lambda: date(2026, 9, 25),
                             teksten=lambda progress=None: calls.append(1) or {"model_calls": 2, "beschreven": ["b1"], "geduid": ["b1"], "fouten": []})
        run = intake.run("auto")
        self.assertEqual((run["status"], len(calls)), ("succeeded", 1))
        self.assertIn("Teksten: 1 beschrijving(en) en 1 duiding(en) geschreven.", run["note"])

    def test_content_is_recorded_for_new_cards_before_the_triage(self):
        volgorde = []

        class Inhoud:
            transport = object()

            def vul(self, card_ids, progress=None):
                volgorde.append(("inhoud", list(card_ids)))
                return {"gelukt": card_ids[1:], "fouten": [{"signal_card_id": card_ids[0], "fout": "Geen artikeltekst."}]}

        class Triage(FakeTriage):
            def run(self, card_id, **kwargs):
                volgorde.append(("triage", card_id))
                return super().run(card_id, **kwargs)

        run = DailyIntake(self.store, FakeBatches(self.store), Triage(), limit=100, today=lambda: date(2026, 9, 25), inhoud=Inhoud()).run("auto")
        self.assertEqual(volgorde[0][0], "inhoud")
        self.assertTrue(all(stap == "triage" for stap, _ in volgorde[1:]) and len(volgorde) > 1)
        self.assertEqual([f["step"] for f in run["failed"]], ["inhoud"])

    def test_budget_stop_in_triage_skips_the_texts(self):
        calls = []
        intake = DailyIntake(self.store, FakeBatches(self.store), FakeTriage(fail_after=1), limit=100, today=lambda: date(2026, 9, 25),
                             teksten=lambda progress=None: calls.append(1) or {"model_calls": 0})
        self.assertEqual((intake.run("auto")["status"], calls), ("budget_stop", []))

    def test_budget_stop_in_triage_is_recorded(self):
        run = self.intake(triage=FakeTriage(fail_after=1)).run("auto")
        self.assertEqual(run["status"], "budget_stop")
        self.assertEqual(len(run["triaged"]), 1)
        self.assertEqual(run["failed"][0]["step"], "triage")

    def test_busy_and_stale_runs(self):
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO daily_intake_runs(run_id, trigger, status, intake_date, limits) VALUES (%s, 'auto', 'running', '2026-09-25', '{}'::jsonb)", (str(uuid4()),))
        with self.assertRaises(DailyIntakeBusy):
            self.intake().run("manual")
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("UPDATE daily_intake_runs SET started_at = CURRENT_TIMESTAMP - INTERVAL '7 hours'")
        self.assertEqual(self.intake().run("manual")["status"], "succeeded")
        statuses = [r["status"] for r in self.store.list_daily_intake_runs()]
        self.assertEqual(statuses, ["succeeded", "failed"])

    def test_a_failing_step_closes_the_run_and_the_next_run_can_start(self):
        class Inhoud:
            transport = object()

            def vul(self, card_ids, progress=None):
                raise RuntimeError("database weg")

        intake = DailyIntake(self.store, FakeBatches(self.store), FakeTriage(), limit=100, today=lambda: date(2026, 9, 25), inhoud=Inhoud())
        with self.assertRaisesRegex(RuntimeError, "database weg"):
            intake.run("auto")
        run = self.store.list_daily_intake_runs()[0]
        self.assertEqual(run["status"], "failed")
        self.assertEqual(run["error"], "Run afgebroken door een fout (RuntimeError: database weg). Onverwerkte bronnen komen in de volgende run.")
        self.assertFalse(self.store.daily_intake_running())
        self.assertEqual(self.intake().run("manual")["status"], "nothing_new")

    def add_failed_run(self, key):
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input) VALUES (%s, %s, %s, 'invalid', '{}'::jsonb)",
                           (str(uuid4()), self.versions[key], f"fp-failed-{key}"))

    def test_earlier_failures_do_not_crowd_out_new_sources(self):
        """Gezien op de VPS: steeds dezelfde mislukte bronnen vulden de daggrens, nieuwe artikelen kwamen niet aan de beurt."""
        self.add_failed_run("d:b")  # nieuwste publicatie, maar eerder mislukt
        intake = self.intake(limit=2)
        status = intake.status()
        self.assertEqual((status["pending"], status["fresh_pending"]), (3, 2))
        run = intake.run("auto")
        self.assertEqual(run["selected"], [self.versions["d:a"], self.versions["d:c"]])
        self.assertIn("nieuwe bronnen eerst", run["limits"]["order"])

    def test_blocked_sources_do_not_count_against_the_daily_limit(self):
        failed = [{"source_version_id": self.versions["d:a"], "step": "kaart", "reason": "Het vastgelegde maximum aan herstelpogingen is bereikt."},
                  {"source_version_id": self.versions["d:b"], "step": "kaart", "reason": "Model gaf geen geldige JSON-uitvoer."}]
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO daily_intake_runs(run_id, trigger, status, intake_date, limits, selected, failed, finished_at) "
                           "VALUES (%s, 'auto', 'partial', '2026-09-25', '{}'::jsonb, %s::jsonb, %s::jsonb, CURRENT_TIMESTAMP)",
                           (str(uuid4()), json.dumps([self.versions["d:a"], self.versions["d:b"]]), json.dumps(failed)))
        self.assertEqual(self.store.daily_intake_used(date(2026, 9, 25)), 1)  # alleen de echte poging telt

    def test_restart_marks_running_runs_failed(self):
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO daily_intake_runs(run_id, trigger, status, intake_date, limits) VALUES (%s, 'auto', 'running', '2026-09-25', '{}'::jsonb)", (str(uuid4()),))
        self.assertEqual(self.store.mark_interrupted_daily_intake_runs(), 1)
        self.assertFalse(self.store.daily_intake_running())
        self.assertIn("herstart", self.store.list_daily_intake_runs()[0]["error"])

    def add_rejected_run(self, key, attempts=1, http_status=429):
        """Een run waarvan de provider alle pogingen weigerde (HTTP 402 of 429): niets verwerkt, niets betaald."""
        run_id = str(uuid4())
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input) VALUES (%s, %s, %s, 'uncertain', '{}'::jsonb)",
                           (run_id, self.versions[key], f"fp-rejected-{key}"))
            for number in range(1, attempts + 1):
                cursor.execute("INSERT INTO signal_card_attempts(attempt_id, run_id, attempt_number, status, reserved_eur, cost_status, error) "
                               "VALUES (%s, %s, %s, 'uncertain', 0, 'unknown', %s)",
                               (str(uuid4()), run_id, number, refused_reason(http_status)))
        return run_id

    def test_rate_limited_attempts_do_not_use_up_the_retries(self):
        """Gezien op de VPS: bronnen die door HTTP 429 werden geweigerd, raakten hun herstelpogingen kwijt en bleven voorgoed liggen."""
        from src.radar_app import storage_budget
        rejected = self.add_rejected_run("d:a", attempts=3)
        out_of_credit = self.add_rejected_run("d:c", attempts=3, http_status=402)
        real = str(uuid4())
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input) VALUES (%s, %s, 'fp-real', 'invalid', '{}'::jsonb)",
                           (real, self.versions["d:b"]))
            for number in (1, 2):
                cursor.execute("INSERT INTO signal_card_attempts(attempt_id, run_id, attempt_number, status, reserved_eur, cost_status, error) "
                               "VALUES (%s, %s, %s, 'invalid', 0, 'known', 'Modeluitvoer mist: claims')", (str(uuid4()), real, number))
            self.assertIsNone(storage_budget.retry_gate(cursor, "signal_card", rejected, 1, unknown_message="onbekend"))
            self.assertIsNone(storage_budget.retry_gate(cursor, "signal_card", out_of_credit, 1, unknown_message="onbekend"))
            self.assertEqual(storage_budget.retry_gate(cursor, "signal_card", real, 1, unknown_message="onbekend")["status"], "blocked")

    def test_rejected_attempt_releases_its_reservation(self):
        from src.radar_app import storage_budget
        with self.store._connect() as connection, connection.cursor() as cursor:
            before = storage_budget.snapshot(cursor)["reserved_eur"]
            storage_budget.reserve(cursor, Decimal("0.01"), "geen budget")
            storage_budget.settle_attempt(cursor, Decimal("0.01"), "uncertain", None, "not_started")
            self.assertEqual(storage_budget.snapshot(cursor)["reserved_eur"], before)
            storage_budget.reserve(cursor, Decimal("0.01"), "geen budget")
            storage_budget.settle_attempt(cursor, Decimal("0.01"), "uncertain", None, "unknown")  # onzeker: reservering blijft staan
            self.assertEqual(storage_budget.snapshot(cursor)["reserved_eur"], before + Decimal("0.01"))

    def test_source_rejected_by_the_provider_counts_as_new(self):
        self.add_rejected_run("d:b")  # nieuwste publicatie, maar de provider weigerde de aanvraag
        self.add_failed_run("d:a")    # echt mislukt: komt pas na nieuwe bronnen
        intake = self.intake()
        self.assertEqual(self.store.signal_card_rejected(list(self.versions.values())), {self.versions["d:b"]})
        status = intake.status()
        self.assertEqual((status["pending"], status["fresh_pending"]), (3, 2))
        self.assertEqual([item["source_version_id"] for item in intake.pending()[1]],
                         [self.versions["d:b"], self.versions["d:c"], self.versions["d:a"]])

    def test_source_refused_for_lack_of_credit_counts_as_new(self):
        """Gezien op de VPS, 6 november 2026: OpenRouter gaf HTTP 402 (tegoed op). Zo'n bron is niet mislukt en komt terug."""
        self.add_rejected_run("d:b", attempts=2, http_status=402)
        self.assertEqual(self.store.signal_card_rejected(list(self.versions.values())), {self.versions["d:b"]})
        self.assertNotIn(self.versions["d:b"], self.store.signal_card_exhausted(list(self.versions.values())))
        self.assertEqual(self.intake().pending()[1][0]["source_version_id"], self.versions["d:b"])

    def test_run_stops_when_the_provider_keeps_rejecting_and_does_not_use_up_the_day(self):
        for day, http_status in ((date(2026, 9, 25), 429), (date(2026, 9, 26), 402)):
            with self.subTest(http_status=http_status):
                class Rejecting:
                    def start(self, batch_id, source_version_ids, manifest_extra=None):
                        return {"status": "partial", "items": [{"source_version_id": v, "status": "error", "run_id": None,
                                                                "reason": refused_reason(http_status)} for v in source_version_ids]}
                self.store.save_execution_settings(2, 1)  # ladingen van twee bronnen
                intake = DailyIntake(self.store, Rejecting(), FakeTriage(), limit=100, today=lambda: day)
                run = intake.run("auto")
                reasons = [item["reason"] for item in run["failed"]]
                self.assertEqual(len(run["selected"]), 3)
                self.assertEqual(sum(f"http_status={http_status}" in reason for reason in reasons), 2)
                self.assertTrue(reasons[-1].startswith("Niet bereikt in deze ronde"))  # de derde bron wacht tot de volgende ronde
                self.assertEqual(self.store.daily_intake_used(day), 0)  # niets verwerkt, niets van de daggrens gebruikt

    def test_failure_kind_names_a_lack_of_credit(self):
        self.assertEqual(failure_kind(refused_reason(402)), "tegoed")
        self.assertEqual(failure_kind(refused_reason(429)), "overbelast")

    def test_failed_card_gets_one_repair_in_the_same_round(self):
        class FailingOnce(FakeBatches):
            def start(self, batch_id, source_version_ids, manifest_extra=None):
                self.calls.append((list(source_version_ids), manifest_extra))
                self.batch = (batch_id, list(source_version_ids))
                return {"batch_id": batch_id, "status": "partial",
                        "items": [{"source_version_id": v, "status": "error", "run_id": None, "reason": "Modeluitvoer mist: claims"} for v in source_version_ids]}

            def resume(self, batch_id):
                self.resumed = batch_id
                return FakeBatches.start(self, batch_id, self.batch[1])

        batches = FailingOnce(self.store)
        run = DailyIntake(self.store, batches, FakeTriage(), limit=100, today=lambda: date(2026, 9, 25)).run("auto")
        self.assertEqual(batches.resumed, batches.batch[0])
        self.assertEqual((run["status"], len(run["carded"]), run["failed"]), ("succeeded", 3, []))

    def test_source_whose_repair_attempts_are_used_up_leaves_the_queue(self):
        def attempts(key, count):
            run_id = str(uuid4())
            with self.store._connect() as connection, connection.cursor() as cursor:
                cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input) "
                               "VALUES (%s, %s, %s, 'invalid', %s::jsonb)",
                               (run_id, self.versions[key], f"fp-{run_id}", json.dumps({"configuration": {"max_retries": 1}})))
                for number in range(1, count + 1):
                    cursor.execute("INSERT INTO signal_card_attempts(attempt_id, run_id, attempt_number, status, reserved_eur, cost_status, error) "
                                   "VALUES (%s, %s, %s, 'invalid', 0, 'known', 'Modeluitvoer mist: claims')", (str(uuid4()), run_id, number))
        attempts("d:a", 1)  # nog één herstelpoging over
        attempts("d:b", 2)  # op
        _, pending, skipped = self.intake()._pending_with_skipped()
        ids = [item["source_version_id"] for item in pending]
        self.assertNotIn(self.versions["d:b"], ids)
        self.assertEqual(ids[-1], self.versions["d:a"])  # eerder mislukt: achteraan
        self.assertEqual(skipped["repair_exhausted"], 1)

    def test_uncertain_and_chunked_runs_with_used_up_attempts_leave_the_queue(self):
        """Dezelfde grens als de herstelpoging: anders meldt de inname zo'n bron iedere dag opnieuw als opgegeven."""
        def run(key, status, frozen, attempts):
            run_id = str(uuid4())
            with self.store._connect() as connection, connection.cursor() as cursor:
                cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input) "
                               "VALUES (%s, %s, %s, %s, %s::jsonb)",
                               (run_id, self.versions[key], f"fp-{run_id}", status, json.dumps({"configuration": {"max_retries": 1}, **frozen})))
                for number, (attempt_status, chunk) in enumerate(attempts, 1):
                    cursor.execute("INSERT INTO signal_card_attempts(attempt_id, run_id, attempt_number, status, reserved_eur, cost_status, error, chunk_index) "
                                   "VALUES (%s, %s, %s, %s, 0, 'unknown', 'Timeout; providerkosten zijn onzeker.', %s)",
                                   (str(uuid4()), run_id, number, attempt_status, chunk))
        run("d:a", "uncertain", {}, [("uncertain", None), ("uncertain", None)])  # op
        run("d:b", "invalid", {"chunked_execution": {}}, [("succeeded", 0), ("invalid", 1), ("invalid", 1)])  # deel 2 op
        run("d:c", "invalid", {"chunked_execution": {}}, [("succeeded", 0), ("invalid", 1)])  # deel 2 heeft nog een poging
        _, pending, skipped = self.intake()._pending_with_skipped()
        ids = [item["source_version_id"] for item in pending]
        self.assertNotIn(self.versions["d:a"], ids)
        self.assertNotIn(self.versions["d:b"], ids)
        self.assertIn(self.versions["d:c"], ids)
        self.assertEqual(skipped["repair_exhausted"], 2)
        failures = {item["source_version_id"]: item for item in self.intake().failures()}
        self.assertEqual({key: failures[self.versions[key]]["given_up"] for key in ("d:a", "d:b", "d:c")},
                         {"d:a": True, "d:b": True, "d:c": False})

    def test_empty_model_answers_never_use_up_repair_attempts_and_failures_are_listed(self):
        """Een leeg antwoord ({}) is een storing van de provider. Het artikel blijft in de wachtrij en staat in de lijst."""
        def run(key, contents):
            run_id = str(uuid4())
            with self.store._connect() as connection, connection.cursor() as cursor:
                cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input, error) "
                               "VALUES (%s, %s, %s, 'invalid', %s::jsonb, 'Modeluitvoer mist: claims')",
                               (run_id, self.versions[key], f"fp-{run_id}", json.dumps({"configuration": {"max_retries": 1}})))
                for number, content in enumerate(contents, 1):
                    attempt_id = str(uuid4())
                    cursor.execute("INSERT INTO signal_card_attempts(attempt_id, run_id, attempt_number, status, reserved_eur, cost_status, error) "
                                   "VALUES (%s, %s, %s, 'invalid', 0, 'known', 'Modeluitvoer mist: claims')", (attempt_id, run_id, number))
                    cursor.execute("INSERT INTO signal_card_responses(attempt_id, raw_response) VALUES (%s, %s::jsonb)",
                                   (attempt_id, json.dumps({"content": content})))
        run("d:a", ["{}", " {} "])          # twee lege antwoorden: telt niet als herstelpoging
        run("d:b", ['{"claims": 1}', "{}"])  # één echte poging, nog één over
        run("d:c", ['{"claims": 1}', '{"claims": 2}'])  # op
        _, pending, skipped = self.intake()._pending_with_skipped()
        ids = [item["source_version_id"] for item in pending]
        self.assertIn(self.versions["d:a"], ids)
        self.assertIn(self.versions["d:b"], ids)
        self.assertNotIn(self.versions["d:c"], ids)
        self.assertEqual(skipped["repair_exhausted"], 1)
        failures = {item["source_version_id"]: item for item in self.intake().failures()}
        self.assertEqual({key: failures[self.versions[key]]["given_up"] for key in ("d:a", "d:b", "d:c")},
                         {"d:a": False, "d:b": False, "d:c": True})
        self.assertEqual(failures[self.versions["d:c"]]["kind"], "onvolledig")
        self.assertEqual((failures[self.versions["d:b"]]["attempts_used"], failures[self.versions["d:b"]]["attempts_allowed"]), (1, 2))

    def test_interrupted_run_counts_only_attempted_sources(self):
        """Een herstart midden in een run mag de rest van de daggrens niet opmaken."""
        selected = [self.versions["d:a"], self.versions["d:b"], self.versions["d:c"]]
        with self.store._connect() as connection, connection.cursor() as cursor:
            cursor.execute("INSERT INTO daily_intake_runs(run_id, trigger, status, intake_date, limits, selected, started_at) "
                           "VALUES (%s, 'auto', 'running', '2026-09-25', '{}'::jsonb, %s::jsonb, CURRENT_TIMESTAMP - INTERVAL '1 minute')",
                           (str(uuid4()), json.dumps(selected)))
            run_id = str(uuid4())
            cursor.execute("INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input) "
                           "VALUES (%s, %s, 'fp-interrupted', 'running', '{}'::jsonb)", (run_id, self.versions["d:a"]))
            cursor.execute("INSERT INTO signal_card_attempts(attempt_id, run_id, attempt_number, status, reserved_eur, cost_status) "
                           "VALUES (%s, %s, 1, 'running', 0, 'unknown')", (str(uuid4()), run_id))
        self.assertEqual(self.store.daily_intake_used(date(2026, 9, 25)), 3)  # loopt nog: alles telt
        progress = self.store.daily_intake_progress()
        self.assertEqual((progress["run_status"], progress["attempts"], progress["cards_saved"]), ("running", {"running": 1}, 0))
        with self.store._connect() as connection, connection.cursor() as cursor:
            attempt_id = str(uuid4())
            cursor.execute("INSERT INTO signal_card_attempts(attempt_id, run_id, attempt_number, status, reserved_eur, cost_status, error) "
                           "VALUES (%s, %s, 2, 'invalid', 0, 'known', 'Model gaf geen geldige JSON-uitvoer.')", (attempt_id, run_id))
            cursor.execute("INSERT INTO signal_card_responses(attempt_id, raw_response) VALUES (%s, %s::jsonb)",
                           (attempt_id, json.dumps({"content": "<think>x</think>{", "provider": {"finish_reason": "stop"}})))
        sample = self.store.daily_intake_progress()["last_invalid_response"]
        self.assertEqual((sample["finish_reason"], sample["length"], sample["start"]), ("stop", 17, "<think>x</think>{"))
        self.store.mark_interrupted_daily_intake_runs()
        self.assertEqual(self.store.daily_intake_used(date(2026, 9, 25)), 1)

    def test_catch_up_runs_only_when_new_sources_wait_and_the_limit_allows(self):
        from src.radar_app.server import RadarApplication
        app = RadarApplication(SimpleNamespace(host="127.0.0.1", port=0, public_proxy_secret=None), store=self.store,
                               model_transport=lambda frozen: {})
        app.daily_intake = self.intake()
        started = app.catch_up_daily_intake()
        self.assertEqual(started["status"], "queued")
        self.assertEqual(wait_job(app, started["job_id"])["result"]["status"], "succeeded")
        self.assertEqual(app.catch_up_daily_intake()["status"], "nothing_new")
        with self.store._connect() as connection, connection.cursor() as cursor:  # één bron opnieuw laten wachten
            cursor.execute("DELETE FROM signal_card_runs WHERE source_version_id = %s", (self.versions["d:a"],))
        self.add_failed_run("d:a")
        self.assertEqual(app.catch_up_daily_intake()["status"], "nothing_new")  # alleen eerder mislukt: uurlijkse ronde wacht
        retry = app.catch_up_daily_intake(include_retries=True)  # ronde direct na een herstart
        self.assertEqual(retry["status"], "queued")
        wait_job(app, retry["job_id"])
        without_model = RadarApplication(SimpleNamespace(host="127.0.0.1", port=0, public_proxy_secret=None), store=self.store)
        self.assertEqual(without_model.catch_up_daily_intake()["status"], "disabled")
        self.assertFalse(without_model.start_intake_catch_up(first_delay=0))

    def test_triage_is_skipped_without_jev_and_journal_survives_backup(self):
        class NoJev:
            transport = None
        run = DailyIntake(self.store, FakeBatches(self.store), NoJev(), limit=100, today=lambda: date(2026, 9, 25)).run("manual")
        self.assertEqual((run["status"], run["triaged"]), ("succeeded", []))
        self.assertIn("Jev is niet ingesteld", run["note"])
        backup = Path(tempfile.gettempdir()) / f"daily-{uuid4().hex}.json"
        self.addCleanup(backup.unlink, missing_ok=True)
        self.store.backup(backup)
        restored = self.new_store()
        restored.restore(backup)
        self.assertEqual(restored.list_daily_intake_runs()[0]["run_id"], run["run_id"])

    def test_http_button_and_status(self):
        from src.radar_app.server import RadarApplication
        app = RadarApplication(SimpleNamespace(host="127.0.0.1", port=0, public_proxy_secret=None), store=self.store)
        app.daily_intake = self.intake()
        server = app.create_server()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            status, data = request(server, "GET", "/api/research/daily-intake")
            self.assertEqual((status, data["pending"], data["model_calls"]), (200, 3, 0))
            self.assertEqual(request(server, "POST", "/api/research/daily-intake", {"x": 1})[0], 400)
            status, started = request(server, "POST", "/api/research/daily-intake", {})
            self.assertEqual(status, 202, started)
            job = wait_job(app, started["job_id"])
            self.assertEqual((job["status"], job["result"]["status"]), ("succeeded", "succeeded"))
            self.assertEqual(request(server, "GET", "/api/research/daily-intake")[1]["used_today"], 3)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(2)

    def test_sync_starts_daily_intake_automatically(self):
        from src.radar_app.server import RadarApplication
        config = SimpleNamespace(host="127.0.0.1", port=0, public_proxy_secret=None)
        app = RadarApplication(config, store=self.store, model_transport=lambda frozen: {})
        app.daily_intake = self.intake()
        result = app.import_source_inventory()
        self.assertEqual(result["daily_intake"]["status"], "queued")
        job = wait_job(app, result["daily_intake"]["job_id"])
        self.assertEqual(job["result"]["trigger"], "auto")
        without_model = RadarApplication(config, store=self.store)
        self.assertEqual(without_model.import_source_inventory()["daily_intake"]["status"], "disabled")


if __name__ == "__main__":
    unittest.main()
