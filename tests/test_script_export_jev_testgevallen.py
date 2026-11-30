"""Tests voor scripts/export_jev_testgevallen.py: alleen-lezen export van Jev-runs, met een nep-cursor."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import types
import unittest
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "export_jev_testgevallen.py"
spec = importlib.util.spec_from_file_location("export_jev_testgevallen_under_test", SCRIPT)
export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export)

T1 = datetime(2026, 9, 1, 12, 0, tzinfo=timezone.utc)
T2 = datetime(2026, 10, 1, 8, 30, tzinfo=timezone.utc)


def run_row(question_type="noul", *, usage=None, cost=Decimal("0.0012"), created=T2, run_id=None, frozen="auto", model="typesafe/jev-1.13"):
    if frozen == "auto":
        frozen = {"request": {"questions": {"q1": {"type": question_type, "criteria": ["a", "b"]}}}}
    usage = {"input_tokens": 10} if usage is None else usage
    return (run_id or uuid.uuid4(), model, created, frozen, {"answers": {"q1": 1}}, usage, cost, {"uitkomst": "x"})


class FakeCursor:
    """Geeft per tabel vooraf bepaalde rijen; onthoudt iedere SQL-opdracht."""

    def __init__(self, run_rows=None, total_rows=None):
        self.run_rows = run_rows or {}
        self.total_rows = total_rows or {}
        self.statements = []
        self._result = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.statements.append(sql)
        table = next(name for name in ("signal_triage_runs", "source_scope_jev_runs") if name in sql)
        self._result = (self.total_rows if "GROUP BY" in sql else self.run_rows).get(table, [])

    def fetchall(self):
        return list(self._result)


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.read_only = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def cursor(self):
        return self._cursor


class DatabaseUrlTests(unittest.TestCase):
    def test_environment_wins_over_file(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / "env"
            env_file.write_text("RADAR_RESEARCH_DATABASE_URL=postgresql://uit-bestand\n", encoding="utf-8")
            with mock.patch.dict("os.environ", {"RADAR_RESEARCH_DATABASE_URL": "  postgresql://uit-omgeving  "}, clear=True):
                self.assertEqual(export.database_url(env_file), "postgresql://uit-omgeving")

    def test_reads_file_with_comments_quotes_and_other_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / "env"
            env_file.write_text("# commentaar\n\nGEEN_IS_REGEL\nANDERE=1\nRADAR_RESEARCH_DATABASE_URL = \"postgresql://u:p@h/db?x=1=2\"\n", encoding="utf-8")
            with mock.patch.dict("os.environ", {}, clear=True):
                self.assertEqual(export.database_url(env_file), "postgresql://u:p@h/db?x=1=2")

    def test_single_quotes_are_stripped(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / "env"
            env_file.write_text("RADAR_RESEARCH_DATABASE_URL='postgresql://h/db'\n", encoding="utf-8")
            with mock.patch.dict("os.environ", {}, clear=True):
                self.assertEqual(export.database_url(env_file), "postgresql://h/db")

    def test_missing_everywhere_exits_with_dutch_message(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / "bestaat-niet"
            with mock.patch.dict("os.environ", {}, clear=True), self.assertRaises(SystemExit) as caught:
                export.database_url(env_file)
        self.assertIn("RADAR_RESEARCH_DATABASE_URL ontbreekt", str(caught.exception))
        self.assertIn(str(env_file), str(caught.exception))

    def test_file_without_the_key_exits(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / "env"
            env_file.write_text("ANDERE=1\n", encoding="utf-8")
            with mock.patch.dict("os.environ", {"RADAR_RESEARCH_DATABASE_URL": "   "}, clear=True), self.assertRaises(SystemExit):
                export.database_url(env_file)


class ConnectTests(unittest.TestCase):
    def test_connection_is_set_to_read_only(self):
        connection = types.SimpleNamespace(read_only=False)
        fake_psycopg = types.SimpleNamespace(connect=mock.Mock(return_value=connection))
        with mock.patch.dict(sys.modules, {"psycopg": fake_psycopg}):
            result = export.connect("postgresql://h/db")
        self.assertIs(result, connection)
        self.assertTrue(connection.read_only)
        fake_psycopg.connect.assert_called_once_with("postgresql://h/db")


class PlainTests(unittest.TestCase):
    def test_converts_decimal_and_datetime_only(self):
        self.assertEqual(export._plain(Decimal("0.5")), 0.5)
        self.assertEqual(export._plain(T1), "2026-09-01T12:00:00+00:00")
        self.assertEqual(export._plain("tekst"), "tekst")
        self.assertIsNone(export._plain(None))
        self.assertEqual(export._plain(3), 3)


class IsLiveTests(unittest.TestCase):
    def test_tokens_make_a_call_live(self):
        for key in ("prompt_tokens", "input_tokens", "total_tokens", "completion_tokens"):
            self.assertTrue(export._is_live({key: 5}, None), key)

    def test_cost_makes_a_call_live(self):
        self.assertTrue(export._is_live({}, Decimal("0.01")))
        self.assertTrue(export._is_live(None, "0.5"))

    def test_zero_or_missing_usage_is_a_fake_call(self):
        self.assertFalse(export._is_live({"input_tokens": 0}, 0))
        self.assertFalse(export._is_live({}, None))
        self.assertFalse(export._is_live(None, None))
        self.assertFalse(export._is_live("geen dict", Decimal("0")))

    def test_non_numeric_tokens_are_ignored(self):
        self.assertFalse(export._is_live({"input_tokens": "12", "total_tokens": None}, None))


class LatestRunTests(unittest.TestCase):
    def test_returns_first_live_run_of_requested_type(self):
        first = uuid.uuid4()
        rows = [
            run_row("noul", usage={}, cost=None),                 # nepserver: overslaan
            run_row("choice"),                                    # verkeerd vraagtype
            run_row("noul", run_id=first, created=T1),            # gekozen
            run_row("noul"),
        ]
        cursor = FakeCursor({"signal_triage_runs": rows})
        result = export.latest_run(cursor, "signal_triage_runs", "noul")
        self.assertEqual(result["run_id"], str(first))
        self.assertEqual(result["bron_tabel"], "signal_triage_runs")
        self.assertEqual(result["gemaakt_op"], T1.isoformat())
        self.assertEqual(result["kosten_usd"], 0.0012)
        self.assertEqual(result["verzoek"]["questions"]["q1"]["type"], "noul")
        self.assertEqual(result["ruw_antwoord"], {"answers": {"q1": 1}})
        self.assertEqual(result["uitkomst_app"], {"uitkomst": "x"})

    def test_no_rows_or_no_match_returns_none(self):
        self.assertIsNone(export.latest_run(FakeCursor(), "signal_triage_runs", "noul"))
        cursor = FakeCursor({"signal_triage_runs": [run_row("choice")]})
        self.assertIsNone(export.latest_run(cursor, "signal_triage_runs", "noul"))

    def test_runs_with_missing_or_odd_frozen_input_do_not_crash(self):
        rows = [run_row(frozen=None), run_row(frozen={}), run_row(frozen={"request": {"questions": None}}),
                run_row(frozen={"request": {"questions": {"q": "geen dict"}}})]
        self.assertIsNone(export.latest_run(FakeCursor({"signal_triage_runs": rows}), "signal_triage_runs", "noul"))

    def test_query_is_a_select_that_only_takes_succeeded_jev_runs(self):
        cursor = FakeCursor()
        export.latest_run(cursor, "source_scope_jev_runs", "choice")
        sql = cursor.statements[0]
        self.assertTrue(sql.lstrip().upper().startswith("SELECT"))
        self.assertIn("status = 'succeeded'", sql)
        self.assertIn("jev", sql)
        self.assertIn("LIMIT 25", sql)


class TotalsTests(unittest.TestCase):
    def test_sums_per_status_with_first_and_last(self):
        rows = [("failed", 2, Decimal("0.01"), T1, T1), ("succeeded", 5, Decimal("0.25"), T1, T2)]
        result = export.totals(FakeCursor(total_rows={"signal_triage_runs": rows}), "signal_triage_runs")
        self.assertEqual(result["per_status"], {"failed": {"runs": 2, "kosten_usd": 0.01}, "succeeded": {"runs": 5, "kosten_usd": 0.25}})
        self.assertEqual(result["eerste"], T1.isoformat())
        self.assertEqual(result["laatste"], T2.isoformat())

    def test_empty_table(self):
        result = export.totals(FakeCursor(), "signal_triage_runs")
        self.assertEqual(result, {"per_status": {}, "eerste": None, "laatste": None})


class MainTests(unittest.TestCase):
    def run_main(self, cursor, directory, extra=None):
        connection = FakeConnection(cursor)
        target = Path(directory) / "uit.json"
        out = io.StringIO()
        with mock.patch.object(export, "database_url", return_value="postgresql://h/db"), \
                mock.patch.object(export, "connect", return_value=connection) as connect, contextlib.redirect_stdout(out):
            code = export.main(["--uit", str(target), *(extra or [])])
        return code, out.getvalue(), target, connect

    def full_cursor(self):
        totals = [("succeeded", 3, Decimal("0.1234"), T1, T2)]
        return FakeCursor(
            run_rows={"signal_triage_runs": [run_row("noul")], "source_scope_jev_runs": [run_row("choice")]},
            total_rows={"signal_triage_runs": totals, "source_scope_jev_runs": totals},
        )

    def test_writes_export_and_returns_zero_when_both_cases_found(self):
        cursor = self.full_cursor()
        with tempfile.TemporaryDirectory() as directory:
            code, output, target, connect = self.run_main(cursor, directory)
            data = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(data["noul"]["bron_tabel"], "signal_triage_runs")
        self.assertEqual(data["choice"]["bron_tabel"], "source_scope_jev_runs")
        self.assertEqual(data["totalen"]["triage"]["per_status"]["succeeded"]["runs"], 3)
        self.assertIn("Noul gevonden: ja; Choice gevonden: ja", output)
        self.assertIn("triage: 3 Jev-runs, samen $0.12340", output)
        self.assertIn(f"Geschreven: {target}", output)
        connect.assert_called_once_with("postgresql://h/db")

    def test_returns_two_when_a_case_is_missing(self):
        cursor = FakeCursor(run_rows={"signal_triage_runs": [run_row("noul")]})
        with tempfile.TemporaryDirectory() as directory:
            code, output, target, _ = self.run_main(cursor, directory)
            data = json.loads(target.read_text(encoding="utf-8"))
        self.assertEqual(code, 2)
        self.assertIsNone(data["choice"])
        self.assertIn("Choice gevonden: nee", output)
        self.assertIn("laatste None", output)

    def test_only_reads_from_the_database(self):
        cursor = self.full_cursor()
        with tempfile.TemporaryDirectory() as directory:
            self.run_main(cursor, directory)
        self.assertEqual(len(cursor.statements), 4)  # twee zoekopdrachten en twee totalen
        for sql in cursor.statements:
            self.assertTrue(sql.lstrip().upper().startswith("SELECT"), sql)
            for word in ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE", "CREATE"):
                self.assertNotRegex(sql.upper(), rf"\b{word}\b")

    def test_uit_is_required(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            export.main([])
        self.assertEqual(caught.exception.code, 2)

    def test_missing_url_stops_before_connecting(self):
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict("os.environ", {}, clear=True), \
                mock.patch.object(export, "connect") as connect, self.assertRaises(SystemExit) as caught:
            export.main(["--uit", str(Path(directory) / "x.json"), "--env-bestand", str(Path(directory) / "geen")])
        connect.assert_not_called()
        self.assertIn("ontbreekt", str(caught.exception))

    def test_output_in_missing_directory_raises_clear_oserror_after_reading(self):
        cursor = self.full_cursor()
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "bestaat-niet" / "uit.json"
            with mock.patch.object(export, "database_url", return_value="u"), mock.patch.object(export, "connect", return_value=FakeConnection(cursor)):
                with self.assertRaises(FileNotFoundError):
                    export.main(["--uit", str(target)])


if __name__ == "__main__":
    unittest.main()
