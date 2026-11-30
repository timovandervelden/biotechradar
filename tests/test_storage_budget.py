import os
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from src.radar_app import storage_budget
from src.radar_app.configuration import RadarConfig
from src.radar_app.storage import ResearchStore
from src.radar_app.storage_core import StorageBudgetError, StorageError, StorageValidationError

D = Decimal


class FakeCursor:
    """Geeft vooraf gekozen rijen terug en onthoudt de uitgevoerde SQL."""

    def __init__(self, rows=(), rowcount=1):
        self.rows = list(rows)
        self.rowcount = rowcount
        self.executed = []

    def execute(self, query, params=()):
        self.executed.append((" ".join(query.split()), params))

    def fetchone(self):
        return self.rows.pop(0) if self.rows else None


class PureHelpersTest(unittest.TestCase):
    def test_cost_values_reads_actual_cost_and_status(self):
        self.assertEqual(storage_budget.cost_values({"actual_cost_eur": "0.25", "cost_status": "known"}), (D("0.25"), "known"))
        self.assertEqual(storage_budget.cost_values({"actual_cost_eur": 0}), (D("0"), "known"))
        self.assertEqual(storage_budget.cost_values({}), (None, "unknown"))
        self.assertEqual(storage_budget.cost_values({"actual_cost_eur": None, "cost_status": "not_started"}), (None, "not_started"))

    def test_unknown_run_kind_is_rejected_everywhere(self):
        cursor = FakeCursor()
        calls = (
            lambda: storage_budget.open_attempt(cursor, "onbekend", "r", D("1"), "op"),
            lambda: storage_budget.retry_gate(cursor, "onbekend", "r", 2, unknown_message="x"),
            lambda: storage_budget.lock_attempt(cursor, "onbekend", "r", "a"),
            lambda: storage_budget.record_attempt(cursor, "onbekend", "a", status="succeeded", actual=None, cost_status="unknown"),
        )
        for call in calls:
            with self.subTest(call=call), self.assertRaisesRegex(StorageValidationError, "Onbekende soort modelrun"):
                call()
        self.assertEqual(cursor.executed, [])

    def test_a_negative_reservation_is_rejected_before_any_query(self):
        cursor = FakeCursor()
        with self.assertRaisesRegex(StorageValidationError, "niet negatief"):
            storage_budget.reserve(cursor, D("-0.01"), "op")
        self.assertEqual(cursor.executed, [])

    def test_a_missing_register_is_an_error(self):
        with self.assertRaisesRegex(StorageError, "kostenregister ontbreekt"):
            storage_budget.reserve(FakeCursor(), D("1"), "op")
        with self.assertRaisesRegex(StorageError, "kostenregister ontbreekt"):
            storage_budget.snapshot(FakeCursor())
        with self.assertRaisesRegex(StorageError, "kostenregister ontbreekt"):
            storage_budget.settle(FakeCursor(rowcount=0), D("1"), D("1"), "known")

    def test_reserve_stops_exactly_at_the_limit(self):
        # limiet, gereserveerd, uitgegeven, onbekend
        row = (D("5"), D("1"), D("2"), D("1"))
        cursor = FakeCursor([row])
        storage_budget.reserve(cursor, D("1"), "op")  # precies op de limiet is toegestaan
        self.assertIn("reserved_eur + %s", cursor.executed[-1][0])
        with self.assertRaisesRegex(StorageBudgetError, "Het budget is op"):
            storage_budget.reserve(FakeCursor([row]), D("1.000001"), "Het budget is op.")

    def test_settle_books_unknown_use_only_without_actual_cost(self):
        cases = [
            ((D("2"), None, "unknown"), ("2", "0", "2")),
            ((D("2"), D("1.5"), "unknown"), ("2", "1.5", "0")),
            ((D("2"), D("1.5"), "known"), ("2", "1.5", "0")),
            ((D("2"), None, "known"), ("2", "0", "0")),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                cursor = FakeCursor()
                storage_budget.settle(cursor, *args)
                self.assertEqual(cursor.executed[0][1][:3], expected)

    def test_an_uncertain_attempt_keeps_its_reservation(self):
        cursor = FakeCursor()
        storage_budget.settle_attempt(cursor, D("1"), "uncertain", None, "unknown")
        self.assertEqual(cursor.executed, [])
        storage_budget.settle_attempt(cursor, D("1"), "succeeded", D("0.5"), "known")
        self.assertEqual(len(cursor.executed), 1)

    def test_retry_gate(self):
        def gate(run_status, last_attempt, max_retries=2, **kwargs):
            cursor = FakeCursor([(run_status,), (last_attempt,)])
            return storage_budget.retry_gate(cursor, "signal_card", "run-1", max_retries, unknown_message="Onbekende run.", **kwargs)

        self.assertEqual(gate("succeeded", 1), {"status": "succeeded", "run_id": "run-1"})
        self.assertEqual(gate("running", 1), {"status": "running", "run_id": "run-1"})
        self.assertIsNone(gate("invalid", 0))
        self.assertIsNone(gate("invalid", 2))
        self.assertEqual(gate("invalid", 3), {"status": "blocked", "run_id": "run-1"})
        self.assertEqual(gate("uncertain", 3, max_retries=2)["status"], "blocked")
        self.assertEqual(gate("done", 1, succeeded_status="done")["status"], "succeeded")
        with self.assertRaisesRegex(StorageValidationError, "Onbekende run"):
            storage_budget.retry_gate(FakeCursor(), "signal_card", "run-1", 2, unknown_message="Onbekende run.")

    def test_lock_attempt(self):
        self.assertEqual(storage_budget.lock_attempt(FakeCursor([("0.5", "running")]), "signal_card", "r", "a"), (D("0.5"), "running"))
        self.assertIsNone(storage_budget.lock_attempt(FakeCursor(), "signal_card", "r", "a"))


DATABASE_URL = os.environ.get("RADAR_TEST_DATABASE_URL")


@unittest.skipUnless(DATABASE_URL and os.environ.get("RADAR_TEST_DATABASE_ISOLATED") == "1",
                     "RADAR_TEST_DATABASE_URL en RADAR_TEST_DATABASE_ISOLATED=1 ontbreken")
class BudgetRegisterPostgreSQLTest(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg import sql

        parts = urlsplit(DATABASE_URL)
        if parts.hostname not in {"localhost", "127.0.0.1"} or "test" not in parts.path.lower():
            self.skipTest("Alleen een expliciete lokale testdatabase is toegestaan")
        self.name = "radar_budget_test_" + uuid4().hex
        with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(self.name)))
        self.addCleanup(self.drop_database)
        url = urlunsplit(parts._replace(path="/" + self.name))
        ResearchStore(RadarConfig(url, None, "127.0.0.1", 0, Path(__file__).parents[1] / "src/radar_app/schema.sql",
                                  Path(tempfile.gettempdir()))).initialize()
        self.connection = psycopg.connect(url)
        self.addCleanup(self.connection.close)

    def drop_database(self):
        import psycopg
        from psycopg import sql

        self.connection.close()
        with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(self.name)))

    def register(self):
        with self.connection.cursor() as cursor:
            row = storage_budget.snapshot(cursor)
        return row["limit_eur"], row["reserved_eur"], row["spent_eur"], row["unknown_eur"]

    def set_limit(self, limit):
        with self.connection.cursor() as cursor:
            cursor.execute("UPDATE extraction_budget_register SET limit_eur = %s WHERE budget_key = %s", (limit, storage_budget.BUDGET_KEY))

    def make_run(self, status="running"):
        run_id, inventory_id, record_id, version_id = (str(uuid4()) for _ in range(4))
        with self.connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO source_inventory_runs(run_id, source_database_id, source_database_path, observed_at, population_count, source_identity, summary) "
                "VALUES (%s, 'test', 'test', CURRENT_TIMESTAMP, 1, '{}'::jsonb, '{}'::jsonb)", (inventory_id,))
            cursor.execute("INSERT INTO source_records(record_id, record_key, source_id, source_raw_id) VALUES (%s, %s, 'bron', 'ruw')", (record_id, record_id))
            cursor.execute(
                "INSERT INTO source_record_versions(version_id, record_id, version_number, source_version, content_hash, metadata_hash, scope_hash, payload, inventory_run_id) "
                "VALUES (%s, %s, 1, 'v1', 'c', 'm', 's', '{}'::jsonb, %s)", (version_id, record_id, inventory_id))
            cursor.execute(
                "INSERT INTO signal_card_runs(run_id, source_version_id, extraction_fingerprint, status, frozen_input) VALUES (%s, %s, %s, %s, '{}'::jsonb)",
                (run_id, version_id, run_id, status))
        return run_id

    def test_the_register_starts_empty_with_the_default_limit(self):
        self.assertEqual(self.register(), (D("5"), D("0"), D("0"), D("0")))

    def test_reserving_and_settling_moves_money_between_columns(self):
        with self.connection.cursor() as cursor:
            storage_budget.reserve(cursor, D("1.25"), "op")
            self.assertEqual(self.register()[1:], (D("1.25"), D("0"), D("0")))
            storage_budget.settle(cursor, D("1.25"), D("0.4"), "known")
        self.assertEqual(self.register()[1:], (D("0"), D("0.4"), D("0")))

    def test_an_unknown_cost_stays_as_unknown_use(self):
        with self.connection.cursor() as cursor:
            storage_budget.reserve(cursor, D("1"), "op")
            storage_budget.settle(cursor, D("1"), None, "unknown")
        self.assertEqual(self.register()[1:], (D("0"), D("0"), D("1")))

    def test_reserving_beyond_the_limit_is_refused_and_leaves_the_register_unchanged(self):
        self.set_limit(D("1"))
        with self.connection.cursor() as cursor:
            storage_budget.reserve(cursor, D("0.6"), "op")
            with self.assertRaisesRegex(StorageBudgetError, "Het budget is op"):
                storage_budget.reserve(cursor, D("0.5"), "Het budget is op.")
        self.assertEqual(self.register()[1:], (D("0.6"), D("0"), D("0")))

    def test_settling_never_makes_the_reservation_negative(self):
        with self.connection.cursor() as cursor:
            storage_budget.settle(cursor, D("2"), D("1"), "known")
        self.assertEqual(self.register()[1:], (D("0"), D("1"), D("0")))

    def test_a_missing_register_row_is_reported(self):
        with self.connection.cursor() as cursor:
            cursor.execute("DELETE FROM extraction_budget_register")
            for call in (lambda: storage_budget.reserve(cursor, D("1"), "op"), lambda: storage_budget.snapshot(cursor),
                         lambda: storage_budget.settle(cursor, D("1"), D("1"), "known")):
                with self.assertRaisesRegex(StorageError, "kostenregister ontbreekt"):
                    call()

    def test_attempt_lifecycle_numbers_attempts_and_settles_the_budget(self):
        run_id = self.make_run()
        with self.connection.cursor() as cursor:
            first = storage_budget.open_attempt(cursor, "signal_card", run_id, D("0.5"), "op")
            second = storage_budget.open_attempt(cursor, "signal_card", run_id, D("0.5"), "op")
            cursor.execute("SELECT attempt_number FROM signal_card_attempts WHERE run_id = %s ORDER BY attempt_number", (run_id,))
            self.assertEqual([row[0] for row in cursor.fetchall()], [1, 2])
            self.assertEqual(self.register()[1], D("1"))

            self.assertEqual(storage_budget.lock_attempt(cursor, "signal_card", run_id, first), (D("0.5"), "running"))
            storage_budget.record_attempt(cursor, "signal_card", first, status="succeeded", actual=D("0.3"), cost_status="known", raw_response={"ok": True})
            storage_budget.settle_attempt(cursor, D("0.5"), "succeeded", D("0.3"), "known")
            storage_budget.record_attempt(cursor, "signal_card", second, status="uncertain", actual=None, cost_status="unknown", error="onzeker")
            storage_budget.settle_attempt(cursor, D("0.5"), "uncertain", None, "unknown")

            cursor.execute("SELECT status, actual_cost_eur, cost_status, raw_response, error FROM signal_card_attempts WHERE attempt_id = %s", (first,))
            self.assertEqual(cursor.fetchone(), ("succeeded", D("0.3"), "known", {"ok": True}, None))
            cursor.execute("SELECT status, actual_cost_eur, error FROM signal_card_attempts WHERE attempt_id = %s", (second,))
            self.assertEqual(cursor.fetchone(), ("uncertain", None, "onzeker"))
        # De onzekere poging houdt haar reservering; de geslaagde poging is afgeboekt.
        self.assertEqual(self.register()[1:], (D("0.5"), D("0.3"), D("0")))

    def test_an_attempt_that_does_not_fit_the_budget_leaves_no_row(self):
        self.set_limit(D("0.4"))
        run_id = self.make_run()
        with self.connection.cursor() as cursor:
            with self.assertRaises(StorageBudgetError):
                storage_budget.open_attempt(cursor, "signal_card", run_id, D("0.5"), "Het budget is op.")
            cursor.execute("SELECT COUNT(*) FROM signal_card_attempts WHERE run_id = %s", (run_id,))
            self.assertEqual(cursor.fetchone()[0], 0)

    def test_retry_gate_blocks_after_the_frozen_number_of_retries(self):
        run_id = self.make_run("invalid")
        with self.connection.cursor() as cursor:
            self.assertIsNone(storage_budget.retry_gate(cursor, "signal_card", run_id, 1, unknown_message="Onbekend."))
            storage_budget.open_attempt(cursor, "signal_card", run_id, D("0.1"), "op")
            storage_budget.open_attempt(cursor, "signal_card", run_id, D("0.1"), "op")
            cursor.execute("UPDATE signal_card_runs SET status = 'running' WHERE run_id = %s", (run_id,))
            self.assertEqual(storage_budget.retry_gate(cursor, "signal_card", run_id, 1, unknown_message="Onbekend."),
                             {"status": "running", "run_id": run_id})
            cursor.execute("UPDATE signal_card_runs SET status = 'invalid' WHERE run_id = %s", (run_id,))
            self.assertEqual(storage_budget.retry_gate(cursor, "signal_card", run_id, 1, unknown_message="Onbekend.")["status"], "blocked")
            self.assertIsNone(storage_budget.retry_gate(cursor, "signal_card", run_id, 2, unknown_message="Onbekend."))
            with self.assertRaisesRegex(StorageValidationError, "Onbekend"):
                storage_budget.retry_gate(cursor, "signal_card", str(uuid4()), 1, unknown_message="Onbekend.")


if __name__ == "__main__":
    unittest.main()
